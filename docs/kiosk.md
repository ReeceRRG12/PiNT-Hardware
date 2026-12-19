# MPI3501 kiosk on Pi 4

**Experimental.** This setup targets the 3.5-inch MPI3501 with an ILI9486 display and XPT2046 resistive touch controller. It needs a bench check on the actual panel. Other 3.5-inch boards can use different pins or controllers.

## First boot

1. Fit the display with the Pi powered off. Use a spare card and Raspberry Pi OS **Lite (Legacy, 64-bit, Bookworm)**. Keep the existing card for recovery.
2. Follow the [main setup guide](../README.md) and replace `--headless` with `--kiosk` in the GitHub command. Alternatively, run `./setup.command reece@pint.local --kiosk` from the project folder on your computer, using your own Pi login.
3. Once the installer finishes, check the hotspot dashboard, then reboot the Pi. The screen services are enabled for the next boot. No console login is needed.
4. Confirm the screen shows all five tabs in portrait, including with Ethernet unplugged. Tap each tab and scroll a long panel to check touch alignment. Power-cycle once to check automatic startup.

The installer uses the [panel pinout](https://www.lcdwiki.com/3.5inch_RPi_Display#Interface) and the [Pi kernel overlays](https://github.com/raspberrypi/linux/blob/rpi-6.12.y/arch/arm/boot/dts/overlays/README). SPI0 CE0 drives the display at 16 MHz with BCM GPIO 25 for reset and 24 for data selection. CE1 serves touch with IRQ on GPIO 17. PiNT uses the built-in `fbtft` and `ads7846` overlays. Do not combine these with LCD-show or another SPI display configuration.

The installer saves the first boot configuration in `/var/backups/pint-kiosk/config.txt.original`. It adds a marked block to `/boot/firmware/config.txt`. Only the display service runs Xorg as root to access the framebuffer and virtual terminal. Chromium runs with its normal sandbox under the separate `pint-kiosk` account. It waits for the local X server and dashboard API. Both services restart automatically after an unexpected exit. No extra DHCP client or Ethernet service is installed.

## If the display stays blank

Use SSH over the management connection to check the following.

```sh
cat /sys/class/graphics/fb*/name
grep -i ADS7846 /proc/bus/input/devices
sudo journalctl -b -u pint-display -u pint-kiosk -u pint --no-pager -n 80
curl -sS http://127.0.0.1:5000/api/health
```

- **No `fb_ili9486`**. Check the board model, seating, boot configuration and kernel messages with `sudo journalctl -b -k | grep -Ei 'spi|ili9486|ads7846'`. The service finds the framebuffer by name, so the number can change between boots.
- **Framebuffer present but no browser**. Check `/var/log/Xorg.0.log` and the service logs. Xorg uses virtual terminal 7. Confirm that the local API returns JSON.
- **No touch device**. Check for `ADS7846 Touchscreen` and the `ads7846` overlay before attempting calibration.
- **Upside down**. Edit the PiNT block using `sudoedit /boot/firmware/config.txt`, change `rotate=0` to `rotate=180`, reboot and check touch alignment. The installer preserves either portrait setting. Keep unrelated changes outside the block.

## Calibrate touch if needed

The supplied settings are a starting point from v0.3. Once Xorg is running, use SSH to pause Chromium and launch the [touch calibration tool](https://manpages.debian.org/bookworm/xinput-calibrator/xinput_calibrator.1.en.html).

```sh
sudo systemctl stop pint-kiosk
sudo -u pint-kiosk env DISPLAY=:0 XAUTHORITY=/run/pint-display/Xauthority \
    xinput_calibrator --output-type xorg.conf.d
```

Tap the crosshairs. Copy the reported `Calibration` and `SwapAxes` settings into the existing input section and restart both services.

```sh
sudoedit /etc/X11/xorg.conf.d/99-pint-touch.conf
sudo systemctl restart pint-display pint-kiosk
```

Reinstalling preserves this file.

## Return to headless operation

These commands stop automatic screen startup and remove only PiNT's display block. The installed packages, dedicated user and touch calibration stay available for a later reinstall. The web app and hotspot continue to run.

```sh
sudo systemctl disable --now pint-kiosk.service pint-display.service
sudo python3 -I /usr/local/lib/pint-kiosk/boot_config.py remove
sudo reboot
```

If SSH is unavailable, power down, mount the boot partition on another computer and remove the lines from `# BEGIN PiNT MPI3501` through `# END PiNT MPI3501` in `config.txt`. After boot, disable the two screen services over SSH. Restoring the full backup can discard later configuration changes.
