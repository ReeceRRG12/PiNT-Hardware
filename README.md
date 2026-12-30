# Pi Network Tools | PiNT Hardware

**v0.8.6 · Pi 4 Model B · headless or optional touchscreen**

PiNT is a portable switch port tester. Plug Ethernet into a port and read the results on a phone connected to the PiNT hotspot, an optional 3.5-inch touchscreen or both at once. The dashboard works without internet access after installation. Checking GitHub for updates needs internet access.

**[Set up with Codex or Claude](#set-up-with-codex-or-claude)** · [Install over SSH](#fresh-sd-card-to-dashboard) · [Screenshots](#screenshots) · [Update or roll back](#local-installation-and-updates)

## Set up with Codex or Claude

Use this prompt for a freshly flashed spare card in a Raspberry Pi 4 Model B. If you need to prepare it, follow [steps 1 to 3](#fresh-sd-card-to-dashboard). Already running PiNT? See [updates and rollback](#local-installation-and-updates).

Expand the prompt and copy the whole block into Codex or Claude as one message. No editing or repository download is needed. The agent can check the Pi over SSH or guide you one command at a time. Keep a private terminal open for passwords.

<details>
<summary><strong>Show the PiNT setup prompt</strong></summary>

```text
Help me set up PiNT Hardware v0.8.6 on a Raspberry Pi 4 Model B using the
GitHub installer below. Default to headless mode and passive discovery.
Don't run network tests automatically. Run read-only checks yourself if
you have SSH access. Otherwise give me one command at a time and wait
for each result. Ask only for missing details.

1. Confirm I just flashed a spare card with Raspberry Pi OS Lite 64-bit
   (Bookworm or Trixie). If I need help, guide me through Raspberry Pi Imager
   with SSH enabled, my own username, hostname pint, the correct wireless
   country and no Wi-Fi credentials. Never erase a card for me. If I want
   a display, confirm it is a compatible MPI3501 with an ILI9486 portrait
   panel and ADS7846 touch. Fit it with the Pi powered off. Both Bookworm
   and Trixie Lite 64-bit support the kiosk option.

2. Ask for my SSH username and hostname or wired IP. Use Ethernet with DHCP
   and internet. Help me verify the SSH host key. Stop on a mismatch.
   Keep passwords and private keys out of chat and tool logs. If SSH or
   sudo asks for a password, let me enter it privately in my terminal.

3. Use read-only checks to verify the model, OS, arm64, NetworkManager,
   wlan0 and that SSH arrived on eth0. Check for non-default wired routes
   overlapping 192.168.50.0/24. Stop if a check fails, the card's history
   is unclear or you find /opt/pint, /etc/pint, PiNT units, active hostapd,
   dnsmasq, eth0-dhcp or other workloads such as Docker. Explain why and
   suggest a spare card. Never remove services or bypass checks.

4. Explain that setup installs packages and services and takes over wlan0
   for the PiNT hotspot. Remind me to save the printed hotspot password
   privately, including the spaces. Run the command below on the Pi over
   wired SSH in a separate interactive terminal I can see and you cannot
   record. If you can't do that, give me the command to run there myself.
   Ask only for success or a redacted error. Only if I request the
   compatible display, replace --headless with --kiosk. If the installer
   says the display needs a reboot, ask for my agreement first, then
   reconnect over Ethernet after the reboot. Never overwrite conflicting
   display settings to force setup.

pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.8.6/bootstrap.sh) && bash -c "$pint" bash --headless

5. While wired, run these on the Pi as the SSH user, one at a time.
   cat /opt/pint/current/pint/VERSION
   pint-check
   Expect 0.8.6 and passing checks. Investigate failures before continuing.
   Help me join PiNT on my phone, stay connected without internet and
   open http://192.168.50.1:5000 to check Overview and Settings. If the
   port has a gateway, check that Link shows it as the Ping target.
   For a kiosk, ask me to check the portrait layout, touch alignment
   and Page up and Page down buttons on the actual screen.

6. Offer an optional unplugged boot test. Wait for my agreement, explain
   that SSH will drop, then ask me to run sudo shutdown -r +1 on the Pi.
   Once scheduled, tell me to unplug Ethernet only. After boot, rejoin PiNT
   and check a fresh dashboard tab shows no link and no stale switch or
   DHCP data. Reconnect Ethernet and repeat pint-check.

Finish with the installed version, mode and what passed, failed or remains
untested. Never claim a phone or hardware check passed without evidence.
```

</details>

## Fresh SD card to dashboard

Use a **spare microSD card** (16 GB or larger), a Pi 4 Model B, a suitable power supply and an Ethernet cable. Keep your working card for comparison. This installer targets a fresh Raspberry Pi OS Lite installation. It does not migrate v0.3, reformat a card or install an OS.

1. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select Pi 4 and **Raspberry Pi OS Lite (64-bit)**. Both Trixie and Bookworm (Legacy) support headless and kiosk setup. For a [compatible MPI3501 touchscreen](docs/kiosk.md), fit the panel with the Pi powered off.
2. Set hostname `pint`, your own username, SSH access (preferably a key) and the correct wireless country. Leave Wi-Fi network credentials blank. If your Imager doesn't set the country, the installer will ask.
3. Connect Ethernet to an internet-connected setup network with DHCP, power on and allow the first boot to finish. Your computer must be able to reach the Pi. Use a setup network outside `192.168.50.0/24`. The Pi needs access to the OS repositories and PyPI during setup.
4. SSH into the Pi over Ethernet with your Imager account, for example `ssh admin@pint.local`. Verify the host key on first connection. Run this command in the Pi's terminal to install **v0.8.6 headless** from GitHub. A fresh installation defaults to passive discovery.

   ```sh
   pint=$(curl -fsSL https://raw.githubusercontent.com/ReeceRRG12/PiNT-Hardware/v0.8.6/bootstrap.sh) && bash -c "$pint" bash --headless
   ```

   For the MPI3501, replace `--headless` with `--kiosk`. On a fresh card, reboot when prompted to load the display drivers, then reconnect over SSH. Check the [screen and touch controls](docs/kiosk.md#first-boot) on the Pi.

   Keep the hotspot password shown in Terminal private. A fresh installation generates three groups of five lowercase letters. Type one space between groups. Updates keep your existing password, even if it uses the older format.

5. While Ethernet is connected, run `pint-check` on the Pi to check listener health, the local API, the access point and the dashboard bindings.

6. Join **PiNT** from your phone. Stay connected if it warns that the network has no internet. Open **[http://192.168.50.1:5000](http://192.168.50.1:5000)**. Disconnecting Ethernet ends wired SSH, but the dashboard should stay available. See the [hardware checklist](docs/bench.md) for more tests.

## Screenshots

These screenshots use [simulated readings](CONTRIBUTING.md#develop-without-a-pi) and show the earlier header icon. In **Overview**, the cable is plugged into port `Gi1/0/24` on VLAN 21. The graph shows the last minute of traffic.

![PiNT Overview showing a 1 Gbps link, switch port, traffic graph, Ethernet details and listener health](docs/screenshots/overview.png)

On a phone, **Link** fills in the wired gateway for Ping. Here all three pings received replies. Open **Settings** with the cog to change theme, check for updates, manage the hotspot password or preview a support report.

<p align="center">
  <a href="docs/screenshots/link-test.png"><img src="docs/screenshots/link-test.png" width="48%" alt="Link in dark mode showing the gateway at 192.0.2.1 with three replies and 1.2 ms mean latency"></a>
  <a href="docs/screenshots/settings.png"><img src="docs/screenshots/settings.png" width="48%" alt="Settings in light mode showing theme choices, Kiosk + phone, software updates and hotspot password controls"></a>
</p>

The [touchscreen layout](docs/kiosk.md) has large **Page up** and **Page down** buttons. Each tap moves most of a page. The phone and screen share live readings and keep their own tab, scroll position and theme.

## Local installation and updates

**Upgrading to v0.8.6?** Use the [full GitHub installer in step 4](#fresh-sd-card-to-dashboard) over wired SSH, including from v0.8.5. The installer has changed, so `sudo pint-update install` will ask for a full install. From v0.7.2 or earlier, this also adds the service account, systemd unit and local management tools introduced in v0.8. Test the optional endpoint on a spare card before field use.

Choose `--kiosk` to set up the supported screen. The `--headless` flag skips display setup and preserves an existing kiosk. To switch it off, use [Display mode](#display-mode).

**Local alternative on Mac or Linux.** Download and extract the [v0.8.6 ZIP](https://github.com/ReeceRRG12/PiNT-Hardware/archive/refs/tags/v0.8.6.zip). Run `bash setup.command --headless` in that folder. Enter your Pi username, or `username@wired-IP` if name resolution fails. The launcher uses two SSH sessions and installs the files in that folder.

If the files are **already on the Pi**, run `bash install.sh` in their directory. Use a wired SSH session or a local console. The launcher and installer support the same mode flags. No Git client is required on the Pi.

For future updates, run `sudo pint-update check` to compare the running app with the newest stable GitHub tag. Run `sudo pint-update install` to install a newer compatible app. If the installer, dependencies or system configuration have changed, use the new release's full installer. Updates require internet access.

The full installer builds a fresh virtual environment, keeps the previous working release, preserves the hotspot password and saves changed PiNT configuration under `/var/backups/pint/`. If a service check fails or setup cannot record a successful installation, it attempts to restore the previous application, configuration and the two global ARP settings used by the hotspot. If the previous build cannot start either, setup reports both faults and you can run it again. Package changes, accounts and radio settings are outside that rollback. The optional kiosk installs after the web setup succeeds.

Run `sudo pint-update rollback` to swap back to the retained app and its Python environment without internet access. A first installation has no previous build. Both `pint-update install` and `pint-update rollback` check the running app after switching and attempt recovery on failure. They leave hotspot settings and display calibration in place. Reload open dashboard pages after switching versions.

## Using PiNT

The phone dashboard at `/` and the Pi's local `/kiosk` view share the same readings. Only the kiosk fits the browser to the 320 × 480 portrait panel and adds large **Page up** and **Page down** buttons for readings and Settings.

| Tab | What to look for |
| --- | --- |
| Overview | Current switch port and VLAN, Ethernet address, gateway, DNS, device details and listener health |
| Link | [On-demand tests](#link-tools), [optional wired endpoint](#optional-wired-endpoint), link speed, duplex, recent receive and transmit rates, errors and drops. These do not certify cable wiring. |
| Switch | LLDP and CDP chassis, port, label, advertised VLAN and management address where available |
| mDNS | Announced services and resolved IPv4 addresses. One device can have several services. |
| DHCP | Current wired lease options in passive mode, or an offer in active mode |

The header shows the link and discovery mode. Tap the refresh icon to read the latest snapshot. All panels update together every three seconds. Moving the cable clears the discovery session, the wired lease and any outstanding DHCP results. The traffic chart shows samples from the past 60 seconds on a shared scale. Its count can fall if the monitor misses a reading. Connection counters start when the monitor first sees link up and reset on a cable change or service restart. Interface totals are cumulative. Unknown readings indicate unavailable data or a counter reset. A switch must advertise LLDP or CDP for neighbours to appear.

**Passive is the initial default.** PiNT listens for announcements and reads the current lease. Raspberry Pi OS still sends ordinary traffic, including DHCP. On a network where you have permission, add `--active` at installation to send periodic mDNS queries and a DHCP DISCOVER using the Pi's own Ethernet MAC. PiNT waits for an offer and does not take out a second lease. If none arrives, it tries again after five seconds, then at longer intervals up to five minutes. Set `--passive` to switch back. Repeat installs preserve this choice when neither flag is supplied.

### Optional wired endpoint

[Field guide and requirements](docs/flow.md) · [Acceptance checklist](docs/bench.md#v08-wired-endpoint-acceptance)

The read-only Flow card on Link shows the wired address, port and remaining time. On an authorised isolated network, an administrator can start standard iPerf3 over SSH for up to ten minutes. The server defaults to Off. Install iPerf3 separately using the [field guide](docs/flow.md#installation-and-recovery). Keep the laptop on the AP under test and the phone on the PiNT hotspot.

Any client that can reach the listener through the wired interface can use it without pairing. Managed Flow remains unavailable. The endpoint passed isolated ARM64 tests on Bookworm and Trixie. Physical endpoint testing on a Pi is still pending.

### Link tools

Choose a tool, check the target and press its action button. Opening the tab sends no probes. Tests use Ethernet and run on demand even in passive mode. Only use them on networks and targets you have permission to test. Anyone with access to the dashboard can start the four Link tools below. The wired performance server requires separate administrator authorisation.

| Tool | How to use it |
| --- | --- |
| **Ping** | The current gateway is filled in automatically. Keep it or enter one IPv4 address. Tap **Ping** to send three requests and see the replies, packet loss and mean latency. Tap **Use gateway** to reset the target. If there is no gateway, enter an address manually. |
| **Traceroute** | Enter one IPv4 address and tap **Trace**. PiNT sends one ICMP echo per hop, up to 12 hops. A silent router can still forward traffic. A trace that hits the limit leaves the destination unconfirmed. |
| **NSlookup** | Enter a DNS name and tap **Look up**. See the wired DNS server, IPv4 answers and lookup time. No ping is sent. |
| **Gateway + DNS** | Enter a name and tap **Run test** for the original v0.6 check. This always tests the wired gateway and the first usable wired DNS server. |

Allow five seconds between starting tests. Switching ports clears previous results and Ping and Traceroute targets, even if the first port never supplied an address. A target typed while the cable is unplugged stays ready for the next port. If a device blocks ICMP, a missing ping reply alone cannot tell you whether the port works.

## Settings

Open the cog in the dashboard header. Choose Dark, Light or High contrast for this browser, manually check GitHub for a newer version, or preview and download a support report. The report includes temperature, power warnings when available, free space and local health checks. It excludes addresses, passwords, hostnames, raw logs and packet contents. Review it before sharing.

### Display mode

Open **Settings → Display mode → Change display mode**. On a computer on the wired network, replace `admin@pint.local` with your Pi login and host, then run

```sh
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 admin@pint.local sudo pint-display
```

Open the one-use private link on that computer within five minutes. Choose **Headless (phone only)** or **Kiosk + phone**, then **Apply display mode**. Keep SSH open until the change finishes. Never share the link.

Alternatively, run `sudo pint-display headless` or `sudo pint-display kiosk` on the Pi over wired SSH. Headless stops and disables both screen services, keeping the drivers, configuration and packages. The phone dashboard stays available in both modes. Reboot only if prompted to load display drivers. See the [display guide](docs/kiosk.md) for hardware and calibration.

### Hotspot password

**Change hotspot password** opens the instructions for a private form. Close any display session first. Use a computer on the wired network with the Pi and replace the example login and host with yours.

```sh
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 admin@pint.local sudo pint-hotspot
```

Open the private link printed by SSH on that computer within five minutes. Keep Terminal open, enter and confirm the new password, then select **Change password**. The form accepts 12 to 63 letters, digits, single spaces and `. _ ! @ + = ? -`. Keep a private copy. Rejoin PiNT with the new password after the hotspot restarts. If necessary, forget the old Wi-Fi network on your phone. The regular dashboard never receives the password. See [password recovery](docs/troubleshooting.md#wi-fi-or-dashboard-unavailable) if you lose it.

## Security and recovery

- The dashboard uses HTTP with no separate login. Share the hotspot password only with people authorised to see the readings. The Waitress server listens on loopback and a systemd socket serves the dashboard on `wlan0`. The installer blocks forwarding to and from the hotspot and provides DHCP only on Wi-Fi. It leaves your SSH configuration in place. The Pi answers for `192.168.50.1` on Wi-Fi only.
- PiNT runs as `pint-svc` with the raw packet capability. Setup leaves wired networking in place and reserves the Wi-Fi radio for a local management access point without internet sharing. On a fresh installation NetworkManager normally manages Ethernet. PiNT adds `/etc/NetworkManager/conf.d/90-pint.conf` so that `eth0` drops its lease as soon as the link goes down. Without it, NetworkManager waits six seconds and a quick cable move can keep the previous port's address.
- For connection problems, password recovery and logs see [troubleshooting](docs/troubleshooting.md). For local tests and simulated readings see [contributing](CONTRIBUTING.md).

## Help improve PiNT Hardware

PiNT is an actively developed, open-source toolkit for network engineers. Your field tests help us make PiNT Hardware more reliable. [Open an issue](https://github.com/ReeceRRG12/PiNT-Hardware/issues) to report a bug, share results from a new device or suggest an improvement.

Issues are public. See the [reporting guide](CONTRIBUTING.md#hardware-and-reporting) for what to remove from field results and how to flag a suspected vulnerability privately.

## What's changed

**v0.8.6** fixes five faults found in a full code review of v0.8.5. [Use the full installer](#local-installation-and-updates), including from v0.8.5.

- A failed upgrade no longer blocks every later one when the previous build cannot start either. Setup reports both faults and you can run it again. The new installer also frees a card that v0.8.5 has already locked.
- Closing the SSH window while setup recovers an interrupted installation no longer stops the recovery with the hotspot off.
- Setup clears unfinished builds left by a dropped connection or power cut before it prepares the next one.
- Switch shows LLDP adverts that leave out the end marker again. v0.8.5 ignored them. Records cut off part-way are still ignored.
- A brief monitor fault no longer clears typed Ping and Traceroute targets, removes the last result or stops a running test while the cable stays in the same port.

These fixes passed automated checks. Testing on a Pi is pending. See the [v0.8.6 release checks](docs/bench.md#v086-release-checks).

**v0.8.5** improves recovery after a failed installation and keeps readings tied to the current connection. [Use the full installer](#local-installation-and-updates), including from v0.8.4.

- If power fails during the service switch, rerun the same full installer over wired SSH. It checks the interrupted switch before retrying. Local copies of changed files allow rollback even if the PiNT filesystem fills up.
- Setup adds an include to `/etc/nftables.conf` so a standard nftables reload keeps the dashboard and hotspot forwarding blocks in place.
- If systemd cannot bind the dashboard socket during startup, setup waits five seconds and retries once on a resource error. A persistent conflict still stops the switch.
- Setup attempts rollback if it cannot save the completion marker. It checks the precise hotspot address and retries incomplete monitor replies without printing their contents.
- Gateway + DNS checks the connection again after Ping. If the monitor has detected a port change, the DNS lookup stops. Missing or conflicting NetworkManager state leaves the wired lease unknown.
- Switch ignores LLDP records without a valid end marker. Full discovery tables reclaim expired entries before dropping a current switch or service.
- The SSH and dashboard endpoint countdowns agree in the last second. Lease duration is unchanged. Traffic labels show the number of samples when the monitor falls behind.
- Settings and the SSH update check explain when a full installation is needed.

See the [v0.8.5 checks](docs/bench.md#v085-release-checks) for offline results and the remaining Pi tests.

**v0.8.4** fixes three problems. [Use the full installer](#local-installation-and-updates) to upgrade from any earlier version.

- Link clears Ping and Traceroute targets when you leave a port without an IP address. You can still enter a target while unplugged for the next port.
- Switch keeps the first LLDP and CDP adverts that arrive before the next link reading. PiNT checks the Ethernet carrier counter before showing them on the new port.
- If setup fails during the service switch, the installer restores the previous `arp_ignore` and `arp_announce` values where the hotspot changed them.

These fixes passed automated checks. Testing on a Pi is pending. See the [v0.8.4 release checks](docs/bench.md#v084-release-checks).

v0.8.3 contained the same fixes as v0.8.2 and added the first GitHub release page.

v0.8.2 fixed 13 bugs found in a full code review.

- Ping sends exactly three requests. Lost replies now show as partial loss or no reply instead of a failed test.
- Moving the cable quickly no longer shows the previous port's address, gateway, DNS or lease options.
- The Pi no longer answers for `192.168.50.1` on Ethernet, so it cannot disrupt a wired network whose gateway uses that address.
- The hotspot returns by itself after NetworkManager or the Wi-Fi supplicant restarts. Phones that were connected before a reboot can rejoin straight away.
- CDP and LLDP that arrive with a VLAN tag are shown. An advertised VLAN of 0 is treated as unknown.
- Overview keeps showing the same switch port when several devices send LLDP.
- Active mode retries DHCP within seconds instead of after five minutes, and keeps discovered services listed between queries.
- Service names keep any "@" they contain.
- Closing the SSH window during an install or update no longer stops a rollback or blocks the next update.
- The wired endpoint keeps running however many neighbours join.

The network and hotspot changes still need [testing on a Pi](docs/bench.md#v082-release-checks).

v0.8.1 kept the wired endpoint running through neighbour changes and consecutive iPerf3 tests, protected running Link tests and typed targets, showed DHCP option 121 in passive mode and cleared old tool files on a full install.

v0.8 added a temporary wired iPerf3 server with local administrator controls, phone and kiosk status, and automatic shutdown on expiry or cable loss.

v0.7.2 brought the PiNT Hardware icon from the website to the phone dashboard and touchscreen. The same artwork is available for browser tabs and home screen shortcuts.

v0.7.1 added display mode switching, a dedicated portrait kiosk layout and MPI3501 setup on Trixie Lite.

v0.7 added assisted setup, dashboard screenshots and separate Ping, Traceroute and NSlookup tools.

v0.6 added the combined network test, Settings, support report, SSH update tools and private password form.

[v0.5](https://github.com/ReeceRRG12/PiNT-Hardware/tree/v0.5) added the port overview, bottom navigation on small displays, a responsive layout, per-connection diagnostics, a single dashboard snapshot, a throughput graph and the local `pint-check` command.

v0.4 introduced the SSH installer, passive lease view, listener health, per-link discovery, corrected LLDP and CDP identifiers, mDNS expiry, multiple DHCP values, local dashboard assets and repeatable offline tests. It replaces the v0.3 manual hotspot and kiosk instructions. See the [v0.3 source](https://github.com/ReeceRRG12/PiNT-Hardware/tree/2ac5d1d85f0484d5280be69ae690df5284ac6fa9) for the previous build.

Early versions of PiNT Hardware were developed with [Claude](https://claude.ai) by Anthropic.

[Pi Network Tools](https://pinetworktools.com) · [MIT licence](LICENSE)

[Buy me a PiNT](https://ko-fi.com/pinetworktools)
