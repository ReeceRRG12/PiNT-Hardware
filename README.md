# Pi Network Tools | PiNT Hardware

**v0.7 preview · Pi 4 Model B · headless or optional touchscreen**

PiNT is a portable switch port tester. Plug Ethernet into a port and read the results on a phone connected to the PiNT hotspot, or on an optional 3.5-inch touchscreen. The dashboard works without internet access after installation. Checking GitHub for updates needs internet access.

**[Set up with Codex or Claude](#set-up-with-codex-or-claude)** · [Install over SSH](#fresh-sd-card-to-dashboard) · [Screenshots](#screenshots) · [Update or roll back](#local-installation-and-updates)

## Set up with Codex or Claude

Start with a freshly flashed card in a Raspberry Pi 4 Model B. If you still need to prepare it, follow [steps 1 to 3](#fresh-sd-card-to-dashboard). Have your SSH username and the Pi's hostname or wired IP address handy.

Expand the prompt, copy the whole block and paste it into Codex or Claude as one message. The agent can check the Pi over SSH if it has terminal access, or guide you one command at a time. Keep a private terminal open for passwords.

**Which version will I get?** The GitHub command installs [v0.6](https://github.com/ReeceRRG12/PiNT-Hardware/tree/v0.6) without a checkout. To try the new [Link tools](#link-tools) before v0.7 is published, open the extracted preview folder in your agent on macOS or Linux and tell it to use the local preview.

<details>
<summary><strong>Show the PiNT setup prompt</strong></summary>

```text
Help me set up PiNT Hardware on a Raspberry Pi 4 Model B. Use the published
v0.6 installer below unless I ask for the local v0.7 preview. Default to
headless mode and passive discovery. Don't run network tests automatically.
Run the checks yourself if you have SSH access. Otherwise give me one
command at a time and wait for each result. Ask only for missing details.

1. Confirm I just flashed a spare card with Raspberry Pi OS Lite 64-bit
   (Bookworm or Trixie). If I need help, guide me through Raspberry Pi Imager
   with SSH enabled, my own username, hostname pint, the correct wireless
   country and no Wi-Fi credentials. Never erase a card for me. If I ask
   for the MPI3501 touchscreen on Trixie, pause and let me choose between
   staying headless and preparing Bookworm Lite 64-bit for the display.

2. Ask for my SSH username and hostname or wired IP. Use Ethernet with DHCP
   and internet. Help me verify the SSH host key. Stop on a mismatch.
   Keep passwords and private keys out of chat and tool logs.

3. Use read-only checks to verify the model, OS, arm64, NetworkManager,
   wlan0 and that SSH arrived on eth0. Check for non-default wired routes
   overlapping 192.168.50.0/24. Stop if a check fails, the card's history
   is unclear or you find /opt/pint, /etc/pint, PiNT units, active hostapd,
   dnsmasq, eth0-dhcp or other workloads such as Docker. Explain why and
   suggest a spare card. Never remove services or bypass checks.

4. Explain that setup installs packages and services and takes over wlan0
   for the PiNT hotspot. Remind me to save the printed hotspot password
   privately, including the spaces. Use a separate interactive terminal
   I can see and you cannot record. If that's unavailable, give me the
   command to run privately. Ask only for success or a redacted error.
   Only for an MPI3501 display on Bookworm, replace --headless with --kiosk
   and get my agreement before rebooting to enable the screen.

   For the published v0.6 release, run this on the Pi over wired SSH.

pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.6/bootstrap.sh) && bash -c "$pint" bash --headless

   For the local preview only, check pint/VERSION is 0.7, then run
   bash setup.command --headless from that folder on my Mac or Linux
   computer instead. Use just one installation method.

5. While wired, run these on the Pi as the SSH user, one at a time.
   cat /opt/pint/current/pint/VERSION
   pint-check
   Expect the selected version and passing checks. Investigate failures
   before continuing. Help me join PiNT on my phone, stay connected without
   internet and open http://192.168.50.1:5000 to check Overview and Settings.

6. Offer an optional unplugged boot test. Wait for my agreement, explain
   that SSH will drop, then run sudo shutdown -r +1 on the Pi.
   Once scheduled, tell me to unplug Ethernet only. After boot, rejoin PiNT
   and check a fresh dashboard tab shows no link and no stale switch or
   DHCP data. Reconnect Ethernet and repeat pint-check.

Finish with the installed version, mode and what passed, failed or remains
untested. Never claim a phone or hardware check passed without evidence.
```

</details>

Already running v0.5? Use [step 4](#fresh-sd-card-to-dashboard) to upgrade in place over Ethernet. It preserves the hotspot password and retains the previous app for rollback.

## Fresh SD card to dashboard

Use a **spare microSD card** (16 GB or larger), a Pi 4 Model B, a suitable power supply and an Ethernet cable. Keep your working card for comparison. This installer targets a fresh Raspberry Pi OS Lite installation. It does not migrate v0.3, reformat a card or install an OS.

1. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select Pi 4 and **Raspberry Pi OS (Legacy, 64-bit) Lite**, Debian **Bookworm**. The [OS downloads page](https://www.raspberrypi.com/software/operating-systems/) also lists the Legacy Lite image. Trixie Lite 64-bit is an alternative for a headless build only.
2. Set hostname `pint`, your own username, SSH access (preferably a key) and the correct wireless country. Leave Wi-Fi network credentials blank. If your Imager doesn't set the country, the installer will ask.
3. Connect Ethernet to an internet-connected setup network with DHCP, power on and allow the first boot to finish. Your computer must be able to reach the Pi. Use a setup network outside `192.168.50.0/24`. The Pi needs access to the OS repositories and PyPI during setup.
4. SSH into the Pi over Ethernet with your Imager account, for example `ssh admin@pint.local`. Verify the host key on first connection. Run this command in the Pi's terminal to install **v0.6 headless** from GitHub.

   ```sh
   pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.6/bootstrap.sh) && bash -c "$pint" bash --headless
   ```

   Alternatively, run `bash setup.command --headless` in the extracted project folder on your Mac or Linux computer. This installs the version in that folder, including the v0.7 preview. Enter your username, or `username@wired-IP` if name resolution fails. The launcher uses two SSH sessions.

   For the optional MPI3501 on Bookworm, replace `--headless` with `--kiosk`. See the [display guide](docs/kiosk.md). Only the kiosk needs a reboot, which you can schedule at the prompt.

   Keep the hotspot password shown in Terminal private. A fresh installation generates three groups of five lowercase letters. Type one space between groups. Updates keep your existing password, even if it uses the older format.

5. While Ethernet is connected, run `pint-check` on the Pi to check listener health, the local API, the access point and the dashboard bindings.

6. Join **PiNT** from your phone. Stay connected if it warns that the network has no internet. Open **[http://192.168.50.1:5000](http://192.168.50.1:5000)**. Disconnecting Ethernet ends wired SSH, but the dashboard should stay available. See the [hardware checklist](docs/bench.md) for more tests.

## Screenshots

These screenshots show the v0.7 preview with [simulated readings](CONTRIBUTING.md#develop-without-a-pi). In **Overview**, the cable is plugged into port `Gi1/0/24` on VLAN 21. The graph shows the last minute of traffic.

![PiNT Overview showing a 1 Gbps link, switch port, traffic graph, Ethernet details and listener health](docs/screenshots/overview.png)

On a phone, **Link** fills in the wired gateway for Ping. Here all three pings received replies. Open **Settings** with the cog to change theme, check for updates, manage the hotspot password or preview a support report.

<p align="center">
  <a href="docs/screenshots/link-test.png"><img src="docs/screenshots/link-test.png" width="48%" alt="Link in dark mode showing the gateway at 192.0.2.1 with three replies and 1.2 ms mean latency"></a>
  <a href="docs/screenshots/settings.png"><img src="docs/screenshots/settings.png" width="48%" alt="Settings in light mode showing theme choices, update status, hotspot password controls and the support report"></a>
</p>

## Local installation and updates

If the files are **already on the Pi**, run `bash install.sh` in their directory. Use a wired SSH session or a local console. The launcher and installer support the same mode flags. No Git client is required on the Pi.

To update, reconnect the Pi by Ethernet and rerun the command from the new release folder. Setup builds a fresh virtual environment, keeps the previous working release, preserves the hotspot password and saves changed PiNT configuration under `/var/backups/pint/`. A failed service check triggers an attempt to restore the previous application and configuration. Package changes, accounts and radio settings are outside that rollback. The optional kiosk installs after the web setup succeeds. Selecting `--headless` skips display configuration and leaves an existing kiosk untouched. See [disable the kiosk](docs/kiosk.md#return-to-headless-operation) to remove it.

The first upgrade from v0.5 to v0.6 requires the full installer above. Once installed, run `sudo pint-update check` over SSH to compare the running app with the newest stable GitHub tag. Run `sudo pint-update install` to install a newer compatible app. If the installer, dependencies or system configuration have changed, use the new release's full installer. Updates require internet access.

Run `sudo pint-update rollback` to swap back to the retained app and its Python environment without internet access. A first installation has no previous build. Both commands check the running app after switching and attempt recovery on failure. They leave hotspot settings and display calibration in place. Reload open dashboard pages after switching versions.

## Using PiNT

| Tab | What to look for |
| --- | --- |
| Overview | Current switch port and VLAN, Ethernet address, gateway, DNS, device details and listener health |
| Link | [On-demand tests](#link-tools), link speed, duplex, recent receive and transmit rates, errors and drops. These do not certify cable wiring. |
| Switch | LLDP and CDP chassis, port, label, advertised VLAN and management address where available |
| mDNS | Announced services and resolved IPv4 addresses. One device can have several services. |
| DHCP | Current wired lease options in passive mode, or an offer in active mode |

The header shows the link and discovery mode. Tap the refresh icon to read the latest snapshot. All panels update together every three seconds. Moving the cable clears the discovery session, including outstanding DHCP results. The traffic chart shows up to 60 seconds on a shared scale. Connection counters start when the monitor first sees link up and reset on a cable change or service restart. Interface totals are cumulative. Unknown readings indicate unavailable data or a counter reset. A switch must advertise LLDP or CDP for neighbours to appear.

**Passive is the initial default.** PiNT listens for announcements and reads the current lease. Raspberry Pi OS still sends ordinary traffic, including DHCP. On a network where you have permission, add `--active` at installation to send periodic mDNS queries and a DHCP DISCOVER using the Pi's own Ethernet MAC. PiNT waits for an offer and does not take out a second lease. Set `--passive` to switch back. Repeat installs preserve this choice when neither flag is supplied.

### Link tools

Choose a tool, check the target and press its action button. Opening the tab sends no probes. Tests use Ethernet and run on demand even in passive mode. Only use them on networks and targets you have permission to test. Anyone with access to the dashboard can start a test.

| Tool | How to use it |
| --- | --- |
| **Ping** | The current gateway is filled in automatically. Keep it or enter one IPv4 address. Tap **Ping** for up to three replies, packet loss and mean latency. Tap **Use gateway** to reset the target. If there is no gateway, enter an address manually. |
| **Traceroute** | Enter one IPv4 address and tap **Trace**. PiNT sends one ICMP echo per hop, up to 12 hops. A silent router can still forward traffic. A trace that hits the limit leaves the destination unconfirmed. |
| **NSlookup** | Enter a DNS name and tap **Look up**. See the wired DNS server, IPv4 answers and lookup time. No ping is sent. |
| **Gateway + DNS** | Enter a name and tap **Run test** for the original v0.6 check. This always tests the wired gateway and the first usable wired DNS server. |

Allow five seconds between starting tests. Switching ports clears previous results. If a device blocks ICMP, a missing ping reply alone cannot tell you whether the port works.

## Settings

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

The v0.7 preview adds assisted setup, dashboard screenshots and separate Ping, Traceroute and NSlookup tools.

v0.6 added the combined network test, Settings, support report, SSH update tools and private password form.

[v0.5](https://github.com/ReeceRRG12/PiNT-Hardware/tree/v0.5) added the port overview, bottom navigation on small displays, a responsive layout, per-connection diagnostics, a single dashboard snapshot, a throughput graph and the local `pint-check` command.

v0.4 introduced the SSH installer, passive lease view, listener health, per-link discovery, corrected LLDP and CDP identifiers, mDNS expiry, multiple DHCP values, local dashboard assets and repeatable offline tests. It replaces the v0.3 manual hotspot and kiosk instructions. See the [v0.3 source](https://github.com/ReeceRRG12/PiNT-Hardware/tree/2ac5d1d85f0484d5280be69ae690df5284ac6fa9) for the previous build.

Early versions of PiNT Hardware were developed with [Claude](https://claude.ai) by Anthropic.

[Pi Network Tools](https://pinetworktools.com) · [MIT licence](LICENSE)
