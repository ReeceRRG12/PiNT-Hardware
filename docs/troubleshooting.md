# Setup and recovery

## Start with the local health report

On v0.5 and later, run `pint-check` on the Pi without sudo. Each line reports a local check without dumping passwords, hostnames or address data. The command returns exit code 1 if any check fails. A disconnected Ethernet cable is a valid state. Local checks cannot prove a phone has obtained a lease or verify isolation from a second machine.

- **Monitor or capture failed**. Check `journalctl -u pint` and verify eth0 exists.
- **Hotspot or DHCP failed**. Check `journalctl -u pint-hotspot` and confirm the WLAN country is configured.
- **Web socket or proxy failed**. Check `systemctl status pint-web.socket pint-web.service`. The proxy may be idle before the first request.
- **Display failed**. Follow the [kiosk checks](kiosk.md#if-the-display-stays-blank).

## The Mac cannot connect

Check the Pi has finished its first boot, Ethernet has a DHCP lease and SSH was enabled in Imager. Use the wired address from the router instead of relying on `pint.local`. For example, run `./setup.command reece@192.168.1.20` from the extracted folder. If executable permissions were lost in transit, use `bash setup.command`. A freshly imaged card has new SSH host keys. Verify that you are connecting to the intended Pi before accepting a changed key.

If the setup LAN overlaps `192.168.50.0/24`, use another setup LAN. The installer checks existing routes at install time. Avoid testing on a wired network that overlaps the hotspot subnet because it can also cause routing ambiguity during use. The Pi does not answer for `192.168.50.1` on Ethernet, so it cannot take over a wired gateway with that address.

## Setup stopped

If power failed during a service switch in v0.8.5 or later, boot the card and repeat the same full installer over wired SSH. Free space first if the disk is full. Leave `/opt/pint/.installing`, hidden copies ending in `.previous` and the release directories in place. Setup checks the saved record, restores an incomplete switch and retries. If it reports a file changed independently, inspect that file and the private backup before continuing.

If v0.8.5 setup keeps stopping straight after `Restoring the interrupted PiNT installation before retrying`, or says `The active release changed after interrupted setup`, an earlier failed upgrade has left its recovery record behind. Run the v0.8.6 full installer. It restores the saved files, clears the record and carries on even if the previous build cannot start. Do not delete the record yourself.

If setup says it could not fully restore the previous build, act on the final message first, then run setup again.

If setup reports that it could not restore `arp_ignore` or `arp_announce`, check the live values with `sysctl net.ipv4.conf.all.arp_ignore net.ipv4.conf.all.arp_announce`. Compare them with the previous values in the warning before retrying. These settings affect all interfaces.

Read the first error above the final message. The installer needs working DNS, correct time and internet access to retrieve packages. For this release use a clean Pi 4 card with Raspberry Pi OS Lite 64-bit. Skip the desktop image and any card already configured with hostapd or a second DHCP client.

The following commands run **on the Pi**. The installer may remove the new service definitions after a failed first start. Earlier logs should still be available in the journal.

```sh
cat /etc/os-release
uname -r
nmcli device status
sudo systemctl status pint pint-hotspot pint-web.socket --no-pager
sudo journalctl -b -u pint -u pint-hotspot -u pint-web.service --no-pager -n 80
```

Correct the cause and rerun the same setup command from the computer. A failure during the optional display stage leaves the core dashboard installed. See [kiosk recovery](kiosk.md).

## Wi-Fi or dashboard unavailable

Connect via wired SSH. Check the hotspot profile, listeners and local API.

```sh
nmcli -g GENERAL.CONNECTION,IP4.ADDRESS device show wlan0
sudo ss -lntup | grep -E ':(5000|67)\b'
sudo nft list table inet pint
python3 -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:5000/api/health').read().decode())"
```

Expect `pint-hotspot`, `192.168.50.1/24`, a local dashboard on `127.0.0.1:5000`, a Wi-Fi socket on `192.168.50.1:5000` and a DHCP listener. The proxy service starts on the first client connection. Use a phone on the PiNT hotspot to test the Wi-Fi address. The hotspot intentionally has no internet gateway.

The hotspot restarts with NetworkManager, the Wi-Fi supplicant and nftables, for example during a system update. Allow a minute for it to return.

From v0.8.5, setup adds `include "/etc/pint/firewall.nft"` to `/etc/nftables.conf`. If you maintain your own ruleset, keep the include after any `flush ruleset`. Check the combined file with `sudo nft --check --file /etc/nftables.conf` before reloading. After a reload, `sudo nft list table inet pint` should show the TCP port 5000 block and both forwarding drops. A running hotspot alone cannot confirm that the rules are present.

To retrieve a forgotten password privately, run this on the Pi. Do not include the output in bug reports.

```sh
sudo grep '^psk=' /etc/NetworkManager/system-connections/pint-hotspot.nmconnection
```

## Private settings and updates

To upgrade to v0.8.6, use the [full installer](../README.md#local-installation-and-updates) over wired SSH. The request for a full installation is expected even on v0.8.5.

The v0.6 password link opens on the computer that started the SSH tunnel. Keep SSH open and use the full link once within five minutes. If the page expired, start the command again. If port 8765 is busy, close the previous session first. An unsuccessful restart triggers an attempt to restore the original Wi-Fi profile. Use wired SSH to run `pint-check` and confirm the hotspot is back before reconnecting the phone. Never share the link or screenshot it.

If `pint-update` is missing, follow the [full installation instructions](../README.md#local-installation-and-updates) over wired SSH. If the update check cannot contact GitHub, check DNS, internet access and the Pi clock. If system requirements changed, use the full installer from the target release. A rollback needs one complete previous build. Keep the installer backups private, as they can contain Wi-Fi credentials. Do not change the current symlink, create installation markers manually or edit release permissions to force an incomplete update.

## Readings missing

Check the link and each listener in `/api/health`. A working capture socket with no advertisements can be normal. Confirm the switch is sending the protocol. Check the wired NetworkManager profile and look for the current lease using `nmcli device show eth0`. In passive mode no additional DHCP probe is sent. In active mode PiNT keeps retrying until it receives an offer, which helps on a switch port that takes 30 seconds to start forwarding. Restart just the monitor with `sudo systemctl restart pint` to start a new session.

If NetworkManager reports `eth0` as unmanaged, check `ip -4 address show dev eth0` and `ip -4 route show default dev eth0`. On an existing card using `dhcpcd`, v0.5 reads the live address and route directly. It displays lease details only when it can read the saved lease and the address matches. Leave the wired DHCP service running while using wired SSH. The fresh-card installer still stops if it finds a legacy PiNT installation.

Before sharing diagnostics, remove passwords, credentials, network names, addresses and identifying details.
