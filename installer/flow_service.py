"""One authorised lease per systemd invocation. No management listener."""

import os
import signal
import socket
import sys
from threading import Event, Timer
import time

if __name__ == "__main__":
    sys.path.insert(0, "/opt/pint/tools")
from installer import flow_context, flow_engine, flow_guard, flow_local as local, flow_server

START_SECONDS = 3
# iPerf3 closes and reopens its listener after every test, so one missed check
# is normal. Anything longer means the port is no longer ours.
LISTENER_GAP_SECONDS = 1


def notify():
    path = os.environ["NOTIFY_SOCKET"]
    if path.startswith("@"):
        path = "\0" + path[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.sendto(b"READY=1", path)


def consume():
    request = local.read("request")
    (local.RUN / "request").unlink()
    if not 0 <= time.monotonic() - request["stamp"] < 10 or not 10 <= request["seconds"] <= 600:
        raise ValueError
    return request


def supervise(request, cancelled):
    binding, info = request["binding"], request["engine"]
    address = binding["address"]
    if request.get("mode") != "standard":
        raise ValueError("Managed host unavailable.")
    deadline = time.monotonic() + request["seconds"]
    record = dict(binding, mode="standard", port=local.PORT, version=info["version"],
                  deadline=deadline, expires=time.time() + request["seconds"], one_off=request["one_off"])
    local.publish(record, "starting")
    try:
        if info["state"] != "ready" or info != flow_engine.engines()["standard"]:
            return local.publish(record, "incompatible", "Engine changed. Run sudo pint-flow diagnostics.")
        if local.observe(address)[0] != binding:
            return local.publish(record, "interrupted", "Ethernet changed. Check Link.")
        if any(flow_server.sockets()):
            return local.publish(record, "failed", flow_server.BUSY)
        flow_guard.install(binding)
        if not flow_guard.verified():
            return local.publish(record, "failed", "Cannot confirm wired isolation. Check nftables.")
        state, warning = serve(request, record, cancelled)
    except local.ERRORS:
        state, warning = "failed", "Check Ethernet, port ownership and nftables with sudo pint-flow diagnostics."
    return local.publish(record, state, warning)


def serve(request, record, cancelled):
    binding = request["binding"]
    deadline = record["deadline"]
    current, snapshot = local.observe(binding["address"])
    if cancelled.is_set() or time.monotonic() >= deadline or current != binding:
        return "interrupted", "Start cancelled or attachment changed."
    context = flow_context.Context(snapshot)
    server = flow_server.backend(record["mode"])(request)
    def expire():
        server.stop()
        cancelled.set()

    timer = Timer(max(0, deadline - time.monotonic()), expire)
    try:
        # Independent of telemetry calls, child activity and wall-clock corrections.
        timer.start()
        local.write("owner", {"pid": server.pid})
        ready = False
        unverified_since = time.monotonic()
        while True:
            if time.monotonic() >= deadline:
                return "expired", "Lease ended. Any unfinished test was interrupted."
            if cancelled.is_set():
                return "interrupted", "Stopped locally. Discard any incomplete result."
            code = server.poll()
            if code is not None:
                if time.monotonic() >= deadline:
                    return "expired", "Lease ended. Any unfinished test was interrupted."
                if ready and request["one_off"] and code == 0:
                    return "off", "One-off server exited. Check the client result."
                return "failed", "Engine exited unexpectedly. Check port 5201 and engine limits."
            if not server.ready():
                now = time.monotonic()
                if unverified_since is None:
                    unverified_since = now
                if now - unverified_since >= (LISTENER_GAP_SECONDS if ready else START_SECONDS):
                    return ("interrupted" if ready else "failed"), "Cannot verify listener ownership. Check port 5201."
                cancelled.wait(0.05)
                continue
            unverified_since = None
            current, snapshot = local.observe(binding["address"])
            if current != binding or not context.update(snapshot) or not flow_guard.verified():
                return "interrupted", "Attachment or wired isolation changed. Check Link."
            if cancelled.is_set() or time.monotonic() >= deadline:
                continue
            notices = list(flow_context.warnings(context.start, context.last))
            if not request["limit"]:
                notices.append("No enforced rate limit.")
            warning = " ".join(notices) or None
            local.publish(record, "listening", warning, ownership="verified", isolation="verified")
            if not ready:
                notify()
                ready = True
            cancelled.wait(1)
    finally:
        timer.cancel()
        try:
            server.stop()
        finally:
            timer.join()
            local.publish(record, "stopping")
            context.finish()


def cleanup():
    # ExecStopPost runs after systemd has cleared the whole cgroup, even on a crash.
    (local.RUN / "owner").unlink(missing_ok=True)
    flow_guard.remove()
    try:
        record = local.read("status.json")
        if record["state"] in {"starting", "listening", "stopping"}:
            local.publish(record, "interrupted", "Supervisor stopped. Discard any incomplete result.",
                          ownership="unknown", isolation="unknown")
    except FileNotFoundError:
        pass


def main():
    if sys.argv[1:] == ["cleanup"]:
        cleanup()
        return
    cancelled = Event()
    signal.signal(signal.SIGTERM, lambda *_: cancelled.set())
    result = supervise(consume(), cancelled)
    if result["state"] in ("failed", "incompatible"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
