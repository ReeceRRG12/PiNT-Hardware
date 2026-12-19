#!/usr/bin/python3 -I
"""Read-only PiNT checks for SSH users. Never print raw service or network data."""

from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import subprocess


def read(*args):
    try:
        return subprocess.check_output(
            args, stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"},
            timeout=4, text=True, errors="replace",
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def health():
    # Use literal loopback, ignore proxy settings and never follow redirects.
    connection = HTTPConnection("127.0.0.1", 5000, timeout=3)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        if response.status == 200:
            data = json.loads(response.read(16384))
            if isinstance(data, dict):
                return data
    except (OSError, HTTPException, ValueError, RecursionError):
        pass
    finally:
        connection.close()
    return {}


def unit(name):
    fields = "ActiveState,UnitFileState,LoadState"
    if name.endswith(".socket"):
        fields += ",BindToDevice"
    result = read("systemctl", "show", "--property=" + fields, name)
    return dict(line.split("=", 1) for line in result.splitlines() if "=" in line)


def ready(state):
    return state.get("ActiveState") == "active" and state.get("UnitFileState") == "enabled"


def bindings(protocol, port):
    listeners = read("ss", "-Hln" + protocol, f"sport = :{port}")
    return {row.split()[3] for row in listeners.splitlines() if len(row.split()) >= 5}


def dashboard_bound(socket_unit):
    addresses = bindings("t", 5000)
    # Some ss versions omit the interface suffix. Check the socket unit as well.
    return socket_unit.get("BindToDevice") == "wlan0" and addresses in (
        {"127.0.0.1:5000", "192.168.50.1%wlan0:5000"},
        {"127.0.0.1:5000", "192.168.50.1:5000"},
    )


def dhcp_scope():
    try:
        lines = Path("/etc/pint/dnsmasq.conf").read_text().splitlines()
    except (OSError, UnicodeError):
        return False
    rules = {line.partition("#")[0].strip() for line in lines}
    return ({"interface=wlan0", "bind-dynamic", "port=0"} <= rules
            and any(rule.startswith("dhcp-range=192.168.50.") for rule in rules)
            and not any(rule.startswith(("conf-file", "conf-dir", "listen-address"))
                        or (rule.startswith("interface") and rule != "interface=wlan0")
                        for rule in rules))


def expected_version():
    current = Path("/opt/pint/current")
    try:
        version = (current / "pint/VERSION").read_text().strip()
    except FileNotFoundError:
        release = current.resolve()
        if (release.parent == current.parent / "releases" and release.name.startswith("v0.4-")
                and (release / ".pint-installed").is_file()):
            return "0.4"
        return None
    except OSError:
        return None
    return version if re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version) else None


def checks():
    yield "Monitor running and enabled", ready(unit("pint.service"))
    yield "Hotspot running and enabled", ready(unit("pint-hotspot.service"))
    web = unit("pint-web.socket")
    yield "Web socket running and enabled", ready(web)
    yield "Dashboard bound to loopback and Wi-Fi only", dashboard_bound(web)
    # The proxy is socket activated. No client may have opened the dashboard yet.
    proxy = unit("pint-web.service")
    yield "Web proxy available", (proxy.get("LoadState") == "loaded" and
                                  proxy.get("ActiveState") in ("active", "inactive"))
    device = read("nmcli", "-g", "GENERAL.CONNECTION,IP4.ADDRESS", "device", "show", "wlan0")
    profile = read("nmcli", "-g", "802-11-wireless.mode,ipv4.method", "connection", "show", "id", "pint-hotspot")
    yield "Wi-Fi access point and management address", (
        {"pint-hotspot", "192.168.50.1/24"} <= set(device.splitlines())
        and {"ap", "manual"} <= set(profile.splitlines()))
    yield "DHCP configuration limited to Wi-Fi", dhcp_scope()
    # An unprivileged user can check for a UDP socket, not reliably see its owner.
    yield "DHCP listener present", bool(bindings("u", 67) & {
        "0.0.0.0:67", "0.0.0.0%wlan0:67", "192.168.50.1:67", "192.168.50.1%wlan0:67",
    })

    data = health()
    endpoint = data.get("endpoint")
    if isinstance(endpoint, dict):
        # Only supervisor codes. No raw interface, peer or command output.
        codes = ("off", "ready", "waiting", "no-link", "missing", "incompatible", "starting",
                 "listening", "stopping", "expired", "failed", "interrupted")
        state = endpoint.get("state")
        version = str(endpoint.get("version"))
        print("[INFO] Optional endpoint", state if state in codes else "unknown",
              "iPerf3", version if re.fullmatch(r"3\.\d{1,3}(?:\.\d{1,3})?", version) else "unknown",
              "bind", "selected" if endpoint.get("bind") == "selected" else "none",
              "ownership", "verified" if endpoint.get("ownership") == "verified" else "unknown",
              "isolation", "verified" if endpoint.get("isolation") == "verified" else "unknown")
    version = expected_version()
    yield "PiNT API responding", (
        version is not None and data.get("version") == version and isinstance(data.get("active"), bool)
        and data.get("status") in ("ok", "starting", "degraded"))
    yield "Monitor ready", data.get("status") == "ok"
    wired = (data.get("link"), data.get("network_manager"))
    yield "Ethernet state available", wired in (("down", "no-link"), ("up", "ok"))
    listeners = data.get("listeners")
    for key in ("lldp", "cdp", "mdns"):
        yield key.upper() + " capture running", isinstance(listeners, dict) and listeners.get(key) == "running"

    display = unit("pint-display.service")
    kiosk = unit("pint-kiosk.service")
    if any(s.get("UnitFileState") == "enabled" for s in (display, kiosk)):
        yield "Kiosk and display running and enabled", ready(display) and ready(kiosk)


def main():
    failed = 0
    for label, ok in checks():
        print("[PASS]" if ok else "[FAIL]", label)
        failed += not ok
    print(f"Local checks complete. {failed} failed.")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
