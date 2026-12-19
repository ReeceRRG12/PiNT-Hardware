# Three proposals for v0.6

These are candidates for discussion after the v0.5 bench test. None is enabled by the current build.

1. **Gateway and DNS test.** One tap checks the wired default gateway, then asks the DNS server supplied on that port to resolve a name chosen by the technician. Show response times, packet loss and DNS results separately. Keep it on demand, bound to Ethernet and available without a public internet service. A failed ping alone cannot establish that a gateway is down. Verify on a working VLAN, one with DNS deliberately unavailable and one with no gateway.
2. **Support report.** Export a small, human-readable report including software version, uptime, temperature, power warnings, free space, listener status and failed local checks. Exclude secrets, captures and site identifiers by default. Let the technician review the report locally before sharing. Verify the exported text using fixtures that contain identifying details.
3. **Update and rollback over SSH.** Show which release is installed and which stable tag is available. Let the administrator choose an update or restore the previous working build without downloading it again. Preserve the hotspot password and calibration. Check the release before activation and exercise rollback with the internet disconnected. Keep privileged controls out of the unauthenticated dashboard.
