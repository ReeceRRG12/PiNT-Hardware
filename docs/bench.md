# PiNT bench checklist

## v0.7.2 release checks

Chrome loaded the new header, browser and touch icons with simulated readings. The header fitted at 320 × 480 in the kiosk and at 390 × 844 and 1366 × 865 on the dashboard in all three themes. The tests included both icon files in the staged application. All 162 Python tests passed on 3.11 and 3.13, along with 21 dashboard tests.

The installer, configuration, kiosk service and dependencies are unchanged from v0.7.1. No physical Pi or touchscreen tests were run for this icon patch.

## v0.7.1 release checks

On 19 December 2026 the Pi 4 Model B running Trixie arm64 was upgraded from v0.7 over wired SSH. The full installer ran in passive mode with `--kiosk`. The Pi kept its working `tft35a` overlay, ILI9486 panel and ADS7846 calibration. The hotspot profile was unchanged and v0.7 remained available for offline rollback.

| Check | Result |
| --- | --- |
| Installed build | The app and management files matched the tested candidate. All 162 Python tests passed on the Pi before installation and in the installed environment. |
| Screen fit | Chromium initially opened at 500 × 480. The launcher now fits the PiNT window to 320 × 480. The tester confirmed the layout, touch and page controls on the physical panel. |
| Phone and screen | Chrome exercised both views together with independent navigation and scrolling. The tester confirmed that the phone still worked while using the screen buttons. |
| Display mode | The private Settings form switched to headless and back to kiosk. The dashboard, hotspot, wired DHCP and Docker kept running with the same process IDs. All 14 headless checks and 15 kiosk checks passed. |
| Wired reboot | The boot ID changed. Both screen services started without retries, Chromium loaded `/kiosk` and the tester confirmed the dashboard fitted without a console login. All 15 checks passed. Ethernet and Docker were active. The boot and Xorg configuration files matched their pre-reboot checksums. |

The local suite passed on Python 3.11 and 3.13, along with 21 dashboard tests and ShellCheck. The [setup prompt](../README.md#set-up-with-codex-or-claude) and manual command matched. Dry runs covered both modes, failed downloads and the local launcher's SSH transfer using stand-ins for external commands.

After publication, both GitHub archives matched the 73 files in the tag. The Pi recognised v0.7.1 as current. The five tabs, three themes, saved preference and support report download passed after reboot. The original GitHub checks failed because the Ubuntu runner lacked the Pi-only `ExecStartPost` executable. The follow-up workflow on `main` substitutes that path during unit verification, just as it does for `ExecStart` and `ExecStartPre`. The installed service and release tag are unchanged.

**Next hardware check**

Keep the working card for recovery. Try the setup prompt with Codex and Claude on separately flashed spare cards. Include a fresh [kiosk installation](kiosk.md#first-boot) to test the built-in `fbtft` and `ads7846` overlays, physical touch alignment and startup after reboot. Confirm the agent stops on existing workloads or a changed SSH key. Keep passwords and terminal output private.

## v0.7 release checks

On 19 December 2026 the headless Pi 4 Model B on Trixie arm64 was upgraded from v0.6 over wired SSH using the v0.7 candidate files. It runs in passive mode. The installer retained v0.6 for offline rollback. The hotspot profile matched byte for byte, Docker and wired DHCP were active and all 14 local checks passed.

| Live check | Result |
| --- | --- |
| Installed build | Runtime files matched the candidate. All 140 Python tests passed on the Pi before installation and in the new environment. |
| Ping | The live dashboard filled in the gateway and sent no probes when opened. The gateway and a manually entered local computer each returned three replies with no loss. Refresh preserved the edit and **Use gateway** restored the default. |
| Phone | The tester rejoined the hotspot and confirmed the gateway was filled in and replied to Ping. |
| Traceroute | The physical gateway replied at hop one. In an isolated Linux network on the Pi, real iputils replies identified an intermediate router and the destination at hop two. |
| NSlookup | The wired resolver returned two IPv4 addresses for `example.com`. |
| Gateway + DNS | The gateway returned three replies and the name resolved. All five dashboard tabs opened in Chrome through SSH. |

All 140 Python tests passed on both 3.11 and 3.13, along with 15 dashboard tests and ShellCheck. Chrome exercised all four Link tools through the Flask API with simulated ping and DNS replies at 320×480, 390×844, 820×1024 and 1180×940. The [README screenshots](../README.md#screenshots) use the local preview.

**Remaining Link checks**

On an authorised bench network, try a missing name and ports without a gateway or DNS. Moving ports should clear old results.

## v0.6 release checks on 19 December 2026

The headless Pi 4 Model B on Trixie arm64 ran v0.6 in passive mode. Its v0.5 app and Python environment were retained for offline rollback. The regular HTTP dashboard has no privileged API.

| Live test | Result |
| --- | --- |
| Wired upgrade | Installed the v0.6 folder over v0.5. Wired access and Docker stayed available. The installer retained the Wi-Fi password. |
| Settings | Chrome tested all five tabs, three themes, saved preferences after reload, the live GitHub check and report download. The exported file matched its preview. |
| Power status | The unprivileged service initially missed the Pi 4's `rpi_volt` sensor. Added a read-only fallback and verified the live report without expanding permissions. The fallback provides current low-voltage status only. |
| Private password form | Exercised the installed helper and its private HTTP endpoints twice on the Pi. A temporary password was loaded, the hotspot and DHCP came back and the original was restored. The restored profile matched the original byte for byte. |
| Offline rollback | With external IP access denied to the update command, switched to the retained v0.5. Swapped forward to v0.6. Both versions served their matching assets and passed all 14 local checks. The Wi-Fi profile stayed identical. |
| Phone | The tester rejoined with the saved password and confirmed Settings worked after the swaps, including changing the theme and previewing the report. |
| Final build | All 114 Python tests passed using the installed v0.6 environment. Live app files, management commands and installed tool files matched the release candidate. |

**Remaining checks.** Run the published one-command setup on a newly imaged spare card. Test an actual newer compatible GitHub update when one exists. The optional display, cable changes across known VLANs and the remaining isolation checks below still need separate verification.

### Earlier isolated checks

The Pi rebooted with Ethernet unplugged. After the phone test, Ethernet reconnected, Docker was active and all 14 v0.5 checks passed. The published [branch](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/50440977712) and [tag](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/50440977658) checks both passed. All 47 files downloaded from GitHub matched the v0.5 tag.

- All 113 Python tests passed on the Pi in a temporary directory using the v0.5 Python environment. The live application, credentials and service configurations stayed on v0.5.
- A single authorised run of the v0.6 test API on that Pi received three of three gateway replies with 1.06 ms mean latency. A single query to the wired resolver returned two IPv4 answers in 10.27 ms. No device addresses are recorded here.
- The support report read the Pi's uptime, CPU temperature, power status and free space. After correcting a v0.5 label mismatch it recognised all 14 passing checks. Custom password samples survived NetworkManager offline parsing. No live password change was attempted.
- In Chrome, the simulated dashboard passed five-tab, network result, theme persistence, update and report download checks at 320×480, 390×844 and 1180×940. The private form rejected mismatched inputs and sent one valid submission to a dummy handler.
- The release checker identified the real v0.5 tag, checked the archive downloaded by commit and declined a downgrade. App activation, failed-start recovery and offline swaps used test directories and simulated service calls.

## v0.5 headless baseline

Confirm that a new user can go from a freshly imaged Pi 4 to an isolated, working tester with one setup command. Use a trusted setup LAN and authorised test ports. A prebuilt OS image and an automated v0.3 migration are outside this release.

The project includes an offline test suite, a simulated dashboard, a release installer and the optional kiosk. Hardware acceptance is open. Record the Pi model, OS image date, kernel, PiNT revision, display model and results below when testing. A successful install command alone does not establish hardware compatibility.

## Off-device checks on 19 December 2026

The development machine resolved the full ARM64 wheel set for Python 3.11 and 3.13. Local Chrome exercised all five tabs at 320×480, 390×844, 1024×760 and 1180×940 with simulated data. The [test commands](../CONTRIBUTING.md) cover packet parsing, link changes, the SSH bundle, simulated install and rollback, and the kiosk launcher. These checks use mocked OS services. The v0.4 code and installers passed the [hosted Linux configuration and Python checks](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/50438588424) on main after a workflow syntax correction. The v0.4 tag is unchanged. The v0.5 build passed 68 Python tests on both 3.11 and 3.13, five Node tests and ShellCheck. Coverage includes a simulated rollback to a v0.4 installation. [Three v0.6 ideas](roadmap.md) are proposals only.

## Existing card test on 19 December 2026

Pi 4 Model B Rev 1.5, Trixie arm64, kernel `6.12.75+rpt-rpi-v8`, Python 3.13.5. The previous PiNT installation used hostapd, dnsmasq, a Chromium kiosk and a separate dhcpcd service on Ethernet. The objective for this card is to replace PiNT with headless v0.5 in passive mode while preserving Raspberry Pi OS, wired access, Docker and the display drivers.

The isolated build initially missed the wired address because NetworkManager did not manage Ethernet. With revision `536284a`, the read-only check matched the kernel's live address and detected gateway, DHCP server and DNS settings.

The Pi passed the offline suite before the switch. A one-off conversion verified the old files, saved a root-only backup under `/var/backups/pint/legacy-*` and used the v0.5 installer to stage and activate the app from local ARM64 wheels. The old PiNT app, hotspot configuration, kiosk startup and console autologin were removed. The Ethernet service, SSH and Docker stayed up. No reboot was performed. This conversion is specific to the bench card. Test the one-command installer independently on a spare fresh card.

The installed files matched the tested app. All 14 local checks passed as a normal user. The dashboard reported passive mode, a gigabit full-duplex link, a growing traffic history, ten lease options and two DNS addresses. Chrome rendered all five tabs from the Pi's HTTP responses at 320×480, 390×844 and 1180×940 via SSH. The separate phone test covered the Wi-Fi access point and proxy.

After the phone test, new installs switched to three lowercase groups separated by spaces. All 22 installer tests passed on the Pi. Its offline NetworkManager parser and the updater preserved all 12 temporary test passwords including the spaces. The live password stayed unchanged. Verify phone entry of the new format on the next fresh-card test.

## Hardware checks

| Check | Pass condition | Result |
| --- | --- | --- |
| Fresh card | [Setup](../README.md#fresh-sd-card-to-dashboard) succeeds with an arbitrary non-admin username and no manual file edits | Pending |
| SSH diagnostics | Run `pint-check` as the normal user and confirm each available check passes | Passed on the existing card, 14 of 14 |
| Management | Phone gets a 192.168.50.x lease from PiNT and loads all five tabs using the numeric address | Passed. Client in Wi-Fi address pool, proxy connected and tester confirmed all five tabs worked on the phone |
| Ethernet isolation | A second machine on the wired setup LAN cannot open the Pi's wired address on TCP 5000. No PiNT DHCP offers on Ethernet and no Wi-Fi forwarding to the wired LAN | Wired HTTP timed out from the Mac while SSH remained available. DHCP and forwarding behaviour on the wire pending |
| Unplugged boot | Reboot with Ethernet disconnected. Wi-Fi and the dashboard recover without a login. Link shows down, with no old neighbours or lease | Passed. The tester unplugged Ethernet before the scheduled reboot and confirmed the hotspot returned, the dashboard opened on a phone, the link was down and old readings had cleared |
| Port A | Compare IP, gateway, DNS, DHCP server, LLDP/CDP port, VLAN and management address against a known port and its switch configuration | Pending |
| Port B | Move to another port. The first port's observations, graph and connection counters reset. Only new advertisements and options appear | Pending |
| Missing services | Test a port without DHCP and a port without LLDP/CDP. The dashboard stays usable and shows unavailable or waiting states | Pending |
| Optional active mode | On an authorised isolated network, compare the displayed DHCP offer with the server, including two DNS values. Switch back to passive | Pending |
| Repeat install | Reconnect setup Ethernet. Rerun the installer, verify one hotspot, the same password and a working dashboard after reboot | Pending |
| Optional display | Follow [kiosk checks](kiosk.md). Confirm portrait orientation, touch in each corner, scrolling, boot and browser recovery | Pending |

Start with the spare Bookworm Lite 64-bit card. For a kiosk build the installer checks the headless services before configuring the display. Keep a phone available during the first boot so that a display issue can be diagnosed independently. Record only sanitised results in shared reports.
