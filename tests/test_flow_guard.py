"""Fictional nft listings. Never read or change the host firewall."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from installer import flow_guard as guard, flow_local as local


BINDING = dict(address="192.0.2.14", index=6, iface="enx7")
TABLE = "pint_flow_" + "a" * 24
CHAIN = "input_" + "b" * 24
FAIL = subprocess.CalledProcessError(1, "nft")


def listing():
    rows = [{"metainfo": {"json_schema_version": 1}},
            {"table": dict(family="ip", name=TABLE, handle=22)},
            {"chain": dict(family="ip", table=TABLE, name=CHAIN, type="filter",
                           hook="input", prio=-5, policy="accept", handle=1)}]
    for protocol in ("tcp", "udp"):
        expr = [
            {"match": {"op": "!=", "left": {"meta": {"key": "iif"}}, "right": "enx7"}},
            {"match": {"op": "==", "left": {"payload": {"protocol": "ip", "field": "daddr"}},
                       "right": "192.0.2.14"}},
            {"match": {"op": "==", "left": {"payload": {"protocol": protocol, "field": "dport"}},
                       "right": 5201}},
            {"drop": None},
        ]
        rows.append({"rule": dict(family="ip", table=TABLE, chain=CHAIN, expr=expr)})
    return rows


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(local, "RUN", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        self.enterContext(patch.object(guard.secrets, "token_hex", side_effect=["a" * 24, "b" * 24]))
        self.apply = self.enterContext(patch.object(subprocess, "run"))
        self.command = self.enterContext(patch.object(local, "command"))
        self.command.return_value = json.dumps({"nftables": listing()})
        self.record = local.RUN / guard.RECORD

    def test_temporary_drop_only_filter_for_both_protocols(self):
        guard.install(BINDING)
        self.assertTrue(guard.verified())
        self.assertEqual(self.record.stat().st_mode & 0o777, 0o600)
        self.apply.assert_called_once()
        self.assertEqual(self.apply.call_args.args[0], [guard.NFT, "-f", "-"])
        script = self.apply.call_args.kwargs["input"].splitlines()
        self.assertEqual(script[:2], [
            f"create table ip {TABLE}",
            f"add chain ip {TABLE} {CHAIN} {{ type filter hook input priority -5; policy accept; }}",
        ])
        self.assertEqual(len(script), 4)
        for protocol, rule in zip(("tcp", "udp"), script[2:]):
            self.assertEqual(rule, f"add rule ip {TABLE} {CHAIN} iif != 6 ip daddr 192.0.2.14 "
                                   f"{protocol} dport 5201 drop")
            # Model rule matching, including hotspot ingress to the wired IP.
            words = rule.split()

            def drops(index, destination, port):
                return index != int(words[7]) and destination == words[10] and port == int(words[13])

            self.assertTrue(drops(3, "192.0.2.14", 5201))
            self.assertFalse(drops(6, "192.0.2.14", 5201))
            self.assertFalse(drops(3, "192.0.2.14", 5000))
            self.assertFalse(drops(3, "192.0.2.15", 5201))
        with self.assertRaises(ValueError):
            guard.install(BINDING)
        guard.remove()
        self.command.assert_called_with(guard.NFT, "delete", "table", "ip", "handle", "22")
        self.command.reset_mock()
        guard.remove()
        self.command.assert_not_called()

    def test_changed_interface_verdict_hook_or_missing_udp_fails_closed(self):
        guard.install(BINDING)
        for change in (lambda rows: rows.pop(), lambda rows: rows[2]["chain"].update(hook="forward"),
                       lambda rows: rows[3]["rule"]["expr"][0]["match"].update(right=3),
                       lambda rows: rows[4]["rule"]["expr"].pop(),
                       lambda rows: rows[1]["table"].update(flags=["dormant"])):
            rows = listing()
            change(rows)
            self.command.return_value = json.dumps({"nftables": rows})
            self.assertFalse(guard.verified())

    def test_name_collision_and_failed_create_do_not_delete_anything(self):
        self.apply.side_effect = FAIL
        with self.assertRaises(subprocess.CalledProcessError):
            guard.install(BINDING)
        self.assertFalse(guard.verified())
        guard.remove()
        self.command.assert_not_called()

    def test_table_replacement_refuses_cleanup(self):
        guard.install(BINDING)
        rows = listing()
        rows[1]["table"]["handle"] = 23
        self.command.return_value = json.dumps({"nftables": rows})
        self.assertFalse(guard.verified())
        with self.assertRaises(ValueError):
            guard.remove()
        self.assertTrue(self.record.exists())
        self.assertFalse(any("delete" in call.args for call in self.command.call_args_list))

    def test_crash_or_timeout_requires_the_private_chain_nonce(self):
        self.apply.side_effect = subprocess.TimeoutExpired("nft", 2)
        with self.assertRaises(subprocess.TimeoutExpired):
            guard.install(BINDING)
        rows = listing()
        rows[2]["chain"]["name"] = "unrelated"
        self.command.return_value = json.dumps({"nftables": rows})
        with self.assertRaises(ValueError):
            guard.remove()
        self.command.return_value = json.dumps({"nftables": listing()})
        guard.remove()
        self.command.assert_called_with(guard.NFT, "delete", "table", "ip", "handle", "22")

    def test_failed_cleanup_retains_record_until_absence_confirmed(self):
        guard.install(BINDING)
        self.command.side_effect = [self.command.return_value, FAIL]
        with self.assertRaises(subprocess.CalledProcessError):
            guard.remove()
        self.assertTrue(self.record.exists())
        self.command.side_effect = [FAIL, json.dumps({"nftables": []})]
        guard.remove()
        self.assertFalse(self.record.exists())
