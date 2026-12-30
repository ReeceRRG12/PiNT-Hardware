"""Exercise the real release files and SSH bundle, without sudo or network access."""

import configparser
from contextlib import redirect_stderr, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from installer import install as setup, update


class InstallerTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        locations = dict(PREFIX="opt/pint", PROFILE="etc/nm/pint-hotspot.nmconnection",
                         NM_CONF="etc/nm/conf.d/90-pint.conf",
                         ARP_CONF="proc/sys/net/ipv4/conf/all",
                         ENV="etc/pint/pint.env", SYSTEMD="etc/systemd/system",
                         BACKUPS="var/backups/pint", CHECK="usr/local/bin/pint-check", ADMIN="usr/local/sbin")
        for name, item in locations.items():
            self.override(name, self.root / item)
        setup.ARP_CONF.mkdir(parents=True)
        self.ignore = setup.ARP_CONF / "arp_ignore"
        self.announce = setup.ARP_CONF / "arp_announce"
        self.ignore.write_text("2\n")
        self.announce.write_text("1\n")
        self.run = self.override("run", Mock())
        self.ready = self.override("wait_for_monitor", Mock())
        self.hotspot = self.override("wait_for_hotspot", Mock())
        self.override("output", Mock(return_value="inet 192.168.50.1/24 brd 192.168.50.255"))

    def override(self, name, value):
        change = patch.object(setup, name, value)
        self.addCleanup(change.stop)
        return change.start()

    def test_staged_release_is_complete_before_switch(self):
        build = setup.stage_release()
        for name in ("app.py", "requirements.txt", "templates/index.html", "pint/VERSION", "pint/dhcp.py",
                     "pint/network.py", "pint/discovery.py", "static/dashboard.js", "static/dashboard.css",
                     "static/pint-hardware.svg", "static/pint-hardware.png"):
            self.assertEqual((build / name).read_bytes(), (setup.SOURCE / name).read_bytes())
            self.assertEqual((build / name).stat().st_mode & 0o777, 0o644)
        self.assertFalse((setup.PREFIX / "current").exists())
        self.assertNotIn(".git", [item.name for item in build.iterdir()])

    def test_venv_failure_preserves_existing_release(self):
        old = setup.stage_release()
        setup.point_to(old)
        self.run.side_effect = RuntimeError("pip unavailable")
        with self.assertRaises(RuntimeError):
            setup.stage_release()
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.assertEqual(list(old.parent.iterdir()), [old])

    def test_new_password_uses_three_lowercase_groups_with_single_spaces(self):
        with patch.object(setup.secrets, "choice", side_effect=lambda pool: pool[0]) as choice:
            files, password = setup.render_config(False)
        self.assertEqual(choice.call_count, 15)
        self.assertEqual(password, "babab babab babab")
        self.assertIn("psk=" + password, files[setup.PROFILE][0].splitlines())
        self.assertEqual(files[setup.PROFILE][1], 0o600)

    def test_existing_mixed_case_password_is_not_rotated(self):
        previous = "aB_12Z-34Wyx9fLP2Z-n"
        setup.atomic_write(setup.PROFILE, f"[wifi-security]\npsk={previous}\n", 0o600)
        with patch.object(setup, "hotspot_password", side_effect=AssertionError):
            files, password = setup.render_config(False)
        self.assertEqual(password, previous)
        self.assertIn("psk=" + previous, files[setup.PROFILE][0].splitlines())

    def test_invalid_spacing_does_not_silently_replace_a_password(self):
        for value in ("extra  space heree", " extra space heree", "extra space heree "):
            setup.atomic_write(setup.PROFILE, f"psk={value}\n", 0o600)
            with self.assertRaisesRegex(ValueError, "Unexpected hotspot password"):
                setup.render_config(False)

    def test_rerun_preserves_credentials_and_limits_release_history(self):
        initial, secret = setup.render_config(False)
        self.assertGreaterEqual(len(secret), 16)
        self.assertNotIn("@PASSWORD@", initial[setup.PROFILE][0])
        self.assertIn("method=manual", initial[setup.PROFILE][0])
        self.assertNotIn("shared", initial[setup.PROFILE][0])
        first = setup.stage_release()
        setup.activate(first, initial)
        self.assertEqual(setup.PROFILE.stat().st_mode & 0o777, 0o600)
        self.assertEqual(setup.CHECK.stat().st_mode & 0o777, 0o755)
        for tool in ("pint-hotspot", "pint-update", "pint-display", "pint-flow"):
            self.assertEqual((setup.ADMIN / tool).stat().st_mode & 0o777, 0o755)
        for asset in ("installer/install.py", "installer/admin.html", "installer/admin-display.html",
                      "installer/admin-display.js", "installer/display.py", "kiosk/install.sh", "kiosk/start-browser",
                      "pint/releases.py",
                      "pint/VERSION", "config/pint.service", "requirements.txt"):
            self.assertEqual((setup.PREFIX / "tools" / asset).read_bytes(), (setup.SOURCE / asset).read_bytes())
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=0\n")
        self.assertEqual(setup.render_config(False), (initial, secret))
        second = setup.stage_release()
        setup.activate(second, setup.render_config(True)[0])
        third = setup.stage_release()
        setup.activate(third, setup.render_config(True)[0])
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=1\n")
        self.assertEqual((setup.BACKUPS / second.name / "pint.env").read_text(), "PINT_ACTIVE=0\n")
        self.assertEqual((setup.PREFIX / "current").resolve(), third)
        self.assertEqual(set(third.parent.iterdir()), {second, third})
        self.assertNotIn(secret, str(self.run.call_args_list))
        self.run.assert_any_call("systemctl", "enable", *setup.UNITS)
        self.run.assert_any_call("systemctl", "stop", "pint-endpoint.service")
        self.assertNotIn("pint-endpoint.service", setup.UNITS)
        self.assertEqual(self.ready.call_count, 3)
        self.assertEqual(self.hotspot.call_count, 3)

    def test_failed_first_start_removes_new_configuration(self):
        files, _ = setup.render_config(False)
        self.ready.side_effect = RuntimeError("listener failed")
        with redirect_stderr(io.StringIO()), self.assertRaises(RuntimeError):
            setup.activate(setup.stage_release(), files)
        self.assertFalse((setup.PREFIX / "current").is_symlink())
        self.assertFalse(any(path.exists() for path in files))
        self.run.assert_any_call("systemctl", "disable", "--now", *setup.UNITS, check=False)

    def test_failed_upgrade_restores_previous_app_and_configuration(self):
        initial, secret = setup.render_config(False)
        old = setup.stage_release()
        setup.activate(old, initial)
        self.ready.side_effect = [RuntimeError("capture failed"), None]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "capture failed"):
            setup.activate(setup.stage_release(), setup.render_config(True)[0])
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        for path, (content, _) in initial.items():
            self.assertEqual(path.read_text(), content)
        self.assertEqual(self.ready.call_count, 3)

    def test_out_of_space_mid_switch_restores_files_without_writing_new_copies(self):
        first = setup.stage_release()
        setup.activate(first, setup.render_config(False)[0])
        tools = setup.PREFIX / "tools/installer"
        changed = [tools / name for name in ("install.py", "update.py")]
        original = {p: p.read_bytes() for p in changed}
        files = setup.render_config(True)[0]
        for path in changed:
            del files[path]
            files[path] = ("# replacement\n", 0o644)
        write = setup.atomic_write
        full = False

        def fill_disk(path, *args):
            nonlocal full
            if path == changed[1]:
                full = True
            if full and path.is_relative_to(tools):
                raise OSError(errno.ENOSPC, "disk full")
            write(path, *args)

        with patch.object(setup, "atomic_write", fill_disk), redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()), self.assertRaises(OSError) as failure:
            setup.activate(setup.stage_release(), files)
        self.assertEqual(failure.exception.errno, errno.ENOSPC)
        self.assertTrue(full)
        self.assertEqual({p: p.read_bytes() for p in changed}, original)
        self.assertEqual((setup.PREFIX / "current").resolve(), first)
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=0\n")

    def test_interrupted_first_install_can_retry_after_profile_write(self):
        release = setup.stage_release()
        write = setup.atomic_write

        def cut(path, *args):
            write(path, *args)
            if path == setup.PROFILE:
                raise InterruptedError("power lost")

        with patch.object(setup, "atomic_write", cut), patch.object(setup, "rollback", side_effect=SystemExit), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            setup.activate(release, setup.render_config(False)[0])
        self.assertTrue(setup.PROFILE.exists())
        setup.recover_install()
        self.simulate_pi("bookworm")
        with redirect_stdout(io.StringIO()):
            setup.install(setup.arguments(["--headless"]))
        self.assertTrue((setup.PREFIX / "current/.pint-installed").exists())
        self.assertFalse(release.exists())

    def test_interrupted_upgrade_preserves_old_settings_and_rollback_target(self):
        old = setup.stage_release()
        setup.activate(old, setup.render_config(True)[0])
        candidate = setup.stage_release()
        with patch.object(setup, "start_services", side_effect=InterruptedError), \
                patch.object(setup, "rollback", side_effect=SystemExit), redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            setup.activate(candidate, setup.render_config(False)[0])
        self.assertEqual((setup.PREFIX / "current").resolve(), candidate)
        setup.recover_install()
        self.simulate_pi("trixie")
        with redirect_stdout(io.StringIO()):
            setup.install(setup.arguments(["--headless"]))
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=1\n")
        self.assertFalse(candidate.exists())
        self.assertTrue((old / ".pint-installed").is_file())

    def install_headless(self):
        """Run the whole installer as its command line does and return what it printed."""
        self.simulate_pi("bookworm")
        # Root is simulated, but the recovery record belongs to the user running the tests.
        setup.os.geteuid = lambda: 0 if sys._getframe(1).f_code.co_name == "preflight" else os.getuid()
        with redirect_stdout(io.StringIO()) as shown, redirect_stderr(shown):
            try:
                setup.install(setup.arguments(["--headless"]))
            except RuntimeError as exc:
                return shown.getvalue() + str(exc)
        return shown.getvalue()

    def older_build(self, name, current=False):
        build = setup.PREFIX / "releases" / name
        build.mkdir(parents=True)
        (build / ".pint-installed").touch()
        if current:
            setup.point_to(build)
        return build

    def interrupt_switch(self):
        """Lose power after the files and link moved, leaving the recovery record."""
        with patch.object(setup, "start_services", side_effect=InterruptedError), \
                patch.object(setup, "rollback", side_effect=SystemExit), redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            setup.activate(setup.stage_release(), setup.render_config(True)[0])
        self.assertTrue((setup.PREFIX / ".installing").exists())

    def test_previous_build_that_cannot_start_does_not_block_the_next_install(self):
        old = self.older_build("v0.8.1-original", current=True)

        def monitor(version=setup.VERSION):
            if version == "0.8.1":
                raise RuntimeError("old build broken")

        self.ready.side_effect = monitor
        self.hotspot.side_effect = [RuntimeError("one slow start"), None]
        shown = self.install_headless()
        self.assertIn("Could not fully restore the previous build. old build broken", shown)
        self.assertTrue(shown.endswith("one slow start"))  # The first fault is the one to act on.
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.assertFalse((setup.PREFIX / ".installing").exists())
        self.assertIn("Dashboard ready", self.install_headless())
        self.assertTrue((setup.PREFIX / "current/.pint-installed").is_file())
        self.assertNotEqual((setup.PREFIX / "current").resolve(), old)

    def test_recovery_carries_on_when_the_previous_build_cannot_start(self):
        # v0.8.5 could leave this record behind for good.
        self.older_build("v0.8.1-original", current=True)
        self.interrupt_switch()

        def monitor(version=setup.VERSION):
            if version == "0.8.1":
                raise RuntimeError("old build broken")

        self.ready.side_effect = monitor
        shown = self.install_headless()
        self.assertIn("did not start. Continuing with setup. old build broken", shown)
        self.assertIn("Dashboard ready", shown)
        self.assertFalse((setup.PREFIX / ".installing").exists())
        self.assertEqual(list(setup.PREFIX.rglob("*.previous")), [])

    def test_uncleared_record_stops_setup_but_still_starts_the_previous_build(self):
        old = self.older_build("v0.8.1-original", current=True)
        self.interrupt_switch()
        self.ready.reset_mock()
        with patch.object(setup, "finish_switch", side_effect=OSError("read-only")), \
                redirect_stdout(io.StringIO()), self.assertRaisesRegex(OSError, "read-only"):
            setup.recover_install()
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.ready.assert_called_once_with("0.8.1")
        self.assertTrue((setup.PREFIX / ".installing").exists())

    def test_recovery_keeps_a_build_chosen_since_the_interruption(self):
        self.older_build("v0.8.4-original", current=True)
        chosen = self.older_build("v0.8.1-retained")
        unfinished = self.older_build("v0.8.2-unfinished")
        (unfinished / ".pint-installed").unlink()
        self.interrupt_switch()
        outside = self.root / "v0.8.1-elsewhere"
        outside.mkdir()
        (outside / ".pint-installed").touch()
        for build in (unfinished, outside):
            setup.point_to(build)
            with self.assertRaisesRegex(ValueError, "active release changed"):
                setup.recover_install()
        # pint-update rollback leaves the link on a completed local build.
        setup.point_to(chosen)
        self.ready.reset_mock()
        with redirect_stdout(io.StringIO()):
            setup.recover_install()
        self.assertEqual((setup.PREFIX / "current").resolve(), chosen)
        self.ready.assert_called_once_with("0.8.1")
        self.assertFalse(setup.ENV.exists())  # Restored to the state before the interrupted switch.
        self.assertFalse((setup.PREFIX / ".installing").exists())

    def test_closed_terminal_does_not_stop_recovery(self):
        old = self.older_build("v0.8.1-original", current=True)
        self.interrupt_switch()
        self.simulate_pi("bookworm")
        setup.os.geteuid = lambda: 0 if sys._getframe(1).f_code.co_name == "preflight" else os.getuid()
        command, hangups = self.run.side_effect, []

        def disconnect(*args, **kwargs):
            if args == ("systemctl", "stop", "pint-hotspot.service"):
                os.kill(os.getpid(), signal.SIGHUP)
            return command(*args, **kwargs)

        self.run.side_effect = disconnect
        previous = signal.signal(signal.SIGHUP, lambda *_: hangups.append("stopped"))
        self.addCleanup(signal.signal, signal.SIGHUP, previous)
        with redirect_stdout(io.StringIO()):
            setup.preflight(setup.arguments(["--headless"]))
        self.assertEqual(hangups, [])
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.assertFalse((setup.PREFIX / ".installing").exists())
        os.kill(os.getpid(), signal.SIGHUP)  # Closing SSH works normally again.
        self.assertEqual(hangups, ["stopped"])

    def test_unfinished_builds_are_cleared_before_the_next_one(self):
        releases = setup.PREFIX / "releases"
        current = self.older_build("v0.8.1-original", current=True)
        kept = [current, self.older_build("v0.8.0-retained"), releases / "v0.8.2-my_own_copy", releases / "notes"]
        dropped = [releases / name for name in ("v0.8.5-jn92ehhj", "v0.8.6-_4c5a0yv")]
        for folder in (*kept[2:], *dropped):
            (folder / "venv").mkdir(parents=True)
        link = releases / "v0.8.5-aaaa1111"
        link.symlink_to(kept[3])
        (setup.PREFIX / ".installing").touch()
        setup.stage_release()  # Recovery has not run, so nothing is removed.
        self.assertTrue(all(folder.is_dir() for folder in dropped))
        (setup.PREFIX / ".installing").unlink()
        build = setup.stage_release()
        self.assertEqual(set(releases.iterdir()), {*kept, link, build})
        # An active build stays even if an interrupted app update never marked it.
        setup.point_to(build)
        setup.stage_release()
        self.assertTrue((build / "app.py").is_file())

    def test_recovery_refuses_a_changed_file_or_permission(self):
        release = setup.stage_release()
        with patch.object(setup, "start_services", side_effect=InterruptedError), \
                patch.object(setup, "rollback", side_effect=SystemExit), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            setup.activate(release, setup.render_config(False)[0])
        pending = setup.PREFIX / ".installing"
        self.assertEqual(pending.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("psk=", pending.read_text())
        setup.ENV.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "changed"):
            setup.recover_install()
        setup.ENV.chmod(0o600)
        setup.ENV.write_text("# changed independently\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            setup.recover_install()
        self.assertTrue(pending.exists())
        self.assertTrue(setup.PROFILE.exists())

    def test_recovery_keeps_a_completed_release_if_cleanup_was_interrupted(self):
        release = setup.stage_release()
        with patch.object(setup, "finish_switch", side_effect=SystemExit), self.assertRaises(SystemExit):
            setup.activate(release, setup.render_config(False)[0])
        setup.recover_install()
        self.assertEqual((setup.PREFIX / "current").resolve(), release)
        self.assertTrue((release / ".pint-installed").is_file())
        self.assertFalse((setup.PREFIX / ".installing").exists())

    def test_existing_safety_copy_is_never_used_or_removed(self):
        setup.activate(setup.stage_release(), setup.render_config(False)[0])
        release = setup.stage_release()
        conflict = setup.saved_file(setup.ENV, release)
        conflict.write_text("unrelated\n")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises((ValueError, OSError)):
            setup.activate(release, setup.render_config(True)[0])
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=0\n")
        self.assertEqual(conflict.read_text(), "unrelated\n")

    def test_transient_boot_socket_conflict_retries_once_before_readiness(self):
        restart = ("systemctl", "restart", "pint-web.socket")
        failure = subprocess.CalledProcessError(1, restart)

        def command(*args, **kwargs):
            if args == restart:
                raise failure

        self.run.side_effect = command
        setup.output.return_value = "resources"
        with patch.object(setup.time, "sleep") as sleep:
            setup.start_services()
        sleep.assert_called_once()
        self.run.assert_any_call("systemctl", "start", "pint-web.socket")
        self.hotspot.assert_called_once_with()

    def test_persistent_socket_conflict_still_fails_without_killing_an_owner(self):
        def command(*args, **kwargs):
            if args[-1] == "pint-web.socket" and args[1] in ("restart", "start"):
                raise subprocess.CalledProcessError(1, args)

        self.run.side_effect = command
        setup.output.return_value = "resources"
        with patch.object(setup.time, "sleep"), self.assertRaises(subprocess.CalledProcessError):
            setup.start_services()
        attempts = [call.args[1] for call in self.run.call_args_list if call.args[-1] == "pint-web.socket"]
        self.assertEqual(attempts, ["restart", "start"])
        self.hotspot.assert_not_called()

    def test_failed_completion_marker_rolls_back_the_switch(self):
        old = setup.stage_release()
        setup.activate(old, setup.render_config(False)[0])
        new = setup.stage_release()
        with patch.object(Path, "touch", side_effect=OSError("marker failed")), \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(OSError, "marker failed"):
                setup.activate(new, setup.render_config(True)[0])
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.assertTrue((old / ".pint-installed").is_file())
        self.assertFalse((new / ".pint-installed").exists())
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=0\n")
        self.assertEqual(self.ready.call_count, 3)

    def test_closed_terminal_does_not_stop_a_rollback(self):
        initial, _ = setup.render_config(False)
        old = setup.stage_release()
        setup.activate(old, initial)
        terminal = Mock()

        def disconnect(*_):
            terminal.write.side_effect = OSError(errno.EIO, "Input/output error")
            self.ready.side_effect = None  # The previous release is still healthy.
            raise RuntimeError("capture failed")

        self.ready.side_effect = disconnect
        with redirect_stdout(terminal), redirect_stderr(terminal):
            with self.assertRaisesRegex(RuntimeError, "capture failed"):
                setup.activate(setup.stage_release(), setup.render_config(True)[0])
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        for path, (content, _) in initial.items():
            self.assertEqual(path.read_text(), content)
        self.assertEqual(self.ready.call_count, 3)

    def start_hotspot(self, *args, **kwargs):
        if args == ("systemctl", "restart", "pint-hotspot.service"):
            # Apply the unit's actual sysctl values to the temporary proc tree.
            unit = (setup.SYSTEMD / "pint-hotspot.service").read_text()
            for name, value in re.findall(r"net\.ipv4\.conf\.all\.(arp_\w+)=(\d+)", unit):
                (setup.ARP_CONF / name).write_text(value + "\n")

    def test_failed_first_install_and_upgrade_restore_both_arp_settings(self):
        self.run.side_effect = self.start_hotspot
        for upgrade in (False, True):
            with self.subTest(upgrade=upgrade), redirect_stderr(io.StringIO()):
                if upgrade:
                    old = setup.stage_release()
                    setup.activate(old, setup.render_config(False)[0])
                    self.assertEqual((self.ignore.read_text(), self.announce.read_text()), ("1\n", "2\n"))
                    # The previous unit writes ARP again when rollback restarts it.
                    self.ignore.write_text("2\n")
                    self.announce.write_text("1\n")
                self.hotspot.side_effect = [RuntimeError("late failure"), None]
                with self.assertRaisesRegex(RuntimeError, "late failure"):
                    setup.activate(setup.stage_release(), setup.render_config(False)[0])
                self.assertEqual((self.ignore.read_text(), self.announce.read_text()), ("2\n", "1\n"))
                if upgrade:
                    self.assertEqual((setup.PREFIX / "current").resolve(), old)

    def test_arp_restored_even_if_older_service_fails_to_recover(self):
        old = setup.PREFIX / "releases/v0.8.1-original"
        old.mkdir(parents=True)
        setup.point_to(old)
        unit = setup.SYSTEMD / "pint-hotspot.service"
        setup.atomic_write(unit, "[Service]\n", 0o644)  # No ARP writes before v0.8.2.
        self.ignore.write_text("0\n")
        self.announce.write_text("0\n")
        self.run.side_effect = self.start_hotspot
        self.hotspot.side_effect = [RuntimeError("new failed"), RuntimeError("old failed")]
        with redirect_stderr(io.StringIO()) as errors, self.assertRaisesRegex(RuntimeError, "new failed"):
            setup.activate(setup.stage_release(), setup.render_config(False)[0])
        self.assertIn("old failed", errors.getvalue())
        self.assertEqual(unit.read_text(), "[Service]\n")
        self.assertEqual((self.ignore.read_text(), self.announce.read_text()), ("0\n", "0\n"))

    def test_partial_hotspot_start_and_independent_arp_change(self):
        def fail(*args, **kwargs):
            if args == ("systemctl", "restart", "pint-hotspot.service"):
                self.ignore.write_text("1\n")
                self.announce.write_text("0\n")  # A different setting from PiNT's.
                raise RuntimeError("hotspot start failed")

        self.run.side_effect = fail
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "hotspot start failed"):
            setup.activate(setup.stage_release(), setup.render_config(False)[0])
        self.assertEqual((self.ignore.read_text(), self.announce.read_text()), ("2\n", "0\n"))

    def test_unreadable_arp_setting_stops_before_switch(self):
        self.announce.unlink()
        with self.assertRaises(OSError):
            setup.activate(setup.stage_release(), setup.render_config(False)[0])
        self.assertFalse((setup.PREFIX / "current").is_symlink())
        self.assertFalse(setup.PROFILE.exists())
        self.hotspot.assert_not_called()

    def test_arp_restore_error_does_not_hide_failure_or_skip_other_setting(self):
        def fail():
            self.ignore.unlink()
            raise RuntimeError("late failure")

        self.run.side_effect = self.start_hotspot
        self.hotspot.side_effect = fail
        with redirect_stderr(io.StringIO()) as errors, self.assertRaisesRegex(RuntimeError, "late failure"):
            setup.activate(setup.stage_release(), setup.render_config(False)[0])
        self.assertIn("arp_ignore", errors.getvalue())
        self.assertEqual(self.announce.read_text(), "1\n")
        self.assertFalse(setup.PROFILE.exists())

    def test_ethernet_settings_are_loaded_and_removed_again_on_failure(self):
        files, _ = setup.render_config(False)
        text, mode = files[setup.NM_CONF]
        settings = configparser.ConfigParser()
        settings.read_string(text)
        section, = settings.sections()
        self.assertTrue(section.startswith("device-"))
        self.assertEqual(dict(settings[section]),
                         {"match-device": "interface-name:eth0", "carrier-wait-timeout": "0"})
        self.assertEqual(mode, 0o644)
        present = []

        def run(*args, **_):
            if args == ("nmcli", "general", "reload", "conf"):
                present.append(setup.NM_CONF.exists())

        self.run.side_effect = run
        for old in (None, setup.PREFIX / "releases/v0.8.1-original"):
            if old:
                old.mkdir(parents=True)
                setup.point_to(old)
            self.hotspot.side_effect = [RuntimeError("no address"), None]
            with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "no address"):
                setup.activate(setup.stage_release(), files)
            self.assertEqual(present, [True, False])
            present.clear()

    def test_tools_dropped_by_a_release_are_removed_or_restored_on_failure(self):
        files, _ = setup.render_config(False)
        setup.activate(setup.stage_release(), files)
        tools = setup.PREFIX / "tools"
        dropped = tools / "installer/dropped.py"
        setup.atomic_write(dropped, "old helper\n", 0o644)
        (tools / "installer/__pycache__").mkdir()
        self.ready.side_effect = [RuntimeError("capture failed"), None, None]
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "capture failed"):
                setup.activate(setup.stage_release(), files)
            self.assertEqual(dropped.read_text(), "old helper\n")
            release = setup.stage_release()
            setup.activate(release, files)
        self.assertFalse(dropped.exists())
        self.assertEqual((setup.BACKUPS / release.name / "tools/installer/dropped.py").read_text(), "old helper\n")
        self.assertEqual(update.compatibility_files(tools), update.compatibility_files(setup.SOURCE))

    def test_upgrade_rollback_checks_the_previous_version(self):
        old = setup.PREFIX / "releases/v0.4-original"
        old.mkdir(parents=True)
        setup.point_to(old)
        self.ready.side_effect = [RuntimeError("bad update"), None]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "bad update"):
            setup.activate(setup.stage_release(), setup.render_config(False)[0])
        self.assertEqual((setup.PREFIX / "current").resolve(), old)
        self.ready.assert_called_with("0.4")
        self.assertFalse(setup.CHECK.exists())

    def test_route_conflict_is_detected_before_wifi_changes(self):
        setup.check_routes([{"dst": "default"}, {"dst": "192.168.50.0/24", "dev": "wlan0"}])
        for dst in ("192.168.0.0/16", "192.168.50.0/24", "192.168.50.128/25"):
            with self.assertRaisesRegex(ValueError, "overlaps"):
                setup.check_routes([{"dst": dst, "dev": "eth0"}])

    def test_check_the_local_ssh_address_even_on_the_same_subnet(self):
        setup.output.return_value = '[{"addr_info":[{"local":"192.0.2.3"}]}]'
        setup.check_ssh("192.0.2.3")
        with self.assertRaisesRegex(ValueError, "wired"):
            setup.check_ssh("192.0.2.4")

    def simulate_pi(self, os_name, active_services=()):
        model = self.root / "proc/device-tree/model"
        model.parent.mkdir(parents=True, exist_ok=True)
        model.write_text("Raspberry Pi 4 Model B Rev 1.4\0")
        for name in ("eth0", "wlan0"):
            (self.root / "sys/class/net" / name).mkdir(parents=True, exist_ok=True)

        def redirect(name):
            path = Path(name)
            return path if path.is_relative_to(self.root) else self.root / name.lstrip("/")

        self.override("Path", redirect)
        self.override("platform", Mock(system=lambda: "Linux",
                                       freedesktop_os_release=lambda: {"VERSION_CODENAME": os_name}))
        self.override("os", Mock(geteuid=lambda: 0, replace=os.replace, fchmod=os.fchmod,
                                 O_DIRECTORY=os.O_DIRECTORY, O_RDONLY=os.O_RDONLY))
        self.override("shutil", Mock(which=lambda name: name, copyfile=setup.shutil.copyfile,
                                     rmtree=setup.shutil.rmtree))
        setup.output.side_effect = ["arm64", '[{"addr_info":[{"local":"192.0.2.15"}]}]',
                                    '[{"dev":"eth0","dst":"192.0.2.0/24"}]']

        def command(*args, **kwargs):
            absent = args[0] == "getent" or args[:2] == ("nft", "list") or (
                args[:2] == ("systemctl", "is-active") and args[-1] in ("hostapd", "dnsmasq", "eth0-dhcp")
                and args[-1] not in active_services)
            return subprocess.CompletedProcess(args, int(absent), stdout="GB" if args[0] == "raspi-config" else "")

        self.run.side_effect = command

    def test_marked_update_retains_unmanaged_wired_dhcp(self):
        self.simulate_pi("bookworm", {"eth0-dhcp"})
        release = setup.PREFIX / "releases/v0.5-existing"
        release.mkdir(parents=True)
        (release / ".pint-installed").touch()
        setup.point_to(release)
        setup.output.side_effect = ["arm64", "[]", "10 (unmanaged)"]
        with redirect_stdout(io.StringIO()):
            setup.install(setup.arguments(["--headless"]))
        setup.output.assert_called_with("env", "LC_ALL=C", "nmcli", "-g", "GENERAL.STATE",
                                        "device", "show", "eth0")
        wired = [call.args for call in self.run.call_args_list if "eth0" in str(call.args)]
        self.assertEqual(wired, [("systemctl", "is-active", "--quiet", "eth0-dhcp")])
        self.assertNotEqual((setup.PREFIX / "current").resolve(), release)

    def test_wired_dhcp_requires_completed_local_release_and_unmanaged_state(self):
        self.simulate_pi("bookworm", {"eth0-dhcp"})
        release = setup.PREFIX / "releases/v0.5-existing"
        release.mkdir(parents=True)
        outside = self.root / "elsewhere"
        outside.mkdir()
        (outside / ".pint-installed").touch()
        marker = release / ".pint-installed"

        def rejected(state="10 (unmanaged)"):
            setup.output.side_effect = ["arm64", "[]", state]
            with self.assertRaisesRegex(ValueError, "eth0-dhcp"):
                setup.preflight(setup.arguments(["--headless"]))

        rejected()  # Fresh card
        setup.point_to(outside)
        rejected()
        setup.point_to(release)
        rejected()  # Unmarked release
        marker.symlink_to(outside / ".pint-installed")
        rejected()
        marker.unlink()
        marker.touch()
        for state in ("100 (connected)", "70 (connecting)", ""):
            rejected(state)

    def test_marked_update_still_rejects_other_network_services(self):
        services = {"eth0-dhcp", "hostapd", "dnsmasq"}
        self.simulate_pi("bookworm", services)
        release = setup.PREFIX / "releases/v0.5-existing"
        release.mkdir(parents=True)
        (release / ".pint-installed").touch()
        setup.point_to(release)
        for service in ("hostapd", "dnsmasq"):
            setup.output.side_effect = ["arm64", "[]"]
            with self.assertRaisesRegex(ValueError, service):
                setup.preflight(setup.arguments(["--headless"]))
            services.remove(service)

    def test_firewall_reload_keeps_local_rules_and_includes_pint_once(self):
        self.simulate_pi("trixie")
        config = self.root / "etc/nftables.conf"
        original = "flush ruleset\ntable inet local_filter {}"
        setup.atomic_write(config, original, 0o640)
        include = 'include "/etc/pint/firewall.nft"'
        for _ in range(2):
            setup.output.side_effect = ["arm64", "[]"]
            with redirect_stdout(io.StringIO()):
                setup.install(setup.arguments(["--headless"]))
            self.assertEqual(config.read_text(), original + "\n" + include + "\n")
            self.assertEqual(config.stat().st_mode & 0o777, 0o640)
        self.run.assert_any_call("nft", "--check", "--file", config)

    def test_failed_switch_restores_the_original_firewall_file(self):
        self.simulate_pi("trixie")
        config = self.root / "etc/nftables.conf"
        original = "flush ruleset\n# locally managed\n"
        setup.atomic_write(config, original, 0o600)
        self.hotspot.side_effect = RuntimeError("late failure")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), self.assertRaises(RuntimeError):
            setup.install(setup.arguments(["--headless"]))
        self.assertEqual(config.read_text(), original)
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)

    def test_clean_install_in_passive_mode(self):
        self.simulate_pi("bookworm")
        args = setup.arguments(["--ssh-address", "192.0.2.15"])
        with patch("builtins.input", return_value="n"), redirect_stdout(io.StringIO()):
            setup.install(args)
        self.assertTrue((setup.PREFIX / "current" / "app.py").is_file())
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=0\n")
        self.assertNotIn("kiosk/install.sh", str(self.run.call_args_list))
        self.assertIn("libpcap0.8", str(self.run.call_args_list))

    def test_kiosk_follows_core_setup_and_reboots_only_for_new_drivers_with_consent(self):
        self.simulate_pi("bookworm")
        original = self.run.side_effect

        def reboot_required(*args, **kwargs):
            if args == ("bash", "kiosk/install.sh", "kiosk"):
                return subprocess.CompletedProcess(args, 10)
            return original(*args, **kwargs)

        self.run.side_effect = reboot_required
        args = setup.arguments(["--kiosk", "--active", "--ssh-address", "192.0.2.15"])
        with patch("builtins.input", return_value="n") as prompt, redirect_stdout(io.StringIO()):
            setup.install(args)
        prompt.assert_called_once()
        self.assertEqual(setup.ENV.read_text(), "PINT_ACTIVE=1\n")
        self.run.assert_called_with("bash", "kiosk/install.sh", "kiosk", cwd=setup.SOURCE, check=False)
        self.assertNotIn("shutdown", str(self.run.call_args_list))

    def test_trixie_with_a_working_panel_skips_reboot(self):
        self.simulate_pi("trixie")
        args = setup.arguments(["--kiosk", "--ssh-address", "192.0.2.15"])
        with patch("builtins.input", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            setup.install(args)
        self.run.assert_any_call("bash", "kiosk/install.sh", "check", cwd=setup.SOURCE)
        self.run.assert_called_with("bash", "kiosk/install.sh", "kiosk", cwd=setup.SOURCE, check=False)
        self.assertNotIn("shutdown", str(self.run.call_args_list))

    def test_display_conflict_stops_before_package_or_network_changes(self):
        self.simulate_pi("trixie")
        original = self.run.side_effect

        def conflict(*args, **kwargs):
            if args == ("bash", "kiosk/install.sh", "check"):
                raise subprocess.CalledProcessError(1, args)
            return original(*args, **kwargs)

        self.run.side_effect = conflict
        with self.assertRaises(subprocess.CalledProcessError), redirect_stdout(io.StringIO()):
            setup.install(setup.arguments(["--kiosk"]))
        self.assertNotIn("apt-get", str(self.run.call_args_list))

    def test_hotspot_follows_its_dependencies_and_stays_off_ethernet(self):
        unit = (setup.CONFIG / "pint-hotspot.service").read_text()
        order = dict(line.split("=", 1) for line in unit.splitlines() if line.startswith(("After=", "PartOf=")))
        restarts = set(order["PartOf"].split())
        self.assertEqual(restarts, {"NetworkManager.service", "wpa_supplicant.service", "nftables.service"})
        self.assertLessEqual(restarts, set(order["After"].split()))
        # Linux must stop answering for 192.168.50.1 on Ethernet before the address exists.
        before, _, _ = unit.partition("connection up")
        self.assertIn("sysctl -q -w net.ipv4.conf.all.arp_ignore=1 net.ipv4.conf.all.arp_announce=2\n", before)
        # Returning phones ask for an address that dnsmasq forgot when it restarted.
        dhcp = (setup.CONFIG / "dnsmasq.conf").read_text().splitlines()
        self.assertIn("leasefile-ro", dhcp)
        self.assertIn("dhcp-authoritative", dhcp)

    def test_service_boundaries(self):
        config = setup.CONFIG
        endpoint = (config / "pint-endpoint.service").read_text()
        self.assertNotIn("[Install]", endpoint)
        self.assertNotIn("CAP_NET_RAW", endpoint)
        self.assertIn("CAP_KILL", next(line.split("=", 1)[1].split()
                                      for line in endpoint.splitlines() if line.startswith("CapabilityBoundingSet=")))
        for text in ("BindsTo=pint.service", "Restart=no", "KillMode=control-group",
                     "RuntimeMaxSec=600", "NoNewPrivileges=yes", "ConditionPathExists=/run/pint-flow/request"):
            self.assertIn(text, endpoint)
        web = (config / "pint-web.socket").read_text()
        self.assertIn("BindToDevice=wlan0", web)
        self.assertIn("ListenStream=192.168.50.1:5000", web)
        app = (config / "pint.service").read_text()
        self.assertIn("User=pint-svc", app)
        self.assertIn("CapabilityBoundingSet=CAP_NET_RAW", app)
        dhcp = (config / "dnsmasq.conf").read_text()
        self.assertIn("interface=wlan0", dhcp)
        self.assertIn("port=0", dhcp)
        nft = (config / "firewall.nft").read_text()
        self.assertNotIn("flush ruleset", nft)
        self.assertIn('iifname "wlan0" drop', nft)
        self.assertIn('oifname "wlan0" drop', nft)


class ReadinessTests(unittest.TestCase):
    @patch.object(setup.time, "sleep")
    @patch.object(setup, "output")
    def test_wait_for_our_own_dhcp_listener(self, output, sleep):
        web = "LISTEN 0 128 192.168.50.1%wlan0:5000"
        output.side_effect = [
            "52", "dnsmasq,pid=152,fd=6", web,
            "52", "dnsmasq,pid=52,fd=6", web,
            "pint-hotspot", "inet 192.168.50.1/24 brd 192.168.50.255"]
        setup.wait_for_hotspot()
        self.assertEqual(sleep.call_count, 1)

    @patch.object(setup.time, "sleep")
    @patch.object(setup, "output")
    def test_hotspot_requires_its_exact_local_web_address(self, output, sleep):
        own = "192.168.50.1"
        for address in (own, own + "%wlan0"):
            with self.subTest(address=address):
                sleep.reset_mock()
                sockets = iter([
                    "LISTEN 0 128 192.168.50.10%wlan0:5000 *:*",
                    "LISTEN 0 128 192.168.50.1%eth0:5000 *:*",
                    "LISTEN 0 128 127.0.0.1:5000 *:*\n"
                    f"LISTEN 0 128 {address}:5000 *:*",
                ])

                def status(*args):
                    if args[0] == "systemctl":
                        return "52"
                    if args[0] == "ss":
                        return next(sockets) if args[1] == "-Hltn" else "dnsmasq,pid=52,fd=6"
                    return "pint-hotspot" if args[0] == "nmcli" else f"inet {own}/24 brd 192.168.50.255"

                output.side_effect = status
                setup.wait_for_hotspot()
                self.assertEqual(sleep.call_count, 2)

    @patch.object(setup.time, "sleep")
    @patch.object(setup, "build_opener")
    def test_invalid_monitor_readings_retry_without_echoing_response_data(self, opener, sleep):
        ready = {"version": setup.VERSION, "status": "ok",
                 "listeners": dict.fromkeys(("lldp", "cdp", "mdns"), "running")}
        incomplete = {**ready, "listeners": None}
        client = opener.return_value
        client.open.side_effect = [io.BytesIO(json.dumps(reply).encode()) for reply in ([], incomplete, ready)]
        setup.wait_for_monitor()
        self.assertEqual(sleep.call_count, 2)
        client.open.side_effect = lambda *a, **kw: io.BytesIO(b'{"status": "starting", "name": "private detail"}')
        with self.assertRaisesRegex(RuntimeError, "Monitor did not become ready") as failure:
            setup.wait_for_monitor()
        self.assertNotIn("private detail", str(failure.exception))

    @patch.object(setup.time, "sleep")
    @patch.object(setup, "build_opener")
    def test_a_live_http_server_is_not_enough(self, opener, sleep):
        stats = {"listeners": dict.fromkeys(("lldp", "cdp", "mdns"), "running"),
                 "version": setup.VERSION, "link": "down", "status": "ok"}
        incomplete = {**stats, "listeners": {"lldp": "running"}}
        opener.return_value.open.side_effect = [
            OSError(), io.BytesIO(json.dumps(incomplete).encode()),
            io.BytesIO(json.dumps(stats).encode())]
        setup.wait_for_monitor()
        self.assertEqual(sleep.call_count, 2)


class TransferTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        stub = self.path / "ssh"
        stub.write_text("""#!/bin/bash
set -eu
[[ $1 == -4 ]] || exit 8
shift
if [[ $1 == -T ]]; then
    cat > "$TEST_DIR/archive.tgz"
    echo "${STAGE:-/tmp/pint.0123456789}"
elif [[ $1 == -tt ]]; then
    printf '%s|%s' "$2" "$3" > "$TEST_DIR/launch"
else
    exit 8
fi
""")
        stub.chmod(0o755)

    def invoke(self, *args, **extra):
        return subprocess.run(
            ["bash", setup.SOURCE / "setup.command", *args], text=True, capture_output=True,
            input="reece\n", cwd=self.path, timeout=5,
            env={"TEST_DIR": str(self.path), "PATH": f"{self.path}:/usr/bin:/bin", **extra})

    def test_one_command_copies_all_runtime_files_and_forwards_options(self):
        result = self.invoke("--kiosk", "--passive")
        self.assertEqual(result.returncode, 0, result.stderr)
        launch = (self.path / "launch").read_text()
        self.assertTrue(launch.startswith("reece@pint.local|"))
        self.assertIn("bash install.sh --kiosk --passive", launch)
        with tarfile.open(self.path / "archive.tgz") as archive:
            names = archive.getnames()
        for name in ("installer/install.py", "installer/flow_service.py", "config/pint-endpoint.service", "installer/check.py", "installer/update.py", "installer/hotspot.py",
                     "installer/admin.html", "installer/admin-display.html", "installer/admin-display.js",
                     "installer/display.py", "pint/releases.py", "pint/VERSION", "install.sh", "config/pint.service",
                     "kiosk/install.sh", "app.py", "static/dashboard.js",
                     "templates/index.html", "pint/discovery.py", "pint/connectivity.py", "pint/trace.py",
                     "requirements.txt"):
            self.assertIn(name, names)
        self.assertFalse(any(".git" in name or "__pycache__" in name for name in names))

    def test_reject_unexpected_host_or_staging_path(self):
        for target in ("-oProxyCommand=test", "user@pint.local;date", "name with spaces"):
            self.assertNotEqual(self.invoke(target).returncode, 0)
        self.assertFalse((self.path / "archive.tgz").exists())
        self.assertNotEqual(self.invoke("test@192.0.2.1", STAGE="/tmp/").returncode, 0)
        self.assertFalse((self.path / "launch").exists())


if __name__ == "__main__":
    unittest.main()
