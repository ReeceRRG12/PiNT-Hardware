#!/usr/bin/python3
"""Manage just the PiNT block on Raspberry Pi OS Bookworm's boot partition."""

import argparse
import os
from pathlib import Path
import re
import tempfile

BOOT = Path("/boot/firmware/config.txt")
BACKUP = Path("/var/backups/pint-kiosk/config.txt.original")
BEGIN = "# BEGIN PiNT MPI3501"
END = "# END PiNT MPI3501"
# SPI0 CE0 drives the ILI9486, CE1 the XPT2046. Firmware lines are limited to 98 characters.
BLOCK = f"""{BEGIN}
[all]
dtparam=spi=on
dtoverlay=fbtft,spi0-0,ili9486,reset_pin=25,dc_pin=24,regwidth=16,bgr,rotate=0,speed=16000000
dtoverlay=ads7846,cs=1,penirq=17,penirq_pull=2,xohms=60,pmax=255
{END}
"""
OTHER_DISPLAY = re.compile(
    r"^\s*dtoverlay\s*=\s*(?:tft35a|mhs35|waveshare35a|piscreen|ads7846|fbtft|spi0-)",
    re.I | re.M,
)


def update_config(original, enabled):
    """Preserve unrelated settings, including comments, line endings and filters."""
    lines = original.splitlines(keepends=True)
    markers = [i for i, line in enumerate(lines) if BEGIN in line or END in line]
    if markers:
        if len(markers) != 2:
            raise ValueError("Incomplete or duplicate PiNT markers. Inspect config.txt first.")
        first, last = markers
        section = "".join(lines[first:last + 1]).splitlines()
        if section not in (BLOCK.splitlines(), BLOCK.replace("rotate=0", "rotate=180").splitlines()):
            raise ValueError("Unrecognised contents in the PiNT block. Inspect config.txt first.")
        del lines[first:last + 1]

    if not enabled:
        return "".join(lines)
    if OTHER_DISPLAY.search("".join(lines)):
        raise ValueError("Existing SPI display or touch overlay. Check config.txt before enabling PiNT.")
    if markers:
        return original
    if original and not original.endswith("\n"):
        original += "\n"
    return original + BLOCK


def configure(operation, path=BOOT, backup=BACKUP):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file at {path}")
    original = path.read_bytes()
    new = update_config(original.decode("utf-8"), operation != "remove").encode("utf-8")
    if operation == "check" or new == original:
        return
    backup.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not backup.exists():
        with backup.open("xb") as saved:
            saved.write(original)
            saved.flush()
            os.fsync(saved.fileno())
    # Never truncate the live boot file. Rename only after a successful write.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        try:
            out.write(new)
            out.flush()
            os.fsync(out.fileno())
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check", "enable", "remove"))
    try:
        configure(parser.parse_args().operation)
    except (ValueError, OSError) as exc:
        raise SystemExit(f"PiNT display configuration failed: {exc}") from exc
