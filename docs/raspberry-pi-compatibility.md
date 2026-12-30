# Which Raspberry Pi can run PiNT Hardware?

**Only the Raspberry Pi 4 Model B has been physically tested and confirmed.** The bench board was a Rev 1.5 running Raspberry Pi OS Trixie arm64. The last physical checks were on **PiNT v0.7.1**. The [v0.8.6 release](https://github.com/ReeceRRG12/PiNT-Hardware/releases/tag/v0.8.6) has **not** been tested on a physical Pi.

For a build today, choose a **Pi 4 Model B** and use the [full wired installer](../README.md#fresh-sd-card-to-dashboard) on a spare card. Keep the working card intact. Even a Pi 5 with both network interfaces fails the current model check.

Preliminary comparison for review, 30 December 2026. [Board specifications](#board-specifications) · [Features and evidence](#features-and-evidence) · [Recording another board](#recording-another-board)

## What the installer checks

- **Board and OS.** [Preflight](../installer/install.py) runs as root on Linux. The value in `/proc/device-tree/model` must contain `Raspberry Pi 4 Model B`, the OS codename must be `bookworm` or `trixie`, and `dpkg --print-architecture` must report `arm64`. A 32-bit userland fails even with a 64-bit kernel. The documented target is **Raspberry Pi OS Lite 64-bit**. Preflight does not check the image name or RAM size.
- **Network.** Both `eth0` and `wlan0` must exist, even for headless use. Use wired SSH via `eth0` or a local console. Setup reserves `wlan0` for the [2.4 GHz access point](../config/hotspot.nmconnection) on channel 6. The [phone dashboard](../config/pint-web.socket) listens at `192.168.50.1:5000`. The wired setup network must avoid `192.168.50.0/24`. A second network adaptor with a different name does not replace `eth0`.
- **System.** Start with a fresh card of at least 16 GB, a configured WLAN country and internet access for setup. The installer needs an active NetworkManager service, `nmcli`, `raspi-config` and systemd socket proxy support. It checks for conflicting services, installs packages including libpcap, dnsmasq-base and nftables, and uses [pinned Python wheels](../requirements.txt). The [optional kiosk](../kiosk/install.sh) also checks for an existing desktop display manager and display conflicts.

## Board specifications

Only the 4B passes the v0.8.6 model check. Every other board is untested with PiNT and excluded by that check. *Candidate* means its hardware looks suitable for future testing.

**OS** refers to the [official Raspberry Pi OS Lite image lists](https://www.raspberrypi.com/software/operating-systems/) for Trixie and legacy Bookworm. **64** means listed for arm64. **32** means the processor is 32-bit. **Unlisted** means a 64-bit processor with no entry on those arm64 lists. CPU names below are Arm Cortex cores unless marked ARM11. The RAM options cover the model range. The 4B bench record does not specify the fitted RAM.

**Ethernet** gives the built-in copper link options in Mbit/s. **Dual** means 2.4 and 5 GHz Wi-Fi. USB counts are external data ports unless the row describes a module. **Negotiated link speed does not guarantee throughput.**

### Models with built-in Ethernet and Wi-Fi

These boards have the interfaces needed for a phone dashboard alongside wired discovery and diagnostics. On the untested models, access point support, packet capture and link reporting still need checking.

| Model | CPU and RAM | OS | Ethernet and USB | Wi-Fi | PiNT evidence and limits |
| --- | --- | --- | --- | --- | --- |
| [Pi 4 Model B](https://www.raspberrypi.com/products/raspberry-pi-4-model-b/) | 4 × A72, 1.5 or 1.8 GHz. 1, 2, 3, 4 or 8 GB | 64 | 10/100/1000, separate from USB. 2 × USB 3 and 2 × USB 2 | Dual | **Physically confirmed**, Rev 1.5 through v0.7.1. v0.8.6 physical checks open. |
| [Pi 5](https://www.raspberrypi.com/products/raspberry-pi-5/) | 4 × A76, 2.4 GHz. 1, 2, 4, 8 or 16 GB | 64 | 10/100/1000 via RP1. 2 × USB 3 and 2 × USB 2 | Dual | Untested candidate. Check RP1 interfaces, power and cooling under load. Check display drivers separately. |
| [Pi 3 Model B](https://www.raspberrypi.com/products/raspberry-pi-3-model-b/) | 4 × A53, 1.2 GHz. 1 GB | 64 | 10/100 over USB 2. 4 × USB 2 | 2.4 GHz | Untested candidate for discovery and Link tools. Built-in port limited to 100 Mbit/s. |
| [Pi 3 Model B+](https://www.raspberrypi.com/products/raspberry-pi-3-model-b-plus/) | 4 × A53, 1.4 GHz. 1 GB | 64 | 10/100/1000 over USB 2. 4 × USB 2 | Dual | Untested candidate. Raspberry Pi quotes about **300 Mbit/s maximum** over USB 2, even on a gigabit link. |
| Pi 400 | 4 × A72, 1.8 GHz. 4 GB | 64 | 10/100/1000. 2 × USB 3 and 1 × USB 2 | Dual | Untested keyboard computer. Different model identity and GPIO access from the 4B. |
| Pi 500 | 4 × A76, 2.4 GHz. 8 GB | 64 | 10/100/1000. 2 × USB 3 and 1 × USB 2 | Dual | Untested keyboard computer. Verify the wired port and access point independently. |
| Pi 500+ | 4 × A76, 2.4 GHz. 16 GB | 64 | 10/100/1000. 2 × USB 3 and 1 × USB 2 | Dual | Untested keyboard computer. A preinstalled desktop image would also conflict with kiosk setup. |

The [classic board tables](https://www.raspberrypi.com/documentation/computers/sbcs.html), [Pi 4 clock history](https://www.raspberrypi.com/news/bullseye-bonus-1-8ghz-raspberry-pi-4/) and [keyboard specifications](https://www.raspberrypi.com/documentation/computers/keyboard-computers.html) distinguish models that share a processor. Pi 4 clock defaults vary with revision and software. The Pi 3B+ figure is Raspberry Pi’s estimate. There is no PiNT throughput measurement for that board.

### Boards missing a network interface or arm64 support

A USB network interface controller (NIC) needs a Linux driver that exposes the wired interface and passes discovery frames. Check carrier changes, speed, duplex and counters on that exact adaptor. No external USB NIC has been confirmed for PiNT. A missing radio requires an adaptor capable of acting as a Wi-Fi access point (AP).

| Model | CPU and RAM | OS | Ethernet and USB | Wi-Fi | PiNT evidence and limits |
| --- | --- | --- | --- | --- | --- |
| [Pi 3 Model A+](https://www.raspberrypi.com/products/raspberry-pi-3-model-a-plus/) | 4 × A53, 1.4 GHz. 512 MB | 64 | None. 1 × USB 2 | Dual | Untested. Needs a supported USB Ethernet adaptor. Memory headroom for Chromium is unknown. |
| [Zero 2 W](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/), with or without headers | 4 × A53, 1 GHz. 512 MB | 64 | None. 1 × micro-USB 2 OTG | 2.4 GHz | Untested. Needs a host adaptor and USB Ethernet, or an equivalent supported board. Check power and RAM before considering a kiosk. |
| Pi 2 Model B Rev 1.2 / 1.3 | 4 × A53, 900 MHz. 1 GB | Unlisted | 10/100 over USB 2. 4 × USB 2 | None | Untested. BCM2837 / BCM2837B0 respectively. Needs an arm64 OS assessment and AP-capable Wi-Fi. |
| Pi 2 Model B Rev 1.0 / 1.1 | 4 × A7, 900 MHz. 1 GB | 32 | 10/100 over USB 2. 4 × USB 2 | None | Unsupported. BCM2836 cannot run the required arm64 userland. |
| Zero W / WH | 1 × ARM11, 1 GHz. 512 MB | 32 | None. 1 × micro-USB 2 OTG | 2.4 GHz | Unsupported. WH adds headers. A USB NIC cannot solve the CPU limit. |
| Original Zero | 1 × ARM11, 1 GHz. 512 MB | 32 | None. 1 × micro-USB 2 OTG | None | Unsupported. Both networks would need external hardware. |
| Pi 1 Model A | 1 × ARM11, 700 MHz. 256 MB | 32 | None. 1 × USB 2 | None | Unsupported. No built-in networking. |
| Pi 1 Model A+ | 1 × ARM11, 700 MHz. 256 or 512 MB | 32 | None. 1 × USB 2 | None | Unsupported. No built-in networking. |
| Pi 1 Model B | 1 × ARM11, 700 MHz. 256 or 512 MB | 32 | 10/100 over USB 2. 2 × USB 2 | None | Unsupported. Wired only. |
| Pi 1 Model B+ | 1 × ARM11, 700 MHz. 512 MB | 32 | 10/100 over USB 2. 4 × USB 2 | None | Unsupported. Wired only. |

For Pi 2, check the board revision against the [model specification](https://www.raspberrypi.com/products/raspberry-pi-2-model-b/). On [Zero models](https://www.raspberrypi.com/documentation/computers/zero.html) only the OTG socket carries data. The power socket cannot take a NIC. The [board revision and USB guide](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html) explains the shared USB 2 bus on the Zero and Pi 1, 2 and 3. A hub adds sockets, but all share 480 Mbit/s before overhead. A gigabit USB adaptor on that bus cannot deliver gigabit payload rates. Allow for the power draw of the adaptor and hub.

### Compute Modules and Pico

A Compute Module needs a carrier. Check the module SKU **and** the carrier design. A Gigabit Ethernet PHY is the physical transceiver. The carrier must provide the correct connection to the cable. Lite modules need carrier storage. USB figures here refer to interfaces available to the carrier.

| Module | CPU and RAM | OS | Ethernet and USB | Wi-Fi | PiNT evidence and limits |
| --- | --- | --- | --- | --- | --- |
| [CM5](https://www.raspberrypi.com/products/compute-module-5/) / Lite | 4 × A76, 2.4 GHz. 2, 4, 8 or 16 GB | 64 | 10/100/1000 PHY. 2 × USB 3 and 1 × USB 2 | Optional dual | Untested. Needs a suitable carrier and a wireless SKU or external AP radio. |
| [CM4](https://www.raspberrypi.com/products/compute-module-4/) / Lite | 4 × A72, 1.5 GHz. 1, 2, 4 or 8 GB | 64 | 10/100/1000 PHY. 1 × USB 2 | Optional dual | Untested. Check the carrier Ethernet path and radio. The 4B result does not transfer. |
| [CM4S](https://www.raspberrypi.com/products/compute-module-4s/) / Lite | 4 × A72, 1.5 GHz. 1, 2, 4 or 8 GB | 64 | None. 1 × USB 2 | Plan for external | Untested. SODIMM carrier needs wired networking and a verified AP radio. |
| CM3+ / Lite | 4 × A53, 1.2 GHz. 1 GB | 64 | None. 1 × USB 2 | None | Untested. Carrier must supply both network interfaces. |
| CM3 / Lite | 4 × A53, 1.2 GHz. 1 GB | 64 | None. 1 × USB 2 | None | Untested. Both networks need carrier hardware. Check storage capacity. |
| [CM Zero](https://www.raspberrypi.com/products/compute-module-zero/) (CM0) / Lite | 4 × A53, 1 GHz. 512 MB | Unlisted | None. 1 × USB 2 | Optional 2.4 GHz | Untested. Needs carrier Ethernet. Check the wireless variant, USB host mode and OS image. |
| CM1 | 1 × ARM11, 700 MHz. 512 MB | 32 | None. 1 × USB 2 | None | Unsupported. Neither the CPU nor the bare module meets PiNT requirements. |

See Raspberry Pi's [module comparison](https://www.raspberrypi.com/documentation/computers/compute-module.html), [network table](https://www.raspberrypi.com/documentation/computers/getting-started.html) and [CM1/3/4S hardware comparison](https://pip-assets.raspberrypi.com/categories/1261-transitioning/documents/RP-003478-WP-4-Transitioning%20from%20CM%203%20to%20CM%204S.pdf#page=4). The general comparison mentions Wi-Fi for CM4S, but the [CM4S datasheet](https://datasheets.raspberrypi.com/cm4s/cm4s-datasheet.pdf) lists no onboard radio. Verify the actual assembly before counting on Wi-Fi.

[Pico microcontrollers](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html) run firmware. They lack built-in Ethernet and cannot run PiNT's Raspberry Pi OS Linux services. USB and header options do not change that limit.

| Microcontroller boards | CPU and SRAM | Built-in Wi-Fi | PiNT status |
| --- | --- | --- | --- |
| Pico, H, W and WH | RP2040, 2 × Cortex-M0+ up to 133 MHz, 264 kB | 2.4 GHz on W and WH only | Unsupported |
| Pico 2 and 2 W, with or without headers | RP2350, 2 × Cortex-M33 or 2 × Hazard3 RISC-V up to 150 MHz, 520 kB | 2.4 GHz on 2 W only | Unsupported |

## Features and evidence

On a Pi 3B, 3B+, 5 or keyboard computer, wired discovery, diagnostics and the phone dashboard look feasible with the built-in interfaces. On a 3A+ or Zero 2 W, the same assessment depends on a suitable Ethernet adaptor. On Compute Modules, it depends on the assembled carrier and radio. Throughput and kiosk operation remain separate checks in every case.

The last column applies only if a future installer accepts the board. A successful boot alone cannot establish feature support.

| Feature in v0.8.6 | Physical evidence on a Pi 4B | Dependency on another Linux board |
| --- | --- | --- |
| [Switch discovery](../pint/discovery.py) listens for LLDP and CDP. There is no FDP decoder. | v0.7.1 saw the switch and port over LLDP. No VLAN was advertised. No physical CDP result recorded. | Plausible with a wired driver that passes the frames to packet capture and a switch that advertises them. An advertised VLAN alone cannot establish the effective VLAN. |
| [Passive DHCP](../pint/dhcp.py) shows the Pi's own current wired lease. [Passive discovery](../app.py) listens for mDNS as well as switch adverts. | v0.7.1 showed ten lease options and cleared stale data on unplug. No separate physical mDNS acceptance recorded. | Needs a readable lease and multicast reception. Passive mode still allows ordinary OS traffic. It does not collect every client's lease. |
| Optional active discovery sends mDNS queries and a DHCP DISCOVER for the Pi's MAC. It does not request a second lease. | The working card ran in passive mode. Active behaviour remains unverified on a Pi. | Requires permission on that network, packet capture and transmit support. The switch or server may withhold replies. |
| [Link tools](../README.md#link-tools) run on demand, including in passive mode. | v0.7 exercised Ping, Traceroute, NSlookup and Gateway + DNS on the Pi. The multi-hop test used an isolated network on that Pi. | Expected with working wired IPv4 and appropriate routes, targets and DNS. An absent ICMP reply alone cannot diagnose a bad port. |
| [Phone dashboard](../config/pint-web.socket) and [hotspot DHCP](../config/dnsmasq.conf) use Wi-Fi. | v0.7.1 showed the phone dashboard alongside the screen and recovered after Ethernet reconnection. | Requires simultaneous wired operation and a 2.4 GHz radio with Linux access point mode. Client-mode Wi-Fi alone is insufficient. A dual-band board still uses PiNT's 2.4 GHz profile. |
| [Optional MPI3501 kiosk](kiosk.md) | v0.7.1 reused a working ILI9486 panel, ADS7846 touch calibration and existing overlay. Touch, layout and reboot passed. | Unknown. Verify pinout, overlays, driver, rotation, touch, available RAM and browser start separately. The fresh overlay path is still unverified even on the 4B. |
| [Ethernet readings](../pint/network.py) show negotiated speed, duplex, counter-derived traffic rates, errors and drops. | v0.7.1 showed a 1 Gbit/s full-duplex link before and after reconnection to the same socket. | Driver-dependent. Check carrier changes, counters, speed and duplex on the exact NIC. Missing data can appear as unknown. The graph shows observed traffic. It cannot measure spare capacity. |
| [Optional standard iPerf3](flow.md) measures a client-to-wired-endpoint path. | No physical Pi throughput result. The working card had no iPerf3 engine. | Throughput unknown on every board. CPU, heat, power, USB sharing, NIC, peer and the whole network path affect results. A wireless client includes the radio path in the measurement. |

### What the tests establish

- **Physical, 19 December 2026.** The [v0.7 diagnostics](bench.md#v07-release-checks), [v0.7.1 phone and screen](bench.md#v071-release-checks) and [Rev 1.5 cable check](bench.md#working-card-baseline-on-19-december-2026) used Trixie arm64. The tests used an existing card with separate wired DHCP. They do not cover a fresh Bookworm build, every RAM option, a move between two different switch ports or recovery in v0.8.5 and later.
- **Virtual Linux, 27 December.** The [v0.8.5 installer](bench.md#offline-arm64-installer-checks-on-27-december-2026) passed on isolated Debian Bookworm and Trixie ARM64 guests, including upgrade, restart, injected failures, interruption, rollback and firewall reload. The guests used a 4B model string, virtual Ethernet and Wi-Fi, and placeholder display overlays. These results do not cover the installer changes in v0.8.6. [Simulated packets and browser tests](bench.md#offline-checks-on-26-december-2026) add software coverage only.
- **Throughput method.** The [Bookworm](bench.md#isolated-linux-verification-on-19-december-2026) and [Trixie](bench.md#trixie-arm64-verification-on-19-december-2026) v0.8 endpoint checks used virtual links and one-second TCP, reverse TCP and UDP runs targeting 1 Mbit/s. They show interoperability only. In v0.8.6 an administrator must install iPerf3 separately and [authorise a session](../installer/flow.py) on an isolated network. It defaults off, uses the wired IPv4 address and port 5201 for up to ten minutes, and reports results at the client. The hotspot is for management. [Managed Flow](flow-integration.md) is unavailable.

## Recording another board

For a future authorised check, add the dated result to the [bench record](bench.md#hardware-checks) first. Split a row if only one revision, RAM size, carrier or adaptor was tried. Link that result from the affected row and update the [short comparison](raspberry-pi-compatibility-summary.md). Keep untested functions marked separately.

| Record | Include |
| --- | --- |
| Board and build | Date, model, revision, RAM, PiNT version or commit, OS image, architecture, kernel and fresh install or upgrade |
| Interfaces | Carrier or adaptor chipset, driver, port and power arrangement, interface names, link negotiation, counters and access point support |
| Results | Pass, fail or untested for install, restart, cable change, LLDP, CDP, DHCP, mDNS, each Link tool, phone and display |
| Throughput, if authorised | Client and server versions, wired or wireless path, negotiated links, protocol, direction, duration, requested rate and actual receiver result |

One future option is to keep a single codebase with model profiles for interface names, radio capabilities and display options. No profiles ship in v0.8.6.
