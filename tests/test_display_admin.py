"""Private display settings with in-memory requests and a stubbed installer."""

from contextlib import redirect_stdout
import fcntl
from io import BytesIO, StringIO
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, MagicMock, Mock, call, patch

from installer import display, hotspot


class DisplayFormTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(token="one-use", used=False, deadline=float("inf"),
                                      apply=Mock(return_value=202))
        self.enterContext(patch.object(hotspot, "ASSETS", Path(hotspot.__file__).parent))

    def request(self, path, data=None, form=display.Form, **headers):
        view = object.__new__(form)
        view.path, view.server = path, self.server
        view.headers = form.MessageClass()
        fields = {"Host": hotspot.HOST}
        if data is not None:
            view.rfile = BytesIO(data)
            fields.update({"Content-Length": str(len(data)), "Content-Type": "text/plain",
                           "Origin": hotspot.ORIGIN, "X-PiNT-Session": self.server.token})
        fields.update(headers)
        for name, value in fields.items():
            if value is not None:
                view.headers[name] = value
        view.reply = Mock()
        if data is None:
            view.do_GET()
        else:
            view.do_POST()
        return view.reply.call_args.args

    def test_serves_only_the_display_assets(self):
        for route, name in (("/", "admin-display.html"), ("/admin-display.js", "admin-display.js"),
                            ("/admin.css", "admin.css")):
            code, data, _ = self.request(route)
            self.assertEqual(code, 200)
            self.assertEqual(data, (hotspot.ASSETS / name).read_bytes())
        for path in ("/admin.js", "/password", "/display", "/../admin.html", "/?mode=kiosk"):
            self.assertEqual(self.request(path), (404,))
        self.assertEqual(self.request("/", Host="foreign.test"), (404,))
        self.assertEqual(self.request("/admin-display.js", form=hotspot.Form), (404,))
        self.server.apply.assert_not_called()

    def test_sessions_cannot_cross_between_actions(self):
        for path in ("/password", "/display?mode=kiosk", "/display/"):
            self.assertEqual(self.request(path, b"kiosk"), (403,))
        self.assertEqual(self.request("/display", b"headless", form=hotspot.Form), (403,))
        for headers in ({"Host": "foreign.test"}, {"Origin": "http://192.168.50.1:5000"},
                        {"X-PiNT-Session": None}, {"X-PiNT-Session": "wrong"}):
            self.assertEqual(self.request("/display", b"kiosk", **headers), (403,))
        self.server.apply.assert_not_called()

    def test_only_exact_plain_text_mode_values(self):
        for value in (b"check", b"KIOSK", b"kiosk ", b"headless\n", b"kiosk;id", b"\xffiosk",
                      b"{}", b"", b"new password"):
            self.assertEqual(self.request("/display", value), (400,))
        for headers in ({"Content-Length": "8"}, {"Content-Length": "999"}, {"Content-Type": None},
                        {"Content-Type": "application/json"}, {"Transfer-Encoding": "chunked"}):
            self.assertEqual(self.request("/display", b"kiosk", **headers), (400,))
        self.server.apply.assert_not_called()
        self.assertEqual(self.request("/display", b"headless"), (202,))
        self.server.apply.assert_called_once_with(b"headless")

    def test_expired_and_used_tokens_are_rejected(self):
        self.server.deadline = 0
        self.assertEqual(self.request("/display", b"kiosk"), (410,))
        self.server.deadline = float("inf")
        self.assertEqual(self.request("/display", b"kiosk"), (202,))
        self.assertEqual(self.request("/display", b"headless"), (410,))
        self.server.apply.assert_called_once_with(b"kiosk")

    def test_http_child_drops_privileges_before_serving_on_loopback(self):
        parent, child = MagicMock(), MagicMock()
        identity = Mock()
        with (patch.object(hotspot, "HTTPServer") as http,
              patch.object(hotspot.socket, "socketpair", return_value=(parent, child)),
              patch.object(hotspot, "serve", identity.serve),
              patch.object(hotspot, "os", identity),
              patch.object(hotspot.sys.stdout, "isatty", return_value=True),
              patch.object(hotspot.time, "monotonic", return_value=100),
              patch.object(hotspot.secrets, "token_urlsafe", return_value="one-use")):
            identity.environ = {"SUDO_UID": "1000", "SUDO_GID": "1001"}
            identity.geteuid.return_value = 0
            identity.fork.return_value = 0
            operation = Mock()
            with self.assertRaises(SystemExit) as result:
                hotspot.private_session("pint-display", display.Form, operation)
            self.assertEqual(result.exception.code, 0)
            http.assert_called_once_with(("127.0.0.1", 8765), display.Form)
            parent.close.assert_called_once()
            identity.assert_has_calls([call.setgroups([]), call.setgid(1001), call.setuid(1000),
                                       call.serve(http.return_value.__enter__.return_value, "one-use", ANY, 400)])
            operation.assert_not_called()


class DisplayCommandTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.kiosk = self.root / "tools/kiosk"
        self.kiosk.mkdir(parents=True)
        self.kiosk.parent.chmod(0o755)
        self.kiosk.chmod(0o755)
        self.script = self.kiosk / "install.sh"
        self.script.write_text("# simulated installer")
        self.script.chmod(0o644)
        self.enterContext(patch.object(display, "KIOSK", self.kiosk))
        self.enterContext(patch.object(hotspot, "LOCK", self.root / "install.lock"))
        self.run = self.enterContext(patch.object(display.subprocess, "run"))
        self.run.return_value.returncode = 0

    def submit(self, body, deadline=float("inf")):
        channel = Mock()
        channel.recv.return_value = body
        code = hotspot.apply_once(channel, display.Form, display.change_mode, deadline)
        channel.recv.assert_called_once_with(64)
        channel.sendall.assert_called_once_with(str(code).encode())
        return code

    def test_parent_rechecks_mode_and_expiry_and_uses_the_install_lock(self):
        for data in (b"\xff", b"check", b"KIOSK", b"headless\n", b"../../install.sh", b"some password"):
            self.assertEqual(self.submit(data), 400)
        self.assertEqual(self.submit(b"kiosk", deadline=0), 410)
        with hotspot.LOCK.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.submit(b"headless"), 409)
        self.run.assert_not_called()

    def test_password_parent_retains_its_own_validation_and_response_codes(self):
        channel = Mock()
        with (patch.object(hotspot, "rotate", side_effect=[False, True]) as rotate,
              patch.object(hotspot.signal, "signal")):
            for data, expected in ((b"kiosk", 400), (b"valid password", 204), (b"updated password", 200)):
                channel.recv.return_value = data
                status = hotspot.apply_once(channel, hotspot.Form, hotspot.change_password, float("inf"))
                self.assertEqual(status, expected)
            self.assertEqual(rotate.call_args_list, [call("valid password"), call("updated password")])
        self.run.assert_not_called()

    def test_parent_runs_only_the_installed_script_and_returns_only_status(self):
        with patch.dict(os.environ, {"BASH_ENV": "untrusted", "PATH": "."}):
            for mode, exit_code, status in (("headless", 0, 200), ("kiosk", 10, 202), ("kiosk", 1, 500)):
                self.run.return_value.returncode = exit_code
                self.assertEqual(self.submit(mode.encode()), status)
                self.run.assert_called_once_with(
                    ["/bin/bash", str(self.script), mode], cwd=self.kiosk,
                    env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
                         "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"},
                    stdin=subprocess.DEVNULL, umask=0o022,
                )
                self.run.reset_mock()
        self.run.side_effect = OSError("private details")
        self.assertEqual(self.submit(b"kiosk"), 500)

    def test_parent_rejects_unsafe_installed_code(self):
        self.script.chmod(0o666)
        self.assertEqual(self.submit(b"kiosk"), 500)
        self.script.chmod(0o644)
        (self.kiosk / "boot_config.py").symlink_to(self.script)
        self.assertEqual(self.submit(b"kiosk"), 500)
        self.run.assert_not_called()

    @patch("installer.hotspot.private_session", return_value=200)
    @patch("installer.display.os.geteuid", return_value=0)
    def test_cli_forms_and_direct_commands_use_the_same_locked_operation(self, uid, session):
        with patch.object(hotspot, "apply_locked", side_effect=[202, 200]) as apply:
            with redirect_stdout(StringIO()) as terminal:
                display.main(["kiosk"])
                self.assertIn("Reboot when ready", terminal.getvalue())
                apply.assert_called_once_with(display.Form, display.change_mode, "kiosk")
                display.main(["headless"])
                apply.assert_called_with(display.Form, display.change_mode, "headless")
                session.assert_not_called()
                display.main([])
                session.assert_called_once_with("pint-display", display.Form, display.change_mode)
            for args in (["check"], ["kiosk", "headless"], ["bad mode"]):
                with self.assertRaises(SystemExit):
                    display.main(args)
            uid.return_value = 1000
            with self.assertRaises(SystemExit):
                display.main(["headless"])
            self.assertEqual(apply.call_count, 2)
            self.run.assert_not_called()
