# PiNT Hardware roadmap

## v0.6

Reece approved these three features after the v0.5 phone and unplugged reboot tests. Settings will bring together a manual update check, browser themes, a private hotspot password change and the support report. Keep v0.5 available on GitHub and on the bench Pi while developing v0.6.

1. **Gateway and DNS test.** One tap checks the wired default gateway, then asks the DNS server supplied on that port to resolve a name chosen by the technician. Show response times, packet loss and DNS results separately. Keep it on demand, bound to Ethernet and available without a public internet service. A failed ping alone cannot establish that a gateway is down. Verify on a working VLAN, one with DNS deliberately unavailable and one with no gateway.
2. **Support report.** Export a small, human-readable report including software version, uptime, temperature, power warnings, free space, listener status and failed local checks. Exclude secrets, captures and site identifiers by default. Let the technician review the report locally before sharing. Verify the exported text using fixtures that contain identifying details.
3. **Update and rollback over SSH.** Show which release is installed and which stable tag is available. Let the administrator choose an update or restore the previous working build without downloading it again. Preserve the hotspot password and calibration. Check the release before activation and exercise rollback with the internet disconnected. Keep privileged controls out of the unauthenticated dashboard.

## v0.7 idea from Reece

**AI-assisted installation.** Provide a copy-and-paste prompt for an agent such as Codex or Claude to help someone build their own PiNT. Use the same published installer as a manual installation. Guide the owner through imaging and wired SSH, check the model, OS and existing services, and distinguish a clean card from a working installation before changing anything. Keep credentials in Terminal. Ask before replacing an existing setup or interrupting services. Run `pint-check` and guide the owner through phone and unplugged boot tests. Finish with a short record of the version installed, results and anything still to test. Try the prompt with both agents on a spare card before recommending it.
