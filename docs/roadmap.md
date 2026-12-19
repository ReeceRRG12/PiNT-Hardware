# PiNT Hardware roadmap

## v0.7 preview

Reece's [setup prompt](../README.md#set-up-with-codex-or-claude) guides a first install from a freshly imaged spare card. It checks for a working installation before changing anything and keeps credentials in a private terminal. The GitHub path uses published v0.6. The local launcher accepts the preview on macOS or Linux. The [screenshots](../README.md#screenshots) use simulated data.

[Link tools](../README.md#link-tools) now include manual Ping with the wired gateway filled in, IPv4 Traceroute and NSlookup alongside the v0.6 combined check. All require an explicit action. No new service, package or continuous probes are needed.

Next, follow the [v0.7 bench checks](bench.md#v07-preview) on a spare card. Keep the working v0.6 card intact. When preparing the release, point both README commands and the prompt at v0.7 and verify the published archive.

## v0.6

The three features below are in v0.6. Settings includes a manual update check, browser themes, a private hotspot password change and the support report. The [bench record](bench.md) covers the upgrade from v0.5 and the return to v0.6 after rollback.

1. **Gateway and DNS test.** One tap checks the wired default gateway, then asks the DNS server supplied on that port to resolve a name chosen by the technician. Show response times, packet loss and DNS results separately. Keep it on demand, bound to Ethernet and available without a public internet service. A failed ping alone cannot establish that a gateway is down. Verify on a working VLAN, one with DNS deliberately unavailable and one with no gateway.
2. **Support report.** Export a small, human-readable report including software version, uptime, temperature, power warnings, free space, listener status and failed local checks. Exclude secrets, captures and site identifiers by default. Let the technician review the report locally before sharing. Verify the exported text using fixtures that contain identifying details.
3. **Update and rollback over SSH.** Show which release is installed and which stable tag is available. Let the administrator choose an update or restore the previous working build without downloading it again. Preserve the hotspot password and calibration. Check the release before activation and exercise rollback with the internet disconnected. Keep privileged controls out of the unauthenticated dashboard.
