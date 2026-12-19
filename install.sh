#!/bin/bash
# Pass the Pi's local SSH address before sudo cleans its environment.
set -eu
cd "$(dirname "$0")"
read -r _ _ address _ <<< "${SSH_CONNECTION:-}"
if [ "$(id -u)" -eq 0 ]; then
    exec /usr/bin/python3 -I installer/install.py --ssh-address "$address" "$@"
fi
exec sudo /usr/bin/python3 -I installer/install.py --ssh-address "$address" "$@"
