#!/bin/bash
# Run only after the parent installer has configured and checked the web app.
set -euo pipefail
cd "$(dirname "$0")"
fail() { echo "PiNT kiosk: $*" >&2; exit 1; }

[[ $EUID == 0 ]] || fail 'Run the PiNT installer as root.'
# shellcheck source=/dev/null
source /etc/os-release
[[ ${VERSION_CODENAME:-} == bookworm ]] || fail 'The display requires the Bookworm Lite image.'
[[ ! -e /etc/systemd/system/display-manager.service ]] || fail 'A desktop display manager is already configured. Use Lite.'
for overlay in fbtft ads7846; do
    [[ -f /boot/firmware/overlays/$overlay.dtbo ]] || fail "Missing $overlay overlay."
done
python3 -I boot_config.py check

if id -u pint-kiosk >/dev/null 2>&1; then
    [[ $(getent passwd pint-kiosk | cut -d: -f6-7) == /run/pint-kiosk:/usr/sbin/nologin &&
       $(id -gn pint-kiosk) == pint-kiosk && $(id -u pint-kiosk) != 0 ]] ||
       fail 'Existing pint-kiosk account is not a PiNT kiosk user.'
fi

DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    chromium chromium-sandbox fonts-dejavu-core dbus-daemon curl xauth x11-utils \
    xserver-xorg-core xserver-xorg-video-fbdev xserver-xorg-input-evdev xinput-calibrator
[[ -x /usr/lib/xorg/Xorg && -x /usr/bin/chromium ]] || fail 'Check the Xorg and Chromium packages.'

if ! id -u pint-kiosk >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /run/pint-kiosk \
        --shell /usr/sbin/nologin pint-kiosk
fi

install -d -m 0755 /usr/local/lib/pint-kiosk /etc/X11/xorg.conf.d
install -m 0755 start-display start-browser boot_config.py /usr/local/lib/pint-kiosk/
install -m 0644 pint-display.service pint-kiosk.service /etc/systemd/system/
# A screen's calibration belongs to the device. Do not reset it on updates.
touch_config=/etc/X11/xorg.conf.d/99-pint-touch.conf
if [[ ! -e $touch_config ]]; then
    install -m 0644 touch.conf "$touch_config"
fi
python3 -I boot_config.py enable
systemctl daemon-reload
systemctl enable pint-display.service pint-kiosk.service
echo 'PiNT kiosk configured for the next boot. Reboot when ready and check the display and touch alignment.'
