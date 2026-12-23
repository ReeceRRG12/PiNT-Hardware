# Optional wired endpoint for v0.8

The [Hardware guide](../README.md#using-pint) covers the existing tester. The [acceptance checklist](bench.md#v08-wired-endpoint-acceptance) records what still needs a spare card. This feature has only been exercised off the Pi.

Use an authorised isolated lab. Leave the phone on PiNT for management and the Mac or Windows laptop on the AP being measured. The server receives client uploads and sends reverse downloads. A successful run measures that whole path. Compare against a wired baseline before drawing conclusions about RF.

## Dependencies

| Capability | Standard iPerf3 | Managed Flow |
| --- | --- | --- |
| Engine | Optional trusted iPerf3 3.x with IPv4 server, address and port options | No verified Linux host or public interface available |
| Client | Stock iPerf3, Beacon iPerf3 client or a Flow client offering standard mode | Would require authenticated pairing and finite local approval |
| Concurrency | One listener and one test at a time on 5201 | Two or four separate stations tested only in a fictional model |
| Results | Read the client output and save the result in Beacon | Requires Flow timing, cancellation and versioned result evidence |
| Pi requirements | Current wired lease or static IPv4, systemd, iproute2, nftables, procfs, dedicated service account | Disabled pending the [integration evidence](flow-integration.md) |

The port tester works without either engine. Standard mode has **no pairing**. Anyone allowed to reach the wired target can test during the lease. No forwarding, dashboard exposure, firewall allow rule, discovery service or controller is needed. A laptop on the lab AP reaches the Pi through the lab network and the Pi's wired port. A device on the management hotspot must not reach the test port, even by using the wired address.

## Installation and recovery

Use the [full Hardware installation path](../README.md#local-installation-and-updates) for v0.8.2 on a spare Pi 4B card. Upgrades from v0.8.1 and earlier require the full installer. The new installer stages the administrator command, an unprivileged service account and a static service with no boot target. It does not install either engine. Existing hotspot credentials, discovery choice and display settings follow the normal upgrade path. Do not change wired networking or enable the unit.

On the authorised Pi only, optionally run `sudo apt install iperf3` and decline the daemon prompt. Check `systemctl is-enabled iperf3.service`, `systemctl is-active iperf3.service` and `sudo ss -lntup 'sport = :5201'`. Expect disabled or absent, inactive and no matching listener. Resolve an existing service with its owner first. If you enabled the package daemon yourself on the spare card, disable that daemon before using PiNT. Verify the package with `/usr/bin/iperf3 --version`, `/usr/bin/iperf3 --help` and the [ESnet iPerf3 options reference](https://software.es.net/iperf/invoking.html). Prefer the installed help for flag availability.

Optional root-owned `/etc/pint/flow.json` defaults to the following paths. Use only the same binary names under `/usr/bin` or `/usr/local/bin`. Executables and parent directories must be root-owned, free of group or other write access and without symlinks, set-ID bits or file capabilities on the executable. A present Flow host remains unverified and is never run.

```json
{"iperf3": "/usr/bin/iperf3", "flow": "/usr/local/bin/pint-flow-host"}
```

To disable, run `sudo pint-flow stop`, verify the port is free and set both paths to JSON `null`. To remove a dedicated engine, review the package removal plan and remove only the optional package you installed. Keep the PiNT tools together. To return to the retained app, use `sudo pint-update rollback` over SSH. Full installation, compatible updates and rollback stop the endpoint before replacing the application. The earlier app may lack endpoint support. Rollback leaves the separate tools installed. Keep the paths disabled, and use a known good spare card for complete system restoration. Do not remove the display drivers, account used by the monitor or hotspot profile.

## Five-minute authorised test

1. **Minute 1.** Confirm the switch, port, advertised VLAN, speed and duplex on Link and Switch. Validate the actual VLAN against the lab configuration. Check power, then open an authorised SSH session, for example `ssh -t admin@pint.local`. Substitute the verified Pi login and host. Run `sudo pint-flow diagnostics` and check the candidate addresses. The regular browser and kiosk cannot issue control commands.
2. **Minute 2.** Substitute your wired IPv4 for the fictional address below. Review interface, subnet, port, time and exposure. Type the displayed authorisation phrase only if the selected policy is appropriate.

   ```sh
   sudo pint-flow start --address 192.0.2.14 --seconds 300
   sudo pint-flow --json status
   ```

3. **Minute 3.** Wait for **Listening** on Link. On the laptop, enter that address and port in the standard iPerf3 client in Beacon or Flow, or use the first command below for a five-second upload. Use `iperf3.exe` on Windows as appropriate.
4. **Minute 4.** Run the second command for a reverse download. For an optional conservative UDP upload use the third. UDP still requires TCP control on the same port.

   ```sh
   iperf3 -c 192.0.2.14 -p 5201 -b 10M -t 5
   iperf3 -c 192.0.2.14 -p 5201 -b 10M -t 5 -R
   iperf3 -c 192.0.2.14 -p 5201 -u -b 1M -t 5
   ```

5. **Minute 5.** Save the client result against the intended run in Beacon. Over SSH run `sudo pint-flow stop`, then `sudo pint-flow diagnostics` and repeat the socket check. Stop closes the lease. Any unfinished test is interrupted. After Stop, diagnostics may show Ready to start.

## Limits and evidence

The lease defaults to 600 seconds and accepts 10 to 600. The monotonic deadline is independent of the child, with systemd cgroup cleanup and a further runtime cap. Use `--one-off` where advertised. It ends after a single client, so start again for a separate reverse test. Readiness uses kernel socket ownership without a probe connection.

Where supported, the default server bitrate abort threshold is 50 Mbit/s. This can terminate a run after the limit is exceeded and cannot prevent bursts. `--heavy` removes it. Without the option in the installed engine or when requesting heavy traffic, the operator must explicitly type `ALLOW HEAVY`. Keep the client rate and duration conservative. The Pi enforces the session deadline, with no separate per-test duration guarantee.

The supervisor cross-checks the monitor, carrier counter, assigned addresses and attachment. A session-specific nftables input filter drops non-wired traffic to the selected IPv4 and port for both protocols. The supervisor checks it before launching the unprivileged child and during the lease. Live checks are sampled, so interruption detection is not instantaneous. iPerf3 reopens its listener between tests, so the supervisor allows up to one second before treating it as lost. A busy port or unverifiable isolation blocks use. An interrupted session requires a fresh start. SSH disconnect alone does not end a lease.

`pint-check` reports cached codes. Use `sudo pint-flow diagnostics` for current engine, ownership and isolation checks. Opening Link never probes or starts a binary. Idle status defaults to Off until an administrator checks readiness. The standard backend reports Listening without inferring Test active from counters. The graph includes all interface traffic. There are no per-client server metrics or saved test results.

The root-only `/run/pint-flow/context` holds the latest start and last observed finish context, including advertised identifiers, link events, load, temperature, power and counters. Nulls, empty observations or Unavailable mean unknown. Review only locally. No automatic export or peer information goes to the dashboard or support report. A changed attachment ends the session. That means a carrier change, a new advertised VLAN on a known port, or losing every port first heard while others are still advertised. A second protocol or device joining later does not end it. Check errors and current power warnings before trusting a run. A warning since boot may predate it. Negotiated rate is an upper bound. Use a faster wired reference for simultaneous stations near that bound.

On independent power, stop before moving the cable whenever practical. With a PoE splitter, run `sudo poweroff` and wait for shutdown before unplugging. Removing Ethernet can remove power immediately. No battery transfer, current measurement or power-source detection is assumed. Status, the single-use request and local context are bounded atomic records in /run. A surviving stale heartbeat is treated as interrupted. An abrupt reboot can erase all evidence. The next boot has no request and opens no test listener.
