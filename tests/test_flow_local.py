"""No external calls, engine, root privileges or listener needed."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
from installer import flow, flow_local as local
from pint import flow as public


ADDRESS = "192.0.2.14"
ENGINE = dict(state="ready", version="3.12", one_off=True, bitrate_limit=True)


def item(address):
    return dict(family="inet", local=address, prefixlen=24, scope="global")


class LocalTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local, "RUN", root))
        self.enterContext(patch.object(flow, "LOCK", root / "lock"))
        self.enterContext(patch.object(public, "STATUS", root / "status.json"))
        self.snapshot = dict(iface="enx7", health=dict(instance="abc", generation=2, link="up",
                            network_manager="ok", status="ok", now=1000), ip={"ip": ADDRESS},
                            interface=dict(carrier_changes=1), neighbours=[])
        self.devices = [dict(ifname="enx7", flags=["LOWER_UP"], ifindex=3, addr_info=[item(ADDRESS)]),
                        dict(ifname="wlan0", addr_info=[item("198.51.100.1")])]
        self.enterContext(patch.object(local, "monitor", return_value=self.snapshot))
        self.enterContext(patch.object(local, "command", side_effect=lambda *a: json.dumps(self.devices)))
        self.enterContext(patch.object(Path, "read_text", return_value="1"))
        self.running = self.enterContext(patch.object(flow, "running", return_value=False))
        self.control = self.enterContext(patch.object(flow, "control"))
        self.enterContext(patch.object(flow.engine, "engines", return_value={"standard": ENGINE}))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))

    def test_no_startup_or_browser_authority(self):
        client = app.app.test_client()
        with patch("subprocess.Popen") as child, patch("socket.socket") as sock:
            self.assertFalse(app.Monitor(active=False).active)
            for path in ("/", "/kiosk", "/api/snapshot", "/api/flow-context"):
                self.assertEqual(client.get(path).status_code, 200)
            for path in ("flow", "start", "stop", "flow-context"):
                self.assertEqual(client.post("/api/" + path, json={}).status_code, 404)
            self.assertEqual(public.status(self.snapshot)["state"], "off")
            child.assert_not_called()
            sock.assert_not_called()

    def test_wired_only(self):
        for ip in ("0.0.0.0", "127.0.0.1", "224.0.0.2", "255.255.255.255", "169.254.1.2",
                   "192.0.2.0", "192.0.2.255", "198.51.100.8", "192.168.50.20"):
            self.devices[0]["addr_info"] = [item(ip)]
            self.snapshot["ip"]["ip"] = ip
            self.assertEqual(local.observe(ip)[0]["state"], "waiting", ip)
        self.snapshot["health"]["link"] = "down"
        self.assertEqual(local.observe()[0]["state"], "no-link")

    def test_must_select_current_address(self):
        self.assertEqual(local.observe()[0]["state"], "ready")
        self.devices[0]["addr_info"].append(item("192.0.2.15"))
        self.assertEqual(local.observe()[0]["state"], "waiting")
        self.assertEqual(local.observe("192.0.2.15")[0]["state"], "ready")
        self.assertEqual(local.observe("192.0.2.16")[0]["state"], "waiting")
        self.devices[0]["addr_info"].clear()
        self.assertEqual(local.observe(ADDRESS)[0]["state"], "waiting")

    def test_admin_start_and_stop(self):
        for uid in (123, 0):
            with patch("os.geteuid", return_value=uid), patch("builtins.input", return_value="START"), \
                    patch.object(local, "write") as write, patch.object(local, "read", return_value={"state":"listening"}):
                if uid:
                    with self.assertRaises(SystemExit):
                        flow.main(["start", "--address", ADDRESS])
                    self.control.assert_not_called()
                else:
                    flow.main(["start", "--address", ADDRESS])
                    self.assertEqual(write.call_args.args[1]["binding"]["address"], ADDRESS)
                    self.control.assert_called_once_with("start")
                    flow.main(["stop"])
                    self.control.assert_called_with("stop")

    def test_status_does_not_require_writable_filesystem(self):
        with patch.object(local, "write", side_effect=PermissionError), patch("os.geteuid", return_value=0):
            flow.main(["--json", "status"])
            self.assertEqual(json.loads(self.out.getvalue())["state"], "ready")
            with patch("builtins.input", return_value="START"), self.assertRaises(SystemExit):
                flow.main(["start", "--address", ADDRESS])
        self.control.assert_not_called()

    def test_restart_and_support_redaction(self):
        record = dict(local.observe()[0], deadline=local.time.monotonic() + 60, secret="private")
        local.publish(record, "listening", "private", version="3.12")
        self.snapshot["health"]["instance"] = "fresh"
        self.assertEqual(public.status(self.snapshot)["state"], "interrupted")
        public.STATUS.unlink()
        self.assertEqual(public.status(self.snapshot)["state"], "off")
        with patch.object(app.support, "_measure", return_value="unknown"):
            report = app.support.report({"endpoint": dict(record, state="listening", version="3.12")})
        self.assertIn("listening · iPerf3 3.12", report)
        for text in ("private", ADDRESS, "enx7"):
            self.assertNotIn(text, report)

    def test_diagnostics_cannot_confirm_stale_owner(self):
        with patch.object(flow.flow_guard, "verified", return_value=False):
            data = flow.diagnostics(dict(state="listening"))
            self.assertEqual((data["ownership"], data["isolation"]), ("stale", "stale"))

    def test_status_uses_the_actual_deadline_even_in_the_last_second(self):
        record = dict(local.observe()[0], deadline=200)
        self.running.return_value = True
        with patch("time.monotonic", return_value=199.25) as clock:
            local.publish(record, "listening")
            for now, expected in ((199.25, ("listening", 1)), (200, ("interrupted", None)),
                                  (199, ("interrupted", None))):  # Future heartbeat.
                clock.return_value = now
                for source, reading in (("dashboard", public.status(self.snapshot)), ("SSH", flow.status(ENGINE))):
                    with self.subTest(now=now, source=source):
                        self.assertEqual((reading["state"], reading.get("remaining")), expected)

    def test_idle_state_and_stale_heartbeat(self):
        for state in ("missing", "incompatible", "ready"):
            flow.status(dict(ENGINE, state=state))
            self.assertEqual(public.status(self.snapshot)["state"], state)
        record = dict(local.observe()[0], deadline=local.time.monotonic() + 60, secret="private")
        local.publish(record, "listening")
        self.assertNotIn("secret", public.status(self.snapshot))
        self.snapshot["health"]["generation"] += 1
        self.assertEqual(public.status(self.snapshot)["state"], "interrupted")
