"""Build a local report from allowlisted fields, never from network observations or logs."""
from datetime import datetime, timezone
from pathlib import Path
import re
import shutil
import subprocess

from . import VERSION

CHECKS = (
    "Monitor running and enabled", "Hotspot running and enabled", "Web socket running and enabled",
    "Dashboard bound to loopback and Wi-Fi only", "Web proxy available",
    "Wi-Fi access point and management address", "DHCP configuration limited to Wi-Fi",
    "DHCP listener present", "PiNT API responding", "Monitor ready", "Ethernet state available",
    "LLDP capture running", "CDP capture running", "MDNS capture running",
    "Kiosk and display running and enabled",
)


def _read(path):
    return Path(path).read_text().strip()


def _uptime():
    minutes = int(float(_read("/proc/uptime").split()[0])) // 60
    days, minutes = divmod(minutes, 1440)
    return f"{days}d {minutes // 60}h {minutes % 60}m"


def _temperature():
    temp = int(_read("/sys/class/thermal/thermal_zone0/temp")) / 1000
    return f"{temp:.1f} °C" if -50 < temp < 150 else "Unavailable"


def _power():
    # The kernel alarm is also readable on some cards without access to the GPU.
    try:
        output = subprocess.check_output(["/usr/bin/vcgencmd", "get_throttled"], text=True,
                                         stderr=subprocess.DEVNULL, timeout=2).strip()
        match = re.fullmatch(r"throttled=0x([0-9a-fA-F]+)", output)
        if match:
            flags = int(match[1], 16)
            labels = ("low voltage", "frequency capped", "throttling", "temperature limit")
            notices = [label + suffix for offset, suffix in ((0, " now"), (16, " since boot"))
                       for bit, label in enumerate(labels) if flags & (1 << (offset + bit))]
            return ", ".join(notices) or "No warnings reported"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    for hw in Path("/sys/class/hwmon").glob("hwmon*"):
        if _read(hw / "name") in ("raspberrypi_hwmon", "rpi_volt"):
            return {"1": "Low voltage now", "0": "No low voltage now (history unavailable)"}.get(
                _read(hw / "in0_lcrit_alarm"), "Unavailable")
    return "Unavailable"


def _checks():
    result = subprocess.run(["/usr/local/bin/pint-check"], capture_output=True, text=True, timeout=10)
    # Earlier versions included the release number in this check's label.
    lines = {line.replace("PiNT v0.5 API responding", "PiNT API responding")
             for line in result.stdout.splitlines()}
    failed = [name for name in CHECKS if "[FAIL] " + name in lines]
    if failed:
        return "\n" + "\n".join("  - " + name for name in failed)
    if result.returncode or any("[PASS] " + name not in lines for name in CHECKS[:-1]):
        return "Unavailable or incomplete"
    return "None"


def _measure(fn):
    try:
        return fn()
    except (OSError, subprocess.SubprocessError, ValueError, OverflowError, IndexError):
        return "Unavailable"


def endpoint_summary(data):
    allowed = ("off", "ready", "waiting", "no-link", "missing", "incompatible", "starting",
               "listening", "stopping", "expired", "failed", "interrupted")
    result = {"state": data["state"] if data.get("state") in allowed else "off"}
    if re.fullmatch(r"3\.\d{1,3}(?:\.\d{1,3})?", str(data.get("version"))):
        result["version"] = data["version"]
    for key in ("isolation", "ownership"):
        result[key] = "verified" if data.get(key) == "verified" else "unknown"
    result["bind"] = "selected" if data.get("address") or data.get("bind") == "selected" else "none"
    return result


def report(health):
    def state(value, options):
        return value if value in options else "Unknown"

    lines = [
        f"PiNT v{VERSION} support report",
        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "",
        "Uptime: " + _measure(_uptime),
        "CPU temperature: " + _measure(_temperature),
        "Power and thermal warnings: " + _measure(_power),
        "Free space: " + _measure(lambda: f"{shutil.disk_usage('/').free / 2**30:.1f} GiB"),
        "Ethernet: " + state(health.get("link"), ("up", "down")),
        "Discovery: " + ("active" if health.get("active") is True else "passive"),
        "Monitor: " + state(health.get("status"), ("starting", "ok", "degraded")),
    ]
    endpoint = endpoint_summary(health.get("endpoint", {}))
    lines.append("Wired endpoint: " + endpoint["state"] + " · iPerf3 " + endpoint.get("version", "unknown"))
    for name in ("lldp", "cdp", "mdns"):
        value = health.get("listeners", {}).get(name)
        lines.append(name.upper() + ": " + state(value, ("running", "starting", "error")))
    lines.append("Failed local checks: " + _measure(_checks))
    return "\n".join(lines) + "\n"
