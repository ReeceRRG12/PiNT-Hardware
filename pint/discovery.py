"""Bounded, link-local LLDP, CDP and DNS-SD observations."""

from ipaddress import IPv4Address, ip_address
from itertools import count
import time
from typing import Any, NamedTuple

from scapy.layers.dns import DNS
from scapy.layers.inet import UDP


# Replies to PiNT's own mDNS queries expire within ten seconds, but it only asks
# once a minute. Keep them for two and a half intervals.
_REPLY_HOLD = 150


def _text(value):
    return value.decode(errors="replace").strip("\0 \t\r\n")


def _identifier(value, mac_type, network_type):
    if len(value) < 2:
        return ""
    subtype, data = value[0], value[1:]
    if subtype == mac_type:
        return data.hex(":")
    if subtype == network_type and data[0] in (1, 2) and len(data) in (5, 17):
        return str(ip_address(data[1:]))
    return _text(data)


def _untagged(frame):
    """Remove VLAN tags. Switches can tag CDP with VLAN 1 and LLDP with a priority."""
    while frame[12:14] in (b"\x81\x00", b"\x88\xa8"):
        frame = frame[:12] + frame[16:]
    return frame


def parse_lldp(frame):
    """Return a subtype-aware identity and a complete advertisement."""
    if frame[12:14] != b"\x88\xcc":
        return None
    entry = {"protocol": "LLDP"}
    chassis = port = b""
    offset = 14
    while offset + 2 <= len(frame):
        header = int.from_bytes(frame[offset:offset + 2], "big")
        kind, length = header >> 9, header & 0x1ff
        offset += 2
        value = frame[offset:offset + length]
        if len(value) != length:
            return None
        offset += length
        if kind == 0:
            if length:
                return None
            break
        if kind == 1:
            chassis = value
            entry["chassis_id"] = _identifier(value, 4, 5)
        elif kind == 2:
            port = value
            entry["port_id"] = _identifier(value, 3, 4)
        elif kind == 3 and length == 2:
            entry["ttl"] = int.from_bytes(value, "big")
        elif kind == 4:
            entry["port_description"] = _text(value)
        elif kind == 5:
            entry["system_name"] = _text(value)
        elif kind == 6:
            entry["system_description"] = _text(value).partition("\n")[0][:80]
        elif kind == 8 and length >= 6 and value[:2] == b"\x05\x01":
            entry["mgmt_ip"] = str(IPv4Address(value[2:6]))
        elif kind == 127 and length == 6 and value[:4] == b"\x00\x80\xc2\x01" and any(value[4:]):
            entry["vlan_id"] = int.from_bytes(value[4:], "big")  # Zero means unknown.
    else:
        # A sender can leave out the end marker, and a short frame can carry one padding byte.
        # Any other leftover is a TLV cut off part-way, which must not replace or withdraw a known port.
        if any(frame[offset:]):
            return None
    if entry.get("chassis_id") and entry.get("port_id") and "ttl" in entry:
        return ("LLDP", chassis, port), entry


def _cdp_ipv4(value):
    # Number of records, then protocol type, length, protocol, address length, address.
    offset = 4
    for _ in range(int.from_bytes(value[:4], "big")):
        if offset + 2 > len(value):
            break
        kind, length = value[offset:offset + 2]
        offset += 2
        protocol = value[offset:offset + length]
        offset += length
        size = int.from_bytes(value[offset:offset + 2], "big")
        offset += 2
        if offset + size > len(value):
            break
        if kind == 1 and protocol == b"\xcc" and size == 4:
            return str(IPv4Address(value[offset:offset + size]))
        offset += size


def parse_cdp(frame):
    # Check LLC/SNAP as several Cisco protocols share the multicast address.
    if len(frame) < 26 or frame[14:22] != b"\xaa\xaa\x03\x00\x00\x0c\x20\x00":
        return None
    end = 14 + int.from_bytes(frame[12:14], "big")
    if end > len(frame) or frame[22] not in (1, 2):
        return None
    entry = {"protocol": "CDP", "ttl": frame[23]}
    offset = 26
    while offset + 4 <= end:
        kind = int.from_bytes(frame[offset:offset + 2], "big")
        length = int.from_bytes(frame[offset + 2:offset + 4], "big")
        if length < 4 or offset + length > end:
            return None
        value = frame[offset + 4:offset + length]
        offset += length
        if kind == 1:
            entry["system_name"] = _text(value)
        elif kind in (2, 22):
            address = _cdp_ipv4(value)
            if address and (kind == 22 or "mgmt_ip" not in entry):
                entry["mgmt_ip"] = address
        elif kind == 3:
            entry["port_id"] = _text(value)
        elif kind == 5:
            entry["system_description"] = _text(value).partition("\n")[0][:80]
        elif kind == 6:
            entry["model"] = _text(value)
        elif kind == 10 and len(value) == 2 and any(value):
            entry["vlan_id"] = int.from_bytes(value, "big")

    entry["chassis_id"] = entry.get("system_name") or entry.get("mgmt_ip")
    if entry["chassis_id"]:
        return ("CDP", entry["chassis_id"], entry.get("port_id")), entry


class _Record(NamedTuple):
    expires: float
    seen: float
    wall: float
    value: Any
    order: int


class _Records:
    """Keep at most one current value per key, with monotonic expiry.

    The dict runs from least to most recently heard, so a full table drops the
    quietest record. Rows keep the order in which they were first heard.
    """

    def __init__(self, limit):
        self.limit = limit
        self.records = {}
        self.next_expiry = float("inf")
        self.arrivals = count()

    def put(self, key, value, ttl, hold=0):
        """Store a value for its TTL. A hold sets a minimum and never cuts an existing life short."""
        now = time.monotonic()
        known = self.records.pop(key, None)
        if ttl <= 0:
            return
        if known and known.expires <= now:
            known = None
        # The dashboard may not be polling. Scan a full table only when space
        # could have become available since the previous expiry pass.
        if len(self.records) >= self.limit and self.next_expiry <= now:
            self.expire(now)
        if len(self.records) >= self.limit:
            del self.records[next(iter(self.records))]
        expires = now + max(ttl, hold)
        if hold and known:
            expires = max(expires, known.expires)
        self.next_expiry = min(self.next_expiry, expires)
        order = known.order if known else next(self.arrivals)
        self.records[key] = _Record(expires, now, time.time(), value, order)

    def expire(self, now):
        if self.next_expiry <= now:
            for key in [k for k, record in self.records.items() if record.expires <= now]:
                del self.records[key]
            self.next_expiry = min((r.expires for r in self.records.values()), default=float("inf"))

    def get(self, key):
        record = self.records.get(key)
        return record.value if record else None

    def rows(self, now):
        return [
            dict(record.value, last_seen=record.wall, age_seconds=int(now - record.seen))
            for record in sorted(self.records.values(), key=lambda record: record.order)
        ]


def _local(name):
    text = _text(name) if isinstance(name, bytes) else str(name)
    text = text.rstrip(".")
    return text[:-6] if text.lower().endswith(".local") else text


_HIDDEN = {"_services._dns-sd._udp", "_sleep-proxy._udp", "_meshcop._udp", "_asquic._udp"}
_SIMPLE = {
    "_airplay._tcp", "_raop._tcp", "_googlecast._tcp", "_spotify-connect._tcp",
    "_http._tcp", "_printer._tcp", "_ipp._tcp", "_smb._tcp", "_ssh._tcp",
}


class Discovery:
    """Discard this object at every carrier change. The monitor serialises access."""

    def __init__(self):
        self.neighbours = _Records(256)
        self.services = _Records(2048)
        self.targets = _Records(2048)
        self.addresses = _Records(2048)

    def ingest(self, kind, packet):
        if kind == "mdns":
            self._mdns(packet)
            return
        parse = parse_lldp if kind == "lldp" else parse_cdp
        advertisement = parse(_untagged(bytes(packet)))
        if advertisement:
            key, entry = advertisement
            self.neighbours.put(key, entry, entry["ttl"])

    def _mdns(self, packet):
        dns = packet.getlayer(DNS)
        if dns is None or not dns.qr:
            return
        # Announcements go to port 5353. Anything else answers PiNT's own query.
        udp = packet.getlayer(UDP)
        hold = _REPLY_HOLD if udp is not None and udp.dport != 5353 else 0
        # Scapy 2.7 exposes lists here, including multiple additional records.
        for section in (dns.an, dns.ar, dns.ns):
            for rr in section:
                if getattr(rr, "type", None) not in (1, 12, 33):
                    continue
                name = _local(rr.rrname).lower()
                if rr.type == 1:
                    self.addresses.put(name, str(IPv4Address(rr.rdata)), rr.ttl, hold)
                elif rr.type == 33:
                    self.targets.put(name, _local(rr.target).lower(), rr.ttl, hold)
                elif name not in _HIDDEN and name.endswith(("._tcp", "._udp")):
                    instance = _local(rr.rdata)
                    if instance.lower().endswith("." + name):
                        friendly = instance[:-(len(name) + 1)]
                        if name == "_raop._tcp":  # Named MAC@speaker
                            friendly = friendly.split("@", 1)[-1]
                        self.services.put(instance.lower(), {
                            "friendly": friendly, "instance": instance,
                            "type": name, "simple": name in _SIMPLE,
                        }, rr.ttl, hold)

    def list_neighbours(self):
        now = time.monotonic()
        self.neighbours.expire(now)
        return self.neighbours.rows(now)

    def list_services(self):
        now = time.monotonic()
        for records in (self.services, self.targets, self.addresses):
            records.expire(now)
        rows = self.services.rows(now)
        # Join at read time. SRV and A can arrive later than the PTR, or expire first.
        for row in rows:
            instance = row["instance"].lower()
            host = self.targets.get(instance) or instance
            row["ip"] = self.addresses.get(host) or "Unknown"
        return rows
