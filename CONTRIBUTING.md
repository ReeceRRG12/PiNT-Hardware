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

[Open an issue](https://github.com/ReeceRRG12/PiNT-Hardware/issues) with the Pi model, OS version, PiNT version, setup mode, expected behaviour and sanitised errors. See [troubleshooting](docs/troubleshooting.md). Do not include wireless credentials, private keys, identifiable network information or unredacted captures.

For other enquiries contact [reece@pinetworktools.com](mailto:reece@pinetworktools.com).
