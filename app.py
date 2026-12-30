"""PiNT runs one monitor and one local web server in the same process."""

import logging
import os
import secrets
import threading
import time

from flask import Flask, jsonify, render_template, request
from scapy.all import sniff

from pint import VERSION, connectivity, dhcp, display, flow, network, releases, support
from pint.discovery import Discovery


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024
LOG = logging.getLogger("pint")
FILTERS = {
    "lldp": "ether proto 0x88cc",
    "cdp": "ether dst 01:00:0c:cc:cc:cc",
    "mdns": "udp port 5353",
}
# Seconds from an offer to the next DISCOVER, and from the first unanswered one.
DHCP_INTERVAL, DHCP_RETRY = 300, 5


def _result(status, options=None, fetched_at=0):
    return {"status": status, "options": options or [], "fetched_at": fetched_at}


class Monitor:
    def __init__(self, active):
        self.active = active
        self.lock = threading.Lock()
        self.listeners = dict.fromkeys(FILTERS, "starting")
        self.instance = secrets.token_hex(8)
        self.generation = 0
        self.link = "unknown"
        self.previous = None
        self.interface = {"link": "unknown"}
        self.session = network.LinkSession()
        self.ip = network.empty_config()
        self.discovery = Discovery()
        self.pending_adverts = None
        self.dhcp = _result("waiting" if active else "passive")
        self.config_status = "starting"
        self.next_config = self.next_dhcp = self.next_mdns = 0
        self.dhcp_retry = DHCP_RETRY

    def update_link(self, sample):
        with self.lock:
            # The kernel counter also catches a down/up cycle between samples.
            if (self.previous is None or self.link != sample["link"]
                    or self.previous["carrier_changes"] != sample["carrier_changes"]):
                self.generation += 1
                self.link = sample["link"]
                self.previous = None
                self.session = network.LinkSession()
                self.ip = network.empty_config()
                self.discovery = Discovery()
                if self.pending_adverts is not None:
                    carrier, adverts = self.pending_adverts
                    observed = sample["carrier_changes"]
                    if self.link == "up" and observed == carrier:
                        self.discovery = adverts
                        self.pending_adverts = None
                    elif observed is not None and observed > carrier:
                        self.pending_adverts = None
                self.config_status = "starting" if self.link == "up" else "no-link"
                self.dhcp = _result("waiting" if self.active else "passive")
                if self.link != "up":
                    self.dhcp = _result("no-link")
                self.next_config = self.next_dhcp = self.next_mdns = 0
                self.dhcp_retry = DHCP_RETRY

            self.interface = {**sample, **network.rates(sample, self.previous)}
            self.interface.pop("sample_time")
            if self.link == "up":
                self.session.observe(sample["sample_time"], self.interface)
            self.previous = sample

    def refresh_config(self):
        with self.lock:
            if self.link != "up" or time.monotonic() < self.next_config:
                return
            generation = self.generation
        try:
            ip, lease = network.configuration()
            status = "ok"
        except Exception:
            if self.config_status != "error":
                LOG.exception("Unable to read NetworkManager state")
            ip, lease, status = network.empty_config(), {}, "error"
        with self.lock:
            if self.generation != generation:
                return
            self.ip = ip
            self.config_status = status
            self.next_config = time.monotonic() + 5
            if not self.active:
                self.dhcp = _result(
                    "passive" if status == "ok" else "error",
                    dhcp.lease_options(lease), time.time() if lease else 0,
                )

    def active_queries(self):
        with self.lock:
            if not self.active or self.link != "up":
                return
            generation = self.generation
            now = time.monotonic()
            address = self.ip["ip"]
            query = (now >= self.next_mdns and address != "Unknown"
                     and self.listeners["mdns"] == "running")
            if query:
                self.next_mdns = now + 60
            probe = now >= self.next_dhcp
            if probe:
                self.dhcp = _result("probing")

        # Blocking network operations run outside the lock. Never publish an old
        # offer or a timeout into a different cable session.
        def current():
            with self.lock:
                return self.generation == generation

        if query and current():
            try:
                network.query_mdns(address)
            except Exception:
                LOG.exception("mDNS query failed")
        if probe and current():
            try:
                options = dhcp.probe(network.IFACE, current)
                status = "offer" if options is not None else "timeout"
            except Exception:
                LOG.exception("DHCP probe failed")
                status, options = "error", None
            with self.lock:
                if self.generation == generation:
                    self.dhcp = _result(status, options, time.time())
                    if status == "offer":
                        delay, self.dhcp_retry = DHCP_INTERVAL, DHCP_RETRY
                    else:
                        # A switch port can take 30 seconds to start forwarding. Retry soon, then back off.
                        delay, self.dhcp_retry = self.dhcp_retry, min(self.dhcp_retry * 2, DHCP_INTERVAL)
                    self.next_dhcp = time.monotonic() + delay

    def _discovery_locked(self, kind):
        """Keep early switch adverts separate until the sampler confirms their cable session."""
        if kind in ("lldp", "cdp"):
            carrier = network.carrier_changes()
            if carrier is not None and (self.link != "up" or carrier != self.interface.get("carrier_changes")):
                # One bounded table, parsed on arrival so TTLs and withdrawals still apply.
                if self.pending_adverts is None or self.pending_adverts[0] != carrier:
                    self.pending_adverts = carrier, Discovery()
                return self.pending_adverts[1]
        return self.discovery if self.link == "up" else None

    def listen(self, kind):
        def ready():
            with self.lock:
                self.listeners[kind] = "running"

        def receive(packet):
            with self.lock:
                discovery = self._discovery_locked(kind)
                if discovery is not None:
                    try:
                        discovery.ingest(kind, packet)
                    except (AttributeError, IndexError, TypeError, ValueError):
                        LOG.debug("Ignoring invalid %s advertisement", kind, exc_info=True)

        try:
            sniff(iface=network.IFACE, filter=FILTERS[kind], store=False,
                  started_callback=ready, prn=receive)
            # Scapy can return after a socket failure instead of raising.
            LOG.error("%s capture stopped", kind)
        finally:
            with self.lock:
                self.listeners[kind] = "error"

    def _health_locked(self, now):
        states = set(self.listeners.values()) | {self.config_status}
        if ("error" in states or (self.previous and self.link == "unknown")
                or (self.previous and now - self.previous["sample_time"] > 5)):
            status = "degraded"
        elif "starting" in states:
            status = "starting"
        else:
            status = "ok"
        return {
            "status": status, "version": VERSION, "link": self.link,
            "active": self.active, "listeners": dict(self.listeners),
            "instance": self.instance, "generation": self.generation, "now": time.time(),
            "network_manager": self.config_status,
        }

    def health(self):
        with self.lock:
            health = self._health_locked(time.monotonic())
            snapshot = {"health": health, "ip": self.ip}
        health["endpoint"] = support.endpoint_summary(flow.status(snapshot))
        return health

    def snapshot(self):
        """Read every panel from the same cable session, then serialise outside the lock."""
        with self.lock:
            now = time.monotonic()
            return {
                "health": self._health_locked(now),
                "session": self.session.report(now),
                "interface": self.interface,
                "ip": self.ip,
                "neighbours": self.discovery.list_neighbours(),
                "mdns": self.discovery.list_services(),
                "dhcp": self.dhcp,
            }

    def start(self):
        def repeat(task, interval, *args):
            while True:
                try:
                    task(*args)
                except Exception:
                    LOG.exception("Worker %s %s failed", task.__name__, args)
                time.sleep(interval)

        jobs = [
            (self.update_sample, 1), (self.refresh_config, 1),
            *((self.listen, 5, kind) for kind in FILTERS),
        ]
        if self.active:
            jobs.append((self.active_queries, 1))
        for job in jobs:
            threading.Thread(target=repeat, args=job, daemon=True).start()

    def update_sample(self):
        self.update_link(network.sample())


monitor = Monitor(active=os.environ.get("PINT_ACTIVE") == "1")
_action_lock = threading.Lock()
_next_run = {}
_delays = {"connectivity": 5, "updates": 30, "support": 5}


def _valid_request(action, data):
    if not isinstance(data, dict):
        return False
    if action != "connectivity":
        return not data
    if set(data) <= {"hostname"}:
        return True  # v0.6 gateway and DNS check
    return (set(data) == {"mode", "target", "generation", "expected_gateway"}
            and data["mode"] in ("ping", "trace", "nslookup")
            and isinstance(data["target"], str)
            and type(data["generation"]) is int
            and (data["expected_gateway"] is None or isinstance(data["expected_gateway"], str)))


def _network_test(data):
    before = monitor.snapshot()
    if before["health"]["link"] != "up":
        return jsonify(error="Connect Ethernet to run this test."), 409
    if before["health"]["status"] != "ok" or before["health"]["network_manager"] != "ok":
        return jsonify(error="Waiting for current Ethernet readings. Try again shortly."), 409

    def current():
        after = monitor.snapshot()
        health = after["health"]
        if before["health"]["generation"] != health["generation"] or health["link"] != "up":
            return False
        if health["status"] == "ok" and health["network_manager"] == "ok":
            return before["ip"] == after["ip"]
        # A listener or NetworkManager fault is not a cable change. The kernel counter confirms
        # that even when readings are late. An address that cannot be read has not changed.
        carrier = network.carrier_changes()
        return (carrier is not None and carrier == before.get("interface", {}).get("carrier_changes")
                and (health["network_manager"] == "error" or before["ip"] == after["ip"]))

    if "mode" in data:
        # The phone may still be showing the gateway from a previous port.
        if (data["generation"] != before["health"]["generation"]
                or data["expected_gateway"] != connectivity.ping_gateway(before)):
            return jsonify(error="Ethernet changed. Check the target and try again."), 409
        try:
            result = connectivity.manual(before, data["mode"], data["target"], current)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except RuntimeError:
            return jsonify(error="Ethernet changed. Check the target and try again."), 409
    else:
        try:
            result = connectivity.run(before, data.get("hostname", "example.com"), current)
        except RuntimeError:
            return jsonify(error="Ethernet changed during the test. Run it again."), 409
        except ValueError:
            return jsonify(error="Enter a DNS name such as example.com, without an IP address or URL."), 400
    if not current():
        return jsonify(error="Ethernet changed during the test. Run it again."), 409
    return jsonify(result)


@app.post("/api/<action>")
def action_request(action):
    if action not in _delays:
        return jsonify(error="Unknown action."), 404
    # The public dashboard has no privileged controls. Keep browser actions
    # same-origin and explicit, even when the hotspot has no upstream network.
    if (request.host not in ("127.0.0.1:5000", "192.168.50.1:5000", "localhost:5000", "127.0.0.1:5050")
            or request.headers.get("Origin") != "http://" + request.host
            or request.headers.get("X-PiNT-Action") != "1" or not request.is_json):
        return jsonify(error="Open the dashboard at its local address."), 403
    data = request.get_json(silent=True)
    if not _valid_request(action, data):
        return jsonify(error="Unexpected request fields."), 400
    if not _action_lock.acquire(blocking=False):
        return jsonify(error="Another check is running. Try again shortly."), 429
    try:
        now = time.monotonic()
        if now < _next_run.get(action, 0):
            return jsonify(error="Please wait before repeating this check."), 429
        _next_run[action] = now + _delays[action]
        if action == "support":
            return jsonify(report=support.report(monitor.health()))
        if action == "updates":
            try:
                return jsonify(releases.check(VERSION))
            except (RuntimeError, ValueError, OSError):
                return jsonify(error="Could not check GitHub. Check Ethernet, internet and the Pi clock."), 503
        return _network_test(data)
    finally:
        _action_lock.release()


@app.after_request
def response_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
@app.get("/kiosk")
def index():
    return render_template("index.html", kiosk=request.path == "/kiosk")


@app.get("/api/health")
def api_health():
    return jsonify(monitor.health())


@app.get("/api/display")
def api_display():
    return jsonify(display.status())


@app.get("/api/snapshot")
def api_snapshot():
    snapshot = monitor.snapshot()
    endpoint = flow.status(snapshot)
    snapshot["health"]["endpoint"] = support.endpoint_summary(endpoint)
    return jsonify(**snapshot, flow=endpoint, ping_gateway=connectivity.ping_gateway(snapshot))


@app.get("/api/flow-context")
def flow_context():
    # Same public readings, without the potentially large mDNS list. No authority.
    snapshot = monitor.snapshot()
    return jsonify(iface=network.IFACE, environment=flow.environment(snapshot),
                   **{key: snapshot[key] for key in ("health", "ip", "interface", "neighbours")})


@app.get("/api/neighbours")
def api_neighbours():
    with monitor.lock:
        rows = monitor.discovery.list_neighbours()
    return jsonify(rows)


@app.get("/api/mdns")
def api_mdns():
    with monitor.lock:
        rows = monitor.discovery.list_services()
    return jsonify(rows)


@app.get("/api/interface")
def api_interface():
    return jsonify(monitor.interface)


@app.get("/api/ip")
def api_ip():
    return jsonify(monitor.ip)


@app.get("/api/dhcp")
def api_dhcp():
    return jsonify(monitor.dhcp)


def main():
    from waitress import serve

    logging.basicConfig(level=logging.INFO)
    monitor.start()
    # The separate hotspot-only socket forwards to this loopback address.
    serve(app, host="127.0.0.1", port=5000, max_request_body_size=4096)


if __name__ == "__main__":
    main()
