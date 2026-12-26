"""Exercise release selection, archive staging and local swaps without a Pi or network."""

from contextlib import redirect_stderr, redirect_stdout
import errno
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import signal
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from installer import install, update
from pint import releases


SHA = "3e" * 20
CONFIG = {
    "kiosk/install.sh": b"echo kiosk\n",
    "config/pint.service": b"User=pint-svc\n",
    "installer/install.py": b"raise AssertionError('remote installer executed')\n",
    "installer/check.py": b"local diagnostic\n",
    "installer/admin.html": b"admin\n",
    "requirements.txt": b"Flask==3.1.3\n",
}
APP = {
    "app.py": b"raise AssertionError('app executed as root')\n",
    "pint/__init__.py": b"",
    "pint/VERSION": b"0.7\n",
    "templates/index.html": b"new",
    "static/dashboard.css": b"",
    "static/dashboard.js": b"",
}


def bundle(changes=None, extra=None, sha=SHA):
    stream = io.BytesIO()
    root = f"PiNT-Hardware-{sha}"
    with tarfile.open(fileobj=stream, mode="w:gz", pax_headers={"comment": sha}) as tar:
        folder = tarfile.TarInfo(root)
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        for name, value in {**CONFIG, **APP, **(changes or {})}.items():
            if value is None:
                continue
            item = tarfile.TarInfo(root + "/" + name)
            item.size = len(value)
            tar.addfile(item, io.BytesIO(value))
        if extra:
            tar.addfile(extra)
    return stream.getvalue()


def tag(name, sha=SHA):
    return {"name": name, "commit": {"sha": sha}}


class TagTests(unittest.TestCase):
    def setUp(self):
        self.connection = self.enterContext(patch.object(releases, "HTTPSConnection"))
        self.response = self.connection.return_value.getresponse.return_value
        self.response.status = 200

    def test_stable_tags_across_pages_and_numeric_comparison(self):
        page = [tag("v9.0-rc1"), tag("v0.09"), tag("v0.9"), tag("not-a-tag")] * 25
        pages = [page, [tag("v0.10.1"), tag("v0.10")]]
        self.response.read.side_effect = [json.dumps(items).encode() for items in pages]
        self.assertEqual(releases.check("0.9"), {
            "current": "0.9", "latest": "0.10.1", "available": True})
        self.connection.assert_called_with("api.github.com", timeout=6)
        self.assertEqual(self.connection.return_value.request.call_args.args[:2],
                         ("GET", "/repos/ReeceRRG12/PiNT-Hardware/tags?per_page=100&page=2"))
        self.assertEqual(self.connection.return_value.close.call_count, 2)

    def test_already_current_or_newer(self):
        self.response.read.return_value = json.dumps([tag("v0.6.0")]).encode()
        for version in ("0.6", "0.6.0", "0.7"):
            self.assertFalse(releases.check(version)["available"])

    def test_invalid_tags_or_commits(self):
        for tags in ([], {}, [tag("0.7")], [tag("v0.7", "abcdef")],
                     [tag("v0.7"), tag("v0.7", "f" * 40)]):
            self.response.read.return_value = json.dumps(tags).encode()
            with self.assertRaises(RuntimeError):
                releases.check("0.6")
        self.connection.reset_mock()
        for value in ("main", "v0.7", SHA + "/path", "a" * 39):
            with self.assertRaises(ValueError):
                releases.archive(value)
        self.connection.assert_not_called()

    def test_reject_redirect_oversize_and_offline(self):
        self.response.status = 302
        with self.assertRaisesRegex(RuntimeError, "302"):
            releases.archive(SHA)
        self.connection.assert_called_once_with("codeload.github.com", timeout=6)
        self.assertEqual(self.connection.return_value.request.call_args.args[1],
                         f"/ReeceRRG12/PiNT-Hardware/tar.gz/{SHA}")
        self.response.status = 200
        self.response.read.return_value = b" " * (256 * 1024 + 1)
        with self.assertRaisesRegex(RuntimeError, "size limit"):
            releases.check("0.6")
        self.response.read.side_effect = TimeoutError()
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            releases.check("0.6")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        # The installer and updater both use 022. Pi OS interactive users may have 002.
        self.addCleanup(os.umask, os.umask(0o022))
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve() / "opt/pint"
        self.enterContext(patch.object(update, "PREFIX", self.root))
        self.enterContext(patch.object(install, "PREFIX", self.root))
        self.enterContext(patch.object(install, "SOURCE", self.root / "tools"))
        self.enterContext(patch.object(install, "VERSION", "0.6"))
        self.commands = self.enterContext(patch.object(install, "run", side_effect=self.run_stub))
        self.health = self.enterContext(patch.object(install, "wait_for_monitor"))
        self.remote = self.enterContext(patch.object(releases, "HTTPSConnection",
                                                     side_effect=AssertionError("no network")))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        for name, value in CONFIG.items():
            path = self.root / "tools" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        self.active = self.release("0.6")
        install.point_to(self.active)

    def fake_venv(self, venv):
        python = venv / "bin/python"
        python.parent.mkdir(parents=True)
        python.write_bytes(b"")
        python.chmod(0o755)

    def release(self, version):
        path = self.root / "releases" / f"v{version}-local"
        (path / "pint").mkdir(parents=True)
        (path / "app.py").write_bytes(b"")
        (path / "pint/VERSION").write_text(version)
        (path / ".pint-installed").touch()
        self.fake_venv(path / "venv")
        return path

    def run_stub(self, *command, **kwargs):
        if command[:3] == ("/usr/bin/python3", "-m", "venv"):
            self.fake_venv(command[-1])
        elif command[0] == "runuser":
            self.assertEqual(command[1:4], ("-u", "pint-svc", "--"))
        elif command[1:3] != ("-m", "pip"):
            self.assertEqual(command, ("systemctl", "restart", "pint.service"))

    def perform_install(self, data):
        with (patch.object(releases, "latest", return_value=("0.7", SHA)),
              patch.object(releases, "archive", return_value=data) as fetch):
            update.execute("install", install, releases)
            fetch.assert_called_once_with(SHA)

    def test_full_installer_supplies_standalone_helpers_and_system_baseline(self):
        source = Path(__file__).resolve().parents[1]
        tools = self.root / "tools"
        with (patch.object(install, "SOURCE", source),
              patch.object(install, "PROFILE", self.root / "profile")):
            files, _ = install.render_config(False)
        for path, (data, mode) in files.items():
            if path.is_relative_to(tools):
                install.atomic_write(path, data, mode)
        baseline = {"requirements.txt": (source / "requirements.txt").read_bytes()}
        for directory in ("installer", "config", "kiosk"):
            for path in (source / directory).iterdir():
                if path.is_file() and not path.name.startswith("."):
                    baseline[str(path.relative_to(source))] = path.read_bytes()
        self.assertEqual(update.compatibility_files(tools), baseline)
        with (patch.object(update, "LOCK", self.root / "lock"),
              patch.object(os, "chdir"), patch.object(update, "execute") as execute):
            update.run_locked("check")
        action, local, tags = execute.call_args.args
        self.assertEqual(action, "check")
        self.assertEqual(local.SOURCE, tools)
        self.assertEqual(tags.version_key(local.VERSION), tags.version_key(
            (source / "pint/VERSION").read_text().strip()))
        self.commands.assert_not_called()

    def test_install_pinned_application_then_restore_without_network(self):
        previous = self.release("0.5")
        self.perform_install(bundle())
        current = (self.root / "current").resolve()
        self.assertEqual((current / "pint/VERSION").read_text().strip(), "0.7")
        self.assertTrue((current / ".pint-installed").is_file())
        self.assertFalse((current / "installer").exists())
        self.assertFalse(previous.exists())
        self.assertTrue(self.active.exists())
        self.assertEqual(install.SOURCE, self.root / "tools")
        self.assertFalse(list(self.root.glob(".download-*")))
        self.health.assert_called_once_with("0.7")
        self.commands.reset_mock()
        update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.commands.assert_called_once_with("systemctl", "restart", "pint.service")
        self.health.assert_called_with("0.6")
        self.remote.assert_not_called()

    def test_rollback_stops_endpoint_before_switch(self):
        self.release("0.5")
        (self.root / "tools/config/pint-endpoint.service").touch()
        self.commands.side_effect = None
        update.execute("rollback", install, releases)
        self.assertEqual([call.args for call in self.commands.call_args_list], [
            ("systemctl", "stop", "pint-endpoint.service"), ("systemctl", "restart", "pint.service")])

    def test_check_is_read_only_and_install_refuses_downgrade(self):
        for target in ("0.5", "0.6", "0.6.0"):
            with patch.object(releases, "latest", return_value=(target, SHA)):
                update.execute("check", install, releases)
                update.execute("install", install, releases)
        self.commands.assert_not_called()
        self.remote.assert_not_called()
        self.assertEqual((self.root / "current").resolve(), self.active)

    def test_check_describes_the_full_installer_fallback_before_compatibility_is_known(self):
        with patch.object(releases, "latest", return_value=("0.7", SHA)), redirect_stdout(io.StringIO()) as out:
            update.execute("check", install, releases)
        self.assertIn("pint-update install", out.getvalue())
        self.assertIn("full installer", out.getvalue())
        self.remote.assert_not_called()
        self.commands.assert_not_called()

    def test_require_matching_runtime_and_system_files(self):
        for changes in ({"requirements.txt": b"unexpected\n"}, {"installer/install.py": b"different"},
                        {"config/pint.service": None}, {"config/added": b"new"},
                        {"pint/VERSION": b"0.8"}, {"templates/index.html": None}):
            with self.subTest(changes=changes), self.assertRaises((ValueError, OSError)):
                self.perform_install(bundle(changes))
        self.commands.assert_not_called()
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.assertFalse(list(self.root.glob(".download-*")))

    def test_reject_malformed_archive_wrong_commit_duplicates_and_links(self):
        root = "PiNT-Hardware-" + SHA
        archives = [bundle(sha="a" * 40), bundle()[:-15]]
        for name in (root + "/../../escape", "/outside", root + "/app.py", "other/project"):
            archives.append(bundle(extra=tarfile.TarInfo(name)))
        for kind in (tarfile.LNKTYPE, tarfile.SYMTYPE, tarfile.FIFOTYPE):
            link = tarfile.TarInfo(root + "/static/linked")
            link.type = kind
            link.linkname = "app.py"
            archives.append(bundle(extra=link))
        for payload in archives:
            with self.assertRaises((ValueError, EOFError, OSError, tarfile.TarError)):
                self.perform_install(payload)
        with patch.object(update, "MAX_TAR", 500), self.assertRaisesRegex(ValueError, "too large"):
            self.perform_install(bundle())
        self.assertFalse((self.root / "escape").exists())
        self.commands.assert_not_called()

    def test_failure_after_swap_restores_current_and_keeps_prior_build(self):
        previous = self.release("0.5")
        self.health.side_effect = [RuntimeError("health failed"), None]
        with self.assertRaisesRegex(RuntimeError, "health failed"):
            self.perform_install(bundle())
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.assertEqual(set(self.active.parent.iterdir()), {previous, self.active})
        self.assertEqual(self.health.call_args_list, [call("0.7"), call("0.6")])

    def test_closed_terminal_does_not_leave_a_third_build(self):
        previous = self.release("0.5")
        terminal = Mock()

        def disconnect(_version):
            terminal.write.side_effect = OSError(errno.EIO, "Input/output error")

        def prune(path, *args, **kwargs):
            if path == previous:
                self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
            remove(path, *args, **kwargs)

        remove, handler = shutil.rmtree, signal.getsignal(signal.SIGHUP)
        self.health.side_effect = disconnect
        with redirect_stdout(terminal), patch("shutil.rmtree", side_effect=prune):
            self.perform_install(bundle())
        current = (self.root / "current").resolve()
        self.assertEqual(set(current.parent.iterdir()), {current, self.active})
        self.assertEqual(signal.getsignal(signal.SIGHUP), handler)
        update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), self.active)

    def test_closed_terminal_does_not_hide_a_failed_update(self):
        terminal = Mock()

        def disconnect(_version):
            terminal.write.side_effect = OSError(errno.EIO, "Input/output error")
            self.health.side_effect = None
            raise RuntimeError("health failed")

        self.health.side_effect = disconnect
        with redirect_stdout(terminal), redirect_stderr(terminal):
            with self.assertRaisesRegex(RuntimeError, "health failed"):
                self.perform_install(bundle())
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.assertEqual(list(self.active.parent.iterdir()), [self.active])

    def test_rollback_failure_and_retry_offline(self):
        old = self.release("0.5")
        self.health.side_effect = [RuntimeError("unhealthy"), None, None]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), self.active)
        update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), old)
        self.assertEqual(self.health.call_args_list, [call("0.5"), call("0.6"), call("0.5")])
        self.remote.assert_not_called()

    def test_legacy_rollback_without_a_version_file(self):
        old = self.release("0.4")
        (old / "pint/VERSION").unlink()
        update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), old)
        self.health.assert_called_once_with("0.4")
        self.remote.assert_not_called()

    def test_service_restart_failure_restores_the_original_link(self):
        self.release("0.5")
        self.commands.side_effect = [OSError("restart failed"), None]
        with self.assertRaisesRegex(OSError, "restart failed"):
            update.execute("rollback", install, releases)
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.health.assert_called_once_with("0.6")
        self.assertEqual(self.commands.call_count, 2)

    def test_shared_installer_lock_prevents_concurrent_changes(self):
        lock_path = self.root / "install.lock"
        (self.root / "tools/pint").mkdir()
        with patch.object(update, "LOCK", lock_path), open(lock_path, "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(SystemExit, "in progress"):
                update.run_locked("rollback")
        self.assertEqual((self.root / "current").resolve(), self.active)
        self.commands.assert_not_called()

    def test_refuse_application_link_outside_the_release_tree(self):
        install.point_to(self.root / "v0.6-unmanaged")
        with self.assertRaisesRegex(ValueError, "release path"):
            update.execute("install", install, releases)
        self.remote.assert_not_called()
        self.commands.assert_not_called()

    def test_never_select_unmarked_unsafe_or_ambiguous_releases(self):
        with self.assertRaises(ValueError):
            update.execute("rollback", install, releases)
        bad = self.release("0.5")
        marker = bad / ".pint-installed"
        marker.unlink()
        with self.assertRaises(ValueError):
            update.execute("rollback", install, releases)
        marker.symlink_to(self.active / ".pint-installed")
        with self.assertRaises(ValueError):
            update.execute("rollback", install, releases)
        marker.unlink()
        marker.touch()
        bad.chmod(0o777)
        with self.assertRaises(ValueError):
            update.execute("rollback", install, releases)
        bad.chmod(0o755)
        self.release("0.4")
        with self.assertRaises(ValueError):
            update.execute("rollback", install, releases)
        self.commands.assert_not_called()
        self.remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
