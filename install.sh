#!/usr/bin/env bash
# Incremental installer: configure the Soloist user service on an already prepared Pi.
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
dry_run=false
restart=false
stage_dir=

fail() { printf '%s\n' "$*" >&2; exit 1; }
cleanup() { if [[ -n "$stage_dir" ]]; then rm -rf -- "$stage_dir"; fi; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for argument in "$@"; do
    case "$argument" in
        --dry-run) dry_run=true ;;
        --restart) restart=true ;;
        --help|-h)
            printf '%s\n' 'Usage: ./install.sh [--dry-run] [--restart]' \
                'Install/update and enable the Soloist user service. Run without sudo.' \
                '--dry-run  Preview the generated unit without writing or running systemd commands.' \
                '--restart  Start/restart Soloist after installation (interrupts playback).'
            exit 0 ;;
        *) fail "Unknown option: $argument" ;;
    esac
done

[[ $(id -u) != 0 ]] || fail 'Run as the audio-service user, without sudo.'
settings="$project_dir/local/soloist.json"
[[ -f "$settings" ]] || fail 'Create local/soloist.json from config/soloist.json.example and review it first.'

# Python owns selection and validation; stdout is data, never shell code.
if [[ ! -e "$project_dir/local/audio.json" ]] && ! "$dry_run"; then
    python3 "$project_dir/scripts/audio.py" configure
fi
audio_node=$(python3 "$project_dir/scripts/audio.py" selected-node)
rendered=$(python3 "$project_dir/scripts/render_service.py" \
    "$project_dir/config/systemd/soloist.service.in" "$settings" --audio-device "$audio_node")
if "$dry_run"; then
    printf '%s\n' "$rendered"
    exit 0
fi

config_home=${XDG_CONFIG_HOME:-$HOME/.config}
[[ "$config_home" = /* ]] || fail 'XDG_CONFIG_HOME must be absolute.'
unit_dir="$config_home/systemd/user"
unit="$unit_dir/soloist.service"
[[ ! -L "$unit" ]] || fail 'Refusing a symlinked Soloist unit.'
[[ ! -e "$unit" || -f "$unit" ]] || fail 'Expected a regular Soloist unit file.'

# Refuse an existing installation whose effective command could be overridden.
if [[ -f "$unit" ]]; then
    fragment=$(systemctl --user show soloist.service --property=FragmentPath --value)
    drop_ins=$(systemctl --user show soloist.service --property=DropInPaths --value)
    [[ "$fragment" = "$unit" ]] || fail 'Soloist is loaded from another location; review it first.'
    [[ -z "$drop_ins" ]] || fail 'Soloist has service drop-ins; review them first.'
fi

umask 077
mkdir -p -- "$unit_dir"
stage_dir=$(mktemp -d "$unit_dir/.pi-media.XXXXXX")
candidate="$stage_dir/soloist.service"
if [[ -f "$unit" ]]; then
    cp -- "$unit" "$stage_dir/original"
    cp -p -- "$unit" "$candidate"
fi
printf '%s\n' "$rendered" > "$candidate"
[[ -f "$stage_dir/original" ]] || chmod 0644 "$candidate"
systemd-analyze --user verify "$candidate"

# Check for edits made while verification was running, then save a private backup.
[[ ! -L "$unit" ]] || fail 'Soloist unit became a symlink during verification.'
if [[ -f "$stage_dir/original" ]]; then
    cmp -s "$unit" "$stage_dir/original" || fail 'Soloist unit changed during verification; nothing replaced.'
elif [[ -e "$unit" ]]; then
    fail 'Soloist unit appeared during verification; nothing replaced.'
fi

if [[ -f "$unit" ]] && cmp -s "$candidate" "$unit"; then
    printf '%s\n' 'Service file already matches; no file changes.'
else
    if [[ -f "$unit" ]]; then
        backup=$(mktemp "$unit.backup.XXXXXX")
        cat "$stage_dir/original" > "$backup"
        printf 'Backup: %s\n' "$backup"
    fi
    mv -f -- "$candidate" "$unit"
    printf 'Installed: %s\n' "$unit"
fi

if ! systemctl --user daemon-reload; then
    fail 'Service file is installed, but systemd reload failed. Resolve the error and rerun before restarting.'
fi
systemctl --user enable soloist.service
if "$restart"; then
    systemctl --user restart soloist.service
    systemctl --user is-active soloist.service
else
    printf '%s\n' 'Service enabled. Run ./install.sh --restart when ready to start/restart playback.'
fi
