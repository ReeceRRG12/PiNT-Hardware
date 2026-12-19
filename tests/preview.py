"""Local preview data for checking the real dashboard without opening any capture sockets."""

import argparse
from math import sin
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from waitress import serve
from flask import request
from scapy.layers.dns import DNSRR, DNSRRSRV

import app
from test_backend import dns, link, tlv, uint16


SCENES = {
    "off": ("off", ""),
    "no-link": ("no-link", "Connect the wired lab cable."),
    "listening": ("listening", ""),
    "busy": ("failed", "Port 5201 is busy. Check the existing service over SSH."),
    "power": ("listening", "Low voltage now. Check the supply."),
    "expired": ("expired", "Time limit reached."),
}


def preview(scene="off"):
    app.app.config["FLOW_DEMO"] = scene
    monitor = app.Monitor(active=False)
    # Simulate the normal one-second sampler without a background thread.
    start = int(time.monotonic()) - 60
    last = start - 1
    received, sent = 6_694_120, 542_880
    lock = threading.Lock()

    def advance():
        nonlocal last, received, sent
        with lock:
            now = int(time.monotonic())
            for stamp in range(max(last + 1, now - 60), now + 1):
                tick = stamp - start
                received += int(151000 + 57000 * sin(tick / 4) + 87000 * (tick % 13 < 3))
                sent += int(17500 + 8800 * sin(tick / 2) + 42000 * (tick % 17 == 8))
                monitor.update_link({
                    **link(rx=received, now=stamp), "tx_bytes_total": sent,
                    "speed_mbps": 1000, "duplex": "full",
                    "rx_packets_total": received // 1150, "tx_packets_total": sent // 780,
                    "rx_errors_total": 0, "tx_errors_total": 0,
                    "rx_dropped_total": 12, "tx_dropped_total": 0,
                })
            last = now

    advance()
    monitor.listeners = dict.fromkeys(app.FILTERS, "running")
    monitor.config_status = "ok"
    monitor.ip.update(hostname="pint-demo", mac="02:00:00:00:00:01",
                      ip="192.0.2.14", subnet="255.255.255.0", gateway="192.0.2.1",
                      dns=["192.0.2.8", "192.0.2.9"], dhcp_enabled=True, dhcp_server="192.0.2.1")
    monitor.dhcp = app._result("passive", app.dhcp.lease_options({
        "subnet_mask": "255.255.255.0", "routers": "192.0.2.1",
        "domain_name_servers": "192.0.2.8 192.0.2.9", "dhcp_lease_time": "3600",
    }), time.time())
    switch = (
        b"\0" * 12 + b"\x88\xcc"
        + tlv(1, b"\x04\x02\x00\x00\x00\x00\x02") + tlv(2, b"\x05Gi1/0/24")
        + tlv(3, uint16(65535)) + tlv(4, b"Studio A / Patch 24")
        + tlv(5, b"Studio-SW01") + tlv(6, b"24-port Gigabit PoE+ switch")
        + tlv(8, b"\x05\x01\xc0\x00\x02\x02\x02\x00\x00\x00\x18\x00")
        + tlv(127, b"\x00\x80\xc2\x01" + uint16(21)) + tlv(0, b"")
    )
    monitor.discovery.ingest("lldp", switch)
    service = "Studio Printer._ipp._tcp.local."
    monitor.discovery.ingest("mdns", dns(
        DNSRR(rrname="_ipp._tcp.local.", type="PTR", rdata=service, ttl=3600),
        extra=[DNSRRSRV(rrname=service, target="printer.local.", port=631, ttl=3600),
               DNSRR(rrname="printer.local.", rdata="192.0.2.22", ttl=3600)]))
    app.monitor = monitor
    disconnected = app.Monitor(active=False)
    disconnected.update_link(link("down", 2))
    disconnected.listeners = dict(monitor.listeners)
    disconnected.ip.update(hostname="pint-demo", mac="02:00:00:00:00:01")
    deadline = time.monotonic() + 300

    app.app.before_request(advance)

    @app.app.before_request
    def demo_actions():
        # The preview must never inspect local hardware, probe a real port or contact GitHub.
        if request.path == "/api/flow-context":
            return {}, 404
        if request.path in ("/api/snapshot", "/api/health") and request.method in ("GET", "HEAD"):
            state, message = SCENES[app.app.config["FLOW_DEMO"]]
            data = (disconnected if state == "no-link" else monitor).snapshot()
            if request.path == "/api/health":
                return data["health"]
            now = data["health"]["now"]
            remaining = max(0, int(deadline - time.monotonic()))
            if state == "listening" and not remaining:
                state, message = SCENES["expired"]
            flow = dict(mode="standard", state=state, warning=("Simulation · " + message if message else "Simulation"),
                        updated=now)
            if state == "listening":
                flow.update(address="192.0.2.14", port=5201, remaining=remaining, expires=now + remaining)
            return dict(data, flow=flow, ping_gateway=app.connectivity.ping_gateway(data))
        if request.path == "/api/display" and request.method in ("GET", "HEAD"):
            return {"mode": "kiosk", "detected": True}
        if request.method != "POST":
            return None
        if request.path == "/api/connectivity":
            data = request.get_json(silent=True) or {}
            ping = {"sent": 3, "received": 3, "loss_percent": 0, "latency_ms": 1.2, "status": "ok"}
            dns = {"latency_ms": 6.3, "status": "ok", "addresses": ["192.0.2.88"]}
            if "mode" not in data:
                return {"gateway": ping, "dns": dns, "hostname": data.get("hostname", "example.com")}
            target = data.get("target")
            if data["mode"] == "ping":
                return {"mode": "ping", "target": target, "ping": ping}
            if data["mode"] == "nslookup":
                return {"mode": "nslookup", "target": target, "server": "192.0.2.8", "dns": dns}
            if data["mode"] == "trace":
                hops = [
                    {"ttl": 1, "address": "192.0.2.1", "status": "hop", "latency_ms": None},
                    {"ttl": 2, "address": None, "status": "timeout", "latency_ms": None},
                    {"ttl": 3, "address": target, "status": "reached", "latency_ms": 8.4},
                ]
                return {"mode": "trace", "target": target, "trace": {"status": "reached", "hops": hops}}
            return {"error": "Unknown preview test."}, 400
        if request.path == "/api/updates":
            return {"current": app.VERSION, "latest": app.VERSION, "available": False}
        if request.path == "/api/support":
            return {"report": f"PiNT v{app.VERSION} support report\nSimulated readings\nMonitor: ok\n"}
        return {"error": "Unknown preview action."}, 404

    return app.app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow", choices=SCENES, default="off")
    options = parser.parse_args()
    print("Simulated readings only. Open http://127.0.0.1:5050", flush=True)
    serve(preview(options.flow), host="127.0.0.1", port=5050)
