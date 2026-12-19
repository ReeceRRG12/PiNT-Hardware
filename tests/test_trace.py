"""Offline traceroute checks with simulated iputils output and a controlled clock."""

import subprocess
import unittest
from unittest.mock import Mock, patch

from pint import trace


TARGET = "203.0.113.25"


def ping(output, code=1, stderr=""):
    return subprocess.CompletedProcess(["ping"], code, f"PING {TARGET} ({TARGET}) 56(84) bytes of data.\n"
                                       + output + "\n", stderr)


ROUTER = ping("From 192.0.2.1 icmp_seq=1 Time to live exceeded")
SILENT = ping("1 packets transmitted, 0 received, 100% packet loss, time 0ms")
DESTINATION = ping(f"64 bytes from {TARGET}: icmp_seq=1 ttl=60 time=12.41 ms", 0)


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.command = self.enterContext(patch("pint.trace.subprocess.run", return_value=SILENT))
        self.clock = self.enterContext(patch("pint.trace.time")).monotonic
        self.clock.return_value = 100
        self.current = Mock(return_value=True)

    def test_router_silence_then_endpoint(self):
        self.command.side_effect = [ROUTER, SILENT, DESTINATION]
        result = trace.run(TARGET, self.current)
        self.assertEqual(result, {"status": "reached", "hops": [
            {"ttl": 1, "status": "hop", "address": "192.0.2.1", "latency_ms": None},
            {"ttl": 2, "status": "timeout", "address": None, "latency_ms": None},
            {"ttl": 3, "status": "reached", "address": TARGET, "latency_ms": 12.41},
        ]})
        for ttl, call in enumerate(self.command.call_args_list, 1):
            args = call.args[0]
            self.assertEqual((args[0], args[-1]), ("ping", TARGET))
            for option, value in (("-c", "1"), ("-I", "eth0"), ("-t", str(ttl)), ("-w", "1")):
                self.assertEqual(args[args.index(option) + 1], value)
            self.assertIn("-4", args)
            self.assertIn("-n", args)
            self.assertFalse(call.kwargs.get("shell"))
            self.assertEqual(call.kwargs["env"]["LC_ALL"], "C")
            self.assertLessEqual(call.kwargs["timeout"], 1.25)

    def test_unreachable_stops_at_reporting_router_or_local_route_error(self):
        for reply, source in ((ping("From 192.0.2.10 icmp_seq=1 Destination Host Unreachable"), "192.0.2.10"),
                              (ping("", 2, "ping: connect: Network is unreachable"), None)):
            self.command.return_value = reply
            self.assertEqual(trace.run(TARGET, self.current), {"status": "unreachable", "hops": [
                {"ttl": 1, "status": "unreachable", "address": source, "latency_ms": None},
            ]})

    def test_missing_exact_time_is_not_zero(self):
        self.command.return_value = ping(f"64 bytes from {TARGET}: icmp_seq=1 ttl=62 time<1 ms", 0)
        result = trace.run(TARGET, self.current)
        self.assertEqual(result["status"], "reached")
        self.assertIsNone(result["hops"][0]["latency_ms"])

    def test_router_notice_on_stderr_takes_precedence_over_packet_loss(self):
        notice = "From 192.0.2.1 icmp_seq=1 Time to live exceeded"
        self.command.side_effect = [ping(SILENT.stdout, stderr=notice), DESTINATION]
        result = trace.run(TARGET, self.current)
        self.assertEqual(result["hops"][0]["address"], "192.0.2.1")
        self.assertEqual(result["status"], "reached")

    def test_maximum_twelve_attempts_even_on_hard_timeouts(self):
        self.command.side_effect = subprocess.TimeoutExpired("ping", 1.2)
        result = trace.run(TARGET, self.current)
        self.assertEqual(result["status"], "limit")
        self.assertEqual([hop["ttl"] for hop in result["hops"]], list(range(1, 13)))
        self.assertTrue(all(hop["status"] == "timeout" for hop in result["hops"]))
        self.assertEqual(self.command.call_count, 12)

    def test_remaining_budget_clamps_last_probe_and_prevents_another(self):
        self.clock.side_effect = [100, 100, 114.25, 115]
        result = trace.run(TARGET, self.current)
        self.assertEqual(result["status"], "limit")
        self.assertEqual(self.command.call_count, 2)
        self.assertLessEqual(self.command.call_args.kwargs["timeout"], 0.75)

    def test_changed_session_sends_no_more_probes_and_discards_old_replies(self):
        self.current.return_value = False
        changed = {"status": "changed", "hops": []}
        self.assertEqual(trace.run(TARGET, self.current), changed)
        self.command.assert_not_called()
        self.current.return_value = True

        def reconnect(*args, **kwargs):
            self.current.return_value = False
            return DESTINATION

        self.command.side_effect = reconnect
        self.assertEqual(trace.run(TARGET, self.current), changed)
        self.command.assert_called_once()

    def test_rechecks_before_each_new_probe(self):
        self.command.return_value = ROUTER
        self.current.side_effect = [True, True, False]
        self.assertEqual(trace.run(TARGET, self.current), {"status": "changed", "hops": []})
        self.command.assert_called_once()

    def test_invalid_target_never_reaches_ping(self):
        for address in (None, 123, "-f", "host.example", "127.1", "127.0.0.1", "0.0.0.0", "0.0.0.2",
                        "::1", "224.0.0.251", "255.255.255.255", TARGET + " -i 0"):
            self.assertEqual(trace.run(address, self.current), {"status": "error", "hops": []})
        self.command.assert_not_called()

    def test_unexpected_responder_or_process_failure_is_not_success_or_silence(self):
        for failure in (FileNotFoundError(), ping("", 2, "private error"),
                        ping("64 bytes from 192.0.2.222: icmp_seq=1 ttl=61 time=0.22 ms", 0),
                        ping("From 999.0.0.1 icmp_seq=1 Time to live exceeded"),
                        ping("From private.example icmp_seq=1 Time to live exceeded")):
            self.command.side_effect = [ROUTER, failure]
            result = trace.run(TARGET, self.current)
            self.assertEqual(result["status"], "error")
            self.assertEqual([hop["status"] for hop in result["hops"]], ["hop"])
