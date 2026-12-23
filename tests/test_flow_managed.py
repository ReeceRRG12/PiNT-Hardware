"""Fictional lifecycle double, no Flow commands, protocol, pairing or results."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from installer.flow_server import backend
from installer import flow_context as context, flow_local as local


class ProvisionalGroup:
    """Exercise local lease invariants pending a verified managed adapter."""

    def __init__(self, reserved, port_context):
        self.reserved = reserved
        self.ports = set()
        self.port_context = port_context
        self.approved = ("fictional-controller", "fictional-run")
        self.deadline = 600

    def open(self, identity, run, count, now=0):
        if ((identity, run) != self.approved or count not in (2, 4)
                or now >= self.deadline or self.ports):
            return False
        for port in range(5201, 5201 + count):
            if port in self.reserved:
                self.stop()
                return False
            self.reserved.add(port)
            self.ports.add(port)
        return True

    def check(self, now, port_context, connected=True):
        if not connected or now >= self.deadline or self.port_context != port_context:
            self.stop()

    def ready(self):
        return bool(self.ports)

    def poll(self):
        return None if self.ports else 1

    def stop(self):
        self.reserved.difference_update(self.ports)
        self.ports.clear()
        self.approved = None


class ManagedTests(unittest.TestCase):
    def test_managed_cannot_fall_back_to_open_iperf(self):
        with self.assertRaises(ValueError):
            backend("managed")
        factory = backend("managed", lambda request: ProvisionalGroup(set(), request["generation"]))
        session = factory({"generation": 1})
        self.assertTrue(session.open(*session.approved, 2))
        self.assertTrue(session.ready())
        self.assertIsNone(session.poll())
        session.stop()
        self.assertFalse(session.ready())
        self.assertEqual(session.poll(), 1)

    def test_identity_stale_run_expiry_and_collision(self):
        for identity, run, now in (("stranger", "fictional-run", 0),
                                   ("fictional-controller", "old", 0),
                                   ("fictional-controller", "fictional-run", 601)):
            group = ProvisionalGroup(set(), 1)
            self.assertFalse(group.open(identity, run, 2, now))
        for port in (5201, 5202):
            reserved = {port}
            group = ProvisionalGroup(reserved, 1)
            self.assertFalse(group.open(*group.approved, 2))
            self.assertEqual(reserved, {port})
            self.assertFalse(group.ports)

    def test_two_stations_and_finite_lease(self):
        for event in ("cancel", "disconnect", "expiry", "move"):
            group = ProvisionalGroup(set(), 1)
            approved = group.approved
            self.assertTrue(group.open(*approved, 2))
            self.assertEqual(group.ports, {5201, 5202})
            if event == "cancel":
                group.stop()
            else:
                group.check(600 if event == "expiry" else 10, 2 if event == "move" else 1,
                            connected=event != "disconnect")
            self.assertFalse(group.reserved)
            self.assertFalse(group.open(*approved, 2))

    def test_four_stations_capacity_is_directional(self):
        group = ProvisionalGroup(set(), 1)
        self.assertTrue(group.open(*group.approved, 4))
        self.assertEqual(len(group.ports), 4)
        self.assertIsNone(context.capacity(1000, [150]*4, [150]*4))
        for up, down in (([200]*4, []), ([], [250]*4)):
            self.assertIn("faster", context.capacity(1000, up, down))

    def test_later_neighbours_and_expiry_are_not_a_cable_move(self):
        lldp = {"protocol": "LLDP", "chassis_id": "02:00:00:00:00:02", "port_id": "Gi1/0/24", "vlan_id": 21}
        cdp = {"protocol": "CDP", "chassis_id": "Fictional", "port_id": "GigabitEthernet1/0/24", "vlan_id": 21}
        phone = {"protocol": "LLDP", "chassis_id": "Phone", "port_id": "1"}
        with tempfile.TemporaryDirectory() as root, patch.object(local, "RUN", Path(root)):
            session = context.Context({"neighbours": []})
            for heard in ([lldp], [lldp, cdp], [lldp, cdp, phone], [lldp], [], [lldp]):
                self.assertTrue(session.update({"neighbours": heard}), heard)
            for heard in ([dict(lldp, port_id="Gi1/0/25")], [dict(lldp, vlan_id=30)],
                          [dict(lldp, vlan_id=30), cdp], [phone]):
                self.assertFalse(session.update({"neighbours": heard}), heard)

    def test_many_neighbours_do_not_hide_the_known_port(self):
        switch = {"protocol": "LLDP", "chassis_id": "02:00:00:00:00:02", "port_id": "Gi1/0/24", "vlan_id": 21}
        phones = [{"protocol": "CDP", "chassis_id": f"Phone{n}", "port_id": "Port 1"} for n in range(12)]
        with tempfile.TemporaryDirectory() as root, patch.object(local, "RUN", Path(root)):
            for first in ([switch], [*phones, switch]):
                session = context.Context({"neighbours": first})
                for heard in ([*phones, switch], [switch], [*phones, switch]):
                    self.assertTrue(session.update({"neighbours": heard}))
                self.assertFalse(session.update({"neighbours": [*phones, dict(switch, vlan_id=30)]}))
                session.finish()
                saved = local.read("context")
                self.assertLessEqual(len(saved["start"]["advertisements"]), 8)
                self.assertEqual(len(saved["finish"]["advertisements"]), 8)

    def test_context_redaction_and_changed_port(self):
        with tempfile.TemporaryDirectory() as root, patch.object(local, "RUN", Path(root)):
            first = {"interface": {"speed_mbps": 1000, "rx_errors_total": 0},
                     "environment": {"power": "low voltage since boot", "temperature": "55.0 °C"},
                     "neighbours": [{"chassis_id": "Fictional", "port_id": "A", "vlan_id": 2}]}
            session = context.Context(first)
            self.assertTrue(session.update(first))
            self.assertFalse(session.update({"interface": {"rx_errors_total": 1},
                                             "environment": {"power": "low voltage now", "temperature": "81 °C"},
                                             "neighbours": [{"port_id": "B"}]}))
            session.finish()
            data = local.read("context")
            self.assertEqual(len(data["warnings"]), 3)
            self.assertNotIn("Fictional", str(data["warnings"]))
            self.assertEqual((Path(root)/"context").stat().st_mode & 0o777, 0o600)
