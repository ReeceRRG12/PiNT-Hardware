# Contributing to PiNT Hardware

## Develop without a Pi

Use Python 3.11 or 3.13, Node 22 or later and a virtual environment. From the repository root run the following.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.js
```

To preview the real dashboard with simulated Ethernet, LLDP, mDNS and DHCP data, run the command below and open [the local preview](http://127.0.0.1:5050). Press Ctrl+C to stop. It uses loopback, starts no sniffers and sends no diagnostic packets.

```sh
.venv/bin/python tests/preview.py
```

The installer transfers the application, configuration and kiosk files only. It never deploys these sample fixtures. Keep changes small and add a regression test for every parser, link-state or install behaviour you change. Run `shellcheck bootstrap.sh setup.command install.sh kiosk/install.sh kiosk/start-*` for shell changes. GitHub Actions also checks ARM64 package availability and Linux configuration syntax.

## Hardware and reporting

For changes to packet capture, services, networking or the display, include the relevant [bench checks](docs/bench.md) in a pull request to `main`. State what you tested and which parts still need hardware.

[Open an issue](https://github.com/ReeceRRG12/PiNT-Hardware/issues) to help us improve reliability on real networks.

- **Bug reports** should include the PiNT version, Pi model, OS image and version, setup and discovery modes, steps to reproduce, expected and actual behaviour, and any sanitised errors. See [troubleshooting](docs/troubleshooting.md).
- **Field results** are welcome even when everything worked. Tell us which device model you tested, what you checked and what happened. Distinguish physical tests from simulations.
- **Feedback** is most useful when you describe the task, what got in the way and what would help.

Remove secrets, credentials, private keys, client and network identifiers from text, logs and screenshots. This includes client and device names, SSIDs, IP addresses and MAC addresses. Keep raw captures private. Share only sanitised excerpts.

If you suspect a vulnerability, keep the details out of public issues. [Email Reece](mailto:reece@pinetworktools.com) with a brief, non-sensitive summary and ask how to share details privately.

For other enquiries contact [reece@pinetworktools.com](mailto:reece@pinetworktools.com).
