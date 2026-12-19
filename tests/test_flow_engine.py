"""Offline engine fixtures, without installing or launching a traffic engine."""

import errno
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from installer import flow_engine as engine


IPERF = engine.DEFAULTS["iperf3"]
HELP = """ -p, --port #
 -B, --bind <host>
 -s, --server
 -4, --version4
"""


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.paths = {}
        self.enterContext(patch.object(Path, "lstat", lambda path: self.metadata(path)))
        self.settings = self.enterContext(patch.object(Path, "read_text", return_value="{}"))
        self.caps = self.enterContext(patch.object(
            os, "getxattr", create=True, side_effect=OSError(errno.ENODATA, "absent")))
        self.probe = self.enterContext(patch.object(
            engine, "_probe", side_effect=["iperf 3.17.1 (cJSON 1.7.15)\n", HELP]))

    def metadata(self, path):
        kind = stat.S_IFREG if path.name in ("flow.json", "iperf3", "pint-flow-host") else stat.S_IFDIR
        entry = self.paths.get(str(path), (0, kind | 0o755))
        if entry is None:
            raise FileNotFoundError
        return SimpleNamespace(st_uid=entry[0], st_mode=entry[1], st_size=123)

    def test_defaults_and_unverified_managed_host(self):
        self.paths[str(engine.CONFIG)] = None
        result = engine.engines()
        self.assertEqual(result["standard"], dict(state="ready", version="3.17.1", path=IPERF,
                                                  one_off=False, bitrate_limit=False))
        self.assertEqual(result["managed"]["state"], "incompatible")
        self.assertIsNone(result["managed"]["path"])
        self.assertEqual(self.probe.call_args_list, [call(IPERF, "--version"), call(IPERF, "--help")])

    def test_optional_flags(self):
        self.settings.return_value = '{"iperf3":"/usr/local/bin/iperf3", "flow":null}'
        self.probe.side_effect = ["iperf 3.12\n", HELP + " -1, --one-off\n --server-bitrate-limit #"]
        result = engine.engines()
        self.assertTrue(result["standard"]["one_off"])
        self.assertTrue(result["standard"]["bitrate_limit"])
        self.assertEqual(result["managed"]["state"], "missing")

    def test_no_engine_or_disabled(self):
        self.paths[IPERF] = None
        self.settings.return_value = '{"flow":null}'
        self.assertEqual([v["state"] for v in engine.engines().values()], ["missing", "missing"])
        self.probe.assert_not_called()

    def test_bad_config_never_executes(self):
        for data in ("{", "[]", '{"flags":"-D"}', '{"iperf3":"iperf3"}',
                     '{"iperf3":"/tmp/iperf3"}', '{"iperf3":"/usr/bin/bash"}'):
            self.settings.return_value = data
            self.assertEqual(engine.engines()["standard"]["state"], "incompatible")
        self.probe.assert_not_called()

    def test_untrusted_parents_permissions_or_file_capabilities(self):
        for path, uid, mode in (
            ("/usr", 0, stat.S_IFDIR | 0o775), ("/usr/bin", 0, stat.S_IFLNK | 0o755),
            (IPERF, 17, stat.S_IFREG | 0o755), (IPERF, 0, stat.S_IFREG | 0o4755),
            (str(engine.CONFIG), 0, stat.S_IFREG | 0o666),
        ):
            self.paths = {path: (uid, mode)}
            self.assertEqual(engine.engines()["standard"]["state"], "incompatible")
        self.paths.clear()
        self.caps.side_effect = None
        self.caps.return_value = b"capability"
        self.assertEqual(engine.engines()["standard"]["state"], "incompatible")
        self.probe.assert_not_called()

    def test_incompatible_versions_or_incomplete_flags(self):
        for version, help_text in (("iperf 2.0.1", HELP), ("other", HELP),
                                   ("iperf 3.1", HELP.replace("-B,", "-Bextra,")),
                                   ("iperf 3.12", subprocess.TimeoutExpired("help", 2))):
            self.probe.side_effect = [version, help_text]
            self.assertEqual(engine.engines()["standard"]["state"], "incompatible")


class ProbeTests(unittest.TestCase):
    def test_child_identity(self):
        with patch.object(engine.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=51, pw_gid=50)) as user, \
                patch.object(engine.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=50)):
            options = engine.child_options()
            self.assertEqual((options["user"], options["group"], options["extra_groups"]), (51, 50, ()))
            self.assertEqual(options["stdin"], subprocess.DEVNULL)
            self.assertEqual(set(options["env"]), {"LC_ALL", "PATH"})
            user.return_value.pw_uid = 0
            with self.assertRaises(ValueError):
                engine.child_options()

    def test_output_and_deadline_are_bounded(self):
        with patch.object(engine, "child_options", return_value={}), patch.object(engine, "MAX_OUTPUT", 128):
            self.assertIn("Python", engine._probe(sys.executable, "--version"))
            with self.assertRaises(ValueError):
                engine._probe(sys.executable, "--help")
            with patch.object(engine, "PROBE_SECONDS", 0), self.assertRaises(ValueError):
                engine._probe(sys.executable, "--version")
