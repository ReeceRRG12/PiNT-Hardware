"""No systemd or firewall commands. Only the last class uses literal loopback."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

from installer import flow, flow_local as local, flow_server as server, flow_service as service


ADDRESS = "192.0.2.14"


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local, "RUN", root))
        self.enterContext(patch.object(flow, "LOCK", root / "lock"))
        self.binding = dict(state="ready", address=ADDRESS, iface="enx7", carrier=3,
                            instance="demo", generation=4, primary=ADDRESS, prefix=24, index=2)
        info = dict(path="/usr/bin/iperf3", state="ready", version="3.12", bitrate_limit=True, one_off=True)
        self.request = dict(mode="standard", binding=self.binding, engine=info, limit=True, seconds=10,
                            stamp=time.monotonic(), one_off=False)
        self.observe = self.enterContext(patch.object(local, "observe", return_value=(self.binding, {})))
        self.enterContext(patch.object(service.flow_engine, "engines", return_value={"standard": info}))
        self.sockets = self.enterContext(patch.object(server, "sockets", return_value=[]))
        self.guard = self.enterContext(patch.object(service, "flow_guard"))
        self.guard.verified.return_value = True
        self.backend = self.enterContext(patch.object(server, "Standard"))
        self.child = self.backend.return_value
        self.child.pid = 123
        self.child.poll.return_value = None
        self.child.ready.return_value = True
        self.notify = self.enterContext(patch.object(service, "notify"))
        self.cancel = Event()
        self.notify.side_effect = self.cancel.set

    def execute(self):
        return service.supervise(self.request, self.cancel)["state"]

    def test_explicit_stop_and_crash_cleanup(self):
        self.assertEqual(self.execute(), "interrupted")
        self.notify.assert_called_once()
        self.child.stop.assert_called_once()
        local.publish(self.binding, "listening")
        service.cleanup()
        self.guard.remove.assert_called_once()
        self.assertEqual(local.read("status.json")["state"], "interrupted")

    def test_no_replay_after_restart(self):
        local.write("request", self.request)
        self.assertEqual(service.consume(), self.request)
        with self.assertRaises(FileNotFoundError):
            service.consume()
        local.write("request", dict(self.request, stamp=time.monotonic() - 11))
        with self.assertRaises(ValueError):
            service.consume()
        self.backend.assert_not_called()

    def test_preflight_checks_both_protocols_and_never_stops_a_stranger(self):
        for proto in ("udp", "tcp", "tcp6"):
            self.sockets.return_value = [(proto, "00000000", "123")]
            self.assertEqual(self.execute(), "failed")
            self.assertIn("busy", local.read("status.json")["warning"])
        self.backend.assert_not_called()
        self.child.stop.assert_not_called()
        self.guard.install.assert_not_called()

    def test_failed_isolation(self):
        self.guard.verified.return_value = False
        self.assertEqual(self.execute(), "failed")
        self.backend.assert_not_called()
        self.guard.verified.side_effect = [True, True, False]
        self.notify.side_effect = None
        with patch.object(self.cancel, "wait"):
            self.assertEqual(self.execute(), "interrupted")
        self.child.stop.assert_called_once()

    def test_exit_and_one_off(self):
        self.child.poll.return_value = 1
        self.assertEqual(self.execute(), "failed")
        self.notify.assert_not_called()
        self.request["one_off"] = True
        self.notify.side_effect = None
        self.child.poll.side_effect = [None, 0]
        with patch.object(self.cancel, "wait"):
            self.assertEqual(self.execute(), "off")
        self.notify.assert_called_once()

    def test_listener_reopening_between_tests_keeps_the_lease(self):
        self.notify.side_effect = None
        self.child.ready.side_effect = [True, False, False, True]
        self.child.poll.side_effect = [None] * 4 + [1]
        with patch.object(self.cancel, "wait"):
            self.assertEqual(self.execute(), "failed")  # Only the later engine exit ends it.
        self.assertEqual(self.child.ready.call_count, 4)
        self.notify.assert_called_once()

    def test_one_off_exit_after_its_listener_closes_is_normal(self):
        self.request["one_off"] = True
        self.notify.side_effect = None
        self.child.ready.side_effect = [True, False]
        self.child.poll.side_effect = [None, None, 0]
        with patch.object(self.cancel, "wait"):
            self.assertEqual(self.execute(), "off")

    def test_a_listener_that_stays_lost_ends_the_lease(self):
        self.notify.side_effect = None
        self.child.ready.side_effect = lambda: self.child.ready.call_count == 1
        with patch.object(self.cancel, "wait"), patch.object(service, "LISTENER_GAP_SECONDS", 0.05):
            self.assertEqual(self.execute(), "interrupted")
        self.assertIn("listener ownership", local.read("status.json")["warning"])
        self.child.stop.assert_called_once()

    def test_changed_context_and_lost_address(self):
        for key, value in (("state", "waiting"), ("carrier", 5), ("generation", 9),
                           ("address", "192.0.2.15"), ("instance", "restarted")):
            self.observe.side_effect = [(self.binding, {})] * 2 + [(dict(self.binding, **{key:value}), {})]
            self.assertEqual(self.execute(), "interrupted")
        self.notify.assert_not_called()
        self.assertEqual(self.child.stop.call_count, 5)

    def test_concurrent_start_and_heavy_consent(self):
        with patch("os.geteuid", return_value=0), patch.object(flow, "running", return_value=False), \
                patch("builtins.input", return_value="START"), patch.object(flow, "control") as run, \
                redirect_stdout(StringIO()):
            args = ["start", "--address", ADDRESS]
            with self.assertRaisesRegex(SystemExit, "Cancelled"):
                flow.main(args + ["--heavy"])
            with flow.LOCK.open("a") as other:
                flow.fcntl.flock(other, flow.fcntl.LOCK_EX)
                with self.assertRaisesRegex(SystemExit, "Another"):
                    flow.main(args)
            run.assert_not_called()

    def test_socket_inode_address_uid_and_privilege(self):
        proc = local.RUN / "proc"
        pid = proc / "123"
        (pid / "fd").mkdir(parents=True)
        (pid / "fd/5").symlink_to("socket:[71]")
        status = "Uid: 500 500 500 500\nCapEff: 0\nCapAmb: 0\nCapInh: 0\nCapPrm: 0\nNoNewPrivs: 1"
        (pid / "status").write_text(status)
        with patch.object(server, "PROC", proc):
            self.sockets.return_value = [("tcp", "0E0200C0", "71")]
            self.assertTrue(server.owned(123, ADDRESS, 500))
            self.assertFalse(server.owned(123, ADDRESS, 0))
            self.assertFalse(server.owned(123, "192.0.2.17", 500))
            (pid / "status").write_text(status.replace("CapEff: 0", "CapEff: 2000"))
            self.assertFalse(server.owned(123, ADDRESS, 500))
            (pid / "status").write_text(status)
            self.sockets.return_value = [("tcp", "0E0200C0", "72")]
            self.assertFalse(server.owned(123, ADDRESS, 500))


class LoopbackTests(unittest.TestCase):
    def test_busy_expiry_and_explicit_stop_leave_unrelated_socket(self):
        for stop in (False, True):
            with self.subTest(stop=stop):
                self.busy_session(stop)

    def busy_session(self, stop):
        # A fictional listener holds one connection. No traffic engine or field bypass.
        program = """import socket, time
with socket.socket() as s:
    s.bind(('127.0.0.1', 0))
    s.listen()
    print(s.getsockname()[1], flush=True)
    s.settimeout(3)
    c, _ = s.accept()
    time.sleep(3)
"""
        with tempfile.TemporaryDirectory() as directory, patch.object(local, "RUN", Path(directory)), \
                subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE) as child, \
                socket.socket() as unrelated:
            unrelated.bind(("127.0.0.1", 0))
            unrelated.listen()
            port = int(child.stdout.readline())
            backend = object.__new__(server.Standard)
            backend.child = child
            backend.ready = Mock(return_value=True)
            binding = dict(address=ADDRESS)
            with socket.create_connection(("127.0.0.1", port), timeout=1), \
                    patch.object(server, "Standard", return_value=backend), \
                    patch.object(local, "observe", return_value=(binding, {})), \
                    patch.object(service, "flow_guard") as guard, patch.object(service, "notify") as ready:
                guard.verified.return_value = True
                cancelled = Event()
                if stop:
                    ready.side_effect = cancelled.set
                state, _ = service.serve(dict(binding=binding, one_off=False, limit=True),
                                         dict(mode="standard", deadline=time.monotonic() + 0.25), cancelled)
                self.assertEqual(state, "interrupted" if stop else "expired")
                self.assertIsNotNone(child.poll())
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", port), timeout=0.3)
            with socket.create_connection(unrelated.getsockname(), timeout=0.3):
                pass

    @unittest.skipUnless(Path("/usr/bin/iperf3").is_file() and os.geteuid() != 0,
                         "requires system iPerf3 as a non-root user")
    def test_real_iperf3_one_off(self):
        host = "127.0.0.1"
        path = "/usr/bin/iperf3"
        for options in ([], ["-R"], ["-u"]):
            with socket.socket() as chosen:
                chosen.bind((host, 0))
                port = chosen.getsockname()[1]
            argv = server.arguments(dict(path=path), host, port, True, False)
            with subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
                try:
                    time.sleep(0.2)
                    self.assertIsNone(child.poll())
                    subprocess.run([path, "-c", host, "-4", "-B", host, "-p", str(port), "-t", "1",
                                    "-b", "1M", *options], check=True, timeout=5, capture_output=True)
                    self.assertEqual(child.wait(timeout=3), 0)
                finally:
                    if child.poll() is None:
                        child.kill()
