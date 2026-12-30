"""Offline regression tests. No listener, HTTP server or diagnostic sends run here."""

import random
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scapy.all import BOOTP, DHCP, DNS, DNSRR, DNSRRSRV, Dot3, Ether, IP, LLC, SNAP, UDP
from scapy.contrib.cdp import CDPAddrRecordIPv4, CDPMsgAddr, CDPMsgDeviceID, CDPv2_HDR

import app
from pint import VERSION, dhcp, network
from pint.discovery import Discovery, _Records


MAC = "02:00:00:00:00:01"
LEASE = """GENERAL.HWADDR:02:00:00:00:00:01
GENERAL.STATE:100 (connected)
GENERAL.CON-UUID:d3cf3a64-9f11-405c-a9bf-471dd0404272
IP4.ADDRESS[1]:192.0.2.4/24
IP4.GATEWAY:192.0.2.1
IP4.DNS[1]:192.0.2.8
IP4.DNS[2]:192.0.2.9
IP4.DOMAIN[1]:bench.test
DHCP4.OPTION[1]:dhcp_server_identifier = 192.0.2.5
DHCP4.OPTION[2]:domain_name_servers = 192.0.2.8 192.0.2.9
DHCP4.OPTION[3]:dhcp_lease_time = 3600
"""
UNMANAGED = LEASE.replace("100 (connected)", "10 (unmanaged)")
WIRED_ADDRESS = """[{"ifname":"eth0","addr_info":[
    {"family":"inet","local":"198.51.100.42","prefixlen":25,"scope":"global","dynamic":true}
]}]"""
WIRED_ROUTES = """[{"dst":"default","gateway":"198.51.100.1","metric":240},
                   {"dst":"default","gateway":"198.51.100.2","metric":450},
                   {"dst":"default","dev":"wlan0","gateway":"192.0.2.1","metric":50}]"""
WIRED_LEASE = """ip_address='198.51.100.42'
dhcp_server_identifier='198.51.100.3'
domain_name_servers="198.51.100.4 198.51.100.5"
domain_name='studio.test'
dhcp_lease_time=3600
"""


def uint16(value):
    return value.to_bytes(2, "big")


def tlv(kind, value):
    return uint16(kind << 9 | len(value)) + value


def advertisement(chassis=b"\x07SwitchA", port=b"Gi1/0/1", vlan=None, ttl=120):
    frame = b"\0" * 12 + b"\x88\xcc"
    frame += tlv(1, chassis) + tlv(2, b"\x05" + port) + tlv(3, uint16(ttl))
    frame += tlv(4, b"Office") + tlv(6, b"")
    if vlan is not None:
        frame += tlv(127, b"\x00\x80\xc2\x01" + uint16(vlan))
    return frame + tlv(0, b"")


def cdp(name=b"SwitchC", port=b"Gi1/0/9", vlan=99):
    body = b"\x02\xb4\x00\x00"
    for kind, value in ((1, name), (3, port), (10, uint16(vlan))):
        body += uint16(kind) + uint16(len(value) + 4) + value
    body = b"\xaa\xaa\x03\x00\x00\x0c\x20\x00" + body
    return b"\x01\x00\x0c\xcc\xcc\xcc" + bytes(6) + uint16(len(body)) + body


def dns(*answers, extra=()):
    packet = DNS(qr=1, aa=1, qd=[], an=list(answers), ar=list(extra))
    return DNS(bytes(packet))


def link(state="up", counter=1, rx=100, now=None):
    return {"link": state, "carrier_changes": counter, "rx_bytes_total": rx,
            "sample_time": time.monotonic() if now is None else now}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.discovery = Discovery()
        instance = "Study._http._tcp.local."
        self.ptr = DNSRR(rrname="_http._tcp.local.", type="PTR", ttl=120, rdata=instance)
        self.srv = DNSRRSRV(rrname=instance, target="DEMO.local.", port=80, ttl=120)
        self.address = DNSRR(rrname="demo.local.", rdata="192.0.2.22", ttl=30)

    def test_lldp_textual_id_port_description_and_fresh_advertisements(self):
        self.discovery.ingest("lldp", advertisement(vlan=21))
        self.discovery.ingest("lldp", advertisement(b"\x07SwitchB"))
        a, b = self.discovery.list_neighbours()
        self.assertEqual((a["chassis_id"], b["chassis_id"]), ("SwitchA", "SwitchB"))
        self.assertEqual((a["port_id"], a["port_description"]), ("Gi1/0/1", "Office"))
        self.assertEqual(a["vlan_id"], 21)
        self.assertNotIn("vlan_id", b)
        self.discovery.ingest("lldp", advertisement())
        self.assertTrue(all("vlan_id" not in row for row in self.discovery.list_neighbours()))

    def test_lldp_mac_and_per_port_withdrawal(self):
        chassis = b"\x04\x02\x00\x00\x00\x00\x01"
        self.discovery.ingest("lldp", advertisement(chassis))
        self.discovery.ingest("lldp", advertisement(chassis, port=b"Gi1/0/2"))
        self.assertEqual(len(self.discovery.list_neighbours()), 2)
        self.discovery.ingest("lldp", advertisement(chassis, ttl=0))
        row, = self.discovery.list_neighbours()
        self.assertEqual((row["port_id"], row["chassis_id"]), ("Gi1/0/2", MAC))

    def test_cdp_real_ipv4_record_with_protocol_and_length(self):
        frame = (
            Dot3(src=MAC, dst="01:00:0c:cc:cc:cc") /
            LLC(dsap=0xaa, ssap=0xaa, ctrl=3) / SNAP(OUI=12, code=0x2000) /
            CDPv2_HDR(ttl=180, msg=[
                CDPMsgDeviceID(val=b"Bench"),
                CDPMsgAddr(addr=[CDPAddrRecordIPv4(addr="192.0.2.17")]),
            ])
        )
        self.discovery.ingest("cdp", Dot3(bytes(frame)))
        row, = self.discovery.list_neighbours()
        self.assertEqual((row["mgmt_ip"], row["ttl"]), ("192.0.2.17", 180))
        frame[CDPv2_HDR].ttl = 0
        self.discovery.ingest("cdp", Dot3(bytes(frame)))
        self.assertEqual(self.discovery.list_neighbours(), [])

    def test_invalid_or_unrelated_frames_are_ignored(self):
        self.discovery.ingest("lldp", advertisement(vlan=20)[:-3])
        self.discovery.ingest("cdp", bytes(64))
        self.discovery.ingest("mdns", DNS(qr=0, an=[self.ptr]))
        self.assertEqual(self.discovery.list_neighbours(), [])
        self.assertEqual(self.discovery.list_services(), [])

    def test_incomplete_advertisement_cannot_replace_or_withdraw_a_port(self):
        rng = random.Random(845)
        for _ in range(16):
            port = f"Étage-{rng.randrange(10000)}".encode()
            vlan = rng.randint(1, 4094)
            cache = Discovery()
            frame = advertisement(port=port, vlan=vlan)
            cache.ingest("lldp", frame + bytes(8))  # Valid Ethernet padding.
            update = advertisement(port=port, vlan=vlan % 4094 + 1)
            for candidate in (update, advertisement(port=port, ttl=0)):
                ends, offset = [], 14
                while offset < len(candidate):
                    offset += 2 + (int.from_bytes(candidate[offset:offset + 2], "big") & 0x1ff)
                    ends.append(offset)
                # From the TTL onwards, a frame that stops between TLVs or half-way through the
                # end marker has lost nothing else.
                for end in set(range(len(candidate))) - {*ends[2:], len(candidate) - 1}:
                    cache.ingest("lldp", candidate[:end])
                cache.ingest("lldp", candidate[:-2] + tlv(0, b"bad"))
                row, = cache.list_neighbours()
                self.assertEqual((row["port_id"], row.get("vlan_id")), (port.decode(), vlan))
            cache.ingest("lldp", advertisement(port=port, ttl=0))
            self.assertEqual(cache.list_neighbours(), [])

    def test_switch_that_leaves_out_the_end_marker_is_shown(self):
        # 802.1AB asks senders for the marker, but no receive rule discards an advert
        # without it (IEEE 802.1 revision request 0027).
        frame = advertisement(port=b"Gi1/0/24", vlan=21)
        self.assertEqual(frame[-2:], b"\0\0")
        self.discovery.ingest("lldp", frame[:-2] + b"\x0a")  # One byte into another TLV.
        self.assertEqual(self.discovery.list_neighbours(), [])
        # A 59-byte frame gains a single padding byte on the way to the 60-byte minimum.
        for padding in (b"", b"\0"):
            with self.subTest(padding=padding):
                self.discovery.ingest("lldp", frame[:-2] + padding)
                row, = self.discovery.list_neighbours()
                self.assertEqual((row["port_id"], row["vlan_id"]), ("Gi1/0/24", 21))
                self.discovery.ingest("lldp", advertisement(port=b"Gi1/0/24", ttl=0)[:-2] + padding)
                self.assertEqual(self.discovery.list_neighbours(), [])

    def test_vlan_tags_do_not_hide_a_switch(self):
        # Scapy puts back the tag that Linux removed. CDP from a trunk whose native
        # VLAN is not 1 arrives tagged with VLAN 1. LLDP can carry a priority tag.
        for kind, frame, name in (("cdp", cdp(), "SwitchC"), ("lldp", advertisement(vlan=21), "SwitchA")):
            untagged = Discovery()
            untagged.ingest(kind, Ether(frame))
            expected, = untagged.list_neighbours()
            self.assertEqual(expected["chassis_id"], name)
            for tag in (b"\x81\x00\x00\x01", b"\x81\x00\xe0\x00", b"\x88\xa8\x00\x05\x81\x00\x00\x01"):
                with self.subTest(kind=kind, tag=tag.hex()):
                    tagged = Discovery()
                    tagged.ingest(kind, Ether(frame[:12] + tag + frame[12:]))
                    row, = tagged.list_neighbours()
                    self.assertEqual(row, dict(expected, last_seen=row["last_seen"]))

    def test_vlan_zero_is_unknown(self):
        self.discovery.ingest("lldp", advertisement(vlan=0))
        self.discovery.ingest("cdp", cdp(vlan=0))
        rows = self.discovery.list_neighbours()
        self.assertEqual([row["protocol"] for row in rows], ["LLDP", "CDP"])
        self.assertTrue(all("vlan_id" not in row for row in rows))

    def test_refreshed_neighbours_keep_their_place(self):
        def names():
            return [row["chassis_id"] for row in self.discovery.list_neighbours()]

        with patch("time.monotonic", return_value=100) as clock:
            switch, phone = advertisement(b"\x07Switch"), advertisement(b"\x07Phone")
            for frame in (switch, phone, switch, phone, phone, switch):
                self.discovery.ingest("lldp", frame)
                self.assertEqual(names()[0], "Switch")
            self.discovery.ingest("lldp", advertisement(b"\x07Switch", ttl=0))
            self.discovery.ingest("lldp", switch)
            self.assertEqual(names(), ["Phone", "Switch"])
            # An expired neighbour starts again, even if nobody opened the dashboard meanwhile.
            clock.return_value = 200
            self.discovery.ingest("lldp", switch)
            clock.return_value = 230
            self.discovery.ingest("lldp", phone)
            self.assertEqual(names(), ["Switch", "Phone"])

    def test_full_table_drops_the_least_recently_heard(self):
        records = _Records(2)
        for key in ("first", "second", "first", "third"):
            records.put(key, {"key": key}, 60)
        self.assertEqual([row["key"] for row in records.rows(time.monotonic())], ["first", "third"])

    def test_full_table_reclaims_expired_rows_before_dropping_live_ones(self):
        records = _Records(2)
        with patch("time.monotonic", return_value=100) as clock:
            records.put("switch", {"key": "switch"}, 120)
            records.put("phone", {"key": "phone"}, 1)
            clock.return_value += 1
            # A new advert can arrive before the next dashboard request expires old rows.
            records.put("speaker", {"key": "speaker"}, 60)
            records.expire(clock.return_value)
            self.assertEqual([row["key"] for row in records.rows(clock.return_value)], ["switch", "speaker"])

    def test_mdns_multiple_additional_records_and_late_address(self):
        for packets in (
            [dns(self.ptr, extra=[self.srv, self.address])],
            [dns(self.ptr, extra=[self.address, self.srv])],
            [dns(self.ptr), dns(self.srv), dns(self.address)],
        ):
            cache = Discovery()
            for packet in packets:
                cache.ingest("mdns", packet)
            row, = cache.list_services()
            self.assertEqual((row["friendly"], row["ip"]), ("Study", "192.0.2.22"))

    def test_mdns_goodbye(self):
        self.discovery.ingest("mdns", dns(self.ptr))
        self.ptr.ttl = 0
        self.discovery.ingest("mdns", dns(self.ptr))
        self.assertEqual(self.discovery.list_services(), [])

    def test_replies_to_our_query_last_until_the_next_ones(self):
        def receive(port, ttl):
            for record in (self.ptr, self.srv, self.address):
                record.ttl = ttl
            packet = (Ether(src=MAC, dst=MAC) / IP(src="192.0.2.22", dst="192.0.2.4") /
                      UDP(sport=5353, dport=port) / dns(self.ptr, extra=[self.srv, self.address]))
            self.discovery.ingest("mdns", Ether(bytes(packet)))

        def addresses():
            return [row["ip"] for row in self.discovery.list_services()]

        with patch("time.monotonic", return_value=100) as clock:
            receive(5353, 10)  # Announcements keep their own TTL.
            clock.return_value = 111
            self.assertEqual(addresses(), [])
            receive(40000, 10)
            clock.return_value = 111 + 121  # Two minutes on, with one round of replies lost
            self.assertEqual(addresses(), ["192.0.2.22"])
            clock.return_value = 111 + 151
            self.assertEqual(addresses(), [])
            receive(5353, 4500)
            receive(40000, 10)  # Never shortens an announcement
            clock.return_value += 4000
            self.assertEqual(addresses(), ["192.0.2.22"])
            receive(40000, 0)
            self.assertEqual(addresses(), [])

    def test_only_speaker_names_drop_an_address_prefix(self):
        for kind, name, friendly in (("_raop._tcp", "0200000000AB@Kitchen", "Kitchen"),
                                     ("_http._tcp", "Printer @ Reception", "Printer @ Reception")):
            instance = f"{name}.{kind}.local."
            self.discovery.ingest("mdns", dns(DNSRR(rrname=kind + ".local.", type="PTR", ttl=120, rdata=instance)))
            self.assertIn(friendly, [row["friendly"] for row in self.discovery.list_services()])

    def test_independent_monotonic_expiry(self):
        with patch("time.monotonic", return_value=100) as clock:
            self.discovery.ingest("lldp", advertisement())
            self.discovery.ingest("mdns", dns(self.ptr, extra=[self.srv, self.address]))
            clock.return_value = 131
            self.assertEqual(self.discovery.list_services()[0]["ip"], "Unknown")
            self.assertEqual(self.discovery.list_neighbours()[0]["age_seconds"], 31)
            clock.return_value = 220
            self.assertEqual(self.discovery.list_services(), [])
            self.assertEqual(self.discovery.list_neighbours(), [])


class InterfaceTests(unittest.TestCase):
    @patch("pint.network._nmcli", return_value=LEASE)
    def test_wired_lease(self, nmcli):
        data, lease = network.configuration()
        self.assertEqual(nmcli.call_args.args[-3:], ("device", "show", "eth0"))
        self.assertEqual(data["gateway"], "192.0.2.1")
        self.assertEqual(data["dns"], ["192.0.2.8", "192.0.2.9"])
        self.assertEqual(data["subnet"], "255.255.255.0")
        self.assertTrue(data["dhcp_enabled"])
        self.assertEqual(data["dhcp_server"], "192.0.2.5")
        rows = {option["option"]: option["value"] for option in dhcp.lease_options(lease)}
        self.assertEqual(rows[6], "192.0.2.8 192.0.2.9")
        self.assertEqual(rows[51], "1h")

    def test_classless_routes_from_networkmanager_and_dhcpcd(self):
        for key in ("rfc3442_classless_static_routes", "classless_static_routes"):
            row, = dhcp.lease_options({key: "198.51.100.0/24 192.0.2.1"})
            self.assertEqual((row["option"], row["value"], row["flag"]),
                             (121, "198.51.100.0/24 192.0.2.1", "notable"))

    def test_unknown_is_not_static(self):
        config = LEASE.split("DHCP4")[0]
        for method, expected in [("manual", False), ("auto", True), (OSError(), None)]:
            with patch("pint.network._nmcli", side_effect=[config, method]):
                data, _ = network.configuration()
                self.assertIs(data["dhcp_enabled"], expected)

    def test_missing_or_ambiguous_device_state_cannot_confirm_a_wired_lease(self):
        for state in ("", "GENERAL.STATE:--", "GENERAL.STATE:100 (connected)\nGENERAL.STATE:70 (connecting)"):
            output = LEASE.replace("GENERAL.STATE:100 (connected)", state)
            with self.subTest(state=state), patch("pint.network._nmcli", return_value=output):
                data, lease = network.configuration()
                self.assertEqual(data["mac"], MAC)
                self.assertEqual((data["ip"], data["gateway"], data["dns"], lease),
                                 ("Unknown", "Unknown", [], {}))

    def test_activating_profile_does_not_echo_previous_lease(self):
        transitional = LEASE.replace("100 (connected)", "70 (connecting)")
        with patch("pint.network._nmcli", return_value=transitional):
            data, lease = network.configuration()
        self.assertEqual(data["mac"], MAC)
        self.assertEqual(data["ip"], "Unknown")
        self.assertEqual(lease, {})

    @patch("pint.network._nmcli", return_value=UNMANAGED)
    def test_unmanaged_wired_address_and_matching_lease(self, _nmcli):
        with patch("pint.network._output", side_effect=[WIRED_ADDRESS, WIRED_ROUTES, WIRED_LEASE]) as read:
            data, lease = network.configuration()
        self.assertEqual([call.args for call in read.call_args_list], [
            ("ip", "-j", "-4", "address", "show", "dev", "eth0"),
            ("ip", "-j", "-4", "route", "show", "default", "dev", "eth0"),
            ("/sbin/dhcpcd", "-U", "eth0"),
        ])
        self.assertEqual(data["mac"], MAC)
        self.assertEqual(data["ip"], "198.51.100.42")
        self.assertEqual(data["subnet"], "255.255.255.128")
        self.assertEqual(data["gateway"], "198.51.100.1")
        self.assertEqual(data["dns"], ["198.51.100.4", "198.51.100.5"])
        self.assertEqual(data["domain"], "studio.test")
        self.assertTrue(data["dhcp_enabled"])
        self.assertEqual(data["dhcp_server"], "198.51.100.3")
        self.assertEqual(lease["dhcp_lease_time"], "3600")

    @patch("pint.network._nmcli", return_value=UNMANAGED)
    def test_unmanaged_rejects_stale_or_unreadable_lease(self, _nmcli):
        address = WIRED_ADDRESS.replace(',"dynamic":true', '')
        for dump in (WIRED_LEASE.replace(".42", ".99"), PermissionError(),
                     subprocess.CalledProcessError(1, "dhcpcd")):
            with patch("pint.network._output", side_effect=[address, "[]", dump]):
                data, lease = network.configuration()
            self.assertIsNone(data["dhcp_enabled"])
            self.assertEqual(data["gateway"], "Unknown")
            self.assertEqual(data["ip"], "198.51.100.42")
            self.assertEqual(data["dns"], [])
            self.assertEqual(lease, {})
        with patch("pint.network._output", side_effect=[WIRED_ADDRESS, WIRED_ROUTES, OSError()]):
            data, lease = network.configuration()
        self.assertTrue(data["dhcp_enabled"])
        self.assertEqual(data["dhcp_server"], "Unknown")
        self.assertEqual(lease, {})

    @patch("pint.network._nmcli", return_value=UNMANAGED)
    def test_unmanaged_without_address_skips_route_and_lease(self, _nmcli):
        with patch("pint.network._output", side_effect=["[]"]):
            data, lease = network.configuration()
        self.assertEqual(data["ip"], "Unknown")
        self.assertIsNone(data["dhcp_enabled"])
        self.assertEqual(lease, {})

    def test_no_interface_never_returns_healthy_zero_counters(self):
        with patch("pathlib.Path.read_text", side_effect=OSError()):
            data = network.sample()
        self.assertEqual(data["link"], "unknown")
        self.assertIsNone(data["speed_mbps"])
        self.assertIsNone(data["rx_errors_total"])

    def test_rates_require_a_valid_non_decreasing_pair(self):
        first = link(now=1)
        second = link(rx=300, now=3)
        self.assertEqual(network.rates(second, first)["rx_bps"], 800)
        self.assertIsNone(network.rates(second, None)["rx_bps"])
        self.assertIsNone(network.rates(link(rx=1, now=4), second)["rx_bps"])
        self.assertIsNone(network.rates(link(rx=None, now=4), second)["rx_bps"])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.monitor = app.Monitor(active=False)
        self.monitor.update_link(link())

    def test_fast_cable_move_resets_everything_even_when_still_up(self):
        self.monitor.discovery.ingest("lldp", advertisement(vlan=21))
        self.monitor.ip["ip"] = "192.0.2.2"
        self.monitor.dhcp["options"] = [{"option": 6}]
        self.monitor.update_link(link(counter=3, rx=1000))
        self.assertEqual(self.monitor.generation, 2)
        self.assertEqual(self.monitor.discovery.list_neighbours(), [])
        self.assertEqual(self.monitor.ip["ip"], "Unknown")
        self.assertEqual(self.monitor.dhcp["options"], [])
        self.assertIsNone(self.monitor.interface["rx_bps"])

    def test_session_uses_deltas_and_resets_on_fast_replug(self):
        monitor = app.Monitor(active=False)
        start = time.monotonic() - 3
        first = dict(link(now=start), tx_bytes_total=55, rx_errors_total=68, tx_errors_total=1,
                     rx_dropped_total=9, tx_dropped_total=0)
        second = dict(first, sample_time=start + 3, rx_bytes_total=400, tx_bytes_total=205,
                      rx_errors_total=69, tx_dropped_total=3)
        monitor.update_link(first)
        monitor.update_link(second)
        with patch("time.monotonic", return_value=start + 3.5):
            reading = monitor.snapshot()
        self.assertEqual(reading["session"], {
            "age_seconds": 3, "rx_errors": 1, "tx_errors": 0, "rx_dropped": 0, "tx_dropped": 3,
            "samples": [{"rx_bps": 800, "tx_bps": 400}],
        })
        self.assertEqual(reading["interface"]["rx_errors_total"], 69)
        monitor.update_link(dict(second, carrier_changes=3))
        new = monitor.snapshot()
        self.assertNotEqual(reading["health"]["generation"], new["health"]["generation"])
        self.assertEqual(new["session"]["rx_errors"], 0)
        self.assertEqual(new["session"]["samples"], [])
        self.assertEqual(reading["session"]["tx_dropped"], 3)

    def test_unplugged_or_unknown_has_no_session(self):
        for state in ("down", "unknown"):
            self.monitor.update_link(dict(link(state), tx_errors_total=9))
            session = self.monitor.snapshot()["session"]
            self.assertIsNone(session["age_seconds"])
            for key in network.LinkSession.COUNTERS:
                self.assertIsNone(session[key])
            self.assertEqual(session["samples"], [])

    def test_counter_reset_or_missing_baseline_does_not_claim_zero(self):
        monitor = app.Monitor(active=False)
        monitor.update_link(dict(link(), rx_errors_total=42, tx_errors_total=None))
        monitor.update_link(dict(link(), rx_errors_total=51, tx_errors_total=8))
        self.assertIsNone(monitor.snapshot()["session"]["tx_errors"])
        # Even a drop to a value above the first sample indicates a reset.
        monitor.update_link(dict(link(), rx_errors_total=50))
        self.assertIsNone(monitor.snapshot()["session"]["rx_errors"])
        monitor.update_link(dict(link(), rx_errors_total=60))
        self.assertIsNone(monitor.snapshot()["session"]["rx_errors"])

    def test_history_is_chronological_bounded_and_expires_on_stall(self):
        monitor = app.Monitor(active=False)
        for i in range(80):
            monitor.update_link(link(now=i, rx=i * i))
        with patch("time.monotonic", return_value=79):
            rows = monitor.snapshot()["session"]["samples"]
            self.assertEqual(len(rows), 60)
            self.assertEqual(rows[0], {"rx_bps": (20**2 - 19**2) * 8, "tx_bps": None})
            self.assertEqual(rows[-1], {"rx_bps": (79**2 - 78**2) * 8, "tx_bps": None})
        with patch("time.monotonic", return_value=139):
            self.assertEqual(monitor.snapshot()["session"]["samples"], [])

    def test_snapshot_contains_the_legacy_api_payloads_for_one_session(self):
        self.monitor.discovery.ingest("lldp", advertisement(vlan=21))
        with patch("pint.network._nmcli", return_value=LEASE):
            self.monitor.refresh_config()
        with patch.object(app, "monitor", self.monitor), patch("time.time", return_value=1234), \
                patch("time.monotonic", return_value=time.monotonic()):
            client = app.app.test_client()
            snapshot = client.get("/api/snapshot").json
            for panel in ("health", "ip", "interface", "neighbours", "mdns", "dhcp"):
                self.assertEqual(snapshot[panel], client.get("/api/" + panel).json)
            self.assertEqual(snapshot["neighbours"][0]["vlan_id"], 21)
            self.assertTrue(snapshot["dhcp"]["options"])
            self.monitor.update_link(link("down"))
            current = client.get("/api/snapshot").json
            self.assertEqual(current["neighbours"], [])
            self.assertEqual(current["dhcp"]["status"], "no-link")
            self.assertEqual(current["ip"]["ip"], "Unknown")
            self.assertEqual(current["health"]["link"], "down")

    def test_passive_mode_and_no_link_never_start_probes(self):
        with patch("pint.dhcp.probe") as probe, patch("pint.network.query_mdns") as query:
            with patch("pint.network._nmcli", return_value=LEASE):
                self.monitor.refresh_config()
            self.monitor.listeners["mdns"] = "running"
            self.monitor.active_queries()
            self.assertEqual(self.monitor.dhcp["status"], "passive")
            self.assertTrue(self.monitor.dhcp["options"])
            self.monitor.active = True
            self.monitor.update_link(link("down"))
            self.monitor.active_queries()
            self.assertEqual(self.monitor.dhcp["status"], "no-link")
            probe.assert_not_called()
            query.assert_not_called()

    def test_offer_from_a_previous_cable_session_is_discarded(self):
        def old_offer(iface, current):
            self.monitor.update_link(link(counter=3))
            self.assertFalse(current())
            return [{"option": 6}]

        self.monitor.active = True
        with patch("pint.dhcp.probe", side_effect=old_offer):
            self.monitor.active_queries()
        self.assertEqual(self.monitor.dhcp["status"], "waiting")
        self.assertEqual(self.monitor.dhcp["options"], [])

    def test_in_flight_nmcli_from_previous_port_is_discarded(self):
        def old_configuration():
            self.monitor.update_link(link(counter=3))
            return {"ip": "192.0.2.22"}, {"dhcp_lease_time": "120"}

        with patch("pint.network.configuration", side_effect=old_configuration):
            self.monitor.refresh_config()
        self.assertEqual(self.monitor.ip["ip"], "Unknown")
        self.assertEqual(self.monitor.dhcp["options"], [])
        self.assertEqual(self.monitor.next_config, 0)

    def test_config_error_does_not_leave_the_old_lease_live(self):
        self.monitor.listeners.update(dict.fromkeys(app.FILTERS, "running"))
        with patch("pint.network._nmcli", side_effect=[LEASE, OSError()]):
            self.monitor.refresh_config()
            self.assertEqual(self.monitor.health()["status"], "ok")
            self.monitor.next_config = 0
            with self.assertLogs("pint", "ERROR"):
                self.monitor.refresh_config()
        self.assertEqual(self.monitor.health()["status"], "degraded")
        self.assertEqual(self.monitor.dhcp["status"], "error")
        self.assertEqual(self.monitor.dhcp["options"], [])
        self.assertIsNone(self.monitor.ip["dhcp_enabled"])

    def test_timeout_and_offer_are_distinct(self):
        self.monitor.active = True
        with patch("pint.dhcp.probe", side_effect=[None, []]):
            self.monitor.active_queries()
            self.assertEqual(self.monitor.dhcp["status"], "timeout")
            self.monitor.update_link(link(counter=3))
            self.monitor.active_queries()
            self.assertEqual(self.monitor.dhcp["status"], "offer")

    def test_unanswered_dhcp_probes_retry_soon_then_back_off(self):
        clock = self.enterContext(patch("time.monotonic", return_value=1000))
        self.monitor.active = True
        sent = []

        def probe(iface, current):
            sent.append(clock.return_value - start)
            clock.return_value += 10
            if len(sent) == 2:
                raise OSError("Network is down")
            return [] if len(sent) == 4 else None

        with patch("pint.dhcp.probe", side_effect=probe), self.assertLogs("pint", "ERROR"):
            for counter in (3, 5):  # A new cable session starts the pattern again.
                self.monitor.update_link(link(counter=counter))
                sent.clear()
                start = clock.return_value
                while clock.return_value < start + 400:
                    self.monitor.active_queries()
                    clock.return_value += 1
                # Waits 5, 10 and 20 seconds after each failure, then 300 after an offer.
                self.assertEqual(sent, [0, 15, 35, 65, 375, 390])

    def capture_switch(self, kind, frame, counter):
        # Use the real receive callback with a simulated kernel carrier counter.
        with tempfile.TemporaryDirectory() as folder, patch.object(network, "_ROOT", Path(folder)):
            if counter is not None:
                (Path(folder) / "carrier_changes").write_text(str(counter))

            def capture(**kwargs):
                kwargs["started_callback"]()
                kwargs["prn"](frame)

            with patch("app.sniff", side_effect=capture), self.assertLogs("pint", "ERROR"):
                self.monitor.listen(kind)

    def test_first_switch_adverts_before_link_sample_are_kept_on_the_right_port(self):
        for initial in (None, link("down", 2), link("up", 1)):
            with self.subTest(initial=initial):
                self.monitor = app.Monitor(active=False)
                if initial:
                    self.monitor.update_link(initial)
                self.capture_switch("lldp", advertisement(), 3)
                self.capture_switch("cdp", cdp(), 3)
                self.assertEqual(self.monitor.snapshot()["neighbours"], [])
                self.monitor.update_link(link("up", 3))
                rows = self.monitor.snapshot()["neighbours"]
                self.assertEqual([row["protocol"] for row in rows], ["LLDP", "CDP"])
                self.monitor.update_link(link("up", 5))
                self.assertEqual(self.monitor.snapshot()["neighbours"], [])

    def test_early_adverts_cannot_cross_another_carrier_change(self):
        self.capture_switch("lldp", advertisement(), 3)
        self.monitor.update_link(link("up", 5))
        self.assertEqual(self.monitor.snapshot()["neighbours"], [])
        self.capture_switch("lldp", advertisement(), 7)
        self.capture_switch("cdp", cdp(), 9)
        self.monitor.update_link(link("up", 9))
        self.assertEqual([row["protocol"] for row in self.monitor.snapshot()["neighbours"]], ["CDP"])

    def test_early_adverts_survive_a_sample_already_in_progress(self):
        self.monitor.discovery.ingest("lldp", advertisement())
        sampling = link("down", 2)
        self.capture_switch("cdp", cdp(), 3)
        self.monitor.update_link(sampling)
        self.assertEqual(self.monitor.snapshot()["neighbours"], [])
        self.monitor.update_link(link("up", 3))
        self.assertEqual([row["protocol"] for row in self.monitor.snapshot()["neighbours"]], ["CDP"])

    def test_early_advert_withdrawal_expiry_and_missing_counter(self):
        self.monitor.update_link(link("down", 2))
        self.capture_switch("cdp", cdp(name=b"NoCounter"), None)
        self.capture_switch("lldp", advertisement(), 3)
        self.capture_switch("lldp", advertisement(ttl=0), 3)
        with patch("time.monotonic", return_value=time.monotonic() - 10):
            self.capture_switch("cdp", cdp(), 3)
            self.capture_switch("lldp", advertisement(chassis=b"\x07Expired", ttl=1), 3)
        self.monitor.update_link(link("up", 3))
        self.assertEqual([row["protocol"] for row in self.monitor.snapshot()["neighbours"]], ["CDP"])

    def test_health_tracks_socket_readiness_and_failure(self):
        self.monitor.update_link(link("down"))
        self.monitor.listeners.update(cdp="running", mdns="running")

        def capture(**kwargs):
            self.assertEqual(kwargs["iface"], "eth0")
            self.assertEqual(self.monitor.health()["status"], "starting")
            kwargs["started_callback"]()
            self.assertEqual(self.monitor.health()["status"], "ok")
            self.monitor.update_link(link())
            kwargs["prn"](advertisement())

        with patch("app.sniff", side_effect=capture), patch("pint.network.carrier_changes", return_value=1), \
                self.assertLogs("pint", "ERROR"):
            self.monitor.listen("lldp")
        self.assertEqual(len(self.monitor.discovery.list_neighbours()), 1)
        self.assertEqual(self.monitor.health()["listeners"]["lldp"], "error")
        self.assertEqual(self.monitor.health()["status"], "degraded")

    def test_flask_routes_and_headers(self):
        with patch.object(app, "monitor", self.monitor):
            client = app.app.test_client()
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])
            for resource in ("health", "neighbours", "mdns", "ip", "interface", "dhcp", "snapshot"):
                response = client.get("/api/" + resource)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.is_json)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(client.get("/api/health").json["version"], VERSION)

    def test_single_process_loopback_only(self):
        with patch("app.monitor.start") as start, patch("waitress.serve") as serve:
            app.main()
        start.assert_called_once()
        serve.assert_called_once_with(app.app, host="127.0.0.1", port=5000, max_request_body_size=4096)


class ProbeTests(unittest.TestCase):
    @patch("pint.network.socket.socket")
    def test_mdns_uses_wired_source_address(self, socket_factory):
        network.query_mdns("192.0.2.4")
        sock = socket_factory.return_value.__enter__.return_value
        sock.setsockopt.assert_any_call(
            socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("192.0.2.4"),
        )
        self.assertTrue(sock.sendto.called)
        for call in sock.sendto.call_args_list:
            packet, target = call.args
            self.assertEqual(target, ("224.0.0.251", 5353))
            self.assertEqual(DNS(packet).qr, 0)

    @patch("pint.dhcp.get_if_hwaddr", return_value=MAC)
    @patch("pint.dhcp.sendp")
    def test_subscribe_before_send_real_mac_and_multiple_dns_servers(self, send, _mac):
        def capture(**kwargs):
            send.assert_not_called()
            kwargs["started_callback"]()
            discover = send.call_args.args[0]
            self.assertEqual(discover.src, MAC)
            self.assertEqual(discover[BOOTP].chaddr, bytes.fromhex(MAC.replace(":", "")))
            options = DHCP(options=[
                ("message-type", "offer"), ("name_server", "192.0.2.8", "192.0.2.9"), "end",
            ])
            packet = BOOTP(op=2, xid=discover[BOOTP].xid,
                           chaddr=discover[BOOTP].chaddr) / DHCP(bytes(options))
            self.assertTrue(kwargs["lfilter"](packet))
            other = packet.copy()
            other.xid += 1
            self.assertFalse(kwargs["lfilter"](other))
            return [packet]

        with patch("pint.dhcp.sniff", side_effect=capture):
            rows = dhcp.probe("eth0", lambda: True)
        self.assertEqual(rows[0]["value"], "192.0.2.8, 192.0.2.9")


if __name__ == "__main__":
    unittest.main()
