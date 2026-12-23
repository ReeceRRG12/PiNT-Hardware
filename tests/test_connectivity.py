"""Offline checks for the on-demand Ethernet diagnostics. No actual sockets or commands."""

import socket
import subprocess
import unittest
from unittest.mock import Mock, patch

from scapy.layers.dns import DNS, DNSQR, DNSRR

from pint import connectivity


def reply(name="example.com.", records=(), **fields):
    return bytes(DNS(id=1001, qr=1, qd=DNSQR(qname=name), an=list(records), **fields))


def ping(*answered):
    """Act as iputils towards a target that only answers the given requests.

    -c normally limits the requests sent. With a deadline (-w), it counts replies
    and iputils keeps sending until enough arrive or time runs out.
    """
    def run(args, **_):
        def option(flag, default=0):
            return float(args[args.index(flag) + 1]) if flag in args else default

        count, interval, deadline = option("-c"), option("-i", 1), option("-w")
        sent = received = 0
        while (received < count and sent * interval < deadline) if deadline else sent < count:
            sent += 1
            received += sent in answered
        output = (f"{sent} packets transmitted, {received} received, "
                  f"{(sent - received) * 100 / sent:.6g}% packet loss, time 600ms\n")
        if received:
            output += "rtt min/avg/max/mdev = 0.882/1.210/1.538/0.328 ms\n"
        failed = received < count if deadline else not received
        return subprocess.CompletedProcess(args, int(failed), stdout=output)
    return run


class ConnectivityTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "health": {"link": "up", "status": "ok", "network_manager": "ok", "now": 1234},
            "interface": {"link": "up"},
            "ip": {"ip": "192.0.2.10", "gateway": "192.0.2.1", "dns": ["192.0.2.2", "192.0.2.3"]},
        }
        self.command = self.stub("subprocess.run", side_effect=ping(1, 2, 3))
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
        # A silent target may still answer later requests, which must never be sent.
        for answered, status, loss in [((1, 2), "partial", 33.3), ((2, 3, 4, 5), "partial", 33.3),
                                       ((3, 4, 5, 6, 7), "partial", 66.7), ((), "timeout", 100)]:
            self.command.side_effect = ping(*answered)
            result = connectivity.run(self.snapshot)
            self.assertEqual(result["gateway"]["status"], status)
            self.assertEqual(result["gateway"]["sent"], 3)
            self.assertEqual(result["gateway"]["received"], len({1, 2, 3}.intersection(answered)))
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

    def test_manual_ping_uses_one_numeric_host_on_eth0_without_dns(self):
        self.snapshot["ip"]["gateway"] = "Unknown"
        result = connectivity.manual(self.snapshot, "ping", "192.0.2.23", lambda: True)
        self.assertEqual(result, {
            "mode": "ping", "target": "192.0.2.23",
            "ping": {"status": "ok", "sent": 3, "received": 3, "loss_percent": 0, "latency_ms": 1.21},
        })
        self.command.assert_called_once()
        args = self.command.call_args.args[0]
        self.assertEqual(args[-1], "192.0.2.23")
        self.assertEqual(args[args.index("-I") + 1], "eth0")
        self.assertEqual(args[args.index("-c") + 1], "3")
        self.assertIn("-n", args)
        self.factory.assert_not_called()

    @patch("pint.trace.run")
    def test_manual_trace_uses_only_validated_address_and_session_guard(self, trace):
        current = Mock(return_value=True)
        trace.return_value = {"status": "reached", "hops": [{"ttl": 1, "address": "192.0.2.1"}]}
        result = connectivity.manual(self.snapshot, "trace", "192.0.2.1", current)
        self.assertEqual(result, {"mode": "trace", "target": "192.0.2.1", "trace": trace.return_value})
        trace.assert_called_once_with("192.0.2.1", current)
        self.command.assert_not_called()
        self.factory.assert_not_called()

    @patch("pint.trace.run")
    def test_manual_addresses_and_gateway_require_one_eligible_host(self, trace):
        self.snapshot["ip"]["subnet"] = "255.255.255.224"
        for target in (None, [], {}, 3221225985, True, "", "192.0.2.010", "192.0.2.1\n",
                       " -n", "-c2", "127.1", "0x7f000001", "192.0.2.3 192.0.2.4", "192.0.2.0/24",
                       "192.0.2.3,192.0.2.4", "192.0.2.3:80", "192.0.2.3;id", "example.com", "::1",
                       "0.0.0.0", "0.7.8.9", "127.42.0.1", "169.254.169.254", "224.0.0.1",
                       "240.0.0.1", "255.255.255.255", "192.168.50.1", "192.168.50.42",
                       "192.0.2.10", "192.0.2.0", "192.0.2.31"):
            with self.subTest(target=target):
                self.snapshot["ip"]["gateway"] = target
                self.assertIsNone(connectivity.ping_gateway(self.snapshot))
                for mode in ("ping", "trace"):
                    with self.assertRaisesRegex(ValueError, "IPv4"):
                        connectivity.manual(self.snapshot, mode, target, lambda: True)
        trace.assert_not_called()
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_gateway_uses_actual_prefix_and_never_guesses_remote_host_bits(self):
        for mask, gateway in (("255.255.255.0", "192.0.2.1"), ("255.255.255.254", "192.0.2.11"),
                              ("255.255.0.0", "192.0.2.0"), ("255.255.0.0", "192.0.2.255"),
                              ("255.255.255.0", "198.51.100.255")):
            self.snapshot["ip"].update(subnet=mask, gateway=gateway)
            self.assertEqual(connectivity.ping_gateway(self.snapshot), gateway)
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_manual_lookup_normalises_name_and_uses_first_eligible_wired_resolver_only(self):
        self.snapshot["ip"]["dns"] = ["::1", "192.168.50.1", "192.0.2.10", "192.0.2.53", "192.0.2.54"]
        result = connectivity.manual(self.snapshot, "nslookup", "EXAMPLE.Com.", lambda: True)
        self.assertEqual(result, {
            "mode": "nslookup", "target": "example.com", "server": "192.0.2.53",
            "dns": {"addresses": ["203.0.113.10"], "latency_ms": 22, "status": "ok"},
        })
        self.sock.connect.assert_called_once_with(("192.0.2.53", 53))
        self.sock.bind.assert_called_once_with(("192.0.2.10", 0))
        self.sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, 25, b"eth0\0")
        self.command.assert_not_called()

    def test_manual_lookup_without_eligible_dns_never_uses_another_interface(self):
        self.snapshot["ip"].update(subnet="255.255.255.0",
                                   dns=["192.168.50.1", "127.0.0.53", "192.0.2.255"])
        result = connectivity.manual(self.snapshot, "nslookup", "example.com", lambda: True)
        self.assertIsNone(result["server"])
        self.assertEqual(result["dns"]["status"], "unavailable")
        self.command.assert_not_called()
        self.factory.assert_not_called()

    def test_manual_unknown_modes_and_invalid_queries_are_not_echoed(self):
        with self.assertRaises(ValueError):
            connectivity.manual(self.snapshot, "unknown", "192.0.2.1", lambda: True)
        for name in ("abc\ndef", "127.1", "192.0.2.1", "é.test", "private.test --help", "a..b", [], None):
            with self.assertRaises(ValueError) as error:
                connectivity.manual(self.snapshot, "nslookup", name, lambda: True)
            self.assertNotIn(str(name), str(error.exception))
        self.command.assert_not_called()
        self.factory.assert_not_called()

    @patch("pint.trace.run")
    def test_manual_diagnostics_and_gateway_require_current_healthy_wired_source(self, trace):
        for key, fields in (("health", {"link": "down"}), ("interface", {"link": "unknown"}),
                            ("health", {"status": "degraded"}), ("health", {"network_manager": "error"}),
                            ("health", {"now": 1228}), ("health", {"now": 1235}),
                            ("ip", {"ip": "Unknown"}), ("ip", {"ip": "192.168.50.1"}),
                            ("ip", {"subnet": "invalid"}), ("ip", {"subnet": None})):
            sample = {**self.snapshot, key: {**self.snapshot[key], **fields}}
            self.assertIsNone(connectivity.ping_gateway(sample))
            for mode in ("ping", "trace", "nslookup"):
                with self.assertRaises(RuntimeError):
                    connectivity.manual(sample, mode, "example.com" if mode == "nslookup" else "192.0.2.1",
                                        lambda: True)
        with self.assertRaises(RuntimeError):
            connectivity.manual(self.snapshot, "ping", "192.0.2.1", lambda: False)
        trace.assert_not_called()
        self.command.assert_not_called()
        self.factory.assert_not_called()

    @patch("pint.trace.run", return_value={"status": "changed", "hops": []})
    def test_manual_results_are_discarded_after_cable_change(self, trace):
        for mode, target in (("ping", "192.0.2.1"), ("trace", "192.0.2.1"), ("nslookup", "example.com")):
            with self.assertRaisesRegex(RuntimeError, "Ethernet changed"):
                connectivity.manual(self.snapshot, mode, target, Mock(side_effect=[True, False]))
        trace.assert_called_once()
        self.command.assert_called_once()
        self.sock.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
