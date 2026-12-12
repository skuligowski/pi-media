#!/usr/bin/env bash
set -euo pipefail
umask 077

binary=/usr/local/bin/soloist
backup=$binary.previous
url=https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz
service=(systemctl --user --machine=pi@.host)
day=86400

fail() { printf '%s\n' "$*" >&2; exit 1; }

build_time() {
    local version
    version=$(runuser -u pi -- timeout 10s "$1" --version) || return 1
    [[ $version =~ ^soloist[[:blank:]]+[^[:space:]]+[[:blank:]]+build[[:blank:]]+([1-9][0-9]{9})[[:blank:]].*\(linux/aarch64\)$ ]] || return 1
    printf '%s\n' "${BASH_REMATCH[1]}"
}

restart_and_check() {
    local pid
    "${service[@]}" restart soloist.service || return 1
    pid=$("${service[@]}" show --property=MainPID --value soloist.service) || return 1
    [[ $pid =~ ^[1-9][0-9]*$ ]] || return 1
    sleep 5
    "${service[@]}" is-active --quiet soloist.service &&
        [[ $("${service[@]}" show --property=MainPID --value soloist.service) == "$pid" ]]
}

[[ $EUID == 0 ]] || fail 'Start soloist-update.service as root.'
[[ -f $binary && -x $binary && ! -L $binary ]] || fail "Expected an installed executable at $binary."
installed=$(build_time "$binary") || fail 'Cannot read the installed Soloist ARM64 build timestamp.'
now=$(date +%s)
(( installed <= now )) || fail 'Installed build timestamp is in the future. Check the system clock.'
(( now - installed >= 75 * day )) || exit 0

# Only root may write here. The version probe can traverse the directory as pi.
stage=$(mktemp -d "${binary%/*}/.soloist-update.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 0711 "$stage"
archive=$stage/soloist.tar.gz
candidate=$stage/soloist
curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 10 --max-time 120 --output "$archive" "$url"
members=$(tar -tzf "$archive")
member=$(grep -Ex '(\./)?soloist' <<< "$members") || fail 'Archive has no soloist executable.'
[[ $member != *$'\n'* ]] || fail 'Archive has multiple soloist entries.'
tar -xOzf "$archive" -- "$member" > "$candidate"
read -r -a elf <<< "$(od -An -tx1 -N20 -w20 "$candidate")"
[[ ${elf[*]:0:6} == '7f 45 4c 46 02 01' && ${elf[*]:18:2} == 'b7 00' ]] ||
    fail 'Downloaded executable is not a little-endian ARM64 ELF.'
chmod 0755 "$candidate"
new=$(build_time "$candidate") || fail 'Cannot validate the downloaded Soloist build.'
now=$(date +%s)
(( new <= now && now - new < 90 * day )) || fail 'Downloaded build has expired or is dated in the future.'
if (( new <= installed )); then
    printf '%s\n' 'Spotify has no newer Soloist build.'
    exit 0
fi

state=$("${service[@]}" show -p ActiveState -p SubState -p ExecMainCode -p ExecMainStatus soloist.service)
restart=false
if grep -qx 'ActiveState=active' <<< "$state"; then
    restart=true
elif grep -Eqx 'ActiveState=failed|SubState=auto-restart' <<< "$state" &&
     grep -qx 'ExecMainCode=1' <<< "$state" && grep -qx 'ExecMainStatus=10' <<< "$state"; then
    "${service[@]}" reset-failed soloist.service
    restart=true
fi
cp -p -- "$binary" "$stage/previous"
mv -Tf -- "$stage/previous" "$backup"
mv -Tf -- "$candidate" "$binary"
printf 'Installed Soloist build %s (previous: %s).\n' "$new" "$installed"

if "$restart" && ! restart_and_check; then
    (( $(date +%s) - installed < 90 * day )) || fail 'Soloist failed to start. Previous build has expired.'
    ln -T -- "$backup" "$stage/restore"
    mv -Tf -- "$stage/restore" "$binary"
    "${service[@]}" reset-failed soloist.service
    restart_and_check || fail 'Restored the previous binary, but Soloist failed to start.'
    fail 'New Soloist build failed to start. Restored and restarted the previous build.'
fi
