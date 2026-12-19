"""Read only eth0 data. Never substitute a different interface's default route or DNS."""

from collections import defaultdict, deque
from ipaddress import IPv4Interface
import os
from pathlib import Path
import socket
import subprocess
import time

from scapy.layers.dns import DNS, DNSQR


IFACE = "eth0"
_ROOT = Path("/sys/class/net") / IFACE


def _read(name, convert=str):
    try:
        return convert((_ROOT / name).read_text().strip())
    except (OSError, ValueError):
        return None


def sample():
    state = _read("operstate")
    speed = _read("speed", int)
    duplex = _read("duplex")
    result = {
        "link": state if state in ("up", "down") else "unknown",
        "speed_mbps": speed if speed and speed > 0 and state == "up" else None,
        "duplex": duplex if state == "up" and duplex in ("full", "half") else None,
        "carrier_changes": _read("carrier_changes", int),
        "sample_time": time.monotonic(),
    }
    for side in ("rx", "tx"):
        for name in ("bytes", "packets", "errors", "dropped"):
            key = f"{side}_{name}"
            result[key + "_total"] = _read(f"statistics/{key}", int)
    return result


def rates(current, previous):
    """Compute interval rates only for two valid readings on the same link."""
    elapsed = current["sample_time"] - previous["sample_time"] if previous else 0
    result = {}
    for side in ("rx", "tx"):
        for source, name, factor in (("bytes", "bps", 8), ("errors", "error_rate", 1)):
            key = f"{side}_{source}_total"
            value = current.get(key)
            before = previous.get(key) if previous else None
            rate = None
            if (current["link"] == "up" and elapsed > 0 and value is not None
                    and before is not None and value >= before):
                rate = round((value - before) * factor / elapsed, None if name == "bps" else 4)
            result[f"{side}_{name}"] = rate
    return result


class LinkSession:
    """History since the first sample on this link, owned by the monitor lock."""

    COUNTERS = ("rx_errors", "tx_errors", "rx_dropped", "tx_dropped")
    WINDOW = 60

    def __init__(self):
        self.started = None
        self.baseline = {}
        self.last_valid = {}
        self.changes = dict.fromkeys(self.COUNTERS)
        self.history = deque(maxlen=self.WINDOW)

    def observe(self, stamp, interface):
        # The first sample establishes a baseline. It contains no rate interval.
        if self.started is None:
            self.started = stamp
            self.baseline = {key: interface.get(key + "_total") for key in self.COUNTERS}
        else:
            self.history.append((stamp, interface["rx_bps"], interface["tx_bps"]))

        for key in self.COUNTERS:
            value = interface.get(key + "_total")
            if value is not None:
                # A counter reset loses part of the session. Do not report a
                # negative delta or silently claim zero errors after a reset.
                if value < self.last_valid.get(key, 0):
                    self.baseline[key] = None
                self.last_valid[key] = value
            first = self.baseline[key]
            self.changes[key] = value - first if value is not None and first is not None else None

    def report(self, now):
        return {
            "age_seconds": None if self.started is None else max(0, int(now - self.started)),
            **self.changes,
            "samples": [
                {"rx_bps": rx, "tx_bps": tx}
                for stamp, rx, tx in self.history if now - stamp < self.WINDOW
            ],
        }


def empty_config():
    return {
        "hostname": socket.gethostname(), "mac": _read("address") or "Unknown",
        "ip": "Unknown", "subnet": "Unknown", "gateway": "Unknown",
        "dns": [], "domain": "Unknown", "dhcp_enabled": None, "dhcp_server": "Unknown",
    }


def _nmcli(*args):
    return subprocess.check_output(
        ["nmcli", "--terse", "--escape", "no", *args],
        env={**os.environ, "LC_ALL": "C"}, text=True, errors="replace",
        stderr=subprocess.DEVNULL, timeout=3,
    )


def configuration():
    output = _nmcli("--mode", "multiline", "--fields", "GENERAL,IP4,DHCP4", "device", "show", IFACE)
    fields = defaultdict(list)
    lease = {}
    for line in output.splitlines():
        key, _, value = line.partition(":")
        key = key.split("[", 1)[0]
        value = value.strip()
        if not value or value == "--":
            continue
        if key == "DHCP4.OPTION":
            name, separator, option = value.partition(" = ")
            if separator:
                lease[name] = option
        else:
            fields[key].append(value)

    data = empty_config()
    if fields["GENERAL.HWADDR"]:
        data["mac"] = fields["GENERAL.HWADDR"][0]
    # During activation NetworkManager can still report addresses for the
    # outgoing profile. Only an activated (100) profile owns a current lease.
    if fields["GENERAL.STATE"] and fields["GENERAL.STATE"][0].split()[0] != "100":
        return data, {}
    if fields["IP4.ADDRESS"]:
        address = IPv4Interface(fields["IP4.ADDRESS"][0])
        data["ip"] = str(address.ip)
        data["subnet"] = str(address.netmask)
    if fields["IP4.GATEWAY"]:
        data["gateway"] = fields["IP4.GATEWAY"][0]
    data["dns"] = fields["IP4.DNS"]
    if fields["IP4.DOMAIN"]:
        data["domain"] = ", ".join(fields["IP4.DOMAIN"])
    elif lease.get("domain_name"):
        data["domain"] = lease["domain_name"]
    if lease:
        data["dhcp_enabled"] = True
        data["dhcp_server"] = lease.get("dhcp_server_identifier", "Unknown")
    elif fields["GENERAL.CON-UUID"]:
        uuid = fields["GENERAL.CON-UUID"][0]
        try:
            method = _nmcli("-g", "ipv4.method", "connection", "show", "uuid", uuid).strip()
            data["dhcp_enabled"] = {"auto": True, "manual": False}.get(method)
        except (OSError, subprocess.SubprocessError):
            pass  # The connection may have disappeared between calls.
    return data, lease


def query_mdns(address):
    """Send only on the wired multicast interface, never via the default route."""
    types = (
        "_airplay._tcp", "_raop._tcp", "_googlecast._tcp", "_companion-link._tcp",
        "_hap._tcp", "_http._tcp", "_printer._tcp", "_smb._tcp", "_sftp-ssh._tcp",
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        for service in types:
            query = DNS(id=0, rd=0, qd=DNSQR(qname=service + ".local.", qtype="PTR"))
            sock.sendto(bytes(query), ("224.0.0.251", 5353))
