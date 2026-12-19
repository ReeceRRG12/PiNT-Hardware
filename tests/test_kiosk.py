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
        self.sysfs = Path(directory.name) / "sys/class"
        self.backup = Path(directory.name) / "backups" / "original"
        self.original = b"# keep\r\ndtoverlay=vc4-kms-v3d\r\n[cm4]\r\notg_mode=1\r\n"
        self.path.write_bytes(self.original)

    def configure(self, operation):
        boot.configure(operation, self.path, self.backup)

    def panel(self, name="fb_ili9486", size="320,480", depth="16", touch="ADS7846 Touchscreen"):
        # HDMI and a keyboard can enumerate before the display and touch devices.
        for path, value in {
            "graphics/fb0/name": "vc4drmfb", "graphics/fb1/name": name,
            "graphics/fb1/virtual_size": size, "graphics/fb1/bits_per_pixel": depth,
            "input/input0/name": "Keyboard", "input/input3/name": touch,
        }.items():
            item = self.sysfs / path
            item.parent.mkdir(parents=True, exist_ok=True)
            item.write_text(value + "\n")

    def plan(self):
        probe = boot.panel_ready
        with patch.object(boot, "panel_ready", lambda: probe(self.sysfs)):
            return boot.display_plan(self.path)

    def test_legacy_panel_and_touch_are_reused_without_changing_boot_settings(self):
        self.panel()
        self.assertTrue(boot.panel_ready(self.sysfs))
        for overlay in (b"tft35a:rotate=0", b"tft35a,rotate=180 # portrait"):
            original = self.original + b"[all]\r\ndtoverlay=" + overlay + b"\r\n"
            self.path.write_bytes(original)
            self.assertEqual(self.plan(), "legacy")
            self.assertEqual(self.path.read_bytes(), original)
            self.assertFalse(self.backup.exists())

    def test_legacy_requires_a_working_portrait_framebuffer_and_touch_pair(self):
        original = "dtoverlay=tft35a:rotate=0\n"
        self.path.write_text(original)
        for mismatch in (None, {"name": "vc4drmfb"}, {"size": "480,320"},
                         {"depth": "32"}, {"touch": "Other Touchscreen"}):
            with self.subTest(mismatch=mismatch):
                if mismatch is not None:
                    self.panel(**mismatch)
                self.assertFalse(boot.panel_ready(self.sysfs))
                with self.assertRaisesRegex(ValueError, "working portrait"):
                    self.plan()
                self.assertEqual(self.path.read_text(), original)

    def test_live_panel_does_not_bypass_overlay_conflict_checks(self):
        self.panel()
        legacy = "dtoverlay=tft35a:rotate=0\n"
        for original in (legacy + boot.BLOCK, legacy + boot.BEGIN, legacy + boot.END,
                         legacy * 2, legacy + "dtoverlay=ads7846", "dtoverlay=tft35a:rotate=90"):
            with self.subTest(original=original):
                self.path.write_text(original)
                with self.assertRaises(ValueError):
                    self.plan()
                self.assertEqual(self.path.read_text(), original)

    def test_managed_overlay_needs_a_boot_until_the_panel_is_ready(self):
        self.assertEqual(self.plan(), "boot")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.configure("enable")
        self.assertEqual(self.plan(), "boot")
        self.panel()
        self.assertEqual(self.plan(), "ready")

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

    def browser(self, stubs, *args):
        # Empty PATH except for the local stubs. Never launch the browser.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in {
                "timeout": 'shift; exec "$@"',
                "sleep": "exit 0",
                **stubs,
            }.items():
                stub = root / name
                stub.write_text("#!/bin/bash\n" + body + "\n")
                stub.chmod(0o755)
            return subprocess.run(
                ["/bin/bash", KIOSK / "start-browser", *args], cwd=root,
                env={"PATH": directory}, text=True, capture_output=True, timeout=8,
            )

    def launch(self, health, ready=True, kiosk=True):
        return self.browser({
            "xdpyinfo": "exit 0" if ready else "exit 1",
            "curl": f"""
                case "${{!#}}" in
                    */api/health) echo '{health}' ;;
                    */kiosk) exit {0 if kiosk else 22} ;;
                    *) exit 1 ;;
                esac""",
            "dbus-run-session": 'echo "$@"',
        })

    def check_window(self, resize=True, state="IsViewable"):
        # Chromium initially opens at 500px wide. Only the PiNT window may move.
        return self.browser({
            "xdotool": f"""
                case "$1" in
                    search) [[ -f checked ]] || echo '12 34' ;;
                    getwindowname)
                        if [[ $2 == 12 ]]; then echo 'Other app'; else echo 'PiNT · Network tester'; fi ;;
                    windowmove)
                        echo "$*"
                        {'echo "$7 $8" > resized' if resize else ':'} ;;
                    *) exit 1 ;;
                esac""",
            "xwininfo": f"""
                [[ $1 == -id && $2 == 34 ]] || exit 1
                : > checked
                w=500 h=480
                if [[ -f resized ]]; then read -r w h < resized; fi
                echo 'Map State: {state}'
                echo "-geometry ${{w}}x${{h}}+0+0" """,
        }, "--ready")

    def test_ready_resizes_only_the_pint_window_and_verifies_it(self):
        result = self.check_window()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "windowmove 34 0 0 windowsize 34 320 480")

    def test_ready_rejects_failed_resize_or_hidden_window(self):
        for result in (self.check_window(resize=False), self.check_window(state="IsUnMapped")):
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Timed out", result.stderr)

    def test_diagnostics_available_even_when_degraded(self):
        result = self.launch('{"status":"degraded"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/usr/bin/chromium --kiosk", result.stdout)
        self.assertIn("http://127.0.0.1:5000/kiosk", result.stdout.split())
        self.assertNotIn("--no-sandbox", result.stdout)
        self.assertIn("User=pint-kiosk", (KIOSK / "pint-kiosk.service").read_text())

    def test_older_release_without_kiosk_route_uses_dashboard_after_rollback(self):
        result = self.launch('{"status":"ok"}', kiosk=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("http://127.0.0.1:5000/", result.stdout.split())

    def test_needs_x_and_backend(self):
        for result in [self.launch('{"status":"ok"}', False), self.launch("")]:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("chromium", result.stdout)
