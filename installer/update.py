#!/usr/bin/python3 -I
"""Apply a compatible PiNT application update, or swap with its local predecessor."""

import argparse
import fcntl
import gzip
import importlib.util
import io
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import zlib


PREFIX = Path("/opt/pint")
LOCK = Path("/run/pint-install.lock")
MAX_TAR = 24 * 1024 * 1024
FULL_INSTALL = "System requirements have changed. Use the full PiNT installer over wired SSH."


def trusted(path, directory=False):
    """Root-owned regular files and directories only. Reject links and shared writes."""
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if info.st_uid != os.geteuid() or info.st_mode & 0o022 or not kind(info.st_mode):
        raise ValueError(f"Unsafe PiNT path {path}.")
    return path


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, trusted(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unpack(data, sha, target):
    """Materialise regular application files only, ignoring permissions from GitHub."""
    root = "PiNT-Hardware-" + sha
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as archive:
        raw = archive.read(MAX_TAR + 1)
    if len(raw) > MAX_TAR:
        raise ValueError("Release archive is too large.")
    seen = set()
    with tarfile.open(mode="r:", fileobj=io.BytesIO(raw)) as tar:
        if tar.pax_headers.get("comment", sha) != sha:
            raise ValueError("Release archive commit mismatch.")
        for member in tar:
            parts = member.name.split("/")
            if (len(seen) >= 1024 or member.name in seen or parts[0] != root
                    or any(piece in ("", ".", "..") or "\\" in piece for piece in parts)
                    or not (member.isdir() or member.isreg()) or member.issparse()):
                raise ValueError("Unsafe or unexpected entry in release archive.")
            seen.add(member.name)
            if member.isdir():
                continue
            if len(parts) < 2 or not 0 <= member.size <= 4 * 1024 * 1024:
                raise ValueError("Invalid file in release archive.")
            if parts[1] not in ("app.py", "requirements.txt", "pint", "templates", "static",
                                "config", "installer", "kiosk"):
                continue
            path = target.joinpath(*parts[1:])
            path.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, path.open("xb") as out:
                shutil.copyfileobj(source, out)


def compatibility_files(root):
    files = {"requirements.txt": trusted(root / "requirements.txt").read_bytes()}
    for folder in ("config", "installer", "kiosk"):
        for entry in trusted(root / folder, directory=True).iterdir():
            if entry.name != "__pycache__":
                files[str(entry.relative_to(root))] = trusted(entry).read_bytes()
    return files


def stage(installer, releases, version, sha):
    # The downloaded installer is only compared as data. The installed, trusted
    # helper creates the venv and runs the new app's smoke test as pint-svc.
    with tempfile.TemporaryDirectory(prefix=".download-", dir=PREFIX) as folder:
        source = Path(folder)
        unpack(releases.archive(sha), sha, source)
        if trusted(source / "pint/VERSION").read_text().strip() != version:
            raise ValueError("Release version does not match its GitHub tag.")
        for name in ("app.py", "pint/__init__.py", "templates/index.html",
                     "static/dashboard.css", "static/dashboard.js"):
            trusted(source / name)
        if compatibility_files(source) != compatibility_files(PREFIX / "tools"):
            raise ValueError(FULL_INSTALL)
        previous = installer.SOURCE, installer.VERSION
        try:
            installer.SOURCE, installer.VERSION = source, version
            return installer.stage_release()
        finally:
            installer.SOURCE, installer.VERSION = previous


def installed_version(path, releases):
    if path.parent != PREFIX / "releases" or not re.fullmatch(r"v[0-9.]+-[a-zA-Z0-9_-]+", path.name):
        raise ValueError("Unexpected PiNT release path.")
    trusted(path, directory=True)
    trusted(path / ".pint-installed")
    trusted(path / "app.py")
    trusted(path / "pint", directory=True)
    trusted(path / "venv", directory=True)
    trusted(path / "venv/bin", directory=True)
    # venv/bin/python is normally a symlink to the system interpreter.
    if not os.access(trusted((path / "venv/bin/python").resolve(strict=True)), os.X_OK):
        raise ValueError("The retained Python environment is not executable.")
    expected = path.name.split("-", 1)[0][1:]
    releases.version_key(expected)
    # v0.4 predates the shared VERSION file.
    if expected != "0.4" and trusted(path / "pint/VERSION").read_text().strip() != expected:
        raise ValueError("Installed PiNT version and directory disagree.")
    return expected


def retained(current):
    candidates = [path for path in current.parent.glob("v*-*")
                  if path != current and (path / ".pint-installed").exists()]
    if len(candidates) > 1:
        raise ValueError("More than one retained build found. Check /opt/pint/releases.")
    return candidates[0] if candidates else None


def activate(installer, current, version, candidate, target, installing, older=None):
    def restart(path, expected):
        installer.point_to(path)
        installer.run("systemctl", "restart", "pint.service")
        installer.wait_for_monitor(expected)

    installer.stop_endpoint()
    previous_hup = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        restart(candidate, target)
        if installing:
            (candidate / ".pint-installed").touch(exist_ok=False)
    except BaseException:
        restart(current, version)
        if installing:
            shutil.rmtree(candidate)
        installer.say("Activation failed. Restored the current build.", file=sys.stderr)
        raise
    else:
        installer.say(f"Running PiNT v{target}. The previous build is available for offline rollback.")
        # Finish pruning before SIGHUP is restored. Two retained builds would block the next update.
        if older is not None:
            shutil.rmtree(older)
    finally:
        signal.signal(signal.SIGHUP, previous_hup)


def execute(action, installer, releases):
    trusted(PREFIX / "releases", directory=True)
    current = (PREFIX / "current").readlink()
    version = installed_version(current, releases)
    if action == "check":
        result = releases.check(version)
        print(f"Installed v{version}. Latest stable GitHub tag v{result['latest']}.")
        if result["available"]:
            print("Run sudo pint-update install to apply the update if compatible.")
            print("If system files have changed, use the full installer over wired SSH.")
        return

    previous = retained(current)
    if previous is not None:
        previous_version = installed_version(previous, releases)
    if action == "rollback":
        if previous is None:
            raise ValueError("No previous PiNT build is available on this card.")
        activate(installer, current, version, previous, previous_version, installing=False)
        return

    newest, sha = releases.latest()
    if releases.version_key(newest) <= releases.version_key(version):
        print(f"PiNT v{version} is installed. No newer stable tag is available.")
        return
    print(f"Staging PiNT v{newest} from GitHub commit {sha}.")
    candidate = stage(installer, releases, newest, sha)
    activate(installer, current, version, candidate, newest, installing=True, older=previous)


def run_locked(action):
    tools = PREFIX / "tools"
    for path in (PREFIX.parent, PREFIX, tools, tools / "installer", tools / "pint"):
        trusted(path, directory=True)
    with open(LOCK, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Another PiNT installation or update is in progress.")
        os.chdir(PREFIX)
        trusted(tools / "pint/VERSION")
        installer = load_helper("pint_installer", tools / "installer/install.py")
        releases = load_helper("pint_releases", tools / "pint/releases.py")
        execute(action, installer, releases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("Run sudo pint-update from an administrator's SSH session.")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LC_ALL="C.UTF-8",
                      PIP_CONFIG_FILE="/dev/null")
    os.umask(0o022)
    sys.dont_write_bytecode = True
    run_locked(args.action)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, EOFError, zlib.error,
            tarfile.TarError, subprocess.CalledProcessError) as exc:
        sys.exit(f"PiNT update stopped. {exc}")
