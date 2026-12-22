# MPI3501 kiosk on Pi 4

PiNT v0.8.1 supports kiosk setup on Raspberry Pi OS Lite 64-bit, Bookworm or Trixie. It targets the 3.5-inch MPI3501 with a 320 × 480 ILI9486 portrait display and resistive touch recognised as `ADS7846 Touchscreen`. Check your board's controllers and [pinout](https://www.lcdwiki.com/3.5inch_RPi_Display#Interface). Other 3.5-inch boards can use different wiring.

The phone at `http://192.168.50.1:5000/` and local screen at `http://127.0.0.1:5000/kiosk` share readings. Only the kiosk fits Chromium to 320 × 480 and adds large **Page up** and **Page down** buttons for readings and Settings.

These screenshots use [simulated readings](../CONTRIBUTING.md#develop-without-a-pi) and show the earlier header icon. Each tap leaves a fifth of the previous page in view. The buttons dim at the top and bottom.

<p align="center">
  <img src="screenshots/kiosk.png" width="45%" alt="Kiosk Overview with switch port, wired address and page buttons above the five tabs">
  <img src="screenshots/kiosk-settings.png" width="45%" alt="Kiosk Settings with an independent pair of page buttons and display mode status">
</p>

## First boot

1. Fit the display with the Pi powered off. For a fresh installation, use a spare card. For an existing PiNT installation, follow the [v0.8.1 upgrade instructions](../README.md#local-installation-and-updates).
2. Use the [full GitHub installer](../README.md#fresh-sd-card-to-dashboard) over wired SSH. Replace `--headless` with `--kiosk`. Alternatively, run `bash setup.command --kiosk` from the extracted v0.8.1 folder on your computer.
3. Save the hotspot password privately. A fresh card needs a reboot to load the drivers. Schedule it when prompted or run `sudo reboot` when ready. If the display starts immediately, skip the reboot.
4. Connect again over Ethernet and run `pint-check`. Check the phone dashboard, then verify all five tabs fit the actual panel. Tap near each corner, page through a long reading and open Settings. A service check alone cannot confirm touch alignment or screen fit.

## How PiNT handles display drivers

**Fresh card.** PiNT saves the original boot configuration in `/var/backups/pint-kiosk/config.txt.original` before adding a marked block to `/boot/firmware/config.txt`. It uses the [built-in overlays](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/README) `fbtft` on SPI0 CE0 (16 MHz, reset GPIO 25, data GPIO 24) and `ads7846` on CE1 (IRQ GPIO 17). This fresh-card path still needs physical verification.

**Working display.** The Trixie bench card used `dtoverlay=tft35a:rotate=0` with a 16-bit `fb_ili9486` framebuffer at 320 × 480 and calibrated ADS7846 touch. The panel was checked manually after fitting the browser window. PiNT reuses a matching working setup without replacing the overlay. If a driver conflicts or the existing panel is unavailable, inspect the configuration before proceeding. Never stack another display overlay on top.

## Switch display mode

Follow [Settings → Display mode](../README.md#display-mode) for the one-use private form. Alternatively, run `sudo pint-display kiosk` on the Pi over wired SSH. The first setup may need internet access to install display packages. Keep SSH open until the command finishes. It tells you if a reboot is needed and never reboots automatically.

Xorg uses the framebuffer on virtual terminal 7. Chromium runs with its normal sandbox as `pint-kiosk`. Both screen services start automatically while enabled. No console login is needed.

## If the display stays blank

Run these commands on the Pi over wired SSH.

```sh
for fb in /sys/class/graphics/fb[0-9]*; do
    cat "$fb/name" "$fb/virtual_size" "$fb/bits_per_pixel"
done
grep -i ADS7846 /proc/bus/input/devices
sudo journalctl -b -u pint-display -u pint-kiosk -u pint --no-pager -n 80
curl -sS http://127.0.0.1:5000/api/health
```

- Look for `fb_ili9486`, `320,480` and `16` together, plus `ADS7846 Touchscreen`. The framebuffer number can change between boots. If any are missing, check the panel, wiring and boot settings before calibration. Read kernel messages with `sudo journalctl -b -k | grep -Ei 'spi|ili9486|ads7846'`.
- If the panel is detected but the browser is missing, check `/var/log/Xorg.0.log`, both service logs and the local API response.
- If the screen is upside down and PiNT added its own block, use `sudoedit /boot/firmware/config.txt` to change only that block’s `rotate=0` to `rotate=180`. Reboot and check alignment. Leave existing third-party overlays alone.

## Calibrate touch if needed

Skip this if touch is already accurate. Once Xorg is running, use wired SSH to pause Chromium and launch the [touch calibration tool](https://manpages.debian.org/bookworm/xinput-calibrator/xinput_calibrator.1.en.html).

```sh
sudo systemctl stop pint-kiosk
sudo -u pint-kiosk env DISPLAY=:0 XAUTHORITY=/run/pint-display/Xauthority \
    xinput_calibrator --output-type xorg.conf.d
```

Tap the crosshairs. PiNT uses `/etc/X11/xorg.conf.d/99-pint-touch.conf` when present. A working `tft35a` setup may use `/etc/X11/xorg.conf.d/99-calibration.conf` instead. Back up the active file, then use `sudoedit` to update only `Calibration` and `SwapAxes` in its ADS7846 section. Leave the temporary copy under `/run/pint-display/` alone. Restart the display first, then Chromium.

```sh
sudo systemctl restart pint-display.service
sudo systemctl start pint-kiosk.service
```

Tap each corner again to check the result. No reboot is needed for calibration.

## Return to headless operation

Choose **Headless (phone only)** in the private form or run this on the Pi over wired SSH.

```sh
sudo pint-display headless
```

This stops and disables `pint-kiosk.service` and `pint-display.service` without rebooting. The phone dashboard and hotspot stay available. Drivers, boot settings, touch calibration and packages remain in place for a later switch back. The installer flag `--headless` simply skips display setup and leaves any existing kiosk running.
