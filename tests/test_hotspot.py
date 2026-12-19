"""Verify private hotspot changes with temporary profiles and no real Wi-Fi or root."""
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from installer import hotspot, install


class PasswordTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.root / "pint-hotspot.nmconnection"
        self.enterContext(patch.object(install, "PROFILE", self.profile))
        self.run = self.enterContext(patch.object(install, "run", return_value=Mock(returncode=0)))
        self.ready = self.enterContext(patch.object(install, "wait_for_hotspot"))
        files, self.old = install.render_config(False)
        install.atomic_write(self.profile, *files[self.profile])
        self.before = self.profile.read_bytes()
        self.new = "Pint Test-0123!"

    def test_only_psk_changes_and_updates_preserve_it(self):
        self.assertTrue(hotspot.rotate(self.new))
        self.assertEqual(self.before.replace(self.old.encode(), self.new.encode()), self.profile.read_bytes())
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)
        self.assertEqual(install.render_config(True)[1], self.new)
        self.ready.assert_called_once()
        commands = str(self.run.call_args_list)
        for excluded in (self.old, self.new, "eth0", "pint.service", "sudo", "reboot"):
            self.assertNotIn(excluded, commands)
        self.run.assert_any_call("systemctl", "start", "pint-hotspot.service", capture=True)

    def test_unmodified_key_does_not_disconnect(self):
        self.assertFalse(hotspot.rotate(self.old))
        self.ready.assert_called_once()
        self.run.assert_not_called()

    def test_failed_restart_restores_file_and_restarts_with_old_key(self):
        self.ready.side_effect = [RuntimeError("DHCP unavailable"), None]
        with self.assertRaises(RuntimeError):
            hotspot.rotate(self.new)
        self.assertEqual(self.profile.read_bytes(), self.before)
        self.assertEqual(self.ready.call_count, 2)

    def test_failed_disconnect_is_not_silently_ignored(self):
        self.run.return_value.returncode = 10
        with patch.object(install, "output", return_value="pint-hotspot"), self.assertRaises(RuntimeError):
            hotspot.restart()
        self.ready.assert_not_called()

    def test_unsafe_input_and_profiles_rejected(self):
        for value in ("too short", " " + self.new, self.new + " ", "aa  bb cc dd ee",
                      "a"*64, "hello\npsk=bad", "bad\\s escaping", None):
            with self.assertRaises(ValueError):
                hotspot.rotate(value)
        self.profile.chmod(0o644)
        with self.assertRaises(ValueError):
            hotspot.rotate(self.new)
        self.profile.chmod(0o600)
        with self.profile.open("a") as writer:
            writer.write("psk=another-secret\n")
        with self.assertRaises(ValueError):
            hotspot.rotate(self.new)
        self.run.assert_not_called()


class FormTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(token="temporary", used=False, deadline=float("inf"),
                                      apply=Mock(return_value=200))

    def post(self, body=b"test only value", path="/password", **overrides):
        view = object.__new__(hotspot.Form)
        view.rfile = BytesIO(body)
        view.server, view.path = self.server, path
        view.headers = hotspot.Form.MessageClass()
        headers = {"Content-Length": str(len(body)), "Content-Type": "text/plain",
                   "Origin": hotspot.ORIGIN, "Host": hotspot.HOST, "X-PiNT-Session": self.server.token}
        headers.update(overrides)
        for name, value in headers.items():
            view.headers[name] = value
        view.reply = Mock()
        view.do_POST()
        return view.reply.call_args.args[0]

    def test_rejects_other_origins_missing_token_and_unexpected_endpoints(self):
        for headers in ({"Origin": "http://192.168.50.1:5000"}, {"Host": "foreign.test"},
                        {"X-PiNT-Session": ""}, {"X-PiNT-Session": "wrong"}, {"path": "/admin"}):
            self.assertEqual(self.post(**headers), 403)
        for headers in ({"Content-Type": "application/json"}, {"Content-Length": "99999"},
                        {"Transfer-Encoding": "chunked"}, {"body": b"invalid\nprofile"}):
            self.assertEqual(self.post(**headers), 400)
        self.server.apply.assert_not_called()

    def test_expired_or_replayed_request_never_changes_password(self):
        self.server.deadline = 0
        self.assertEqual(self.post(), 410)
        self.server.deadline = float("inf")
        self.assertEqual(self.post(), 200)
        self.assertEqual(self.post(), 410)
        self.server.apply.assert_called_once_with(b"test only value")
