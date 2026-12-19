#!/bin/bash
# The full installer and the private Settings helper hold the PiNT install lock.
set -euo pipefail
umask 022
cd "$(dirname "$0")"
fail() { echo "PiNT kiosk: $*" >&2; exit 1; }

[[ $EUID == 0 ]] || fail 'Run the PiNT installer as root.'
case ${1:-kiosk} in
    headless)
        for service in pint-kiosk.service pint-display.service; do
            if [[ -f /etc/systemd/system/$service ]]; then
                systemctl disable --now "$service"
            fi
        done
        echo 'Screen services disabled. PiNT remains available on the phone.'
        exit 0 ;;
    kiosk|check) ;;
    *) fail 'Choose kiosk or headless.' ;;
esac
# shellcheck source=/dev/null
source /etc/os-release
[[ ${VERSION_CODENAME:-} == bookworm || ${VERSION_CODENAME:-} == trixie ]] ||
    fail 'Use Raspberry Pi OS Lite Bookworm or Trixie.'
[[ ! -e /etc/systemd/system/display-manager.service ]] || fail 'A desktop display manager is configured. Use Lite.'
if [[ -S /tmp/.X11-unix/X0 ]] && ! systemctl is-active --quiet pint-display.service; then
    fail 'X display :0 is already in use. Leave the existing session running.'
fi
plan=$(python3 -I boot_config.py plan)
if [[ $plan != legacy ]]; then
    for overlay in fbtft ads7846; do
        [[ -f /boot/firmware/overlays/$overlay.dtbo ]] || fail "Missing $overlay overlay."
    done
fi

if id -u pint-kiosk >/dev/null 2>&1; then
    [[ $(getent passwd pint-kiosk | cut -d: -f6-7) == /run/pint-kiosk:/usr/sbin/nologin &&
       $(id -gn pint-kiosk) == pint-kiosk && $(id -u pint-kiosk) != 0 ]] ||
       fail 'Existing pint-kiosk account is not a PiNT kiosk user.'
fi
[[ ${1:-} != check ]] || exit 0

packages=(chromium chromium-sandbox fonts-dejavu-core dbus-daemon curl xauth x11-utils xdotool
          xserver-xorg-core xserver-xorg-video-fbdev xserver-xorg-input-evdev xinput-calibrator)
missing=()
for package in "${packages[@]}"; do
    if [[ $(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true) != 'install ok installed' ]]; then
        missing+=("$package")
    fi
done
if (( ${#missing[@]} )); then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -o APT::Update::Error-Mode=any
    apt-get install -y --no-remove --no-install-recommends "${missing[@]}"
fi
[[ -x /usr/lib/xorg/Xorg && -x /usr/bin/chromium ]] || fail 'Check the Xorg and Chromium packages.'

if ! id -u pint-kiosk >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /run/pint-kiosk \
        --shell /usr/sbin/nologin pint-kiosk
fi

install -d -m 0755 /usr/local/lib/pint-kiosk /etc/X11/xorg.conf.d
install -m 0755 start-display start-browser boot_config.py /usr/local/lib/pint-kiosk/
install -m 0644 pint-display.service pint-kiosk.service /etc/systemd/system/
touch_config=/etc/X11/xorg.conf.d/99-pint-touch.conf
old_config=/etc/X11/xorg.conf.d/99-calibration.conf
if [[ ! -e $touch_config ]]; then
    if [[ $plan == legacy && -f $old_config ]] && grep -q 'ADS7846 Touchscreen' "$old_config"; then
        echo 'Using existing ADS7846 calibration.'
    else
        install -m 0644 touch.conf "$touch_config"
    fi
fi
if [[ $plan == boot ]]; then python3 -I boot_config.py enable; fi
systemctl daemon-reload
systemctl enable pint-display.service pint-kiosk.service
if [[ $plan == boot ]]; then
    echo 'Kiosk enabled. Reboot when ready to load the display drivers.'
    exit 10
fi

systemctl stop pint-kiosk.service
if ! systemctl restart pint-display.service || ! systemctl start pint-kiosk.service; then
    systemctl disable --now pint-kiosk.service pint-display.service
    fail 'Screen startup failed. Check journalctl -u pint-display -u pint-kiosk. Phone access remains available.'
fi
echo 'Kiosk and phone dashboard are running.'
