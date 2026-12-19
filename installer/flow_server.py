"""Standard iPerf3 backend. Read Linux socket ownership without consuming a test."""

import os
from pathlib import Path
import socket
import subprocess

from installer import flow_engine, flow_local as local


PROC = Path("/proc")
BUSY = "Port 5201 is busy. Check existing TCP and UDP services before retrying."


def sockets():
    for protocol in ("tcp", "tcp6", "udp", "udp6"):
        try:
            stream = (PROC / "net" / protocol).open()
        except FileNotFoundError:
            if protocol.endswith("6") and not (PROC / "net/if_inet6").exists():
                continue
            raise
        with stream:
            next(stream)
            for line in stream:
                fields = line.split()
                address, port = fields[1].split(":")
                if int(port, 16) != local.PORT or (protocol.startswith("tcp") and fields[3] != "0A"):
                    continue
                yield protocol, address, fields[9]


def owned(pid, target, uid):
    root = PROC / str(pid)
    status = dict(line.split(":", 1) for line in (root / "status").read_text().splitlines())
    if ({int(n) for n in status["Uid"].split()} != {uid} or not uid
            or any(int(status[k], 16) for k in ("CapEff", "CapPrm", "CapInh", "CapAmb"))
            or int(status["NoNewPrivs"]) != 1):
        return False
    expected = socket.inet_aton(target)[::-1].hex().upper()  # arm64 little endian
    descriptors = set()
    for fd in (root / "fd").iterdir():
        try:
            descriptors.add(os.readlink(fd))
        except FileNotFoundError:
            continue
    listening = False
    for protocol, address, inode in sockets():
        if address != expected or f"socket:[{inode}]" not in descriptors:
            return False
        listening |= protocol == "tcp"
    return listening


def arguments(info, address, port, one_off, limit):
    command = [info["path"], "-s", "-4", "-B", address, "-p", str(port)]
    if one_off:
        command.append("-1")
    if limit:
        command.extend(["--server-bitrate-limit", "50M"])
    return command


class Standard:
    def __init__(self, request):
        self.address = request["binding"]["address"]
        options = flow_engine.child_options()
        self.uid = options["user"]
        argv = arguments(request["engine"], self.address, local.PORT,
                         request["one_off"], request["limit"])
        self.child = subprocess.Popen(argv, **options, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)

    @property
    def pid(self):
        return self.child.pid

    def poll(self):
        return self.child.poll()

    def ready(self):
        return (self.child.poll() is None and owned(self.child.pid, self.address, self.uid)
                and self.child.poll() is None)

    def stop(self):
        # Popen owns this unreaped child. Never signal a PID read from disk.
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=1)


def backend(mode, managed=None):
    """Select by capability. A managed factory is injected in offline tests only."""
    if mode == "standard":
        return Standard
    if mode == "managed" and managed is not None:
        return managed
    raise ValueError("No verified managed host. Choose standard iPerf3 explicitly.")
