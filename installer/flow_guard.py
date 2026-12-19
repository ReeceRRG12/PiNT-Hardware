"""Per-lease Linux input guard. No accept rules or changes to other tables."""

from ipaddress import IPv4Address
import json
import re
import secrets
import subprocess

from installer import flow_local as local


NFT = "/usr/sbin/nft"
RECORD = "guard"


def _list(*args):
    rows = json.loads(local.command(NFT, "-j", "-n", "-a", "list", *args))["nftables"]
    return [row for row in rows if "metainfo" not in row]


def _owned(record):
    # The chain nonce identifies a successful create even if the supervisor
    # died before saving the kernel's table handle. Never trust a name alone.
    name = record["name"]
    if not re.fullmatch("pint_flow_[0-9a-f]{24}", name):
        raise ValueError("Invalid isolation record.")
    rows = _list("table", "ip", name)
    table, chain = rows[0]["table"], rows[1]["chain"]
    handle = table["handle"]
    if (type(handle) is not int or handle <= 0 or handle != record.get("handle", handle)
            or table["family"] != "ip" or table["name"] != name
            or chain["table"] != name or chain["name"] != record["chain"]
            or not re.fullmatch("input_[0-9a-f]{24}", chain["name"])):
        raise ValueError("Cannot establish ownership of the isolation table.")
    return handle, rows


def _intact(record):
    handle, rows = _owned(record)
    chain = rows[1]["chain"]
    if (len(rows) != 4 or rows[0]["table"].get("flags")
            or chain["type"] != "filter" or chain["hook"] != "input"
            or chain["prio"] != -5 or chain["policy"] != "accept"):
        raise ValueError("Unexpected isolation table.")
    for protocol, row in zip(("tcp", "udp"), rows[2:]):
        rule = row["rule"]
        ingress, target, port, verdict = rule["expr"]
        match = ingress["match"]
        if (rule["chain"] != record["chain"] or rule["table"] != record["name"]
                or match["op"] != "!=" or match["left"] != {"meta": {"key": "iif"}}
                or match["right"] not in (record["index"], record["iface"])
                or target != _equals("ip", "daddr", record["address"])
                or port != _equals(protocol, "dport", local.PORT) or verdict != {"drop": None}):
            raise ValueError("Missing wired ingress restriction.")
    return handle


def _equals(protocol, field, value):
    return {"match": {"op": "==", "left": {"payload": {"protocol": protocol, "field": field}},
                      "right": value}}


def install(binding):
    """Atomically install both drops before spawning any process that can listen."""
    if (local.RUN / RECORD).exists():
        raise ValueError("Check the previous isolation table before starting.")
    address = str(IPv4Address(binding["address"]))
    index = binding["index"]
    if type(index) is not int or index <= 0:
        raise ValueError("Missing wired interface index.")
    name = "pint_flow_" + secrets.token_hex(12)
    chain = "input_" + secrets.token_hex(12)
    record = dict(name=name, chain=chain, address=address, index=index, iface=binding["iface"])
    local.write(RECORD, record)
    script = (f"create table ip {name}\n"
              f"add chain ip {name} {chain} {{ type filter hook input priority -5; policy accept; }}\n")
    for protocol in ("tcp", "udp"):
        script += (f"add rule ip {name} {chain} iif != {index} ip daddr {address} "
                   f"{protocol} dport {local.PORT} drop\n")
    try:
        subprocess.run([NFT, "-f", "-"], input=script, check=True, text=True, timeout=2,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        # Failed transaction (including a name collision). An ambiguous timeout
        # instead leaves the nonce for the service's ExecStopPost recovery.
        (local.RUN / RECORD).unlink()
        raise
    local.write(RECORD, dict(record, handle=_intact(record)))


def verified():
    try:
        record = local.read(RECORD)
        return _intact(record) == record["handle"]
    except local.ERRORS:
        return False


def remove():
    """Run only after the service's test processes have exited."""
    try:
        record = local.read(RECORD)
    except FileNotFoundError:
        return
    try:
        handle, _ = _owned(record)
    except subprocess.CalledProcessError:
        # Distinguish disappearance from a failed read. Preserve the private
        # record until we can safely confirm deletion or absence.
        if any(row["table"]["family"] == "ip" and row["table"]["name"] == record["name"]
               for row in _list("tables")):
            raise
    else:
        local.command(NFT, "delete", "table", "ip", "handle", str(handle))
    (local.RUN / RECORD).unlink()
