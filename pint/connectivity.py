"""On-demand checks of the gateway and DNS supplied on the current Ethernet link."""

from ipaddress import IPv4Address
import os
import re
import secrets
import socket
import subprocess
import time

from scapy.layers.dns import DNS, DNSQR

from .network import IFACE


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_COUNTS = re.compile(r"(\d+) packets transmitted, (\d+) received")
_TIMES = re.compile(r"rtt min/avg/max/\w+ = [\d.]+/(\d+(?:\.\d+)?)/")


def _hostname(name):
    if isinstance(name, str) and name.isascii():
        name = name.removesuffix(".").lower()
        labels = name.split(".")
        if (len(name) <= 253 and all(_LABEL.fullmatch(label) for label in labels)
                and not all(re.fullmatch(r"[0-9]+|0x[0-9a-f]+", label) for label in labels)):
            return name
    raise ValueError("Enter an ASCII hostname such as example.com, without an IP address or URL.")


def _ipv4(value):
    if not isinstance(value, str):
        return None
    try:
        ip = IPv4Address(value)
    except ValueError:
        return None
    if ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_unspecified:
        return None
    return str(ip)


def _ping(gateway):
    result = {"status": "unavailable", "sent": 0, "received": 0, "loss_percent": None, "latency_ms": None}
    if not gateway:
        return result
    result["status"] = "error"
    try:
        process = subprocess.run(
            ["ping", "-4", "-n", "-q", "-I", IFACE, "-c", "3", "-i", "0.3",
             "-W", "1", "-w", "2", gateway],
            env={**os.environ, "LC_ALL": "C"}, capture_output=True, text=True, timeout=3,
        )
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        return result
    except OSError:
        return result

    # iputils also returns 1 on partial loss when both count and deadline are set.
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


def run(snapshot, hostname="example.com"):
    """Probe only destinations supplied by the monitor. Never use the OS resolver."""
    name = _hostname(hostname)
    health = snapshot.get("health", {})
    config = snapshot.get("ip", {})
    source = _ipv4(config.get("ip"))
    stamp = health.get("now")
    gateway = server = None
    if (source and health.get("link") == "up" and snapshot.get("interface", {}).get("link") == "up"
            and health.get("status") == "ok" and health.get("network_manager") == "ok"
            and isinstance(stamp, (int, float)) and 0 <= time.time() - stamp <= 5):
        gateway = _ipv4(config.get("gateway"))
        if gateway == source:
            gateway = None
        for value in config.get("dns") or []:
            candidate = _ipv4(value)
            if candidate and candidate != source:
                server = candidate
                break
    gateway_result = _ping(gateway)
    if server and not 0 <= time.time() - stamp <= 5:
        server = None
    return {"gateway": gateway_result, "dns": _resolve(server, source, name), "hostname": name}
