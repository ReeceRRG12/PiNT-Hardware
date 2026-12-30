# PiNT Hardware validation matrix

Reviewed on 30 December 2026. **[v0.8.6](https://github.com/ReeceRRG12/PiNT-Hardware/releases/tag/v0.8.6) has not been tested on a physical Raspberry Pi.** Raspberry Pi 4 Model B is the only board with physical confirmation, through v0.7.1.

Each result applies to the listed version, device and test only. For supported configurations, see [Raspberry Pi compatibility](raspberry-pi-compatibility.md). For the earlier v0.5 card conversion, see the [bench notes](bench.md#existing-card-test-on-19-december-2026).

## Validation matrix

“Physical user-confirmed” covers the tester’s stated actions. The linked bench notes identify the accompanying instrument readings. Hosted checks cover packages and software on the runner. Offline checks include simulated inputs and isolated virtual machines. “Pending” marks a test still to run. “N/A” marks an unsupported configuration or feature.

| Version | Date | Platform and device | Status | Scope, result and evidence |
| --- | --- | --- | --- | --- |
| v0.8.6 candidate | 30 Dec 2026 | macOS, Python 3.14, Node 25, simulated services and browser readings | Synthetic/offline | [Fixes and regression tests](bench.md#v086-release-checks) for setup recovery, LLDP and Link. The changed installer has not run on Linux or a Pi. The v0.8.5 virtual machine results below do not cover it. |
| v0.8.6 candidate | 30 Dec 2026 | Ubuntu 24.04 runner, Python 3.11 and 3.13 | Hosted package test | [Three branch jobs passed](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/52829310469) for the Python, dashboard, shell and configuration checks. They did not run the installer. |
| v0.8.5 | 28 Dec 2026 | Ubuntu 24.04 runner, Python 3.11 and 3.13 | Hosted package test | [Three tag jobs passed](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/52198246813). Downloaded ARM64 wheels, installed runner wheels, ran Python and dashboard tests and checked Linux configuration. The ARM64 wheel check verified availability only. |
| v0.8.5 candidate | 27 Dec 2026 | Debian 12.15 and 13.8 arm64 guests | Synthetic/offline | [Installer at 46b584a](bench.md#offline-arm64-installer-checks-on-27-december-2026). Fresh setup, v0.8.4 upgrade, rollback, interrupted writes, restart, firewall reload and kiosk configuration passed. Virtual Ethernet and radio, simulated board and display. Only documentation changed between this installer check and the tag. |
| v0.8.5 candidate | 26 Dec 2026 | macOS, Python 3.14, Node 25, simulated browser readings | Synthetic/offline | [Replay and UI](bench.md#offline-checks-on-26-december-2026) covered LLDP/CDP, lease changes, mDNS, DHCP, DNS, Ping, Traceroute and link resets. Socket and real iPerf3 cases excluded from the Mac suite. |
| v0.8.6 | Pending | Pi 4B, Raspberry Pi OS Lite arm64, Bookworm and Trixie separately | Expected/untested | [Spare-card checks](bench.md#hardware-checks) remain open for install and recovery, hotspot, display, discovery and diagnostics. [Wired endpoint checks](bench.md#physical-checks) remain open too. |
| v0.8.6 | N/A | Other Pi models, 32-bit userland or codenames other than Bookworm and Trixie | Unsupported | [Installer limits](raspberry-pi-compatibility.md#what-the-installer-checks) exclude other models and require arm64, Bookworm or Trixie, `eth0` and `wlan0`. Other boards remain physically untested. |
| v0.8.6 | N/A | FDP and Managed Flow | Unsupported | [No FDP decoder](raspberry-pi-compatibility.md#features-and-evidence). [Managed Flow is disabled](flow.md#dependencies). Optional standard wired iPerf3 is separate. |
| v0.8 development | 19 Dec 2026 | Debian arm64 guests, virtual Ethernet | Synthetic/offline | [Bookworm, iPerf3 3.12](bench.md#isolated-linux-verification-on-19-december-2026) and [Trixie, 3.18](bench.md#trixie-arm64-verification-on-19-december-2026). TCP forward/reverse and UDP upload worked at a requested 1 Mbit/s for one second. Interoperability only. |
| v0.7.1 | 19 Dec 2026 | Pi 4B Rev 1.5, Trixie arm64, phone | Physical user-confirmed | [Hotspot and same-socket reconnect](bench.md#working-card-baseline-on-19-december-2026). Passive mode showed the LLDP switch and port again, along with the lease options. The link negotiated 1 Gbit/s full duplex. No VLAN was advertised. No different-port or throughput test was recorded. |
| v0.7.1 | 19 Dec 2026 | Pi 4B, Trixie arm64, ILI9486 and ADS7846 | Physical user-confirmed | [Phone and touchscreen controls](bench.md#v071-release-checks) worked together after upgrade with the existing overlay and calibration. Fresh display setup remains open. |
| v0.7 | 19 Dec 2026 | Pi 4B, Trixie arm64, phone | Physical user-confirmed | [Phone gateway Ping](bench.md#v07-release-checks) confirmed. The bench notes also record DNS and gateway Traceroute. The two-hop route was isolated on the Pi. |
| v0.6 | 19 Dec 2026 | Pi 4B, Trixie arm64, phone | Physical user-confirmed | [Settings and report preview](bench.md#v06-release-checks-on-19-december-2026) confirmed after offline rollback to v0.5 and return. The downloaded report matched its preview. |

**Negotiated link speed does not guarantee throughput.** The recorded iPerf3 checks used virtual links. No physical throughput result is available for v0.8.6.

## Share a field result

Follow the [reporting guide](../CONTRIBUTING.md#hardware-and-reporting). Include the test date, PiNT version, board revision, OS and architecture, mode, protocol, steps and outcome. Say whether you used physical hardware or a simulation. Remove credentials and client or network identifiers, and keep raw captures private.
