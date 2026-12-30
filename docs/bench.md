# PiNT bench checklist

## v0.8.6 release checks

A full code review of v0.8.5 found five faults. On 30 December 2026, 256 Python tests ran on macOS with 255 passes and one skip for a real iPerf3 engine. All 28 dashboard tests passed. The runs used Python 3.14 and Node 25. The new regression tests fail on the v0.8.5 code.

GitHub's [branch checks](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/52829310469) on Ubuntu 24.04 gave the same results with Python 3.11 and 3.13, and with Node 24 for the dashboard. ShellCheck and the dnsmasq, NetworkManager, nftables and systemd configuration checks also passed. They did not run the installer.

| Case | v0.8.5 | v0.8.6 |
| --- | --- | --- |
| One upgrade fails and the previous build cannot start either | Every later install stopped, four of four | The next install completed |
| A card already locked by v0.8.5, left as it was or moved to a healthy build with `pint-update rollback` | Both stopped | Both installed |
| SSH hang-up while setup recovers an interrupted installation | Setup ended with the hotspot stopped | Recovery and setup carried on |
| SSH hang-up while setup prepares a build, then a second run | The unfinished build stayed | Cleared first. The current and retained builds stayed |
| LLDP advert without an end marker | Ignored unless zero padding supplied one | Shown, including with one padding byte |
| A listener or NetworkManager fault during a Traceroute on the same port | Traceroute stopped and both typed targets cleared | Traceroute finished and both targets stayed |
| Cable moved during a listener fault, with the same address on the new port | Test discarded and targets cleared | Test discarded and targets cleared |

- The installer cases used temporary folders, simulated services and simulated commands. The hang-ups were real signals. One run killed recovery at 133 successive points and the next install finished cleanly each time. Another confirmed that the previous build still starts if the recovery record cannot be cleared.
- The page cases used a desktop browser with the real monitor and test route. The readings and probe replies were simulated.
- LLDP frames cut off inside a field are still ignored, tested at each of those byte positions for 16 port names. A replay of 162,211 malformed LLDP, CDP and mDNS packets raised nothing that would stop a listener.
- The v0.8.5 updater requested the full installer for these files. The v0.8.6 updater accepted its own layout. These checks used local archives and stopped before any build.

**The changed installer has not run on a real Linux system or a Pi.** The [v0.8.5 virtual machine results](#offline-arm64-installer-checks-on-27-december-2026) do not cover the changed installer. Use a spare card for the [hardware checks](#hardware-checks), starting with the locked upgrade, unfinished build and monitor fault rows.

## v0.8.5 release checks

### Offline ARM64 installer checks on 27 December 2026

The full v0.8.5 installer at `46b584a` ran in disposable Debian ARM64 guests under Apple Virtualization. Each guest had a writable system disk, read-only package media, no external network adapter and no host share. The disk images matched Debian’s SHA-512 sums. We checked the main and security package indexes against Debian’s published SHA-256 hashes and each downloaded package against its index. The pinned Python wheels matched PyPI’s SHA-256 hashes. APT and pip used only local files.

| Guest | Kernel | Python | systemd | NetworkManager | nftables |
| --- | --- | --- | --- | --- | --- |
| Bookworm 12.15 | 6.1.0-50-arm64 | 3.11.2 | 252 | 1.42.4 | 1.0.6 |
| Trixie 13.8 | 6.12.117+deb13-arm64 | 3.13.5 | 257 | 1.52.1 | 1.1.3 |

The Pi model and WLAN country were fixtures. A veth pair with an isolated peer represented Ethernet. The kernel’s `mac80211_hwsim` supplied virtual radios. NetworkManager, wpa_supplicant, the PiNT monitor, systemd sockets, dnsmasq, nftables and the kernel ARP settings were real. The screen fixture used a boot configuration and placeholder overlays. No Pi firmware, physical display, touch controller or real radio was involved.

| Installer case | Bookworm | Trixie |
| --- | --- | --- |
| Failed fresh setup, including a partial hotspot start | 35/35 passed | 35/35 passed |
| Failed upgrade, returning to v0.8.4 | 38/38 passed | 38/38 passed |
| Failure after each managed file write, fresh and upgrade | 53/53 and 8/8 passed | 53/53 and 8/8 passed |
| Reload via systemd and directly via nft | 3 drops retained | 3 drops retained |
| Fresh install and cold restart of the same disk | Passed | Passed |
| Upgrade from v0.8.4, retaining the hotspot profile and active discovery | Passed | Passed |
| Repeat install, retaining settings and two completed releases | Passed | Passed |
| VM killed after profile write and after release switch, then reboot and retry | Both passed, socket retry observed | Both passed |
| No space before staging and partway through the switch | Both restored v0.8.4 | Both restored v0.8.4 |
| Optional kiosk packages, boot block and service enablement | Passed | Passed |

#### What failed and what changed

- Debian’s standard nftables reload removed all three PiNT drops while the hotspot and DHCP stayed active. Setup now includes the PiNT rules in the same transaction as the system rules. The check compares all three drops immediately and two seconds later, the original filter table and the DHCP process ID. It also loads the file with `nft -f`.
- When space ran out midway through an upgrade, the old app ran with a new helper. Setup now keeps hard links to originals on their own filesystems and prepares the old release link before switching. Rollback can rename those copies back without rewriting them.
- A cut after writing the first hotspot profile left a card that refused the next install. A cut after changing the active release could also lose the old settings and rollback target. A private record now identifies the interrupted switch. Retrying checks the files and modes before restoring it. A completed release survives interrupted cleanup.
- On Bookworm, two of three replays of the same interrupted upgrade failed to bind the dashboard socket. The journal reported an address in use and `ss` showed an agetty child holding the listener. Setup now waits five seconds and retries once on systemd’s resources error. Three replays of the same disk then passed, each with one retry. A persistent conflict still failed in the offline test.

The failure tests invoked the installer with one fault at a time. They covered preflight, rendering, both APT commands, dnsmasq and nftables checks, Wi-Fi setup, accounts, the virtual environment, pip, the app smoke test, ARP reads, endpoint stop, recovery record, directory sync, file replacement, release link, systemd reload, monitor startup and health, both NetworkManager commands, partial and complete hotspot startup, proxy stop, socket restart, each active-unit check, DHCP readiness, enablement and the completion marker. Upgrade cases also covered backup, stale helper removal and saving the old file link.

For a partial hotspot start, the unit ran the real ARP writes before connection activation failed. The tests started with `arp_ignore=2` and `arp_announce=1`, distinct from PiNT’s `1` and `2`. Checks compared managed file contents and permissions, the active release, service state, profile and address, socket ownership, the PiNT table, the original firewall file and an unrelated table. The installer’s rollback covers PiNT activation. System packages, accounts and radio setup remain outside that transaction. The optional display stage follows successful web setup.

The power tests killed the VM after syncing at a chosen write boundary, booted the same disk and reran the installer. These tests cover interruption between writes. They cannot reproduce torn flash writes or SD card damage. Disk-full tests exhausted a bounded guest filesystem mounted at `/opt/pint`. The host disk and guest root were never filled.

On 27 December, the final macOS offline run passed 246 Python tests and 27 dashboard tests. It excluded the two socket cases and blocked network socket I/O. All 45 installer tests passed, including the recovery and socket conflict regressions.

### Offline checks on 26 December 2026

On 26 December 2026, 236 offline Python tests and all 27 dashboard tests passed on macOS with Python 3.14 and Node 25. The same selection on v0.8.4 passed 227 Python and 26 dashboard tests. Both runs excluded the local socket and real iPerf3 cases. The candidate used the same pinned dependencies from a Python archive without optional native MarkupSafe acceleration.

Headless Chrome used simulated readings at 320 × 480 and 390 × 844. All five tabs and Settings fitted horizontally at normal and 150% body text size. Settings focused its close button, the accented switch name appeared, and the listening state and traffic sample label were visible. The fixture sent no test requests. Physical touch, screen readers and supported Linux runtimes still need separate checks.

The v0.8.4 updater accepted its own archived layout and requested the full installer for the v0.8.5 files. The v0.8.5 updater accepted its own layout. These checks used local Git archives and stopped before any install.

- Temporary releases and simulated services cover a failed completion marker, the precise hotspot listener and invalid monitor replies. Setup errors omit raw health response data.
- Gateway + DNS was exercised with the same addresses across a simulated cable move during Ping. The resolver was not called for the old connection. A missing or conflicting NetworkManager state left the lease unknown.
- The switch test cuts LLDP records at every byte for 16 port names. It checks malformed and complete withdrawals, padding and VLAN updates. Another case checks expiry when the discovery table fills before a poll.
- The dashboard and SSH status checks use a simulated clock around the endpoint deadline. Test records never open a listener. The graph reports the sample count even after a monitoring gap.

A separate offline replay used seed 20261226. It checked 12,500 discovery events against an independent model, 18,028 cut-short LLDP and CDP frames, 1,200 link samples and 112 simulated rollback swaps. Synthetic DNS, mDNS, DHCP, Ping, Traceroute, kiosk, profile, update and local status cases also passed.

**Physical testing remains pending.** Use a spare card for the [hardware checks](#hardware-checks) and [physical checks](#physical-checks). Verify installation recovery, the hotspot listener, first switch advert, a quick cable move and the endpoint countdown on the Pi.

## v0.8.4 release checks

On 26 December 2026 the macOS checks used Python 3.11 and 3.13. Each ran 229 tests with 228 passes and one skip for system iPerf3. All 26 dashboard tests and ShellCheck passed. The v0.8.3 updater accepted its own files and requested the full installer when given the v0.8.4 files.

- Headless Chrome at 390 × 844 and 320 × 480 used simulated phone and kiosk readings. Ping and Traceroute cleared targets from an unnumbered port on unplug and on a quick move between samples. Targets typed while unplugged survived the next connection. Neither screen sent a test request.
- Simulated LLDP and CDP capture used the real receive callback and a temporary carrier counter. Early adverts appeared only on the matching link, including after a fast replug. Withdrawal, expiry and a second cable change were checked.
- The installer tests used temporary files in place of the two global ARP settings. Failed first installs, upgrades and partial hotspot starts exercised restoration. A separate change to a different value was preserved. A restore error did not prevent the other setting from being restored.

**Physical testing is pending.** No Pi, touchscreen, real iPerf3 engine or live Linux network settings were used for these checks. Use a spare card for the [hardware checks](#hardware-checks) and [physical checks](#physical-checks).

## v0.8.3 release checks

v0.8.3 changes only the version number, the pinned install commands and the documentation. The application, installer, configuration and tests are the same as v0.8.2, so the [v0.8.2 checks](#v082-release-checks) below still describe how the fixes were tested.

On 24 December 2026 all 25 dashboard tests, shell syntax and diff checks passed on macOS. The Python suite was not repeated there. GitHub Actions ran it for v0.8.2 on Python 3.11 and 3.13, with 219 of 220 tests passing and one real-engine skip on each, and repeats it for v0.8.3 before the tag is published. The v0.8.2 updater accepts v0.8.3. The v0.8.1 updater refuses it and asks for the full installer.

**No Pi, touchscreen, Linux guest or real iPerf3 engine was used for this release.** Complete the pending [hardware checks](#hardware-checks), starting with the quick cable move and hotspot recovery, and the [physical checks](#physical-checks).

## v0.8.2 release checks

On 23 December 2026 the full Python suite ran 220 tests on macOS with Python 3.15, with 219 passes and one real-engine skip. All 25 dashboard tests, shell syntax and diff checks passed. The same tests passed from a clean copy of the release files. The regression tests for these fixes failed against the v0.8.1 code and passed with the changes. GitHub Actions covers the supported Python 3.11 and 3.13, ShellCheck, the DHCP server file and the systemd units.

The send loops from iputils 20221126 and 20240905, used by Bookworm and Trixie, were compiled on the Mac and run with simulated replies. For every combination of lost replies they sent exactly three requests and finished within two seconds, against PiNT's three-second limit. With any reply missing, the v0.8.1 options sent seven. At phone size in the built-in Chromium browser, the dashboard correctly showed all, some and none of the replies, with no console errors.

A terminal was closed partway through a simulated install and update. The failed install restored the previous build, the update finished and the next one was accepted. The v0.8 and v0.8.1 updaters both refused the v0.8.2 files and asked for the full installer.

**No Pi, touchscreen, Linux guest or real iPerf3 engine was used for this release.** The NetworkManager, ARP, hotspot recovery and DHCP server settings were checked only against source code and documentation. The isolated ARM64 results below are for v0.8. Complete the pending [hardware checks](#hardware-checks), starting with the quick cable move and hotspot recovery, and the [physical checks](#physical-checks).

## v0.8.1 release checks

On 22 December 2026 the full Python suite ran 207 tests on macOS with Python 3.15, with 206 passes and one real-engine skip. All 25 dashboard tests, ShellCheck and diff checks passed. GitHub Actions covers the supported Python 3.11 and 3.13. The regression tests for all six fixes failed against the v0.8 code and passed with the changes.

The built-in Chromium browser loaded the dashboard with simulated readings. A trace survived one missed refresh and showed its result. Unplugging cleared the previous target and result. A target typed while unplugged was still there after connecting, with the new gateway filled in for Ping. There were no console errors.

**No Pi, touchscreen, Linux guest or real iPerf3 engine was used for this release.** Fixtures simulated the listener gap between iPerf3 tests and the arrival and expiry of neighbours. The isolated ARM64 results below are for v0.8. Complete the [physical checks](#physical-checks), which now include consecutive tests and a port that sends both LLDP and CDP.

## v0.8 wired endpoint acceptance

The [optional wired endpoint](flow.md) passed isolated Bookworm and Trixie ARM64 checks. The [working card baseline](#working-card-baseline-on-19-december-2026) covers the installed v0.7.1 tester. Next, use a spare card with v0.8.5 and optional stock iPerf3, starting at physical check 1 on independent power without Ethernet. Field use remains pending physical acceptance.

### Local evidence

| Check | Observed result |
| --- | --- |
| Endpoint control | Passed offline. No listener at startup or page load, passive default, administrator and browser boundaries, trusted path checks, missing and incompatible binaries, multiple addresses, missing link or lease, stale data and read-only state. |
| Temporary server | Real loopback fixture passed expiry and explicit Stop while connected. The owned listener closed and another listener remained reachable. Fixtures covered concurrent starts, occupied ports, one-off exit, failure, privilege and inode checks, both ingress protocols, changed attachment and cleanup. Real iPerf3 TCP forward, reverse and UDP passed in both isolated ARM64 guests below. |
| Managed Flow | Simulated only. Two reservations, four-station directional warnings, identity and stale session refusal, disconnect, expiry, partial allocation, cancellation and changed attachment passed. Real managed session **Pending** a [verified contract](flow-integration.md). |
| Phone and kiosk | Chrome with fictional data passed Off, missing link, listening, port busy, low voltage and expired at 390 × 844 and 320 × 480. The live card fitted and expanded guidance stayed within the width. Requests were intercepted locally. No real endpoint or sensor calls, and control posts rejected. |
| Power and recovery | Offline fixtures passed crash cleanup, stale or consumed request rejection, monitor replacement, empty runtime state after restart, health warnings, report redaction and rollback ordering. No destructive power test. |
| Regression | On 19 December 2026, Python 3.11 and 3.13 each ran 201 tests with 200 passes and one real-engine skip. All 23 Node tests passed. ShellCheck, JavaScript syntax and diff checks passed. Linux endpoint service and filter checks passed in both guests. NetworkManager, dnsmasq, full ARM64 packaging and physical checks remain **Pending**. The host and Pi services were untouched. |

Follow [Contributing](../CONTRIBUTING.md) for the Python requirements. These are the offline checks with the two local environments and Chrome available. The loopback integration test uses a short-lived socket bound to 127.0.0.1 and runs the real engine only when /usr/bin/iperf3 is present under a non-root test user.

```sh
for v in 3.11 3.13; do
    "$PINT_TOOLS/venv$v/bin/python" -B -m unittest discover -s tests
done
node --test tests/*.js
node --check static/dashboard.js
shellcheck bootstrap.sh setup.command install.sh kiosk/install.sh kiosk/start-*
git diff --check
PYTHON="$PINT_TOOLS/venv3.13/bin/python" node tests/flow-preview.cjs
```

Set `PINT_TOOLS` to the directory holding the two virtual environments. The optional last check needs Chrome and Node Playwright available via local modules or `NODE_PATH`. To explore manually, run `.venv/bin/python tests/preview.py --flow listening` and select Link on [phone](http://127.0.0.1:5050/) or [kiosk](http://127.0.0.1:5050/kiosk). Repeat with `no-link`, `busy`, `power`, `expired` and `off`. The scenes are simulations.

### Isolated Linux verification on 19 December 2026

An Apple Virtualization guest booted a disposable Debian Bookworm ARM64 userspace and kernel 6.1.0-50-arm64 with systemd 252, nftables 1.0.6 and iPerf3 3.12. No external NIC or host mount was attached. Two network namespaces connected by veth pairs represented the lab and management peers. The monitor supplied fictional context with the live kernel carrier count. The hotspot service was a stand-in. The endpoint unit, privileged helper, unprivileged engine, kernel sockets, firewall and systemd lifecycle were real.

- The non-root repository test `test_flow_service.LoopbackTests.test_real_iperf3_one_off` passed. Through the actual endpoint on the virtual wired port, 1-second runs with a 1 Mbit/s target reported 131,072 received bytes for TCP upload and reverse, and 125,976 for UDP. These are functional checks only.
- `systemd-analyze verify --man=no /etc/systemd/system/pint-endpoint.service` passed. The package firewall loaded using `nft -f` inside the guest. Diagnostics verified the socket owner and temporary rules. The child ran as UID 991 with zero effective capabilities and NoNewPrivs set. Duplicate Start was refused.
- Neither management peer target (hotspot address or wired address) accepted the test. Independent input counters before and after the guard saw one TCP and one UDP packet destined for the wired address before filtering and zero after. The virtual wired peer could not reach port 5000. Both forwarding drops remained installed. Actual Wi-Fi, DHCP, dashboard proxy and forwarding behaviour require the physical checks.
- Initial link loss and busy expiry cleaned up but reported Failed. Adding CAP_KILL to the supervisor bounding set let it stop its different-UID child. The rerun reported Interrupted on link loss and monitor restart, Expired during a 10-second lease and Off after one-off use. The child retained zero effective capabilities. All 23 installer tests passed on both supported Python versions after the fix.
- An occupied port refused startup and the unrelated server survived. Explicit Stop and killing the supervisor with SIGKILL during established tests both cleared the child, TCP/UDP sockets and temporary filter. The management table remained. No automatic restart was observed.

### Trixie ARM64 verification on 19 December 2026

**Passed.** A disposable Apple Virtualization guest ran Debian 13.8 ARM64 packages, Linux `6.12.117+deb13-arm64`, Python 3.13.5, systemd 257.13, nftables 1.1.3 and iPerf3 3.18. Package SHA-256 hashes matched the Debian index. The guest had no external network adapter, host mount or attached disk. As on Bookworm, two network namespaces and veth pairs represented the lab and hotspot peers. The monitor and hotspot were stand-ins. The monitor read the virtual interface's real carrier counter.

| Check | Trixie result |
| --- | --- |
| Service and engine | `systemd-analyze verify` passed for the worktree's endpoint unit. The package firewall passed `nft -c` and loaded in the guest. The non-root one-off loopback test passed. A deliberate start bound the selected wired address on 5201. Diagnostics verified ownership and isolation. Duplicate Start was refused. |
| Privileges | The iPerf3 process ran as UID 991 with NoNewPrivs set and zero effective, permitted, inheritable and ambient capabilities. |
| Wired client | At a requested 1 Mbit/s for one second, TCP upload and reverse download each reported 131,072 receiver bytes. UDP upload reported 125,976 receiver bytes. These short runs establish interoperability only. |
| Management isolation | Independent input counters for hotspot traffic to the wired address recorded one TCP and one UDP packet before filtering and zero after. The hotspot address refused both protocols. A wired TCP probe to port 5000 counted once before filtering and zero after. IPv4 forwarding was disabled and both forwarding drops were installed. |
| Session endings | One-off completed as Off. A 10-second lease expired during an established transfer. Link loss, monitor restart, explicit Stop and supervisor SIGKILL each reported Interrupted. Neither link recovery nor monitor restart reopened the endpoint. |
| Port ownership and cleanup | A separate server on 5201 caused the expected Failed start with a busy-port warning. Its socket and process survived. After all seven lifecycle cases, checks found no stray iPerf3 child, leased socket, request, owner record, guard record or temporary table. The management table remained unchanged. |

On a separate disconnected boot, all 77 selected repository tests passed as an unprivileged user with no skips. These covered installer and transfer fixtures (23), updates (17), diagnostics (8), engine detection (8), service and loopback (10), filtering (6) and simulated managed sessions (5). No installer ran against a live system. The real Pi radio, dashboard proxy, DHCP, wiring, power and touch checks remain pending.

### Working card baseline on 19 December 2026

The tester confirmed independent power, a phone connected to the PiNT hotspot and a brief disconnect and reconnect on the same Ethernet socket. The wired Mac used the saved SSH host key. The Pi 4 Model B Rev 1.5 ran Trixie arm64, kernel `6.12.75+rpt-rpi-v8`, PiNT v0.7.1 in passive mode, with Docker active. The image date was unavailable. PiNT v0.8, iPerf3 and the managed Flow host were all absent. No installation, service change or reboot took place.

| Check | Physical observations |
| --- | --- |
| Health and power | All 15 installed `pint-check` checks passed before and after the cable move. CPU temperature sampled between 57.5 and 59.4 °C. `vcgencmd get_throttled` returned `0x0` before and after. No current or historical flags were set at those readings. |
| Discovery and link | 1 Gbit/s full duplex on both readings. LLDP supplied switch and port identifiers. No VLAN was advertised, so the effective VLAN remains unconfirmed. The recovered connection had ten lease options, two DNS entries, a gateway and zero receive or transmit errors or drops in the new session. |
| Cable reset | A bounded RAM-only sampler captured 69 snapshots. All were healthy and passive with no listening sockets observed on TCP or UDP 5201 to 5204. The session generation advanced from 1 to 2 to 3. All 13 Link down snapshots had cleared the address, lease options, neighbours, mDNS and graph. The new session started at zero. The address and lease reappeared about 6 seconds after Link up and LLDP after about 21 seconds. |
| Management isolation | The wired Mac timed out connecting to the Pi's Ethernet address on TCP 5000. Dashboard bindings and Wi-Fi-only DHCP configuration passed the installed checks. Kernel IPv4 forwarding was enabled and IPv6 forwarding disabled. The live PiNT nftables table contained both hotspot forwarding drops and the wired dashboard block. End-to-end forwarding and hotspot access to an active test listener remain pending. |
| Phone and kiosk | The Pi detected a 320 × 480 16-bit ILI9486 panel and ADS7846 touch controller. Chromium used the local kiosk URL. The tester confirmed Link, Page down, Page up, Settings, touch alignment and layout worked, and both screens showed Link down and recovered. |
| Privacy and recovery | Both dashboard routes returned HTTP 200. The support preview contained no observed network or port identifiers beyond a hostname match with the fixed PiNT product heading, and no IPv4, MAC or credential markers. The monitor, hotspot, display, kiosk and Docker were active with zero reported restarts. The temporary RAM record was removed and the SSH connection closed. |

Behaviour under load on the Pi remains unverified. No live endpoint, traffic measurement, active-test cancellation, cold boot or rollback was attempted on the working card.

### Physical checks

Use a spare card and an authorised isolated network. Record each run separately for Bookworm and Trixie Lite arm64. Neither platform has been physically tested for this change. Record the OS image and kernel, Pi model, power and wiring, Hardware build, engine version, observation and sanitised evidence in each row. Keep secrets, captures and identifiers out of shared evidence.

| Check | OS, model, wiring | Build, engine | Observed result | Evidence |
| --- | --- | --- | --- | --- |
| 1. Boot on independent power without Ethernet. Check local dashboard and no listener. Attach the cable and verify switch, port, advertised VLAN and link. Confirm no automatic start. | Pending | Pending | Pending | Pending |
| 2. Authorise one listener. Check UID, capabilities, exact bind, socket owner and active nft rules. Wired lab client reaches 5201 and cannot reach private dashboard. Hotspot peer cannot test on either Pi address via TCP or UDP. Confirm no forwarding and hotspot-only DHCP. | Pending | Pending | Pending | Pending |
| 3. Use a laptop on the AP under test for short forward and reverse tests and a conservative UDP test, back to back in one lease. Where available, repeat on a port that sends both LLDP and CDP, starting soon after link up. The lease must continue throughout. Save in Beacon. Compare wired baseline, speed, CPU and power warnings. Low throughput alone cannot diagnose interference. | Pending | Pending | Pending | Pending |
| 4. Check one-off mode, explicit Stop, expiry during load and no stale sockets or filter. Where supported, verify two independent stations on distinct assigned ports and compare a faster reference. | Pending | Pending | Pending | Pending |
| 5. On independent power move the cable during a test. Verify cancellation, cleared context and no automatic return. Shut down cleanly before a PoE move. Boot with Flow off. Simulate sudden loss only in software. | Pending | Pending | Pending | Pending |
| 6. Check phone, physical touch and paging, themes, headless setup without engines, management isolation, discovery, all Link tools, redaction, update and rollback during a lease. Check retained password, passive mode, wired settings, SSH and display drivers. | Pending | Pending | Pending | Pending |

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
| Quick cable move | With NetworkManager managing Ethernet, move the cable to a port on another VLAN in under six seconds. The previous address, gateway, DNS and lease options never appear on the new port | Pending |
| Targets without DHCP | Enter Ping and Traceroute targets while linked on a port with no address. Move to a working port. Ping fills in its gateway and Traceroute is blank. Repeat with targets typed while unplugged and confirm both survive | Pending |
| First switch advert | Compare a timed LLDP or CDP advert at link-up with the Switch tab. Check a quick replug with a different switch port. Confirm the new advert appears without waiting for a repeat and the previous port is absent | Pending |
| Failed setup | On an isolated spare installation, record both global ARP settings before a controlled hotspot start failure. Verify the original values after rollback and confirm normal hotspot operation after a successful install | Pending |
| Trunk port | Connect to a Cisco trunk with a native VLAN other than 1. CDP shows the switch, port and native VLAN. With two LLDP devices on one port, Overview keeps showing the same one | Pending |
| Ping without replies | Ping an unused address, then a target that drops some requests. Each result shows three sent, with no reply or partial loss instead of a failed test | Pending |
| Hotspot address on Ethernet | On an isolated switch where another device uses 192.168.50.1, capture ARP on Ethernet. Only that device answers | Pending |
| Hotspot recovery | Over wired SSH, restart NetworkManager, wpa_supplicant and nftables in turn. The hotspot and dashboard return each time. After a reboot, a phone that was connected before gets an address promptly | Pending |
| Interrupted install | Close the SSH window during a full install and during `pint-update install`. Each one finishes or restores the previous build, and the next update is accepted | Pending |
| Locked upgrade | On a spare card, stop the current build from starting, then make one upgrade fail. The next full install completes and `/opt/pint/.installing` is gone. Repeat on a card already locked by v0.8.5 | Pending |
| Unfinished build | Close the SSH window while setup installs the Python packages, then run setup again. Only the current and previous builds remain in `/opt/pint/releases` | Pending |
| Monitor fault | Run a Traceroute from the touchscreen and restart NetworkManager over wired SSH. If the session timer keeps counting, the Traceroute finishes and the typed targets stay. If it restarts, both clear | Pending |
| Optional active mode | On an authorised isolated network, compare the displayed DHCP offer with the server, including two DNS values. On a port that takes 30 seconds to start forwarding, the offer appears within a minute. Services stay listed between queries. Switch back to passive | Pending |
| Repeat install | Reconnect setup Ethernet. Rerun the installer, verify one hotspot, the same password and a working dashboard after reboot | Pending |
| Optional display | Follow [kiosk checks](kiosk.md). Confirm portrait orientation, touch in each corner, scrolling, boot and browser recovery | Pending |

Start with the spare Bookworm Lite 64-bit card. For a kiosk build the installer checks the headless services before configuring the display. Keep a phone available during the first boot so that a display issue can be diagnosed independently. Record only sanitised results in shared reports.
