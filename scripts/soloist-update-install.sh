#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID != 0 ]]; then
    printf 'Run with sudo: sudo bash %s\n' "${BASH_SOURCE[0]}" >&2
    exit 1
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
install -D -m 0755 "$repo/scripts/update-soloist.sh" /usr/local/sbin/update-soloist.sh
install -m 0644 "$repo/config/systemd/soloist-update.service" /etc/systemd/system/
install -m 0644 "$repo/config/systemd/soloist-update.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now soloist-update.timer
