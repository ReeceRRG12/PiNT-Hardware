"""Read-only endpoint status and cached, local power observations."""

from functools import lru_cache
import json
import math
from pathlib import Path
from threading import Lock
import time

from . import support


STATUS = Path("/run/pint-flow/status.json")
LIVE = ("starting", "listening", "active", "stopping")


def status(snapshot):
    health = snapshot["health"]
    now = time.monotonic()
    idle = {"state": "off", "mode": "standard", "updated": health.get("now", time.time())}
    try:
        with STATUS.open("rb") as handle:
            data = json.loads(handle.read(4096))
        if not isinstance(data, dict) or not isinstance(data.get("state"), str):
            raise ValueError
        same = (data.get("instance") == health.get("instance")
                and data.get("generation") == health.get("generation")
                and data.get("primary") == snapshot["ip"].get("ip")
                and health.get("link") == "up")
        age = now - float(data["stamp"])
        if data["state"] in LIVE:
            remaining = math.ceil(float(data["deadline"]) - now)
            if not same or not 0 <= age <= 6 or remaining <= 0:
                return dict(idle, state="interrupted", warning="Status lost. Check sudo pint-flow status.")
            data["remaining"] = remaining
        elif not same or age > 600:
            data = {}
        if data:
            fields = ("state", "address", "port", "one_off", "remaining", "updated",
                      "expires", "warning", "version", "isolation", "ownership")
            return {**idle, **{k: data[k] for k in fields if k in data}}
    except FileNotFoundError:
        pass
    except (OSError, TypeError, ValueError, KeyError, OverflowError, RecursionError):
        return dict(idle, warning="Cannot read endpoint status. Check sudo pint-flow diagnostics.")
    if health["link"] != "up":
        return dict(idle, state="no-link")
    if snapshot["ip"].get("ip") in (None, "Unknown"):
        return dict(idle, state="waiting")
    return idle


# Reuse the unprivileged Pi power checks. Only sample during a live lease,
# irrespective of how many browser sessions poll the read-only API.
def environment(snapshot):
    if status(snapshot)["state"] not in LIVE:
        return {}
    with _lock:
        key = (snapshot["health"]["generation"], int(time.monotonic() // 5))
        return _sample(key)


@lru_cache(maxsize=1)
def _sample(key):
    return {"power": support._measure(support._power),
            "temperature": support._measure(support._temperature)}


_lock = Lock()
