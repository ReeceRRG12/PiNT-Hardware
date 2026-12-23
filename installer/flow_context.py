"""Local observations only. Never copy switch identity into public status."""

import os
import time

from installer import flow_local as local


def advertised(snapshot):
    """Identify every neighbour, including its advertised VLAN."""
    return sorted(
        (str(n.get("protocol") or "")[:8], str(n.get("chassis_id") or "")[:128],
         str(n.get("port_id") or "")[:128], str(n.get("vlan_id") or "")[:8])
        for n in snapshot.get("neighbours", [])
    )


def capture(snapshot):
    iface = snapshot.get("interface", {})
    environment = snapshot.get("environment", {})
    data = {key: iface.get(key) for key in ("speed_mbps", "duplex", "carrier_changes",
                                            "rx_errors_total", "tx_errors_total",
                                            "rx_dropped_total", "tx_dropped_total")}
    data["observed"] = time.time()
    data["temperature"] = environment.get("temperature", "Unavailable")
    data["power"] = environment.get("power", "Unavailable")
    try:
        data["load_1m"] = round(os.getloadavg()[0], 2)
    except OSError:
        data["load_1m"] = None
    data["advertisements"] = advertised(snapshot)[:8]
    return data


def warnings(start, now):
    power = now["power"]
    if power != "Unavailable" and not power.startswith("No "):
        yield power
    elif power != start["power"]:
        yield "Power reading changed."
    if now["temperature"] != "Unavailable" and float(now["temperature"].split()[0]) >= 80:
        yield "High CPU temperature."
    if any(start[k] != now[k] for k in ("speed_mbps", "duplex", "rx_errors_total", "tx_errors_total",
                                        "rx_dropped_total", "tx_dropped_total")):
        yield "Link or error counters changed. Check the result."


def capacity(speed, uploads, downloads):
    """Requested Mbit/s per direction, never an aggregate of measured results."""
    if not speed:
        return "Wired capacity unknown."
    if max(sum(uploads), sum(downloads)) >= speed * 0.8:
        return "Near negotiated link speed. Useful throughput is lower. Try a faster wired host."
    return None


def same_attachment(known, current):
    """Compare advertisements with the first ones heard during this lease.

    Another protocol or device can join later, and records can expire. Neither
    means the cable moved. A new VLAN on a known port does, as does losing every
    known port while others are still heard. The caller checks carrier changes.
    """
    if not known or not current:
        return True
    vlans = {tuple(port): vlan for *port, vlan in known}
    kept = {tuple(port): vlan for *port, vlan in current if tuple(port) in vlans}
    return bool(kept) and all(vlans[port] == vlan for port, vlan in kept.items())


class Context:
    def __init__(self, snapshot):
        self.start = self.last = capture(snapshot)
        self.ports = advertised(snapshot)  # The saved record is capped. Compare them all.
        local.write("context", {"start": self.start, "finish": None})

    def update(self, snapshot):
        self.last = capture(snapshot)
        adverts = advertised(snapshot)
        if not self.ports:
            self.ports = adverts
        return same_attachment(self.ports, adverts)

    def finish(self):
        local.write("context", {"start": self.start, "finish": self.last,
                                "warnings": list(warnings(self.start, self.last))})
