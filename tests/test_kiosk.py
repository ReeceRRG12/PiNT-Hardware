"""No root, SPI devices, network or real system services required."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from kiosk import boot_config as boot

KIOSK = Path(__file__).resolve().parents[1] / "kiosk"


class BootConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "config.txt"
        self.backup = Path(directory.name) / "backups" / "original"
        self.original = b"# keep\r\ndtoverlay=vc4-kms-v3d\r\n[cm4]\r\notg_mode=1\r\n"
        self.path.write_bytes(self.original)

    def configure(self, operation):
        boot.configure(operation, self.path, self.backup)

    def test_enable_twice_then_remove_retains_unrelated_edits_and_first_backup(self):
        self.configure("check")
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.path.read_bytes(), self.original)
        self.configure("enable")
        self.assertEqual(self.path.read_bytes(), self.original + boot.BLOCK.encode())
        user_settings = b"[all]\nenable_uart=1\n"
        modified = self.path.read_bytes().replace(b"rotate=0", b"rotate=180") + user_settings
        self.path.write_bytes(modified)
        self.configure("enable")
        self.assertEqual(self.path.read_bytes(), modified)
        self.configure("remove")
        self.configure("remove")
        self.assertEqual(self.path.read_bytes(), self.original + user_settings)
        self.assertEqual(self.backup.read_bytes(), self.original)

    def test_overlays_do_not_exceed_firmware_limit(self):
        self.assertIn("spi0-0,ili9486", boot.BLOCK)
        self.assertIn("ads7846,cs=1,penirq=17", boot.BLOCK)
        config = boot.update_config("# existing setting", True)
        self.assertTrue(config.startswith("# existing setting\n" + boot.BEGIN + "\n[all]\n"))
        for line in config.replace("rotate=0", "rotate=180").splitlines():
            self.assertLessEqual(len(line), 98)

    def test_refuse_conflicts_and_malformed_blocks(self):
        for existing in (
            "dtoverlay=tft35a:rotate=90", " dtoverlay = ads7846,cs=1",
            boot.BEGIN, boot.END, boot.BLOCK * 2, boot.BLOCK + "dtoverlay=fbtft",
            boot.BLOCK.replace("[all]", "[all]\nenable_uart=1"),
        ):
            with self.subTest(existing=existing):
                self.path.write_text(existing)
                with self.assertRaises(ValueError):
                    self.configure("enable")
                self.assertEqual(self.path.read_text(), existing)
        self.assertFalse(self.backup.exists())

    def test_failed_rename_leaves_original_in_place(self):
        with patch.object(boot.os, "replace", side_effect=OSError("read-only")):
            with self.assertRaises(OSError):
                self.configure("enable")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), self.original)


class LauncherTests(unittest.TestCase):
    def test_bash_syntax(self):
        for name in ("install.sh", "start-browser", "start-display"):
            subprocess.run(["/bin/bash", "-n", KIOSK / name], check=True)

    def launch(self, health, ready=True):
        # Empty PATH except for the local stubs. Never launch the browser.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in {
                "xdpyinfo": "exit 0" if ready else "exit 1",
                "curl": f"echo '{health}'",
                "dbus-run-session": 'echo "$@"',
                "sleep": "exit 0",
            }.items():
                stub = root / name
                stub.write_text("#!/bin/bash\n" + body + "\n")
                stub.chmod(0o755)
            return subprocess.run(
                ["/bin/bash", KIOSK / "start-browser"],
                env={"PATH": directory}, text=True, capture_output=True, timeout=8,
            )

    def test_diagnostics_available_even_when_degraded(self):
        result = self.launch('{"status":"degraded"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/usr/bin/chromium --kiosk", result.stdout)
        self.assertIn("http://127.0.0.1:5000/", result.stdout)
        self.assertNotIn("--no-sandbox", result.stdout)
        self.assertIn("User=pint-kiosk", (KIOSK / "pint-kiosk.service").read_text())

    def test_needs_x_and_backend(self):
        for result in [self.launch('{"status":"ok"}', False), self.launch("")]:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("chromium", result.stdout)
