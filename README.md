# Pi Network Tools | PiNT Hardware

**v0.6 development build · Pi 4 Model B · headless or optional touchscreen**

PiNT is a portable switch port tester. Plug Ethernet into a port and read the results on a phone connected to the PiNT hotspot, or on an optional 3.5-inch touchscreen. The dashboard works without internet access after installation. Checking GitHub for updates needs internet access.

Use the extracted **v0.6** folder to test the new settings and network tools. The published one-command installer below installs **v0.5**. It is intended for a fresh card.

## Fresh SD card to dashboard

Use a **spare microSD card** (16 GB or larger), a Pi 4 Model B, a suitable power supply and an Ethernet cable. Keep your working card for comparison. This installer targets a fresh Raspberry Pi OS Lite installation. It does not migrate v0.3, reformat a card or install an OS.

1. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select Pi 4 and **Raspberry Pi OS (Legacy, 64-bit) Lite**, Debian **Bookworm**. The [OS downloads page](https://www.raspberrypi.com/software/operating-systems/) also lists the Legacy Lite image. Trixie Lite 64-bit is an alternative for a headless build only.
2. Set hostname `pint`, your own username, SSH access (preferably a key) and the correct wireless country. Leave Wi-Fi network credentials blank. If your Imager doesn't set the country, the installer will ask.
3. Connect Ethernet to an internet-connected setup network with DHCP, power on and allow the first boot to finish. Your computer must be able to reach the Pi. Use a setup network outside `192.168.50.0/24`. The Pi needs access to the OS repositories and PyPI during setup.
4. For **v0.6**, run `./setup.command --headless` in the extracted project folder on your Mac or Linux computer. Enter your username, or `username@wired-IP` if name resolution fails. Verify the SSH host key on first connection. The launcher uses two SSH sessions.

   For **published v0.5** instead, SSH into the Pi over Ethernet with your Imager account, for example `ssh reece@pint.local`. Run this single command in the Pi's terminal.

   ```sh
   pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.5/bootstrap.sh) && bash -c "$pint" bash --headless
   ```

   For the optional MPI3501 on Bookworm, replace `--headless` with `--kiosk`. See the [display guide](docs/kiosk.md). Only the kiosk needs a reboot, which you can schedule at the prompt.

   Keep the hotspot password shown in Terminal private. A fresh installation generates three groups of five lowercase letters. Type one space between groups. Updates keep your existing password, even if it uses the older format.

5. Join **PiNT** from your phone. Stay connected if it warns that the network has no internet. Open **[http://192.168.50.1:5000](http://192.168.50.1:5000)**. This address works without name resolution. Disconnect the setup Ethernet cable and the dashboard should stay available.

6. On the Pi, run `pint-check` to check the installation, including listener health, the local API, the access point and the dashboard bindings. Then follow the [hardware checklist](docs/bench.md) to test from a second device.

## Local installation and updates

If the files are **already on the Pi**, run `bash install.sh` in their directory. Use a wired SSH session or a local console. The launcher and installer support the same mode flags. No Git client is required on the Pi.

To update, reconnect the Pi by Ethernet and rerun the command from the new release folder. Setup builds a fresh virtual environment, keeps the previous working release, preserves the hotspot password and saves changed PiNT configuration under `/var/backups/pint/`. A failed service check triggers an attempt to restore the previous application and configuration. Package changes, accounts and radio settings are outside that rollback. The optional kiosk installs after the web setup succeeds. Selecting `--headless` skips display configuration and leaves an existing kiosk untouched. See [disable the kiosk](docs/kiosk.md#return-to-headless-operation) to remove it.

The first upgrade from v0.5 to v0.6 requires the full installer above. Once installed, run `sudo pint-update check` over SSH to compare the running app with the newest stable GitHub tag. Run `sudo pint-update install` to install a newer compatible app. If the installer, dependencies or system configuration have changed, use the new release's full installer. Updates require internet access.

Run `sudo pint-update rollback` to swap back to the retained app and its Python environment without internet access. A first installation has no previous build. Both commands check the running app after switching and attempt recovery on failure. They leave hotspot settings and display calibration in place. Reload open dashboard pages after switching versions.

## Using PiNT

| Tab | What to look for |
| --- | --- |
| Overview | Current switch port and VLAN, Ethernet address, gateway, DNS, device details and listener health |
| Link | On-demand gateway and DNS test, link speed, duplex, recent receive and transmit rates, errors and drops. These do not certify cable wiring. |
| Switch | LLDP and CDP chassis, port, label, advertised VLAN and management address where available |
| mDNS | Announced services and resolved IPv4 addresses. One device can have several services. |
| DHCP | Current wired lease options in passive mode, or an offer in active mode |

The header shows the link and discovery mode. Tap the refresh icon to read the latest snapshot. All panels update together every three seconds. Moving the cable clears the discovery session, including outstanding DHCP results. The traffic chart shows up to 60 seconds on a shared scale. Connection counters start when the monitor first sees link up and reset on a cable change or service restart. Interface totals are cumulative. Unknown readings indicate unavailable data or a counter reset. A switch must advertise LLDP or CDP for neighbours to appear.

**Passive is the initial default.** PiNT listens for announcements and reads the current lease. Raspberry Pi OS still sends ordinary traffic, including DHCP. On a network where you have permission, add `--active` at installation to send periodic mDNS queries and a DHCP DISCOVER using the Pi's own Ethernet MAC. PiNT waits for an offer and does not take out a second lease. Set `--passive` to switch back. Repeat installs preserve this choice when neither flag is supplied.

**Link → Run test** sends up to three pings to the wired gateway and asks the first usable wired DNS server for an IPv4 address for the chosen name. Use a name that the site can resolve. A gateway may ignore pings even when routing works. The test runs only when requested, including in passive mode, and does not change discovery settings.

## Settings in v0.6

Open the cog in the dashboard header. Choose Dark, Light or High contrast for this browser, manually check GitHub for a newer version, or preview and download a support report. The report includes temperature, power warnings when available, free space and local health checks. It excludes addresses, passwords, hostnames, raw logs and packet contents. Review it before sharing.

**Change hotspot password** opens the instructions for a private form. Use a computer on the wired network with the Pi and replace the example login and host with yours.

```sh
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 admin@pint.local sudo pint-hotspot
```

Open the private link printed by SSH on that computer within five minutes. Keep Terminal open, enter and confirm the new password, then select **Change password**. The form accepts 12 to 63 letters, digits, single spaces and `. _ ! @ + = ? -`. Keep a private copy. Rejoin PiNT with the new password after the hotspot restarts. If necessary, forget the old Wi-Fi network on your phone. The regular dashboard never receives the password. See [password recovery](docs/troubleshooting.md#wi-fi-or-dashboard-unavailable) if you lose it.

## Security and recovery

- The dashboard uses HTTP with no separate login. Share the hotspot password only with people authorised to see the readings. The Waitress server listens on loopback and a systemd socket serves the dashboard on `wlan0`. The installer blocks forwarding to and from the hotspot and provides DHCP only on Wi-Fi. It leaves your SSH configuration in place.
- PiNT runs as `pint-svc` with the raw packet capability. Setup leaves wired networking in place and reserves the Wi-Fi radio for a local management access point without internet sharing. On a fresh installation NetworkManager normally manages Ethernet.
- For connection problems, password recovery and logs see [troubleshooting](docs/troubleshooting.md). For local tests and simulated readings see [contributing](CONTRIBUTING.md).

## What's changed

v0.6 adds the on-demand network test, Settings, support report, SSH update tools and private password form.

[v0.5](https://github.com/ReeceRRG12/PiNT-Hardware/tree/v0.5) added the port overview, bottom navigation on small displays, a responsive layout, per-connection diagnostics, a single dashboard snapshot, a throughput graph and the local `pint-check` command.

v0.4 introduced the SSH installer, passive lease view, listener health, per-link discovery, corrected LLDP and CDP identifiers, mDNS expiry, multiple DHCP values, local dashboard assets and repeatable offline tests. It replaces the v0.3 manual hotspot and kiosk instructions. See the [v0.3 source](https://github.com/ReeceRRG12/PiNT-Hardware/tree/2ac5d1d85f0484d5280be69ae690df5284ac6fa9) for the previous build.

Early versions of PiNT Hardware were developed with [Claude](https://claude.ai) by Anthropic.

[Pi Network Tools](https://pinetworktools.com) · [MIT licence](LICENSE)
