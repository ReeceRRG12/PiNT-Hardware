"""Administrator-side observations and ephemeral handoff. Standard library only."""

from http.client import HTTPConnection, HTTPException
from ipaddress import IPv4Interface, IPv4Network
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


RUN = Path("/run/pint-flow")
UNIT = "pint-endpoint.service"
PORT = 5201
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
          RecursionError, OverflowError, HTTPException, subprocess.SubprocessError)


def write(name, data, public=False):
    RUN.mkdir(mode=0o755, exist_ok=True)
    info = RUN.lstat()
    if info.st_uid != os.geteuid() or RUN.is_symlink() or info.st_mode & 0o022:
        raise PermissionError
    if info.st_mode & 0o777 != 0o755:
        RUN.chmod(0o755)
    payload = json.dumps(data, allow_nan=False).encode()
    if len(payload) > (4096 if public else 65536):
        raise ValueError
    with tempfile.NamedTemporaryFile(dir=RUN, delete=False) as handle:
        try:
            handle.write(payload)
            handle.flush()
            os.fchmod(handle.fileno(), 0o644 if public else 0o600)
            os.replace(handle.name, RUN / name)
        finally:
            Path(handle.name).unlink(missing_ok=True)


def read(name):
    with (RUN / name).open("rb") as handle:
        return json.loads(handle.read(65536))


def publish(record, state, warning=None, **extra):
    data = {**record, "state": state, "updated": time.time(), "stamp": time.monotonic(),
            "warning": warning, **extra}
    write("status.json", data, public=True)
    return data


def command(*args):
    return subprocess.check_output(args, text=True, timeout=1, stderr=subprocess.DEVNULL)


def monitor():
    connection = HTTPConnection("127.0.0.1", 5000, timeout=3)
    try:
        connection.request("GET", "/api/flow-context")
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError
        return json.loads(response.read(512 * 1024))
    finally:
        connection.close()


def usable(item, hotspots):
    if (item.get("family") != "inet" or item.get("scope") != "global"
            or any(item.get(k) for k in ("tentative", "deprecated", "dadfailed"))
            or item.get("preferred_life_time") == 0 or item.get("valid_life_time") == 0):
        return False
    item_ip = IPv4Interface((item["local"], item["prefixlen"]))
    ip, net = item_ip.ip, item_ip.network
    return not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_reserved
                or ip.is_link_local or ip.packed[0] == 0 or str(ip) == item.get("broadcast")
                or (net.prefixlen < 31 and ip in (net.network_address, net.broadcast_address))
                or any(net.overlaps(hotspot) for hotspot in hotspots))


def observe(selected=None):
    """Cross-check the current PiNT selection against the kernel at each use."""
    snapshot = monitor()
    health, interface = snapshot["health"], snapshot["interface"]
    name = snapshot["iface"]
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}", name) or name in ("lo", "wlan0"):
        raise ValueError
    identity = dict(instance=health["instance"], generation=health["generation"],
                    primary=snapshot["ip"]["ip"], iface=name, carrier=interface["carrier_changes"])
    if health["link"] != "up":
        return dict(identity, state="no-link"), snapshot
    devices = json.loads(command("/usr/sbin/ip", "-j", "-4", "address", "show"))
    wired = next((dev for dev in devices if dev["ifname"] == name), {})
    if not wired:
        # ip -4 can omit an interface until the first address arrives.
        return dict(identity, state="waiting"), snapshot
    if "LOWER_UP" not in wired.get("flags", []):
        return dict(identity, state="no-link"), snapshot
    hotspots = [IPv4Network("192.168.50.0/24")]  # Reserved even while the AP is down.
    others = set()
    for dev in devices:
        if dev["ifname"] == name:
            continue
        for item in dev.get("addr_info", []):
            others.add(item["local"])
            if dev["ifname"] == "wlan0":
                hotspots.append(IPv4Interface((item["local"], item["prefixlen"])).network)
    addresses = {item["local"]: item["prefixlen"] for item in wired.get("addr_info", [])
                 if usable(item, hotspots) and item["local"] not in others}
    identity.update(index=wired["ifindex"], candidates=sorted(addresses))
    if (health["network_manager"] != "ok" or identity["primary"] not in addresses
            or identity["carrier"] is None or health["status"] == "degraded"):
        return dict(identity, state="waiting", warning="Check wired readings and hotspot overlap."), snapshot
    if selected is None and len(addresses) == 1:
        selected = identity["primary"]
    if selected not in addresses:
        return dict(identity, state="waiting", warning="Select one current wired IPv4 address."), snapshot
    root = Path("/sys/class/net") / name
    if ((root / "wireless").exists() or (root / "type").read_text().strip() != "1"
            or int((root / "carrier_changes").read_text()) != identity["carrier"]):
        return dict(identity, state="interrupted", warning="Check the Ethernet attachment."), snapshot
    return dict(identity, state="ready", address=selected, prefix=addresses[selected]), snapshot
