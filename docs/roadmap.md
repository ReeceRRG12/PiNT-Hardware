# PiNT Hardware roadmap

## v0.8.6

A maintenance release from a full code review of v0.8.5. A failed upgrade can no longer block later ones, recovery survives a closed SSH window and setup clears unfinished builds. Switch shows LLDP adverts without an end marker. Link keeps its targets, results and running tests through a brief monitor fault. Use the [full installer](../README.md#local-installation-and-updates) to upgrade, including from v0.8.5. The [release checks](bench.md#v086-release-checks) list what still needs a Pi.

## v0.8.5

Setup checks the hotspot listener and monitor more closely and attempts rollback if it cannot mark a build as complete. Link and Switch handle partial readings, port changes and expired records. The dashboard and SSH agree on the endpoint countdown and explain the full installer requirement. See the [release checks](bench.md#v085-release-checks).

## v0.8.4

Link clears targets when leaving a port that never got an IP address. Switch keeps early LLDP and CDP adverts for the correct connection. The installer restores the hotspot's global ARP settings if activation fails. Use the [full installer](../README.md#local-installation-and-updates) to upgrade, including from v0.8.3. The [release checks](bench.md#v084-release-checks) list what still needs a Pi.

## v0.8.3

The same software as v0.8.2 with a new version number, and the first version with a GitHub release page. The [release checks](bench.md#v083-release-checks) list what still needs a Pi.

## v0.8.2

A second maintenance release, from a deeper code review. Ping reports lost replies correctly, a quick cable move no longer shows the previous port's lease, and the hotspot address stays off the wired network. The hotspot recovers when its system services restart, tagged CDP is shown and Active mode retries DHCP sooner. The [release checks](bench.md#v082-release-checks) list what still needs a Pi.

## v0.8.1

A maintenance release from a full code review. It keeps the wired endpoint running through new neighbours and consecutive tests, preserves Link tests and typed targets on the dashboard, shows DHCP option 121 in passive mode and clears old tool files on a full install. The [release checks](bench.md#v081-release-checks) list what still needs a Pi.

## v0.8

The [wired endpoint](flow.md) offers temporary standard iPerf3 over Ethernet. Start and stop it over authorised SSH and read its status on Link. The [bench checklist](bench.md#v08-wired-endpoint-acceptance) records the isolated Linux results and remaining Pi checks. Managed sessions require a [verified Flow host interface](flow-integration.md).

## v0.7.2

The dashboard, kiosk and browser tab use the PiNT Hardware icon. The [app updater](../README.md#local-installation-and-updates) can apply this patch to v0.7.1 without a full installation.

## v0.7.1

The [touchscreen](kiosk.md) and phone can run together on the existing Trixie installation. They share measurements and keep independent tabs, scrolling and themes. The kiosk adds **Page up** and **Page down** to the dashboard and Settings. [Display mode](../README.md#display-mode) lets the administrator switch the screen on or off through a private SSH session while the phone stays connected.

The [bench record](bench.md#v071-release-checks) covers both modes, physical touch, the phone and automatic startup after reboot. Next, test the [updated setup prompt](../README.md#set-up-with-codex-or-claude) with each agent on a freshly imaged spare card. Verify the fresh display drivers and calibration separately from the existing Trixie setup. Keep the working card intact.

## v0.7

The Codex and Claude setup prompt and manual SSH instructions first shipped together in v0.7. The prompt guides a first install on a freshly imaged spare card, checks for existing workloads and keeps passwords in a private terminal. The [screenshots](../README.md#screenshots) use simulated data.

[Link tools](../README.md#link-tools) now include manual Ping with the wired gateway filled in, IPv4 Traceroute and NSlookup alongside the v0.6 combined check. All require an explicit action. No new service, package or continuous probes are needed.

The [v0.7 bench record](bench.md#v07-release-checks) covers the upgrade from v0.6, all four Link tests and phone confirmation.

## v0.6

The three features below are in v0.6. Settings includes a manual update check, browser themes, a private hotspot password change and the support report. The [bench record](bench.md) covers the upgrade from v0.5 and the return to v0.6 after rollback.

1. **Gateway and DNS test.** One tap checks the wired default gateway, then asks the DNS server supplied on that port to resolve a name chosen by the technician. Show response times, packet loss and DNS results separately. Keep it on demand, bound to Ethernet and available without a public internet service. A failed ping alone cannot establish that a gateway is down. Verify on a working VLAN, one with DNS deliberately unavailable and one with no gateway.
2. **Support report.** Export a small, human-readable report including software version, uptime, temperature, power warnings, free space, listener status and failed local checks. Exclude secrets, captures and site identifiers by default. Let the technician review the report locally before sharing. Verify the exported text using fixtures that contain identifying details.
3. **Update and rollback over SSH.** Show which release is installed and which stable tag is available. Let the administrator choose an update or restore the previous working build without downloading it again. Preserve the hotspot password and calibration. Check the release before activation and exercise rollback with the internet disconnected. Keep privileged controls out of the unauthenticated dashboard.
