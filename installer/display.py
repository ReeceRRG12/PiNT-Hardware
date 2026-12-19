#!/usr/bin/python3 -I
"""Choose PiNT's display mode from a private SSH form or the terminal."""

import os
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, "/opt/pint/tools")
from installer import hotspot, update


KIOSK = hotspot.TOOLS / "kiosk"
MODES = ("kiosk", "headless")


class Form(hotspot.Form):
    endpoint = "/display"
    files = {
        "/": ("admin-display.html", "text/html"),
        "/admin-display.js": ("admin-display.js", "text/javascript"),
        "/admin.css": ("admin.css", "text/css"),
    }
    lengths = tuple(map(len, MODES))

    @staticmethod
    def valid(value):
        return value in MODES


def change_mode(mode):
    """Run the installed root-owned helper. Output stays on the SSH terminal."""
    if not Form.valid(mode):
        return 400
    for folder in (KIOSK.parent.parent, KIOSK.parent, KIOSK):
        update.trusted(folder, directory=True)
    for path in KIOSK.iterdir():
        update.trusted(path)
    process = subprocess.run(
        ["/bin/bash", str(KIOSK / "install.sh"), mode], cwd=KIOSK,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
             "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"},
        stdin=subprocess.DEVNULL, umask=0o022,
    )
    return {0: 200, 10: 202}.get(process.returncode, 500)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) > 1 or (args and not Form.valid(args[0])):
        sys.exit("Usage: sudo pint-display [kiosk|headless]")
    if os.geteuid():
        sys.exit("Run sudo pint-display to change display mode.")
    if args:
        status = hotspot.apply_locked(Form, change_mode, args[0])
    else:
        status = hotspot.private_session("pint-display", Form, change_mode)
    if status == 202:
        print("Display configuration saved. Reboot when ready to apply the change.")
    elif status == 200:
        print("Display configuration applied.")
    elif status == 409:
        sys.exit("Another installation is running. Try again later.")
    elif status == 410:
        sys.exit("Private link expired. Run sudo pint-display again.")
    else:
        sys.exit("Display setup failed. Check the terminal output and run pint-check.")


if __name__ == "__main__":
    try:
        main()
    except OSError:
        sys.exit("Could not complete display setup. Check port 8765 and run pint-check.")
