"""Exercise the read-only kiosk status without systemd or real devices."""

from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import app


ACTIVE = "LoadState=loaded\nUnitFileState=enabled\nActiveState=active"
INACTIVE = ACTIVE.replace("=active", "=inactive")
DISABLED = INACTIVE.replace("enabled", "disabled")
ABSENT = "LoadState=not-found"
STARTING = ACTIVE.replace("=active", "=activating")


class DisplayStatusTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        self.run = self.enterContext(patch("pint.display.subprocess.run"))
        self.files = {
            "/sys/class/graphics/fb0/name": "vc4drmfb\n",
            "/sys/class/graphics/fb2/name": "fb_ili9486\n",
            "/sys/class/graphics/fb2/virtual_size": "320,480\n",
            "/sys/class/graphics/fb2/bits_per_pixel": "16\n",
            "/sys/class/input/input13/name": "ADS7846 Touchscreen\n",
        }

        def glob(root, pattern):
            return [Path(name).parent for name in self.files
                    if Path(name).match(str(root / pattern / "name"))]

        def read(path):
            if str(path) not in self.files:
                raise FileNotFoundError()
            return self.files[str(path)]

        self.enterContext(patch.object(Path, "glob", autospec=True, side_effect=glob))
        self.enterContext(patch.object(Path, "read_text", autospec=True, side_effect=read))

    def services(self, display, kiosk, code=0):
        self.run.return_value = subprocess.CompletedProcess(
            [], code, f"Id=pint-display.service\n{display}\n\nId=pint-kiosk.service\n{kiosk}\n")

    def test_only_requests_display_status_on_demand(self):
        self.services(ACTIVE, ACTIVE)
        self.client.get("/api/snapshot")
        self.client.get("/api/health")
        self.assertEqual(self.client.post("/api/display").status_code, 404)
        self.run.assert_not_called()
        response = self.client.get("/api/display")
        self.assertEqual(response.json, {"mode": "kiosk", "detected": True})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.run.assert_called_once()
        command = self.run.call_args.args[0]
        self.assertEqual(command[:2], ["/usr/bin/systemctl", "show"])
        self.assertEqual(command[-2:], ["pint-display.service", "pint-kiosk.service"])
        self.assertEqual(self.run.call_args.kwargs["timeout"], 2)

    def test_startup_headless_and_partial_states(self):
        for first, second, mode in (
            (ABSENT, ABSENT, "headless"), (DISABLED, DISABLED, "headless"),
            (INACTIVE, INACTIVE, "starting"), (STARTING, INACTIVE, "starting"),
            (ACTIVE, STARTING, "starting"), (ACTIVE, INACTIVE, "error"),
            (ACTIVE, STARTING + "\nSubState=auto-restart", "error"),
            (ACTIVE, ACTIVE.replace("=active", "=failed"), "error"),
            (ABSENT, ACTIVE, "error"), (ACTIVE, DISABLED, "error"),
            (ACTIVE, "LoadState=loaded", "unknown"),
        ):
            with self.subTest(display=first, kiosk=second):
                self.services(first, second, 4 if ABSENT in (first, second) else 0)
                self.assertEqual(self.client.get("/api/display").json, {"mode": mode, "detected": True})

    def test_unavailable_systemd_does_not_imply_headless_or_disclose_errors(self):
        self.run.side_effect = [
            FileNotFoundError(), subprocess.TimeoutExpired("private", 2),
            subprocess.CompletedProcess([], 1, "private"), subprocess.CompletedProcess([], 0, ""),
        ]
        for _ in range(4):
            self.assertEqual(self.client.get("/api/display").json, {"mode": "unknown", "detected": True})

    def test_detection_requires_matching_panel_dimensions_and_touch(self):
        self.services(ABSENT, ABSENT)
        self.files["/sys/class/graphics/fb0/virtual_size"] = "320,480"
        for name, wrong in (("graphics/fb2/name", "vc4drmfb"), ("graphics/fb2/virtual_size", "480,320"),
                            ("graphics/fb2/bits_per_pixel", "32"),
                            ("input/input13/name", "Other Touchscreen")):
            with self.subTest(name=name), patch.dict(self.files, {"/sys/class/" + name: wrong}):
                self.assertEqual(self.client.get("/api/display").json, {"mode": "headless", "detected": False})
        del self.files["/sys/class/graphics/fb2/virtual_size"]
        self.assertFalse(self.client.get("/api/display").json["detected"])
