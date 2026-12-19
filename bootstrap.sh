#!/bin/bash
# Fetch a fixed release as the SSH user. Only install.sh escalates privileges.
set -euo pipefail

install_from_github() {
    release=v0.7.2
    archive="https://codeload.github.com/ReeceRRG12/PiNT-Hardware/tar.gz/refs/tags/$release"
    umask 077
    stage=$(mktemp -d)
    trap 'rm -rf -- "$stage"' EXIT
    echo "Downloading PiNT Hardware $release from GitHub…"
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 -o "$stage/release.tar.gz" "$archive"
    tar -xzf "$stage/release.tar.gz" -C "$stage" --strip-components=1
    bash "$stage/install.sh" "$@"
}

install_from_github "$@"
