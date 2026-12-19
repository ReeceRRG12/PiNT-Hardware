# PiNT v0.5 bench checklist

Confirm that a new user can go from a freshly imaged Pi 4 to an isolated, working tester with one setup command. Keep the original card unchanged. Use a trusted setup LAN and authorised test ports. A prebuilt OS image and migration of v0.3 are outside this release.

The project includes an offline test suite, a simulated dashboard, a release installer and the optional kiosk. Hardware acceptance is open. Record the Pi model, OS image date, kernel, PiNT revision, display model and results below when testing. A successful install command alone does not establish hardware compatibility.

## Off-device checks on 19 December 2026

The development machine resolved the full ARM64 wheel set for Python 3.11 and 3.13. Local Chrome exercised all five tabs at 320×480, 390×844, 1024×760 and 1180×940 with simulated data. The [test commands](../CONTRIBUTING.md) cover packet parsing, link changes, the SSH bundle, simulated install and rollback, and the kiosk launcher. These checks use mocked OS services. The v0.4 code and installers passed the [hosted Linux configuration and Python checks](https://github.com/ReeceRRG12/PiNT-Hardware/actions/runs/50438588424) on main after a workflow syntax correction. The v0.4 tag is unchanged. The v0.5 build passed 59 Python tests on both 3.11 and 3.13, five Node tests and ShellCheck. Coverage includes a simulated rollback to a v0.4 installation. [Three v0.6 ideas](roadmap.md) are proposals only.

The next step is the headless v0.5 install on a freshly imaged card over wired SSH. Keep discovery passive for the first test, run `pint-check` and verify the dashboard from the hotspot. Leave the display disabled for this run.

## Hardware checks

| Check | Pass condition | Result |
| --- | --- | --- |
| Fresh card | [Setup](../README.md#fresh-sd-card-to-dashboard) succeeds with an arbitrary non-admin username and no manual file edits | Pending |
| SSH diagnostics | Run `pint-check` as the normal user and confirm each available check passes | Pending |
| Management | Phone gets a 192.168.50.x lease from PiNT and loads all five tabs using the numeric address | Pending |
| Ethernet isolation | A second machine on the wired setup LAN cannot open the Pi's wired address on TCP 5000. No PiNT DHCP offers on Ethernet and no Wi-Fi forwarding to the wired LAN | Pending |
| Unplugged boot | Power off cleanly, disconnect Ethernet and boot. Wi-Fi and the dashboard recover without a login. Link shows down, with no old neighbours or lease | Pending |
| Port A | Compare IP, gateway, DNS, DHCP server, LLDP/CDP port, VLAN and management address against a known port and its switch configuration | Pending |
| Port B | Move to another port. The first port's observations, graph and connection counters reset. Only new advertisements and options appear | Pending |
| Missing services | Test a port without DHCP and a port without LLDP/CDP. The dashboard stays usable and shows unavailable or waiting states | Pending |
| Optional active mode | On an authorised isolated network, compare the displayed DHCP offer with the server, including two DNS values. Switch back to passive | Pending |
| Repeat install | Reconnect setup Ethernet. Rerun the installer, verify one hotspot, the same password and a working dashboard after reboot | Pending |
| Optional display | Follow [kiosk checks](kiosk.md). Confirm portrait orientation, touch in each corner, scrolling, boot and browser recovery | Pending |

Start with the spare Bookworm Lite 64-bit card. For a kiosk build the installer checks the headless services before configuring the display. Keep a phone available during the first boot so that a display issue can be diagnosed independently. Record only sanitised results in shared reports.
