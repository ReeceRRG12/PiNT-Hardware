"""On-demand IPv4 trace using one numeric iputils echo per Ethernet hop."""

from ipaddress import IPv4Address
import re
import subprocess
import time

from .network import IFACE


_ECHO = re.compile(r"^\d+ bytes from ([0-9.]+): icmp_seq=1\b(.*)$", re.MULTILINE)
_ICMP = re.compile(r"^From ([0-9.]+):? icmp_seq=1 (.+)$", re.MULTILINE)
_RTT = re.compile(r"\btime=(\d{1,5}(?:\.\d+)?) ms\b")


def _unicast(value):
    if not isinstance(value, str):
        return False
    try:
        ip = IPv4Address(value)
    except ValueError:
        return False
    return not (ip.is_multicast or ip.is_loopback or ip.is_reserved or value.startswith("0."))


def _probe(address, ttl, timeout):
    try:
        reply = subprocess.run(
            ["ping", "-4", "-n", "-I", IFACE, "-c", "1", "-t", str(ttl), "-W", "1", "-w", "1", address],
            env={"LC_ALL": "C"}, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return "timeout", None, None
    except OSError:
        return "error", None, None

    echo = _ECHO.search(reply.stdout)
    if reply.returncode == 0 and echo and echo[1] == address:
        rtt = _RTT.search(echo[2])
        return "reached", address, float(rtt[1]) if rtt else None

    # iputils reports a router's ICMP error without a round-trip measurement.
    # Process runtime includes startup and waiting, so it cannot stand in for RTT.
    router = _ICMP.search(reply.stdout) or _ICMP.search(reply.stderr or "")
    if reply.returncode == 1 and router and _unicast(router[1]):
        if router[2].startswith("Time to live exceeded"):
            return "hop", router[1], None
        if router[2].startswith(("Destination ", "Packet filtered", "Source Route Failed")):
            return "unreachable", router[1], None
    if reply.returncode and "Network is unreachable" in (reply.stderr or ""):
        return "unreachable", None, None
    if reply.returncode == 1 and "1 packets transmitted, 0 received, 100% packet loss" in reply.stdout:
        return "timeout", None, None
    return "error", None, None


def run(address, current):
    """Return only observations from one still-current cable session."""
    if not _unicast(address):
        return {"status": "error", "hops": []}
    deadline = time.monotonic() + 14.5  # Reserve time for subprocess cleanup.
    hops = []
    for ttl in range(1, 13):
        if not current():
            return {"status": "changed", "hops": []}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        status, source, rtt = _probe(address, ttl, min(1.2, remaining))
        if not current():
            return {"status": "changed", "hops": []}
        if status != "error":
            hops.append({"ttl": ttl, "address": source, "latency_ms": rtt, "status": status})
        if status in ("reached", "unreachable", "error"):
            return {"status": status, "hops": hops}
    return {"status": "limit", "hops": hops}
