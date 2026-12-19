"""Offline checks for the on-demand Ethernet diagnostics. No actual sockets or commands."""

import socket
import subprocess
import unittest
from unittest.mock import Mock, patch

from scapy.layers.dns import DNS, DNSQR, DNSRR

from pint import connectivity


def reply(name="example.com.", records=(), **fields):
    return bytes(DNS(id=1001, qr=1, qd=DNSQR(qname=name), an=list(records), **fields))


def ping(received):
    output = f"3 packets transmitted, {received} received, {(3 - received) * 100 / 3:.4g}% packet loss, time 600ms\n"
    if received:
        output += "rtt min/avg/max/mdev = 0.882/1.210/1.538/0.328 ms\n"
    return subprocess.CompletedProcess(["ping"], 0 if received == 3 else 1, stdout=output)


class ConnectivityTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "health": {"link": "up", "status": "ok", "network_manager": "ok", "now": 1234},
            "interface": {"link": "up"},
            "ip": {"ip": "192.0.2.10", "gateway": "192.0.2.1", "dns": ["192.0.2.2", "192.0.2.3"]},
        }
        self.command = self.stub("subprocess.run", return_value=ping(3))
        self.factory = self.stub("socket.socket")
        self.sock = self.factory.return_value.__enter__.return_value
        self.stub("socket.SO_BINDTODEVICE", 25, create=True)
        self.stub("secrets.randbits", return_value=1001)
        self.stub("time", Mock(time=lambda: 1234, monotonic=Mock(side_effect=[1, 1.022] * 10)))
        self.sock.recv.return_value = reply(records=[DNSRR(rrname="example.com.", rdata="203.0.113.10")])

    def stub(self, target, *args, **kwargs):
        change = patch("pint.connectivity." + target, *args, **kwargs)
        self.addCleanup(change.stop)
        return change.start()

    def test_default_request_uses_only_wired_targets(self):
        self.snapshot["ip"]["dns"] = ["::1", "127.0.0.53", "invalid", "192.0.2.2", "192.0.2.3"]
        result = connectivity.run(self.snapshot)
        self.assertEqual(result["hostname"], "example.com")
        self.assertEqual(result["gateway"], {"sent": 3, "received": 3, "loss_percent": 0,
                                             "latency_ms": 1.21, "status": "ok"})
        self.assertEqual(result["dns"], {"addresses": ["203.0.113.10"], "latency_ms": 22, "status": "ok"})
        args = self.command.call_args.args[0]
        self.assertEqual(args[-1], "192.0.2.1")
        self.assertEqual(args[args.index("-I") + 1], "eth0")
        self.assertEqual(args[args.index("-c") + 1], "3")
        self.assertIn("-n", args)
        self.assertLessEqual(self.command.call_args.kwargs["timeout"], 3)
        self.assertEqual(self.command.call_args.kwargs["env"]["LC_ALL"], "C")
        self.sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, 25, b"eth0\0")
        self.sock.settimeout.assert_called_once_with(2)
        self.sock.bind.assert_called_once_with(("192.0.2.10", 0))
        self.sock.connect.assert_called_once_with(("192.0.2.2", 53))
        request = DNS(self.sock.send.call_args.args[0])
        self.assertEqual((request.id, request.qr, request.rd), (1001, 0, 1))
        self.assertEqual((request.qd[0].qname, request.qd[0].qtype), (b"example.com.", 1))

    def test_invalid_input_is_rejected_before_any_traffic(self):
        for name in (None, [], 3, "", ".", "two words", "-first", "last-", "a..b", "é.test", "a.b\n",
                     "a" * 64 + ".test", ".".join(["b" * 63] * 4), "192.0.2.5", "192.0.2.5.",
                     "::1", "127.1", "0xc0000201", "http://host", "host:53", "abc.local/"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                connectivity.run(self.snapshot, name)
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_no_probes_on_stale_or_missing_configuration(self):
        for key, changes in (("health", {"link": "down"}), ("interface", {"link": "unknown"}),
                             ("health", {"status": "degraded"}), ("health", {"network_manager": "starting"}),
                             ("health", {"now": 1228}), ("health", {"now": None}),
                             ("ip", {"ip": "Unknown"}), ("ip", {"ip": "0.0.0.0"})):
            with self.subTest(key=key, changes=changes):
                sample = {**self.snapshot, key: {**self.snapshot[key], **changes}}
                result = connectivity.run(sample)
                for check in ("gateway", "dns"):
                    self.assertEqual(result[check]["status"], "unavailable")
                    self.assertIsNone(result[check]["latency_ms"])
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_invalid_servers_never_fall_back_to_another_interface(self):
        self.snapshot["ip"].update(gateway="invalid", dns=["0.0.0.0", "127.0.0.1", "224.0.0.5", "192.0.2.10"])
        result = connectivity.run(self.snapshot)
        self.assertEqual(result["gateway"]["status"], "unavailable")
        self.assertEqual(result["dns"]["status"], "unavailable")
        self.assertIsNone(result["gateway"]["loss_percent"])
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_gateway_partial_loss_or_timeout_does_not_hide_dns(self):
        for received, status, loss in [(2, "partial", 33.3), (0, "timeout", 100)]:
            self.command.return_value = ping(received)
            result = connectivity.run(self.snapshot)
            self.assertEqual(result["gateway"]["status"], status)
            self.assertEqual(result["gateway"]["received"], received)
            self.assertEqual(result["gateway"]["loss_percent"], loss)
            self.assertEqual(result["dns"]["status"], "ok")
        self.assertIsNone(result["gateway"]["latency_ms"])

    def test_skip_dns_if_the_snapshot_aged_out_during_ping(self):
        connectivity.time.time = Mock(side_effect=[1238, 1240])
        result = connectivity.run(self.snapshot)
        self.assertEqual(result["gateway"]["status"], "ok")
        self.assertEqual(result["dns"]["status"], "unavailable")
        self.factory.assert_not_called()

    def test_failed_ping_has_no_invented_packet_statistics(self):
        self.snapshot["ip"]["dns"] = []
        for error, status in [(FileNotFoundError(), "error"), (subprocess.TimeoutExpired("ping", 3), "timeout")]:
            self.command.side_effect = error
            result = connectivity.run(self.snapshot)
            self.assertEqual(result["gateway"]["status"], status)
            self.assertIsNone(result["gateway"]["loss_percent"])
            self.assertEqual(result["dns"]["status"], "unavailable")
        self.factory.assert_not_called()

    def test_dns_without_gateway_follows_cname_only_for_queried_host(self):
        self.snapshot["ip"]["gateway"] = "Unknown"
        self.sock.recv.return_value = reply("Desk-1.bench.", [
            DNSRR(rrname="device.bench.", rdata="192.0.2.12"),
            DNSRR(rrname="DEVICE.bench.", rdata="192.0.2.12"),
            DNSRR(rrname="device.bench.", rdata="192.0.2.13"),
            DNSRR(rrname="other.bench.", rdata="192.0.2.40"),
            DNSRR(rrname="desk-1.bench.", type="CNAME", rdata="device.bench."),
        ])
        data = connectivity.run(self.snapshot, "DESK-1.Bench.")
        self.assertEqual(data["hostname"], "desk-1.bench")
        self.assertEqual(data["dns"]["addresses"], ["192.0.2.12", "192.0.2.13"])
        self.command.assert_not_called()

    def test_dns_distinguishes_nxdomain_empty_and_invalid_replies(self):
        for payload, status in [(reply(rcode=3), "nxdomain"), (reply(), "ok"),
                                (reply(rcode=2), "error"), (reply(tc=1), "error"),
                                (reply("wrong.test."), "error"), (b"bad", "error"),
                                (bytes(DNS(id=42, qr=1, qd=DNSQR(qname="example.com."))), "error")]:
            self.sock.recv.return_value = payload
            result = connectivity.run(self.snapshot)
            self.assertEqual(result["dns"]["status"], status)
            self.assertEqual(result["dns"]["addresses"], [])
            self.assertEqual(result["gateway"]["status"], "ok")

    def test_no_retry_on_another_dns_server_after_timeout_or_bind_error(self):
        self.sock.recv.side_effect = socket.timeout()
        result = connectivity.run(self.snapshot)
        self.assertEqual(result["dns"]["status"], "timeout")
        self.sock.bind.side_effect = PermissionError()
        result = connectivity.run(self.snapshot)
        self.assertEqual(result["dns"]["status"], "error")
        self.sock.connect.assert_called_once_with(("192.0.2.2", 53))
        self.sock.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
