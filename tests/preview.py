"""Local preview data for checking the real dashboard without opening any capture sockets."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from waitress import serve
from scapy.layers.dns import DNSRR, DNSRRSRV

import app
from test_backend import advertisement, dns, link


def preview():
    monitor = app.Monitor(active=False)
    monitor.update_link(link())
    monitor.listeners = dict.fromkeys(app.FILTERS, "running")
    monitor.config_status = "ok"
    monitor.ip.update(hostname="pint-demo", mac="02:00:00:00:00:01",
                      ip="192.0.2.14", subnet="255.255.255.0", gateway="192.0.2.1",
                      dns=["192.0.2.8", "192.0.2.9"], dhcp_enabled=True, dhcp_server="192.0.2.1")
    monitor.interface.update(speed_mbps=1000, duplex="full", rx_bps=1234000, tx_bps=93400,
                             rx_packets_total=5319, tx_packets_total=892,
                             rx_dropped_total=0, tx_dropped_total=0, rx_errors_total=0, tx_errors_total=0)
    monitor.dhcp = app._result("passive", app.dhcp.lease_options({
        "subnet_mask": "255.255.255.0", "routers": "192.0.2.1",
        "domain_name_servers": "192.0.2.8 192.0.2.9", "dhcp_lease_time": "3600",
    }), time.time())
    monitor.discovery.ingest("lldp", advertisement(b"\x07Studio-SW01", b"Gi1/0/24", 21, 65535))
    service = "Studio Printer._ipp._tcp.local."
    monitor.discovery.ingest("mdns", dns(
        DNSRR(rrname="_ipp._tcp.local.", type="PTR", rdata=service, ttl=3600),
        extra=[DNSRRSRV(rrname=service, target="printer.local.", port=631, ttl=3600),
               DNSRR(rrname="printer.local.", rdata="192.0.2.22", ttl=3600)]))
    app.monitor = monitor

    @app.app.before_request
    def preview_clock():
        monitor.previous["sample_time"] = time.monotonic()

    return app.app


if __name__ == "__main__":
    print("Simulated readings only. Open http://127.0.0.1:5050", flush=True)
    serve(preview(), host="127.0.0.1", port=5050)
