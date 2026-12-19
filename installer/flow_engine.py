"""Local, read-only capability checks for the optional wired endpoint."""

import errno
import grp
import json
import os
from pathlib import Path
import pwd
import re
import select
import stat
import subprocess
import time


CONFIG = Path("/etc/pint/flow.json")
DEFAULTS = {"iperf3": "/usr/bin/iperf3", "flow": "/usr/local/bin/pint-flow-host"}
ACCOUNT = "pint-endpoint"
MAX_OUTPUT = 32768
PROBE_SECONDS = 2


def child_options():
    """Drop root and all supplementary groups before exec, including for probes."""
    try:
        user = pwd.getpwnam(ACCOUNT)
        group = grp.getgrnam(ACCOUNT)
    except KeyError as exc:
        raise ValueError("Missing endpoint service account.") from exc
    if not user.pw_uid or not group.gr_gid or user.pw_gid != group.gr_gid:
        raise ValueError("Invalid endpoint service account.")
    return dict(user=user.pw_uid, group=group.gr_gid, extra_groups=(), cwd="/",
                env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, stdin=subprocess.DEVNULL)


def _trusted(path):
    for item in (*reversed(path.parents), path):
        entry = item.lstat()
        expected = stat.S_ISREG if item == path else stat.S_ISDIR
        if entry.st_uid != 0 or entry.st_mode & 0o022 or not expected(entry.st_mode):
            raise ValueError("Untrusted path.")
    return entry


def _config():
    try:
        info = _trusted(CONFIG)
    except FileNotFoundError:
        return DEFAULTS
    if info.st_size > 4096:
        raise ValueError("Oversized endpoint settings.")
    settings = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or settings.keys() - DEFAULTS.keys():
        raise ValueError("Unexpected endpoint settings.")
    return {**DEFAULTS, **settings}


def _executable(name, value):
    binary = Path(DEFAULTS[name]).name
    if value not in (f"/usr/bin/{binary}", f"/usr/local/bin/{binary}"):
        raise ValueError("Unexpected endpoint executable.")
    info = _trusted(Path(value))
    if info.st_mode & 0o6000 or not info.st_mode & 0o001 or not hasattr(os, "getxattr"):
        raise ValueError("Unsafe executable mode or unavailable capability check.")
    try:
        os.getxattr(value, "security.capability", follow_symlinks=False)
    except OSError as exc:
        if exc.errno == errno.ENODATA:
            return
        raise
    raise ValueError("Endpoint executables must not have file capabilities.")


def _probe(path, option):
    deadline = time.monotonic() + PROBE_SECONDS
    data = bytearray()
    with subprocess.Popen([path, option], **child_options(), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as child:
        try:
            while len(data) <= MAX_OUTPUT:
                wait = deadline - time.monotonic()
                if wait <= 0 or not select.select([child.stdout], [], [], wait)[0]:
                    break
                part = os.read(child.stdout.fileno(), 4096)
                if not part:
                    if child.wait(timeout=max(0, deadline - time.monotonic())) == 0:
                        return data.decode("ascii", errors="replace")
                    break
                data.extend(part)
            raise ValueError("Engine probe failed or exceeded its limit.")
        finally:
            if child.poll() is None:
                child.kill()


def _inspect(name, path):
    result = dict(state="incompatible", path=None, version=None, one_off=False, bitrate_limit=False)
    if path is None:
        return dict(result, state="missing")
    try:
        _executable(name, path)
    except FileNotFoundError:
        return dict(result, state="missing")
    except (OSError, ValueError):
        return result
    if name == "flow":
        # There is no verified public host contract yet, even for version probes.
        return result
    try:
        match = re.match(r"iperf (3\.[0-9]{1,3}(?:\.[0-9]{1,3})?)(?:\s|$)", _probe(path, "--version"))
        if not match:
            return result
        result["version"] = match[1]
        options = set(re.findall(r"(?<!\S)--?[a-zA-Z0-9-]+(?=[,\s]|$)", _probe(path, "--help")))
        if {"-s", "-4", "-B", "-p"} <= options:
            result.update(state="ready", path=path, one_off="-1" in options,
                          bitrate_limit="--server-bitrate-limit" in options)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return result


def engines():
    """Only return an executable path for a verified backend."""
    try:
        settings = _config()
    except (OSError, ValueError, RecursionError):
        settings = {"iperf3": "", "flow": ""}
    return {"standard": _inspect("iperf3", settings["iperf3"]),
            "managed": _inspect("flow", settings["flow"])}
