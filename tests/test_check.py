"""Exercise the SSH health report with no sockets, Pi services or root access."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from installer import check


ROOT = Path(__file__).resolve().parents[1]
ENABLED = "LoadState=loaded\nActiveState=active\nUnitFileState=enabled"


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "version": "0.5", "active": False, "status": "ok",
            "link": "down", "network_manager": "no-link",
            "listeners": {"lldp": "running", "cdp": "running", "mdns": "running"},
        }
        self.services = {
            "pint.service": ENABLED,
            "pint-hotspot.service": ENABLED,
            "pint-web.socket": ENABLED + "\nBindToDevice=wlan0",
            "pint-web.service": "LoadState=loaded\nActiveState=inactive\nUnitFileState=static",
        }
        self.addresses = ["127.0.0.1:5000", "192.168.50.1%wlan0:5000"]
        self.dhcp = "UNCONN 0 0 0.0.0.0%wlan0:67 0.0.0.0:*"
        self.profile = "ap\nmanual"
        conf = (ROOT / "config/dnsmasq.conf").read_text()
        self.file = self.enterContext(patch.object(Path, "read_text", return_value=conf))
        self.version = self.enterContext(patch.object(check, "expected_version", return_value="0.5"))
        self.commands = self.enterContext(patch.object(check.subprocess, "check_output", side_effect=self.reply))
        self.http = self.enterContext(patch.object(check, "HTTPConnection"))
        self.response = self.http.return_value.getresponse.return_value
        self.response.status = 200

    def reply(self, args, **kwargs):
        if args[:2] == ("systemctl", "show"):
            return self.services.get(args[-1], "LoadState=not-found")
        if args[0] == "ss":
            if args[-1] == "sport = :67":
                return self.dhcp
            return "\n".join("LISTEN 0 128 " + addr + " 0.0.0.0:*" for addr in self.addresses)
        if args[:2] == ("nmcli", "-g"):
            return "pint-hotspot\n192.168.50.1/24" if args[-1] == "wlan0" else self.profile
        self.fail("Unexpected diagnostic command")

    def report(self, code):
        self.response.read.return_value = json.dumps(self.data).encode()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(check.main(), code, out.getvalue())
        return out.getvalue()

    def test_unplugged_and_idle_proxy_are_healthy(self):
        summary = self.report(0)
        self.assertNotIn("Kiosk", summary)
        self.assertNotIn("192.168", summary)
        self.http.assert_called_once_with("127.0.0.1", 5000, timeout=3)
        self.http.return_value.request.assert_called_once_with("GET", "/api/health")
        self.http.return_value.close.assert_called_once()

    def test_optional_endpoint_only_prints_codes(self):
        self.data["endpoint"] = {"state": "missing", "address": "192.0.2.1", "version": "private",
                                 "ownership": "private", "isolation": "private"}
        summary = self.report(0)
        self.assertIn("Optional endpoint missing", summary)
        self.assertNotIn("private", summary)
        self.assertNotIn("192.0.2.1", summary)

    def test_display_only_when_enabled(self):
        self.services["pint-kiosk.service"] = ENABLED
        self.assertIn("[FAIL] Kiosk", self.report(1))
        self.services["pint-display.service"] = ENABLED
        self.assertIn("[PASS] Kiosk", self.report(0))

    def test_rollback_requires_the_running_version_to_match_the_selected_app(self):
        self.version.return_value = "0.6"
        self.assertIn("[FAIL] PiNT API", self.report(1))
        self.data["version"] = "0.6"
        self.assertIn("[PASS] PiNT API", self.report(0))

    def test_ethernet_and_wildcard_listeners_fail(self):
        for other in ("0.0.0.0:5000", "192.0.2.10%eth0:5000", "[::]:5000"):
            self.addresses.append(other)
            summary = self.report(1)
            self.assertIn("[FAIL] Dashboard", summary)
            self.assertNotIn(other, summary)
            self.addresses.pop()
        self.services["pint-web.socket"] = ENABLED
        self.assertIn("[FAIL] Dashboard", self.report(1))

    def test_check_profile_scope_and_listener_separately(self):
        self.profile = "ap\nshared"
        self.file.return_value += "interface=eth0\n"
        self.dhcp = "UNCONN 0 0 0.0.0.0%eth0:67 0.0.0.0:*"
        summary = self.report(1)
        for label in ("Wi-Fi", "DHCP configuration", "DHCP listener"):
            self.assertIn("[FAIL] " + label, summary)

    def test_bad_shape_and_raw_errors_are_not_echoed(self):
        self.data["listeners"] = ["private name"]
        self.data["version"] = "private name"
        summary = self.report(1)
        self.assertIn("[FAIL] LLDP", summary)
        self.assertIn("[FAIL] PiNT", summary)
        self.assertNotIn("private name", summary)
        self.commands.side_effect = subprocess.TimeoutExpired("secret command", 4)
        self.http.return_value.request.side_effect = OSError("private address")
        summary = self.report(1)
        for protected in ("secret command", "private address"):
            self.assertNotIn(protected, summary)

    def test_redirect_and_bad_json_fail_without_further_requests(self):
        self.response.status = 302
        self.assertEqual(check.health(), {})
        self.response.status = 200
        self.response.read.return_value = b"not json"
        self.assertEqual(check.health(), {})
        self.assertEqual(self.http.call_count, 2)
