"""Install one PiNT release on Raspberry Pi OS Lite. Run via install.sh."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

SOURCE = Path(__file__).resolve().parents[1]
CONFIG = SOURCE / "config"
VERSION = (SOURCE / "pint/VERSION").read_text().strip()
PREFIX = Path("/opt/pint")
CHECK = Path("/usr/local/bin/pint-check")
ADMIN = Path("/usr/local/sbin")
PROFILE = Path("/etc/NetworkManager/system-connections/pint-hotspot.nmconnection")
NM_CONF = Path("/etc/NetworkManager/conf.d/90-pint.conf")
ARP_CONF = Path("/proc/sys/net/ipv4/conf/all")
HOTSPOT_ARP = {"arp_ignore": 1, "arp_announce": 2}
ENV = Path("/etc/pint/pint.env")
SYSTEMD = Path("/etc/systemd/system")
BACKUPS = Path("/var/backups/pint")
UNITS = ("pint.service", "pint-hotspot.service", "pint-web.socket")
HOTSPOT = "192.168.50.1"
SUBNET = ipaddress.ip_network(HOTSPOT + "/24", strict=False)
PCAP = {"bookworm": "libpcap0.8", "trixie": "libpcap0.8t64"}


def run(*command, capture=False, check=True, cwd=None):
    return subprocess.run(
        [str(arg) for arg in command], check=check, cwd=cwd, text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def output(*command):
    return run(*command, capture=True).stdout.strip()


def say(message, file=None):
    """Report progress during a switch. A closed SSH terminal must not interrupt it."""
    try:
        print(message, file=file, flush=True)
    except OSError:
        pass


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--kiosk", dest="kiosk", action="store_true")
    display.add_argument("--headless", dest="kiosk", action="store_false")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--active", dest="active", action="store_true",
                      help="Enable additional DHCP and mDNS queries on authorised networks")
    mode.add_argument("--passive", dest="active", action="store_false")
    parser.set_defaults(kiosk=None, active=None)
    parser.add_argument("--ssh-address", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def check_routes(routes):
    for route in routes:
        dest = route.get("dst", "default")
        if dest == "default" or route.get("dev") == "wlan0":
            continue
        if ipaddress.ip_network(dest, strict=False).overlaps(SUBNET):
            raise ValueError(f"{dest} overlaps PiNT's {SUBNET}. Use a different wired setup network.")


def check_ssh(address):
    if not address:
        return
    interfaces = json.loads(output("ip", "-j", "address", "show", "dev", "eth0"))
    addresses = {entry["local"] for item in interfaces for entry in item.get("addr_info", [])}
    if address.split("%")[0] not in addresses:
        raise ValueError("Use SSH via the wired eth0 address. Setup takes control of wlan0.")


def can_keep_wired_service():
    """Only a previously completed PiNT install may retain separate eth0 DHCP."""
    current = PREFIX / "current"
    if not current.is_symlink():
        return False
    release = current.resolve()
    marker = release / ".pint-installed"
    if release.parent != PREFIX / "releases" or marker.is_symlink() or not marker.is_file():
        return False
    state = output("env", "LC_ALL=C", "nmcli", "-g", "GENERAL.STATE", "device", "show", "eth0")
    return state in ("10", "10 (unmanaged)")


def preflight(args):
    if os.geteuid() != 0 or platform.system() != "Linux":
        raise ValueError("Run bash install.sh on the Pi, or setup.command on your computer.")
    model = Path("/proc/device-tree/model")
    if not model.is_file() or "Raspberry Pi 4 Model B" not in model.read_text():
        raise ValueError("This installer targets a Raspberry Pi 4 Model B.")
    os_name = platform.freedesktop_os_release().get("VERSION_CODENAME")
    if os_name not in PCAP or output("dpkg", "--print-architecture") != "arm64":
        raise ValueError("Use Raspberry Pi OS Lite 64-bit Bookworm or Trixie.")
    check_ssh(args.ssh_address)
    check_routes(json.loads(output("ip", "-j", "-4", "route", "show")))
    if not Path("/sys/class/net/eth0").exists() or not Path("/sys/class/net/wlan0").exists():
        raise ValueError("PiNT needs eth0 and wlan0. Check the Pi model and Wi-Fi settings.")
    for binary in ("nmcli", "raspi-config", "/lib/systemd/systemd-socket-proxyd"):
        if not shutil.which(binary):
            raise ValueError(f"{binary} is missing. Start with a fresh Raspberry Pi OS Lite image.")
    run("systemctl", "is-active", "--quiet", "NetworkManager.service")
    with ignore_hangup():
        recover_install()
    for service in ("hostapd", "dnsmasq", "eth0-dhcp"):
        if run("systemctl", "is-active", "--quiet", service, check=False).returncode == 0:
            if service == "eth0-dhcp" and can_keep_wired_service():
                continue
            raise ValueError(f"Found existing {service}. Use a new card to avoid changing your setup.")
    if not (PREFIX / "current").is_symlink() and any(path.exists() for path in
            (SYSTEMD / "pint.service", PROFILE, ENV, PREFIX / "current")):
        raise ValueError("Existing PiNT files detected. Use a fresh card for the first install.")
    for command, source in ((ADMIN / "pint-flow", "installer/flow.py"),
                            (SYSTEMD / "pint-endpoint.service", "config/pint-endpoint.service")):
        if command.exists() and not (PREFIX / "tools" / source).is_file():
            raise ValueError(f"Existing {command.name} needs checking before setup.")
    if args.kiosk is None:
        args.kiosk = input("Configure the optional MPI3501 touchscreen? [y/N] ").lower() in ("y", "yes")
    if args.kiosk:
        run("bash", "kiosk/install.sh", "check", cwd=SOURCE)
    if args.active is None:
        args.active = ENV.exists() and "PINT_ACTIVE=1" in ENV.read_text().splitlines()
    if args.active:
        print("Active discovery enabled. Use only on networks where you have permission.")
    return os_name


def wifi_country():
    current = run("raspi-config", "nonint", "get_wifi_country", capture=True, check=False)
    country = current.stdout.strip()
    if not re.fullmatch("[A-Z]{2}", country):
        country = input("Two-letter WLAN country code for this Pi (e.g. GB): ").strip().upper()
        if not re.fullmatch("[A-Z]{2}", country):
            raise ValueError("Invalid WLAN country code.")
        run("raspi-config", "nonint", "do_wifi_country", country)
    run("rfkill", "unblock", "wifi")
    run("nmcli", "radio", "wifi", "on")


def hotspot_password():
    """Three pronounceable groups that only need the lower-case phone keyboard."""
    consonants, vowels = "bdfghjkmnprstvwz", "aeiou"
    pattern = (consonants, vowels, consonants, vowels, consonants)
    return " ".join("".join(secrets.choice(pool) for pool in pattern) for _ in range(3))


def valid_password(value):
    return (isinstance(value, str) and 12 <= len(value) <= 63
            and value.strip() == value and "  " not in value
            and bool(re.fullmatch(r"[A-Za-z0-9 ._!@+=?-]+", value)))


def render_config(active):
    # Preserve the generated secret across updates. It never appears on a command line.
    if PROFILE.exists():
        keys = re.findall(r"^psk=(.*)$", PROFILE.read_text(), re.MULTILINE)
        if len(keys) != 1 or not valid_password(keys[0]):
            raise ValueError(f"Unexpected hotspot password format in {PROFILE}. Check before updating.")
        password = keys[0]
    else:
        password = hotspot_password()
    profile = (CONFIG / "hotspot.nmconnection").read_text().replace("@PASSWORD@", password)
    files = {
        PROFILE: (profile, 0o600),
        NM_CONF: ((CONFIG / "networkmanager.conf").read_text(), 0o644),
        ENV: (f"PINT_ACTIVE={int(active)}\n", 0o600),
        CHECK: ((SOURCE / "installer/check.py").read_text(), 0o755),
        ADMIN / "pint-flow": ((SOURCE / "installer/flow.py").read_text(), 0o755),
        ADMIN / "pint-update": ((SOURCE / "installer/update.py").read_text(), 0o755),
        ADMIN / "pint-hotspot": ((SOURCE / "installer/hotspot.py").read_text(), 0o755),
        ADMIN / "pint-display": ((SOURCE / "installer/display.py").read_text(), 0o755),
    }
    # Keep privileged helpers independent of the active web application.
    for pattern in ("installer/*.py", "installer/admin*.html", "installer/admin*.js", "installer/admin.css",
                    "config/*", "kiosk/*",
                    "requirements.txt", "pint/VERSION", "pint/releases.py"):
        for path in SOURCE.glob(pattern):
            if path.is_file() and not path.is_symlink():
                files[PREFIX / "tools" / path.relative_to(SOURCE)] = (path.read_text(), 0o644)
    for name in ("dnsmasq.conf", "firewall.nft"):
        files[ENV.parent / name] = ((CONFIG / name).read_text(), 0o644)
    for name in (*UNITS, "pint-web.service", "pint-endpoint.service"):
        files[SYSTEMD / name] = ((CONFIG / name).read_text(), 0o644)
    return files, password


def include_firewall(files):
    """Debian reloads /etc/nftables.conf, normally starting with flush ruleset."""
    path = Path("/etc/nftables.conf")
    if path.is_symlink():
        raise ValueError(f"Refusing to replace symlink {path}.")
    # Include the drops in the same transaction. A second ExecReload command
    # would leave a window with no isolation while the hotspot is still up.
    original = path.read_bytes().decode() if path.exists() else ""
    include = 'include "/etc/pint/firewall.nft"'
    if include not in original.splitlines():
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
        separator = "\n" if original and not original.endswith("\n") else ""
        files[path] = (original + separator + include + "\n", mode)


def atomic_write(path, content, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as handle:
        try:
            handle.write(content)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
            os.replace(handle.name, path)
        finally:
            Path(handle.name).unlink(missing_ok=True)


def ensure_account(name="pint-svc"):
    existing = run("getent", "passwd", name, capture=True, check=False)
    if existing.returncode == 0:
        fields = existing.stdout.strip().split(":")
        if fields[-2:] != ["/nonexistent", "/usr/sbin/nologin"] or fields[2] == "0":
            raise ValueError(f"Existing {name} account is not a PiNT service user.")
    else:
        run("useradd", "--system", "--user-group", "--no-create-home", "--home-dir",
            "/nonexistent", "--shell", "/usr/sbin/nologin", name)


def discard_unfinished(releases):
    """Remove builds left by a dropped connection or power cut before activation."""
    if (PREFIX / ".installing").exists():
        return  # Recovery decides what to keep.
    current = PREFIX / "current"
    active = current.resolve() if current.is_symlink() else None
    for directory in releases.iterdir():
        # Only the installer's own temporary names, never a completed or active build.
        if (re.fullmatch(r"v[0-9.]+-[a-z0-9_]{8}", directory.name) and directory.is_dir()
                and not directory.is_symlink() and directory != active
                and not (directory / ".pint-installed").exists()):
            shutil.rmtree(directory)


def stage_release():
    releases = PREFIX / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    discard_unfinished(releases)
    dest = Path(tempfile.mkdtemp(dir=releases, prefix=f"v{VERSION}-"))
    try:
        dest.chmod(0o755)
        for group in ("app.py", "requirements.txt", "pint", "static", "templates"):
            root = SOURCE / group
            for source in (root.rglob("*") if root.is_dir() else [root]):
                if source.is_symlink():
                    raise ValueError(f"Unexpected symlink in release: {source}")
                if source.is_file() and "__pycache__" not in source.parts:
                    path = dest / source.relative_to(SOURCE)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, path)
                    path.chmod(0o644)
        run("/usr/bin/python3", "-m", "venv", dest / "venv")
        python = dest / "venv/bin/python"
        run(python, "-m", "pip", "--disable-pip-version-check", "install",
            "--only-binary=:all:", "--no-cache-dir", "-r", dest / "requirements.txt")
        run(python, "-m", "pip", "check")
        run("runuser", "-u", "pint-svc", "--", python, "-B", "-c",
            "import app,waitress; assert app.app.test_client().get('/').status_code == 200", cwd=dest)
        return dest
    except BaseException:
        shutil.rmtree(dest)
        raise


def point_to(release):
    link = PREFIX / ".next"
    link.unlink(missing_ok=True)
    link.symlink_to(release)
    link.replace(PREFIX / "current")


def wait_for_monitor(version=VERSION):
    # Bypass any system HTTP proxy. A healthy unplugged Pi is a valid appliance.
    client = build_opener(ProxyHandler({}))
    last = "server not listening"
    for _ in range(30):
        try:
            with client.open("http://127.0.0.1:5000/api/health", timeout=2) as response:
                data = json.loads(response.read(16384))
            if not isinstance(data, dict) or not isinstance(data.get("listeners"), dict):
                last = "incomplete health response"
            elif data.get("version") != version:
                last = "unexpected monitor version"
            elif (data.get("status") != "ok" or
                  any(data["listeners"].get(name) != "running" for name in ("lldp", "cdp", "mdns"))):
                last = "monitor or listeners not ready"
            else:
                return
        except (OSError, HTTPException, ValueError, RecursionError):
            last = "unavailable or invalid health response"
        time.sleep(1)
    raise RuntimeError(f"Monitor did not become ready ({last}). Check journalctl -u pint.")


def wait_for_hotspot():
    # Type=simple can be active before dnsmasq has bound its DHCP socket.
    # A loopback request cannot exercise a listener bound to wlan0.
    for _ in range(15):
        pid = output("systemctl", "show", "-p", "MainPID", "--value", "pint-hotspot.service")
        dhcp = output("ss", "-Hlunp", "sport = :67")
        web = output("ss", "-Hltn", "sport = :5000")
        # Some versions of ss omit the interface suffix. Match the local endpoint exactly.
        listeners = {row.split()[3] for row in web.splitlines() if len(row.split()) >= 4}
        if (pid.isdigit() and pid != "0" and f"pid={pid}," in dhcp
                and listeners & {f"{HOTSPOT}:5000", f"{HOTSPOT}%wlan0:5000"}
                and output("nmcli", "-g", "GENERAL.CONNECTION", "device", "show", "wlan0") == "pint-hotspot"
                and f"inet {HOTSPOT}/24 " in output("ip", "-4", "address", "show", "dev", "wlan0")):
            return
        time.sleep(1)
    raise RuntimeError("Hotspot, DHCP or web socket unavailable. Check journalctl -u pint-hotspot.")


def start_services(version=VERSION):
    run("systemctl", "daemon-reload")
    run("systemctl", "restart", "pint.service")
    wait_for_monitor(version)
    run("nmcli", "general", "reload", "conf")
    run("nmcli", "connection", "load", PROFILE)
    run("systemctl", "restart", "pint-hotspot.service")
    run("systemctl", "stop", "pint-web.service")
    try:
        run("systemctl", "restart", "pint-web.socket")
    except subprocess.CalledProcessError:
        # At boot a child of systemd can briefly hold the old listening socket
        # until it execs. Allow one retry without displacing another owner.
        if output("systemctl", "show", "-p", "Result", "--value", "pint-web.socket") != "resources":
            raise
        say("Dashboard socket busy at startup. Retrying once.")
        time.sleep(5)
        run("systemctl", "start", "pint-web.socket")
    for name in UNITS:
        run("systemctl", "is-active", "--quiet", name)
    wait_for_hotspot()
    run("systemctl", "enable", *UNITS)


def stop_endpoint():
    # Both activation paths hold the same lock as pint-flow start. Finish
    # ExecStopPost with the original tools before replacing any files.
    if (PREFIX / "tools/config/pint-endpoint.service").is_file():
        run("systemctl", "stop", "pint-endpoint.service")


def stale_tools(files):
    """Tools left by an earlier release. The updater refuses while any remain."""
    folders = (PREFIX / "tools" / name for name in ("config", "installer", "kiosk"))
    return [path for folder in folders if folder.is_dir() for path in folder.iterdir()
            if path not in files and (path.is_symlink() or not path.is_dir())]


def restore_arp(previous):
    """Undo only the live settings written by the hotspot, even after a partial start."""
    for name, saved in previous.items():
        path = ARP_CONF / name
        try:
            if saved != HOTSPOT_ARP[name] and int(path.read_text()) == HOTSPOT_ARP[name]:
                path.write_text(f"{saved}\n")
        except (OSError, ValueError) as exc:
            say(f"Could not restore {name} to {saved}. {exc}", file=sys.stderr)


def sync_directory(path):
    if platform.system() == "Linux":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def saved_file(path, release):
    # A hard link on the original filesystem needs no new data blocks to restore.
    return path.with_name(f".{path.name}.{release.name}.previous")


def read_entry(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to replace symlink {path}.")
    if not path.exists():
        return None
    return path.read_bytes().decode(), path.stat().st_mode & 0o777


def digest(entry):
    if entry is None:
        return None
    content, mode = entry
    return f"{mode:o}:" + hashlib.sha256(content.encode()).hexdigest()


@contextmanager
def ignore_hangup():
    """Do not abandon an in-progress service switch if the SSH terminal closes."""
    previous = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        yield
    finally:
        signal.signal(signal.SIGHUP, previous)


def finish_switch(release, paths):
    for path in paths:
        saved_file(path, release).unlink(missing_ok=True)
    saved_file(PREFIX / "current", release).unlink(missing_ok=True)
    for folder in {path.parent for path in paths}:
        if folder.exists():
            sync_directory(folder)
    (PREFIX / ".installing").unlink(missing_ok=True)
    sync_directory(PREFIX)


def recover_install():
    """Recover only the switch recorded by this installer, under the install lock."""
    pending = PREFIX / ".installing"
    if not pending.exists():
        return
    for path in (PREFIX, pending):
        info = path.lstat()
        if path.is_symlink() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError(f"Check ownership and permissions of {path} before recovery.")
    if not pending.is_file() or pending.stat().st_mode & 0o077:
        raise ValueError("The PiNT recovery record must be a private file.")
    data = json.loads(pending.read_text())
    releases = PREFIX / "releases"
    release = releases / data["release"]
    old = releases / data["old"] if data["old"] else None
    current = PREFIX / "current"
    for directory in (release, old):
        if directory and (directory.parent != releases or not directory.name.startswith("v")
                          or directory.is_symlink() or directory.resolve().parent != releases):
            raise ValueError("Unexpected release path in interrupted setup.")
    if current.exists() and not current.is_symlink():
        raise ValueError("Check /opt/pint/current before recovery.")
    active = current.resolve() if current.is_symlink() else None
    if active not in (release, old):
        # pint-update can switch to another completed build before setup runs again. Keep that choice.
        if not old or not active or active.parent != releases or not (active / ".pint-installed").is_file():
            raise ValueError("The active release changed after interrupted setup. Check /opt/pint.")
        old = active
    if old == release or (old and not old.is_dir()):
        raise ValueError("Check the previous PiNT release before recovery.")
    paths = {Path(name): values for name, values in data["files"].items()}
    allowed = set(render_config(False)[0]) | {Path("/etc/nftables.conf")}
    folders = {PREFIX / "tools" / name for name in ("config", "installer", "kiosk")}
    if any(path not in allowed and path.parent not in folders for path in paths):
        raise ValueError("Unexpected file in the PiNT recovery record.")
    if (release / ".pint-installed").is_file():
        finish_switch(release, paths)
        return
    changes = {}
    for path, (before, after) in paths.items():
        saved = saved_file(path, release)
        actual = digest(read_entry(path))
        if path.is_symlink() or saved.is_symlink() or actual not in (before, after):
            raise ValueError(f"File changed since interrupted setup. Check {path}.")
        if saved.exists() or (before is not None and actual != before):
            if digest(read_entry(saved)) != before:
                raise ValueError(f"Missing or changed original for {path}. Check the PiNT backup.")
        changes[path] = before
    say("Restoring the interrupted PiNT installation before retrying.")
    try:
        rollback(current, old, changes, release)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        if pending.exists():
            raise
        # The files are restored and this install is about to replace the build.
        say(f"The previous build did not start. Continuing with setup. {exc}", file=sys.stderr)
    if release.exists():
        shutil.rmtree(release)


def rollback(current, old, changes, release):
    if old and current.resolve() != old:
        # Cancel any queued restart of the failed unit before restoring its files.
        run("systemctl", "stop", "pint-hotspot.service", check=False)
    if not old:
        run("systemctl", "stop", "pint-web.service", check=False)
        run("systemctl", "disable", "--now", *UNITS, check=False)
        if PROFILE in changes and PROFILE.exists():
            run("nmcli", "connection", "down", "id", "pint-hotspot", check=False)
        run("nft", "delete", "table", "inet", "pint", check=False)
    for path, before in changes.items():
        if before is None:
            path.unlink(missing_ok=True)
        else:
            saved = saved_file(path, release)
            if saved.exists():
                saved.replace(path)
    if old:
        if current.resolve() != old:
            link = saved_file(current, release)
            if not link.is_symlink() or link.resolve() != old:
                raise ValueError("Check the previous PiNT release link before recovery.")
            link.replace(current)
    else:
        current.unlink(missing_ok=True)
    try:
        # Everything is back on disk. Clear the record first, or a previous build
        # that cannot start would block every later install.
        finish_switch(release, changes)
    finally:
        if old:
            # v0.4 releases predate the shared VERSION file.
            start_services(old.name.split("-", 1)[0].removeprefix("v"))
        else:
            run("systemctl", "daemon-reload")
            run("nmcli", "general", "reload", "conf", check=False)
            run("nmcli", "connection", "reload", check=False)


def activate(release, files):
    # Read both values before touching the running installation. These kernel
    # settings survive a failed service start and are outside the file backup.
    arp_before = {name: int((ARP_CONF / name).read_text()) for name in HOTSPOT_ARP}
    stop_endpoint()
    current = PREFIX / "current"
    old = current.resolve(strict=True) if current.is_symlink() else None
    backup = BACKUPS / release.name
    changes = {}
    # None marks a file to remove. Removals are backed up and rolled back too.
    wanted = {**files, **dict.fromkeys(stale_tools(files))}
    for path, new in wanted.items():
        before = read_entry(path)
        if before != new:
            changes[path] = before
            if before is not None:
                backup.mkdir(mode=0o700, parents=True, exist_ok=True)
                target = path.relative_to(PREFIX) if path.is_relative_to(PREFIX) else path.name
                atomic_write(backup / target, before[0], 0o600)
    if backup.exists():
        say(f"Previous configuration saved in {backup}")
    pending = PREFIX / ".installing"
    if pending.exists() or pending.is_symlink():
        raise ValueError("An interrupted PiNT installation needs recovery.")
    for path in (*changes, current):
        saved = saved_file(path, release)
        if saved.is_symlink() or saved.exists():
            raise ValueError(f"Refusing to overwrite {saved}.")
    record = {"release": release.name, "old": old.name if old else None,
              "files": {str(p): [digest(before), digest(wanted[p])] for p, before in changes.items()}}
    atomic_write(pending, json.dumps(record), 0o600)
    try:
        if old:
            saved_file(current, release).symlink_to(old)
        sync_directory(PREFIX)
        for path, before in changes.items():
            if before is not None:
                saved_file(path, release).hardlink_to(path)
                sync_directory(path.parent)
        for path in changes:
            if wanted[path] is None:
                path.unlink()
            else:
                atomic_write(path, *wanted[path])
        firewall = Path("/etc/nftables.conf")
        if firewall in changes:
            run("nft", "--check", "--file", firewall)
        for folder in {path.parent for path in changes}:
            sync_directory(folder)
        point_to(release)
        sync_directory(PREFIX)
        start_services()
        # The updater requires this marker. An unmarked build cannot be kept.
        (release / ".pint-installed").touch(exist_ok=False)
    except BaseException:
        say("Setup failed. Restoring the previous PiNT configuration.", file=sys.stderr)
        try:
            rollback(current, old, changes, release)
        except Exception as exc:
            # Report the original fault below. The previous build can have its own.
            say(f"Could not fully restore the previous build. {exc}", file=sys.stderr)
        finally:
            # The restored unit can also set ARP when it restarts.
            restore_arp(arp_before)
        raise
    sync_directory(release)
    finish_switch(release, changes)
    # Keep the last successful build. Only prune releases marked by this installer.
    for directory in release.parent.glob("v*-*"):
        if (directory not in (old, release) and not directory.is_symlink()
                and (directory / ".pint-installed").is_file()):
            shutil.rmtree(directory)


def install(args):
    print("Checking the card, wired connection and network settings…")
    os_name = preflight(args)
    new_hotspot = not PROFILE.exists()
    files, password = render_config(args.active)
    os.environ.update(DEBIAN_FRONTEND="noninteractive", LC_ALL="C")
    os.umask(0o022)
    print("Installing system packages…")
    run("apt-get", "update", "-o", "APT::Update::Error-Mode=any")
    run("apt-get", "install", "-y", "--no-install-recommends", "python3-venv", PCAP[os_name],
        "ca-certificates", "dnsmasq-base", "nftables", "rfkill", "iproute2", "iputils-ping")
    run("dnsmasq", "--test", f"--conf-file={CONFIG / 'dnsmasq.conf'}")
    run("nft", "--check", "--file", CONFIG / "firewall.nft")
    if not (PREFIX / "current").exists() and run(
            "nft", "list", "table", "inet", "pint", check=False, capture=True).returncode == 0:
        raise ValueError("An existing nftables table named pint needs checking before installing.")
    include_firewall(files)
    wifi_country()
    ensure_account()
    ensure_account("pint-endpoint")
    print("Preparing an isolated PiNT release…")
    release = stage_release()
    print("Starting PiNT and checking packet listeners and hotspot…")
    with ignore_hangup():
        try:
            activate(release, files)
        except BaseException:
            if (PREFIX / "current").resolve() != release:
                shutil.rmtree(release)
            raise
    # Keep credentials visible at the end, even if the optional screen setup fails.
    reboot_needed = False
    try:
        if args.kiosk:
            print("Setting up the optional display. The web dashboard is already installed.")
            display = run("bash", "kiosk/install.sh", "kiosk", cwd=SOURCE, check=False)
            reboot_needed = display.returncode == 10
            if not reboot_needed:
                display.check_returncode()
    finally:
        print(f"\nDashboard ready. Join Wi-Fi PiNT, then open http://{HOTSPOT}:5000")
        if not new_hotspot:
            print("Your existing Wi-Fi password has been kept.")
        elif sys.stdout.isatty():
            print(f"Hotspot password: {password}")
        else:
            print(f"Read the root-only psk entry in {PROFILE} for the hotspot password.")
        print("Discovery mode:", "active" if args.active else "passive")
    if reboot_needed:
        if input("Schedule a reboot in one minute to enable the display? [y/N] ").lower() in ("y", "yes"):
            run("shutdown", "-r", "+1")


if __name__ == "__main__":
    args = arguments()
    try:
        if os.geteuid() or platform.system() != "Linux":
            sys.exit("Use setup.command on the computer, or bash install.sh on the Pi.")
        with open("/run/pint-install.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            install(args)
    except (OSError, ValueError, RuntimeError, EOFError, subprocess.CalledProcessError) as exc:
        sys.exit(f"PiNT setup stopped. {exc}")
