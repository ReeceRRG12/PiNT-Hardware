"""Exercise local dashboard actions without a live Pi, GitHub or network traffic."""

from pathlib import Path
import subprocess
import unittest
from unittest.mock import ANY, patch

import app
from pint import support
from pint.connectivity import run as run_connectivity


ORIGIN = "http://192.168.50.1:5000"
HEADERS = {"Origin": ORIGIN, "X-PiNT-Action": "1"}
PING = {"mode": "ping", "target": "192.0.2.19", "generation": 2, "expected_gateway": "192.0.2.1"}


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        self.enterContext(patch.dict(app._next_run, clear=True))
        self.clock = self.enterContext(patch("app.time")).monotonic
        self.clock.return_value = 100
        self.monitor = self.enterContext(patch("app.monitor"))
        self.before = {"health": {"link": "up", "generation": 2, "status": "ok", "network_manager": "ok"},
                       "ip": {"ip": "192.0.2.15"}}
        self.monitor.snapshot.return_value = self.before
        self.run = self.enterContext(patch("app.connectivity.run", return_value={"hostname": "example.com"}))
        self.gateway = self.enterContext(patch("app.connectivity.ping_gateway", return_value=PING["expected_gateway"]))
        self.manual = self.enterContext(patch("app.connectivity.manual", return_value={"mode": "ping"}))
        self.check = self.enterContext(patch("app.releases.check"))
        self.report = self.enterContext(patch("app.support.report", return_value="local report"))

    def post(self, action="connectivity", data=None, headers=HEADERS, origin=ORIGIN):
        return self.client.post("/api/" + action, base_url=origin, headers=headers,
                                json={} if data is None else data)

    def test_requires_explicit_same_origin_json_post(self):
        other = "http://untrusted.test:5000"
        for headers, origin in (({"Origin": ORIGIN}, ORIGIN), ({"X-PiNT-Action": "1"}, ORIGIN),
                                ({**HEADERS, "Origin": other}, ORIGIN), ({**HEADERS, "Origin": other}, other)):
            self.assertEqual(self.post(headers=headers, origin=origin).status_code, 403)
        response = self.client.post("/api/connectivity", base_url=ORIGIN, headers=HEADERS, data="{}")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/connectivity").status_code, 405)
        self.assertEqual(self.post("install").status_code, 404)
        self.run.assert_not_called()

    def test_cannot_override_gateway_dns_or_other_fields(self):
        for action, data in (("connectivity", {"gateway": "192.0.2.1"}), ("connectivity", {"dns": "8.8.8.8"}),
                             ("updates", {"url": "https://untrusted.test"}), ("support", {"logs": True}),
                             ("support", [])):
            self.assertEqual(self.post(action, data).status_code, 400)
        self.check.assert_not_called()
        self.report.assert_not_called()
        self.run.assert_not_called()
        self.run.side_effect = ValueError("private detail")
        response = self.post(data={"hostname": "192.0.2.10"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("private", response.json["error"])

    def test_unplugged_or_stale_does_not_start_probe(self):
        for changes in ({"link": "down"}, {"status": "degraded"}, {"network_manager": "starting"}):
            self.clock.return_value += 60
            self.monitor.snapshot.return_value = {"health": {**self.before["health"], **changes}}
            self.assertEqual(self.post().status_code, 409)
        self.run.assert_not_called()

    def test_discards_results_on_changed_or_stale_session(self):
        for health, ip in (({"generation": 4}, {}), ({"link": "down"}, {}),
                           ({"status": "degraded"}, {}), ({}, {"ip": "192.0.2.16"})):
            self.clock.return_value += 60
            after = {"health": {**self.before["health"], **health}, "ip": {**self.before["ip"], **ip}}
            self.monitor.snapshot.side_effect = [self.before, after]
            response = self.post()
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("hostname", response.json)

    def test_combined_skips_dns_if_cable_moves_during_gateway_ping(self):
        # Different ports can supply the same addresses. Check the generation too.
        self.before["health"]["now"] = 100
        self.before["interface"] = {"link": "up"}
        self.before["ip"].update(gateway="192.0.2.1", dns=["192.0.2.2"])
        self.run.side_effect = run_connectivity

        def move_cable(address):
            self.monitor.snapshot.return_value = {
                **self.before, "health": {**self.before["health"], "generation": 3}}
            return {"status": "timeout"}

        with patch("pint.connectivity.time.time", return_value=100), \
                patch("pint.connectivity._ping", side_effect=move_cable) as ping, \
                patch("pint.connectivity._resolve", return_value={}) as dns:
            self.assertEqual(self.post().status_code, 409)
            ping.assert_called_once_with("192.0.2.1")
            dns.assert_not_called()

    def test_busy_lock_and_per_action_cooldown(self):
        with app._action_lock:
            self.assertEqual(self.post().status_code, 429)
        response = self.post()
        self.assertEqual(response.json, self.run.return_value)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.post().status_code, 429)
        self.run.assert_called_once_with(self.before, "example.com", ANY)
        self.assertEqual(self.post("support").json, {"report": "local report"})
        self.report.assert_called_once_with(self.monitor.health.return_value)
        self.clock.return_value += 5
        self.assertEqual(self.post(data={"hostname": "test.example"}).status_code, 200)
        self.run.assert_called_with(self.before, "test.example", ANY)

    def test_snapshot_advertises_eligible_gateway_without_probing(self):
        for gateway in ("192.0.2.1", None):
            self.gateway.return_value = gateway
            response = self.client.get("/api/snapshot")
            data = response.json
            self.assertEqual(data.pop("flow")["state"], "off")
            self.assertEqual(data, {**self.before, "ping_gateway": gateway})
            self.gateway.assert_called_with(self.before)
        self.run.assert_not_called()
        self.manual.assert_not_called()

    def test_manual_modes_use_the_displayed_session_and_selected_target(self):
        for mode, target, gateway in (("ping", "192.0.2.19", "192.0.2.1"),
                                      ("trace", "192.0.2.20", "192.0.2.1"),
                                      ("nslookup", "test.example", None)):
            with self.subTest(mode=mode):
                self.clock.return_value += 5
                self.gateway.return_value = gateway
                self.manual.return_value = {"mode": mode, "target": target}
                response = self.post(data={**PING, "mode": mode, "target": target, "expected_gateway": gateway})
                self.assertEqual(response.json, self.manual.return_value)
                before, selected, destination, current = self.manual.call_args.args
                self.assertEqual((before, selected, destination), (self.before, mode, target))
                self.assertTrue(current())
        self.run.assert_not_called()

    def test_manual_requests_require_exact_fields_and_types(self):
        missing = [{k: v for k, v in PING.items() if k != key} for key in PING]
        invalid = [{"mode": "other"}, {"mode": []}, {"target": 1}, {"generation": True},
                   {"generation": 2.0}, {"generation": "2"}, {"expected_gateway": False},
                   {"hostname": "test.example"}]
        for data in missing + [{**PING, **change} for change in invalid]:
            with self.subTest(data=data):
                self.clock.return_value += 5
                self.assertEqual(self.post(data=data).status_code, 400)
        self.manual.assert_not_called()
        self.run.assert_not_called()

    def test_manual_requests_share_origin_lock_and_cooldown(self):
        self.assertEqual(self.post(data=PING, headers={"Origin": ORIGIN}).status_code, 403)
        headers = {**HEADERS, "Origin": "http://other.test:5000"}
        self.assertEqual(self.post(data=PING, headers=headers).status_code, 403)
        with app._action_lock:
            self.assertEqual(self.post(data=PING).status_code, 429)
        self.assertEqual(self.post(data=PING).status_code, 200)
        self.assertEqual(self.post().status_code, 429)
        self.assertEqual(self.post(data={**PING, "mode": "trace"}).status_code, 429)
        self.manual.assert_called_once()
        self.run.assert_not_called()

    def test_stale_generation_or_gateway_prevents_manual_probe(self):
        for changes in ({"generation": 1}, {"expected_gateway": "192.0.2.2"}, {"expected_gateway": None}):
            self.clock.return_value += 5
            self.assertEqual(self.post(data={**PING, **changes}).status_code, 409)
        self.manual.assert_not_called()

    def test_trace_checks_session_in_flight_and_discards_stale_results(self):
        def trace(before, mode, target, current):
            self.assertTrue(current())
            self.monitor.snapshot.return_value = after
            self.assertFalse(current())
            return {"trace": ["stale result"]}

        self.manual.side_effect = trace
        changes = (({"generation": 3}, {}), ({"link": "down"}, {}), ({"status": "degraded"}, {}),
                   ({"network_manager": "starting"}, {}), ({}, {"ip": "192.0.2.16"}))
        for health, ip in changes:
            self.clock.return_value += 5
            self.monitor.snapshot.return_value = self.before
            after = {"health": {**self.before["health"], **health}, "ip": {**self.before["ip"], **ip}}
            response = self.post(data={**PING, "mode": "trace"})
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("trace", response.json)
        self.assertEqual(self.manual.call_count, len(changes))

    def test_monitor_fault_on_the_same_cable_does_not_discard_a_test(self):
        listeners = {"lldp": "running", "cdp": "running", "mdns": "running"}
        self.before["health"]["listeners"] = listeners
        self.before["interface"] = {"carrier_changes": 4}
        kernel = self.enterContext(patch("app.network.carrier_changes"))

        def reading(ip="192.0.2.15", **health):
            return {"health": {**self.before["health"], "status": "degraded", **health}, "ip": {"ip": ip}}

        listener = {"listeners": {**listeners, "mdns": "error"}}
        cases = (
            ("listener stopped", reading(**listener), 4, True),
            ("address unreadable", reading("Unknown", network_manager="error"), 4, True),
            ("late reading", reading(), 4, True),
            ("cable moved before the next sample", reading(**listener), 6, False),
            ("moved while the address was unreadable", reading("Unknown", network_manager="error"), 6, False),
            ("no carrier counter", reading(**listener), None, False),
            ("address changed", reading("192.0.2.16", **listener), 4, False),
            ("new session", reading("Unknown", network_manager="error", generation=3), 4, False),
        )
        for name, after, carrier, same in cases:
            with self.subTest(name):
                def trace(before, mode, target, current):
                    self.monitor.snapshot.return_value = after
                    self.assertIs(current(), same)
                    return {"mode": "trace"}

                self.clock.return_value += 5
                self.monitor.snapshot.return_value = self.before
                self.manual.side_effect, kernel.return_value = trace, carrier
                response = self.post(data={**PING, "mode": "trace"})
                self.assertEqual(response.status_code, 200 if same else 409)

    def test_manual_validation_and_stale_session_errors(self):
        self.manual.side_effect = ValueError("Enter one IPv4 address.")
        response = self.post(data={**PING, "target": "not an address"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json["error"], "Enter one IPv4 address.")
        self.clock.return_value += 5
        self.manual.side_effect = RuntimeError("Ethernet changed.")
        self.assertEqual(self.post(data={**PING, "mode": "trace"}).status_code, 409)

    def test_update_check_offline_then_retry(self):
        available = {"current": app.VERSION, "latest": "1.0", "available": True}
        self.check.side_effect = [RuntimeError("private error"), available]
        response = self.post("updates")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.json["error"])
        self.check.assert_called_once_with(app.VERSION)
        self.assertEqual(self.post("updates").status_code, 429)
        self.clock.return_value += 30
        self.assertEqual(self.post("updates").json, available)


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.read = self.enterContext(patch("pint.support._read"))
        self.devices = self.enterContext(patch.object(Path, "glob", return_value=[]))
        self.power = self.enterContext(patch("pint.support.subprocess.check_output"))
        self.check = self.enterContext(patch("pint.support.subprocess.run"))
        self.disk = self.enterContext(patch("pint.support.shutil.disk_usage"))

    def test_report_only_includes_known_values_and_check_labels(self):
        private = "private-host 10.1.2.3 02:00:00:00:00:01 secret"
        self.read.side_effect = ["90060.12 1234.5", "42500"]
        self.power.return_value = "throttled=0x0"
        self.disk.return_value.free = 3 * 2**30
        self.check.return_value = subprocess.CompletedProcess(
            ["pint-check"], 1, "[FAIL] Monitor ready\n[FAIL] " + private, stderr=private)
        report = support.report({"status": "ok", "link": private, "ip": private, "version": private,
                                 "listeners": {"lldp": "running", "cdp": private}, "active": False})
        for visible in ("1d 1h 1m", "42.5 °C", "No warnings reported", "3.0 GiB", "Ethernet: Unknown",
                        "LLDP: running", "CDP: Unknown", "Discovery: passive", "  - Monitor ready"):
            self.assertIn(visible, report)
        for sensitive in private.split():
            self.assertNotIn(sensitive, report)

    def test_power_distinguishes_live_and_historical_warnings(self):
        self.power.return_value = "throttled=0xc0003\n"
        self.assertEqual(support._power(), "low voltage now, frequency capped now, "
                         "throttling since boot, temperature limit since boot")
        self.power.side_effect = FileNotFoundError()
        self.devices.return_value = [Path("hwmon0")]
        self.read.side_effect = ["raspberrypi_hwmon", "1"]
        self.assertEqual(support._power(), "Low voltage now")

    def test_pi4_unprivileged_voltage_alarm_without_gpu_access(self):
        self.power.side_effect = PermissionError()
        self.devices.return_value = [Path("hwmon0"), Path("hwmon1")]
        for alarm, expected in (("0", "No low voltage now (history unavailable)"),
                                ("1", "Low voltage now"), ("invalid", "Unavailable")):
            self.read.side_effect = ["cpu_thermal", "rpi_volt", alarm]
            self.assertEqual(support._power(), expected)
            self.read.assert_called_with(Path("hwmon1/in0_lcrit_alarm"))

    def test_missing_tools_or_data_do_not_break_report(self):
        self.read.side_effect = self.disk.side_effect = self.power.side_effect = OSError("private")
        self.check.side_effect = subprocess.TimeoutExpired("private", 10)
        report = support.report({"link": "down"})
        self.assertEqual(report.count("Unavailable"), 5)
        self.assertIn("Ethernet: down", report)
        self.assertNotIn("private", report)

    def test_old_and_new_check_labels_are_recognised(self):
        good = "\n".join("[PASS] " + label for label in support.CHECKS[:-1])
        for title in ("PiNT v0.5 API responding", "PiNT API responding"):
            text = good.replace("PiNT API responding", title)
            self.check.return_value = subprocess.CompletedProcess([], 0, stdout=text)
            self.assertEqual(support._checks(), "None")
            self.check.return_value = subprocess.CompletedProcess(
                [], 1, stdout=text.replace("[PASS] " + title, "[FAIL] " + title))
            self.assertIn("PiNT API responding", support._checks())

    def test_incomplete_check_output_is_not_a_pass(self):
        self.check.return_value = subprocess.CompletedProcess([], 0, stdout="[PASS] Monitor ready")
        self.assertIn("incomplete", support._checks())
        self.check.return_value.stdout = "\n".join("[PASS] " + name for name in support.CHECKS[:-1])
        self.assertEqual(support._checks(), "None")
