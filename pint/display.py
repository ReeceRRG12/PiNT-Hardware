"""Read the optional kiosk state only when the dashboard asks for it."""

from pathlib import Path
import subprocess


_UNITS = ("pint-display.service", "pint-kiosk.service")


def _read(path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return ""


def _detected():
    # The SPI display can have a different framebuffer number after reboot.
    panel = any(
        _read(fb / "name") == "fb_ili9486"
        and _read(fb / "virtual_size") == "320,480"
        and _read(fb / "bits_per_pixel") == "16"
        for fb in Path("/sys/class/graphics").glob("fb[0-9]*")
    )
    return panel and any(
        _read(device / "name") == "ADS7846 Touchscreen"
        for device in Path("/sys/class/input").glob("input[0-9]*")
    )


def _mode():
    try:
        result = subprocess.run(
            ["/usr/bin/systemctl", "show", "--no-pager",
             "--property=Id,LoadState,UnitFileState,ActiveState,SubState", *_UNITS],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return "unknown"

    units = {}
    for block in result.stdout.strip().split("\n\n"):
        fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        units[fields.get("Id")] = fields
    if units.keys() != set(_UNITS):
        return "unknown"
    loads = {unit.get("LoadState") for unit in units.values()}
    if None in loads or (result.returncode and "not-found" not in loads):
        return "unknown"
    if loads == {"not-found"}:
        return "headless"
    if loads != {"loaded"}:
        return "error"

    enabled = {unit.get("UnitFileState") for unit in units.values()}
    states = {unit.get("ActiveState") for unit in units.values()}
    if None in enabled or None in states:
        return "unknown"
    if enabled == {"disabled"} and states == {"inactive"}:
        return "headless"
    if enabled != {"enabled"} or any(unit.get("SubState") == "auto-restart" for unit in units.values()):
        return "error"
    if states == {"active"}:
        return "kiosk"
    # The installer enables both services for the first reboot.
    if states == {"inactive"} or ("activating" in states and states <= {"activating", "active", "inactive"}):
        return "starting"
    return "error"


def status():
    return {"mode": _mode(), "detected": _detected()}
