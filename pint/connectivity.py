"""On-demand diagnostics restricted to a healthy, current Ethernet link."""

from ipaddress import IPv4Address, IPv4Interface, IPv4Network
import os
import re
import secrets
import socket
import subprocess
import time

from scapy.layers.dns import DNS, DNSQR

from . import trace
from .network import IFACE


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_COUNTS = re.compile(r"(\d+) packets transmitted, (\d+) received")
_TIMES = re.compile(r"rtt min/avg/max/\w+ = [\d.]+/(\d+(?:\.\d+)?)/")
_HOTSPOT = IPv4Network("192.168.50.0/24")
_STALE = "Ethernet changed. Try again."


def _hostname(name):
    if isinstance(name, str) and name.isascii():
        name = name.removesuffix(".").lower()
        labels = name.split(".")
        if (len(name) <= 253 and all(_LABEL.fullmatch(label) for label in labels)
                and not all(re.fullmatch(r"[0-9]+|0x[0-9a-f]+", label) for label in labels)):
            return name
    raise ValueError("Enter an ASCII hostname such as example.com, without an IP address or URL.")


def _ipv4(value, wired=None):
    if not isinstance(value, str):
        return None
    try:
        ip = IPv4Address(value)
    except ValueError:
        return None
    if (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
            or ip.packed[0] == 0 or ip in _HOTSPOT):
        return None
    if wired is not None:
        network = wired.network
        # Both ends of a /31 are hosts. Don't guess the prefix of a remote subnet.
        if ip == wired.ip or (network.prefixlen < 31 and
                              ip in (network.network_address, network.broadcast_address)):
            return None
    return str(ip)


def _ping(address):
    result = {"status": "unavailable", "sent": 0, "received": 0, "loss_percent": None, "latency_ms": None}
    if not address:
        return result
    result["status"] = "error"
    try:
        process = subprocess.run(
            ["ping", "-4", "-n", "-q", "-I", IFACE, "-c", "3", "-i", "0.3", "-W", "1", address],
            env={**os.environ, "LC_ALL": "C"}, capture_output=True, text=True, timeout=3,
        )
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        return result
    except OSError:
        return result

    # Don't add a deadline (-w). iputils then sends until three replies arrive, not three requests.
    # It returns 1 when nothing replied.
    counts = _COUNTS.search(process.stdout)
    if process.returncode not in (0, 1) or not counts:
        return result
    sent, received = map(int, counts.groups())
    if not 0 <= received <= sent <= 3 or not sent:
        return result
    result.update(sent=sent, received=received, loss_percent=round(100 * (sent - received) / sent, 1))
    if not received:
        result["status"] = "timeout"
    else:
        result["status"] = "ok" if received == sent else "partial"
        times = _TIMES.search(process.stdout)
        if times:
            result["latency_ms"] = round(float(times[1]), 3)
    return result


def _answers(packet, question):
    # Follow aliases independently of wire order and ignore unrelated answers.
    aliases = {rr.rrname.lower(): rr.rdata.lower() for rr in packet.an
               if rr.rclass == 1 and rr.type == 5}
    while question in aliases:
        question = aliases.pop(question)
    addresses = (str(IPv4Address(rr.rdata)) for rr in packet.an
                 if rr.rclass == 1 and rr.type == 1 and rr.rrname.lower() == question)
    return list(dict.fromkeys(addresses))


def _resolve(server, source, hostname):
    result = {"status": "unavailable", "latency_ms": None, "addresses": []}
    if not server:
        return result
    name = hostname.encode("ascii") + b"."
    transaction = secrets.randbits(16)
    request = bytes(DNS(id=transaction, rd=1, qd=DNSQR(qname=name, qtype="A")))
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(2)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, IFACE.encode() + b"\0")
            sock.bind((source, 0))
            # A connected UDP socket only accepts responses from this specific resolver.
            sock.connect((server, 53))
            start = time.monotonic()
            sock.send(request)
            payload = sock.recv(4096)
            elapsed = round((time.monotonic() - start) * 1000, 2)
    except TimeoutError:
        result["status"] = "timeout"
        return result
    except (AttributeError, OSError):
        result["status"] = "error"
        return result

    result["status"] = "error"
    try:
        response = DNS(payload)
        if (response.id != transaction or not response.qr or response.opcode or response.tc
                or response.ancount != len(response.an)
                or len(response.qd) != 1 or response.qd[0].qname.lower() != name
                or response.qd[0].qtype != 1 or response.qd[0].qclass != 1):
            return result
        result["latency_ms"] = elapsed
        if response.rcode == 3:
            result["status"] = "nxdomain"
        elif response.rcode == 0:
            result["addresses"] = _answers(response, name)
            result["status"] = "ok"
    except Exception:
        # Keep a malformed DNS datagram from hiding the independent gateway result.
        return result
    return result


def _wired(snapshot):
    """Validate the source once, using only this session's Ethernet data."""
    health = snapshot.get("health", {})
    config = snapshot.get("ip", {})
    source = _ipv4(config.get("ip"))
    stamp = health.get("now")
    if (not source or health.get("link") != "up" or snapshot.get("interface", {}).get("link") != "up"
            or health.get("status") != "ok" or health.get("network_manager") != "ok"
            or not isinstance(stamp, (int, float)) or not 0 <= time.time() - stamp <= 5):
        return None
    mask = config.get("subnet", 32)
    if not isinstance(mask, (int, str)):
        return None
    try:
        wired = IPv4Interface((source, mask))
    except ValueError:
        return None
    network = wired.network
    if network.prefixlen < 31 and wired.ip in (network.network_address, network.broadcast_address):
        return None
    return wired


def ping_gateway(snapshot):
    """Return the eligible gateway address without sending any packets."""
    wired = _wired(snapshot)
    return _ipv4(snapshot["ip"].get("gateway"), wired) if wired else None


def _dns_server(snapshot, wired):
    for value in snapshot["ip"].get("dns") or []:
        server = _ipv4(value, wired)
        if server:
            return server


def manual(snapshot, mode, target, current):
    """Run one user-requested Ethernet test, with no automatic name lookups."""
    if mode not in ("ping", "trace", "nslookup"):
        raise ValueError("Select Ping, Traceroute or NSlookup.")
    wired = _wired(snapshot)
    if not wired or not current():
        raise RuntimeError(_STALE)
    if mode == "nslookup":
        name = _hostname(target)
        server = _dns_server(snapshot, wired)
        result = {"mode": mode, "target": name, "server": server,
                  "dns": _resolve(server, str(wired.ip), name)}
    else:
        address = _ipv4(target, wired)
        if not address:
            raise ValueError("Enter one unicast IPv4 address outside the PiNT hotspot, excluding this Pi.")
        if mode == "ping":
            data = _ping(address)
        else:
            data = trace.run(address, current)
            if data.get("status") == "changed":
                raise RuntimeError(_STALE)
        result = {"mode": mode, "target": address, mode: data}
    if not current():
        raise RuntimeError(_STALE)
    return result


def run(snapshot, hostname="example.com", current=None):
    """Probe only destinations supplied by the monitor. Never use the OS resolver."""
    name = _hostname(hostname)
    wired = _wired(snapshot)
    source = str(wired.ip) if wired else None
    gateway = _ipv4(snapshot["ip"].get("gateway"), wired) if wired else None
    server = _dns_server(snapshot, wired) if wired else None
    gateway_result = _ping(gateway)
    # A new cable session can have the same address and start within five seconds.
    if server and current is not None and not current():
        raise RuntimeError(_STALE)
    if server and not 0 <= time.time() - snapshot["health"]["now"] <= 5:
        server = None
    return {"gateway": gateway_result, "dns": _resolve(server, source, name), "hostname": name}
