#!/usr/bin/python3 -I
"""One-use password form over an SSH tunnel. No admin route on the public dashboard."""

import fcntl
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import sys
import time

TOOLS = Path("/opt/pint/tools")
if __name__ == "__main__":
    sys.path.insert(0, str(TOOLS))
from installer import install

ADDRESS = ("127.0.0.1", 8765)
HOST = f"{ADDRESS[0]}:{ADDRESS[1]}"
ORIGIN = "http://" + HOST
ASSETS = TOOLS / "installer"
FILES = {"/": ("admin.html", "text/html"), "/admin.css": ("admin.css", "text/css"),
         "/admin.js": ("admin.js", "text/javascript")}


def restart():
    # A fresh association is necessary for the access point to use its new PSK.
    install.run("systemctl", "stop", "pint-hotspot.service", capture=True)
    down = install.run("nmcli", "--wait", "15", "connection", "down", "id", "pint-hotspot",
                       capture=True, check=False)
    if down.returncode and install.output("nmcli", "-g", "GENERAL.CONNECTION", "device", "show",
                                         "wlan0") == "pint-hotspot":
        raise RuntimeError("Access point did not disconnect.")
    install.run("nmcli", "connection", "load", install.PROFILE, capture=True)
    install.run("systemctl", "start", "pint-hotspot.service", capture=True)
    install.wait_for_hotspot()


def rotate(password):
    if not install.valid_password(password):
        raise ValueError("Unsupported password.")
    profile = install.PROFILE
    if profile.is_symlink() or not profile.is_file() or profile.stat().st_mode & 0o077:
        raise ValueError("Unexpected profile permissions.")
    original = profile.read_text()
    keys = re.findall(r"^psk=(.*)$", original, re.MULTILINE)
    if len(keys) != 1 or "id=pint-hotspot" not in original.splitlines():
        raise ValueError("Unexpected hotspot profile.")
    if password == keys[0]:
        install.wait_for_hotspot()
        return False
    updated = re.sub(r"^psk=.*$", "psk=" + password, original, flags=re.MULTILINE)
    install.atomic_write(profile, updated, 0o600)
    try:
        restart()
    except BaseException:
        install.atomic_write(profile, original, 0o600)
        restart()
        raise
    return True


class Form(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # Never log a request, link or credential.

    def reply(self, code, data=b"", kind="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != HOST or self.path not in FILES:
            return self.reply(404)
        name, kind = FILES[self.path]
        self.reply(200, (ASSETS / name).read_bytes(), kind)

    def do_POST(self):
        supplied = self.headers.get("X-PiNT-Session", "")
        if (self.path != "/password" or self.headers.get("Host") != HOST
                or self.headers.get("Origin") != ORIGIN or not supplied.isascii()
                or not hmac.compare_digest(supplied, self.server.token)):
            return self.reply(403)
        length = self.headers.get("Content-Length", "")
        if (not re.fullmatch(r"[0-9]{1,2}", length) or not 12 <= int(length) <= 63
                or self.headers.get_content_type() != "text/plain" or "Transfer-Encoding" in self.headers):
            return self.reply(400)
        raw = self.rfile.read(int(length))
        if len(raw) != int(length) or not raw.isascii() or not install.valid_password(raw.decode()):
            return self.reply(400)
        if self.server.used or time.monotonic() >= self.server.deadline:
            return self.reply(410)
        self.server.used = True
        self.reply(self.server.apply(raw))


def serve(server, token, apply):
    server.token = token
    server.apply = apply
    server.used = False
    server.deadline = time.monotonic() + 300
    server.timeout = 1
    while not server.used and time.monotonic() < server.deadline:
        server.handle_request()


def apply_once(channel):
    # Only the parent has privilege. Accept one bounded value, never a command or path.
    channel.settimeout(310)
    data = channel.recv(64)
    if not data:
        return False
    if not data.isascii() or not install.valid_password(data.decode()):
        channel.sendall(b"400")
        return False
    with open("/run/pint-install.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            channel.sendall(b"409")
            return False
        # Losing the SSH terminal during an AP restart must not prevent recovery.
        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, signal.SIG_IGN)
        try:
            changed = rotate(data.decode())
        except Exception:
            channel.sendall(b"500")
            return False
    channel.sendall(b"200" if changed else b"204")
    return True


def main():
    uid, gid = int(os.environ.get("SUDO_UID", "0")), int(os.environ.get("SUDO_GID", "0"))
    if os.geteuid() or not uid or not gid or not sys.stdout.isatty():
        sys.exit("Run sudo pint-hotspot as your regular user through the wired SSH tunnel in Settings.")
    os.umask(0o077)
    with HTTPServer(ADDRESS, Form) as server:
        parent, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
        token = secrets.token_urlsafe(32)
        pid = os.fork()
        if pid == 0:
            parent.close()
            os.setgroups([])
            os.setgid(gid)
            os.setuid(uid)
            def submit(value):
                child.sendall(value)
                return int(child.recv(3))
            with child:
                serve(server, token, submit)
            return
        child.close()
        print("Open this private link on the computer running SSH within five minutes.")
        print(f"{ORIGIN}/#{token}", flush=True)
        try:
            with parent:
                ok = apply_once(parent)
        finally:
            os.waitpid(pid, 0)
        if not ok:
            sys.exit("Session expired or change unsuccessful. Run pint-check to verify the hotspot.")
        print("Hotspot ready. You may close the private form.")


if __name__ == "__main__":
    try:
        main()
    except OSError:
        sys.exit("Could not complete the private session. Check port 8765 and run pint-check.")
