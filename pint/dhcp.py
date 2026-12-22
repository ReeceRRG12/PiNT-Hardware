"""Format the current wired lease and optionally collect a DHCP offer."""

import secrets

from scapy.all import BOOTP, DHCP, Ether, IP, UDP, get_if_hwaddr, sendp, sniff
from scapy.layers.dhcp import DHCPRevOptions


# Option number, display label and corresponding NetworkManager lease key.
_OPTIONS = {
    1: ("Subnet Mask", "subnet_mask"),
    3: ("Router / Gateway", "routers"),
    6: ("DNS Servers", "domain_name_servers"),
    12: ("Hostname", "host_name"),
    15: ("Domain Name", "domain_name"),
    28: ("Broadcast Address", "broadcast_address"),
    42: ("NTP Servers", "ntp_servers"),
    43: ("Vendor Specific", "vendor_encapsulated_options"),
    44: ("WINS Servers", "netbios_name_servers"),
    51: ("Lease Time", "dhcp_lease_time"),
    54: ("DHCP Server", "dhcp_server_identifier"),
    58: ("Renewal Time (T1)", "dhcp_renewal_time"),
    59: ("Rebinding Time (T2)", "dhcp_rebinding_time"),
    66: ("TFTP Server", "tftp_server_name"),
    67: ("Bootfile Name", "bootfile_name"),
    119: ("Domain Search List", "domain_search"),
    121: ("Classless Static Routes", "classless_static_routes"),
    252: ("WPAD (Proxy)", "wpad"),
}
# NetworkManager and dhcpcd use different names for option 121.
_ALIASES = {"rfc3442_classless_static_routes": "classless_static_routes"}
_NOTABLE = {42, 43, 44, 66, 67, 119, 121, 252}


def _format(number, value):
    if number in (51, 58, 59) and str(value).isdigit():
        days, rest = divmod(int(value), 86400)
        hours, rest = divmod(rest, 3600)
        minutes, seconds = divmod(rest, 60)
        units = ((days, "d"), (hours, "h"), (minutes, "m"), (seconds, "s"))
        return " ".join(f"{n}{unit}" for n, unit in units if n) or "0s"
    if isinstance(value, bytes):
        text = value.rstrip(b"\x00").decode(errors="replace")
        return text if text.isprintable() and "\ufffd" not in text else value.hex()
    return str(value)


def _option(number, values):
    label = _OPTIONS.get(number, (f"Option {number}", None))[0]
    flag = "notable" if number in _NOTABLE else "standard"
    return {
        "option": number, "label": label,
        "value": ", ".join(_format(number, value) for value in values),
        "flag": flag if number in _OPTIONS else "unknown",
    }


def lease_options(lease):
    lease = {_ALIASES.get(key, key): value for key, value in lease.items()}
    return [
        _option(number, [lease[key]])
        for number, (_, key) in _OPTIONS.items() if key in lease
    ]


def _offer_options(options):
    rows = []
    for opt in options:
        if not isinstance(opt, tuple) or len(opt) < 2:
            continue
        code = opt[0]
        if isinstance(code, str):
            code = DHCPRevOptions.get(code, (None,))[0]
        if isinstance(code, int) and code != 53:
            rows.append(_option(code, opt[1:]))
    return sorted(rows, key=lambda row: row["option"])


def probe(iface, current):
    """Request one offer for our own MAC. Do not request or apply a lease."""
    mac = get_if_hwaddr(iface)
    address = bytes.fromhex(mac.replace(":", ""))
    xid = secrets.randbits(32)
    discover = (
        Ether(dst="ff:ff:ff:ff:ff:ff", src=mac) /
        IP(src="0.0.0.0", dst="255.255.255.255") /
        UDP(sport=68, dport=67) /
        BOOTP(op=1, xid=xid, chaddr=address) /
        DHCP(options=[("message-type", "discover"), ("param_req_list", list(_OPTIONS)), "end"])
    )

    def matches(packet):
        return (
            BOOTP in packet and DHCP in packet and packet[BOOTP].op == 2
            and packet[BOOTP].xid == xid and packet[BOOTP].chaddr[:6] == address
            and ("message-type", 2) in packet[DHCP].options
        )

    def send():
        if current():
            sendp(discover, iface=iface, verbose=False)

    # Scapy opens the receiving socket before running started_callback.
    replies = sniff(
        iface=iface, filter="udp src port 67 and udp dst port 68",
        lfilter=matches, started_callback=send, timeout=10, count=1,
    )
    return _offer_options(replies[0][DHCP].options) if replies else None
