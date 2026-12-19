#!/bin/bash
# Run on macOS or Linux. No Git, Python or package manager needed on the computer.
set -euo pipefail
cd "$(dirname "$0")"

usage() {
    cat <<'HELP'
Usage: ./setup.command [user@pint.local] [--kiosk | --headless] [--active | --passive]
Use Ethernet for the first boot, enable SSH in Imager, then run this on your computer.
Without arguments the installer asks for the Pi login and whether to add the display.
HELP
}

target=
options=
for arg in "$@"; do
    case "$arg" in
        -h|--help) usage; exit 0 ;;
        --headless|--kiosk|--active|--passive) options="$options $arg" ;;
        -* ) usage >&2; exit 2 ;;
        *) if [[ -n $target ]]; then usage >&2; exit 2; fi; target=$arg ;;
    esac
done

if [[ -z $target ]]; then
    read -r -p 'Pi username from Imager (or user@host): ' target
fi
if [[ $target != *@* ]]; then target=$target@pint.local; fi
if [[ ! $target =~ ^[a-z_][a-z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]; then
    echo 'Use the Pi login, e.g. reece@pint.local or reece@192.168.1.20.' >&2
    exit 2
fi

echo "Copying PiNT to $target over SSH. You may be asked for the Pi password twice."
# Only transfer the installer and runtime, never .git, developer settings or a local venv.
export COPYFILE_DISABLE=1
stage=$(tar --exclude=__pycache__ --exclude='.DS_Store' -czf - \
    install.sh installer/*.py installer/admin*.html installer/admin*.js installer/admin.css config requirements.txt app.py pint static templates kiosk |
    ssh -4 -T "$target" 'set -eu
        umask 077
        dir=$(mktemp -d /tmp/pint.XXXXXXXXXX)
        tar -xzf - -C "$dir"
        printf "%s\n" "$dir"')
if [[ ! $stage =~ ^/tmp/pint\.[A-Za-z0-9]{10}$ ]]; then
    echo 'Unexpected staging path from the Pi. Check your SSH login messages.' >&2
    exit 1
fi
# Only validated options and a mktemp path enter the remote command.
ssh -4 -tt "$target" "set -e; trap 'rm -rf -- $stage' EXIT; cd $stage; bash install.sh$options"
