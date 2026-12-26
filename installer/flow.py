#!/usr/bin/python3 -I
"""Authorise a temporary wired iPerf3 server over local console or SSH."""

import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, "/opt/pint/tools")
from installer import flow_engine as engine, flow_guard, flow_local as local, flow_server


LOCK = Path("/run/pint-install.lock")
LIVE = {"starting", "listening", "stopping"}
GUIDANCE = {
    "missing": "Install the optional iPerf3 package without its daemon.",
    "incompatible": "Check the trusted iPerf3 path, permissions and server options.",
    "no-link": "Connect the authorised wired socket.",
    "waiting": "Wait for a current wired IPv4 address.",
}


def running():
    return local.command("/usr/bin/systemctl", "show", "-p", "ActiveState", "--value",
                         local.UNIT).strip() not in ("inactive", "failed")


def control(action):
    subprocess.run(["/usr/bin/systemctl", action, local.UNIT], check=True, timeout=20,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def status(info):
    if running():
        data = local.read("status.json")
        now = time.monotonic()
        if data["state"] not in LIVE or not 0 <= now - data["stamp"] <= 6 or now >= data["deadline"]:
            return dict(state="interrupted", warning="Stale supervisor. Run sudo pint-flow stop.")
        return dict(data, remaining=math.ceil(data["deadline"] - now))
    binding, _ = local.observe()
    state = info["state"] if binding["state"] == "ready" else binding["state"]
    warning = binding.get("warning", GUIDANCE.get(state))
    try:
        last = local.read("status.json")
        if last["state"] in LIVE:
            warning = "Previous session interrupted. Verify the port before starting."
        elif last["state"] in ("expired", "failed", "interrupted"):
            binding["previous"] = last["state"]
            warning = last.get("warning") or warning
    except FileNotFoundError:
        pass
    record = dict(binding, mode="standard", version=info["version"], port=local.PORT)
    try:
        return local.publish(record, state, warning)
    except OSError:
        return dict(record, state=state, warning="Cannot refresh dashboard status. Check /run.")


def start(args, info):
    if info["state"] != "ready":
        raise SystemExit(GUIDANCE[info["state"]])
    if args.one_off and not info["one_off"]:
        raise SystemExit("This engine lacks one-off mode. Omit --one-off for a timed session.")
    binding, _ = local.observe(args.address)
    if binding["state"] != "ready":
        raise SystemExit(binding.get("warning") or "Check the selected wired address and carrier.")
    limit = info["bitrate_limit"] and not args.heavy
    print(f"Standard iPerf3 on {binding['iface']} {args.address}/{binding['prefix']} "
          f"TCP/UDP {local.PORT} for up to {args.seconds}s" + (" (one-off)" if args.one_off else ""))
    print("Any reachable wired client may test without pairing. Only proceed on an authorised lab network.")
    print("50 Mbit/s server abort threshold, not a shaper." if limit else
          "No enforced rate limit. Traffic could saturate this port.")
    phrase = "START" if limit else "ALLOW HEAVY"
    if input(f"Type {phrase} to authorise: ") != phrase:
        raise SystemExit("Cancelled.")
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if running():
            raise SystemExit("Endpoint busy. Stop it before starting again.")
        if local.observe(args.address)[0] != binding:
            raise SystemExit("Wired context changed. Review it and try again.")
        local.write("request", dict(mode="standard", binding=binding, engine=info, seconds=args.seconds,
                                    one_off=args.one_off, limit=limit, stamp=time.monotonic()))
        try:
            control("start")
        except subprocess.CalledProcessError:
            result = local.read("status.json")
            raise SystemExit(result.get("warning") or "Start failed. Check sudo pint-flow diagnostics.")
        finally:
            (local.RUN / "request").unlink(missing_ok=True)
    return local.read("status.json")


def diagnostics(data):
    if data["state"] == "listening":
        data["isolation"] = "verified" if flow_guard.verified() else "stale"
        data["ownership"] = "stale"
        try:
            pid = local.read("owner")["pid"]
            cgroup = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
            if (any(line.endswith("/" + local.UNIT) for line in cgroup)
                    and flow_server.owned(pid, data["address"], engine.child_options()["user"])):
                data["ownership"] = "verified"
        except local.ERRORS:
            pass
    else:
        data["isolation"] = "check previous guard" if (local.RUN / flow_guard.RECORD).exists() else "off"
        data["ownership"] = "port busy" if any(flow_server.sockets()) else "no listener"
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "diagnostics", "stop"):
        commands.add_parser(action)
    begin = commands.add_parser("start", allow_abbrev=False)
    begin.add_argument("--address", required=True)
    begin.add_argument("--seconds", type=int, default=600)
    begin.add_argument("--one-off", action="store_true")
    begin.add_argument("--heavy", action="store_true", help="Request unrestricted traffic")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        raise SystemExit("Use sudo pint-flow over authorised SSH.")
    if args.action == "start" and (args.json or not 10 <= args.seconds <= 600):
        parser.error("Start interactively with a lease of 10 to 600 seconds.")
    try:
        if args.action == "stop":
            control("stop")
            data = {"state": "off"}
        else:
            capabilities = engine.engines()
            standard = capabilities["standard"]
            if args.action == "start":
                data = start(args, standard)
            else:
                with LOCK.open("a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    data = status(standard)
                if args.action == "diagnostics":
                    diagnostics(data)
                    data.update(engines=capabilities, managed="No verified Flow host contract. Use standard mode.")
    except BlockingIOError:
        raise SystemExit("Another start, update or install is in progress.")
    except (EOFError, *local.ERRORS):
        raise SystemExit("Endpoint unavailable. Check Link, /run and sudo pint-flow diagnostics.")
    if args.json:
        print(json.dumps(data))
    else:
        print("Standard iPerf3 ·", data["state"])
        for key in ("iface", "candidates", "address", "port", "version", "remaining", "previous",
                    "warning", "ownership", "isolation", "engines", "managed"):
            if data.get(key) is not None:
                print(key.replace("_", " ").capitalize(), data[key])


if __name__ == "__main__":
    main()
