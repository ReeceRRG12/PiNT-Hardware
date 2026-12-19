# Pi Network Tools | PiNT Hardware

**v0.4 · Pi 4 Model B · ready for bench testing**

PiNT is a portable switch port tester. Plug Ethernet into a port and read the results on a phone connected to the PiNT hotspot, or on an optional 3.5-inch touchscreen. The dashboard works without internet access after installation.

## Fresh SD card to dashboard

Use a **spare microSD card** (16 GB or larger), a Pi 4 Model B, a suitable power supply and an Ethernet cable. Keep your working card for comparison. This installer targets a fresh Raspberry Pi OS Lite installation. It does not migrate v0.3, reformat a card or install an OS.

1. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select Pi 4 and **Raspberry Pi OS (Legacy, 64-bit) Lite**, Debian **Bookworm**. The [OS downloads page](https://www.raspberrypi.com/software/operating-systems/) also lists the Legacy Lite image. Trixie Lite 64-bit is an alternative for a headless build only.
2. Set hostname `pint`, your own username, SSH access (preferably a key) and the correct wireless country. Leave Wi-Fi network credentials blank. If your Imager doesn't set the country, the installer will ask.
3. Connect Ethernet to an internet-connected setup network with DHCP, power on and allow the first boot to finish. Your computer must be able to reach the Pi. Use a setup network outside `192.168.50.0/24`. The Pi needs access to the OS repositories and PyPI during setup.
4. SSH into the Pi over Ethernet as the user you created. For example, use `ssh reece@pint.local` or substitute the wired IP address from your router. Verify the SSH host key. Run this one command **in the Pi's SSH terminal**.

```sh
pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.4/bootstrap.sh) && bash -c "$pint"
```

The [bootstrap script](bootstrap.sh) downloads the tagged v0.4 source into a private temporary folder, starts the [installer](installer/install.py) and removes the download on exit. Run it as your normal Pi user. It will ask for sudo access when needed. Git is unnecessary.

Choose **N** for the phone dashboard or **Y** to add the [experimental MPI3501 kiosk](docs/kiosk.md). The installer prints the unique hotspot password on your terminal. Save it privately. Only the kiosk needs a reboot, which you can schedule at the prompt.

5. Join **PiNT** from your phone. Stay connected if it warns that the network has no internet. Open **[http://192.168.50.1:5000](http://192.168.50.1:5000)**. This address works without name resolution. Disconnect the setup Ethernet cable and the dashboard should stay available.

The installer checks the local API, packet listeners, Wi-Fi profile, DHCP listener and web socket. Verify a phone can connect and the dashboard is isolated from Ethernet using the [bench checklist](docs/bench.md). A real Pi is still needed to validate the v0.4 installation and display.

## Alternative commands and updates

To install from an extracted copy on your Mac or Linux computer instead, run `./setup.command` from the project folder and enter the login when prompted. This route opens two SSH sessions. To select a mode directly, replace the example login below with your own.

```sh
./setup.command reece@pint.local --headless
./setup.command reece@pint.local --kiosk
```

If the files are **already on the Pi**, run `bash install.sh` in their directory. Use a wired SSH session or a local console. The launcher and installer support the same mode flags. No Git client is required on the Pi.

To update, reconnect the Pi by Ethernet and rerun the command from the new release folder. Setup builds a fresh virtual environment, keeps the previous working release, preserves the hotspot password and saves changed PiNT configuration under `/var/backups/pint/`. A failed service check triggers an attempt to restore the previous application and configuration. Package changes, accounts and radio settings are outside that rollback. The optional kiosk installs after the web setup succeeds. Selecting `--headless` skips display configuration and leaves an existing kiosk untouched. See [disable the kiosk](docs/kiosk.md#return-to-headless-operation) to remove it.

## Using PiNT

| Tab | What to look for |
| --- | --- |
| Device | Wired address, subnet, gateway, DNS, MAC and DHCP information reported by NetworkManager |
| Interface | Link status, negotiated speed, duplex, rates and cumulative interface counters. These do not certify cable wiring. |
| L2 | LLDP and CDP chassis, port, label, advertised VLAN and management address where available |
| mDNS | Announced services and resolved IPv4 addresses. One device can have several services. |
| DHCP | Current wired lease options in passive mode, or an offer in active mode |

The header shows the link and discovery mode. Tap the clock to refresh the displayed readings. Moving the cable clears the discovery session, including outstanding DHCP results. The interface counters are totals since the interface started. A switch must advertise LLDP or CDP for neighbours to appear.

**Passive is the initial default.** PiNT listens for announcements and reads the current lease. Raspberry Pi OS still sends ordinary traffic, including DHCP. On a network where you have permission, add `--active` at installation to send periodic mDNS queries and a DHCP DISCOVER using the Pi's own Ethernet MAC. PiNT waits for an offer and does not take out a second lease. Set `--passive` to switch back. Repeat installs preserve this choice when neither flag is supplied.

## Security and recovery

- The dashboard uses HTTP with no separate login. Share the hotspot password only with people authorised to see the readings. The Waitress server listens on loopback and a systemd socket serves the dashboard on `wlan0`. The installer blocks forwarding to and from the hotspot and provides DHCP only on Wi-Fi. It leaves your SSH configuration in place.
- PiNT runs as `pint-svc` with the raw packet capability. NetworkManager continues to own Ethernet. The installer reserves the Wi-Fi radio for a local management access point without internet sharing.
- For connection problems, password recovery and logs see [troubleshooting](docs/troubleshooting.md). For local tests and simulated readings see [contributing](CONTRIBUTING.md).

## What's changed

v0.4 introduces the SSH installer, passive lease view, listener health, per-link discovery, corrected LLDP and CDP identifiers, mDNS expiry, multiple DHCP values, local dashboard assets and repeatable offline tests. It replaces the v0.3 manual hotspot and kiosk instructions. See the [v0.3 source](https://github.com/ReeceRRG12/PiNT-Hardware/tree/2ac5d1d85f0484d5280be69ae690df5284ac6fa9) for the previous build.

Early versions of PiNT Hardware were developed with [Claude](https://claude.ai) by Anthropic.

[Pi Network Tools](https://pinetworktools.com) · [MIT licence](LICENSE)
