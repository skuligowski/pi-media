# pi-media — development handoff for VS Code agent

**Context through 10 December 2026.** This document transfers the relevant decisions, observed results and open tasks from the ChatGPT migration conversation and subsequent development. It is not a new installation procedure. Use the repository's `SETUP.md` and actual source files as the implementation baseline; inspect them before editing.

## 1. Project and immediate objective

- Repository: https://github.com/skuligowski/pi-media
- Intended documentation baseline branch: `setup`.
- Owner wants to continue discussions and make source changes in VS Code with an agent that can access the local Git checkout.
- First record and review the complete manual setup, with standalone systemd/configuration files. Then develop a single entry-point, idempotent Bash installer for a fresh Raspberry Pi OS Lite 64-bit system. Avoid premature abstraction or large frameworks (no Ansible or Docker for the media stack).
- The previous conversation produced `pi-media-setup.zip` and `SETUP.md` plus config files. The owner committed the verified baseline on local branch `setup` as `e44dc4d` (`feat: Record verified media setup and CEC boot fix`). The checkout was clean when subsequent repository cleanup began. Remote publication has not been verified.
- Keep `setup` as the committed manual reference baseline. Subsequent cleanup and read-only audio discovery development are on local branch `audio-discovery`; no new commit or push has been made by the agent. Do not overwrite or discard unrelated changes, publish secrets, or push without the owner's approval.
- Work incrementally: discuss design, supply commands for the owner to run over SSH, obtain real results, then incorporate verified changes into source. The owner prefers practical English technical discussion, exact commands, and hardware-independent solutions. Do not claim real hardware tests from static checks.

## 2. Why we migrated

Old system: OSMC April 2024, Debian Bullseye, glibc 2.31, armhf userspace on a 64-bit-capable Raspberry Pi 4. Raspotify `0.48.1~librespot.v0.8.0-ea81314` repeatedly skipped tracks when the owner used their own Spotify account, while the son's account worked on the same receiver. Verbose logs showed metadata/CDN access and downloads, but `librespot_core::audio_key` reported `error audio key 0 1`, followed by `Unable to load key, continuing without decryption: Service unavailable { audio key error }` and decoder errors. This pointed to a key/authentication failure for that account, rather than a DAC failure; exact server-side cause unknown.

Newer Raspotify dependencies could not be satisfied on Bullseye. Spotify's official Soloist binary also required a newer glibc. An ARM32 Soloist binary was runnable in a Debian Trixie container on the old Pi, but playback was not tested there. Rather than maintain the compatibility workaround, the owner installed Raspberry Pi OS Lite 64-bit on a **new SD card**, leaving the original OSMC card intact for rollback.

On the new OS, native Soloist authentication and music playback worked with the previously failing account. The original symptom is resolved in the manual playback test. Do not reintroduce Raspotify/librespot unless explicitly requested.

## 3. Reference hardware and OS

| Item | Observed/reference value |
|---|---|
| Board | Raspberry Pi 4 Model B Rev 1.1, 4 GB RAM |
| OS | Raspberry Pi OS Lite 64-bit, Debian 13 Trixie (13.8 observed) |
| Kernel | `6.18.65+rpt-rpi-v8` (observed, not a version pin) |
| Architecture | `aarch64`, dpkg `arm64` |
| glibc | 2.41 |
| User / group | `pi` / `pi`, UID/GID 1000; NOT `osmc` |
| Home | `/home/pi` |
| Hostname | `pi` |
| Network | Ethernet DHCP, SSH administration from MacBook |
| Time zone | Europe/Warsaw |
| System storage | 32 GB SD card |
| Existing media storage | ZEUS, 2 TB ext4, `/media/zeus` |
| Music hardware | IQaudIO DAC Plus, PCM512x, I²S HAT |
| Video hardware | HDMI television, HDMI-CEC TV remote |

These are reference values, not universal installer defaults. Detect or configure them where appropriate. Avoid exposing host-specific network details, filesystem UUIDs, account names or keys in public Git sources.

## 4. Intended architecture

```text
Kodi (standalone GBM/KMS, system service, user pi)
  -> direct ALSA -> HDMI -> TV (movie soundtrack)
  -> HDMI-CEC for TV remote control

Spotify Soloist (native ARM64, systemd user service)
  -> PipeWire + WirePlumber -> ALSA -> IQaudIO DAC -> Hi-Fi amplifier

Existing ext4 disk /media/zeus -> local movies, series, cartoons, music, photos
```

No desktop environment, PulseAudio compatibility layer, PipeWire ALSA replacement, or Docker is required for this design. Kodi is used for browsing a relatively small local movie collection; subtitles and remote control matter. DLNA was rejected because it does not meet the desired Kodi/subtitle workflow. HDMI and DAC playback are intentionally independent. Kodi must not silently switch to PipeWire on reboot, and Spotify must not unexpectedly play through the television.

## 5. Existing setup baseline

The current repository baseline contains these setup/configuration files:

```text
SETUP.md
.gitignore
config/
  systemd/kodi.service
  systemd/soloist.service.in
  soloist.json.example
  wireplumber/51-disable-hdmi.conf
  boot/config.txt.fragment
  storage/fstab.example
```

`SETUP.md` describes the manual sequence, diagnostic commands and acceptance tests. It distinguishes owner-confirmed hardware results from unverified changes. Use Bash for future installation orchestration and Python 3 standard-library code for audio discovery/selection. The important work is correctness, readable implementation, hardware discovery and safe re-runs.

### 5.1 OS and storage

Recommended packages: `curl wget git nano vim-tiny htop tree jq rsync unzip zip ca-certificates dnsutils screen lsof smartmontools`; not all are strictly necessary or independently confirmed installed. `apt update` and `apt full-upgrade -y` were proposed at the start; avoid blindly requiring every optional utility or upgrading the whole system on every installer re-run.

The existing ZEUS disk was successfully mounted, read-write, with roughly 980 GB used and 761 GB available. It contains `backup`, `cartoons`, `download`, `movies`, `music`, `photos`, `private`, `series`. Existing UID 1000 ownership maps correctly to `pi`; do not recursively chmod/chown the disk. Its existing directory permissions should be preserved.

Reference `/etc/fstab` entry (substitute the actual verified filesystem UUID; the public example intentionally omits the owner's UUID):

```fstab
UUID=YOUR_EXT4_UUID /media/zeus ext4 defaults,nofail 0 2
```

Create the mount point, back up fstab, merge a single entry, run `sudo systemctl daemon-reload`, validate and mount; use `findmnt`/`lsblk` to verify. Never format existing storage. The owner confirmed mount persistence in the final boot test. `nofail` permits boot without the disk; future write-dependent services must explicitly require the mount to prevent writing to the SD card's empty mount point.

### 5.2 Kodi

Packages: `sudo apt install -y kodi cec-utils alsa-utils`.

Native Kodi using `/usr/bin/kodi-standalone --windowing=gbm` initially played video and TV HDMI sound successfully. After adding PipeWire and rebooting, Kodi offered only PipeWire and lost HDMI sound, because HDMI devices had been excluded from WirePlumber. Correction: force ALSA in the service with `--audio-backend=alsa`. **The owner confirmed this fix works on 7 December 2026.** CEC boot-wake and shutdown power-state results are recorded in Section 5.6. The owner subsequently confirmed automatic startup after reboot, subtitles and simultaneous Kodi/Soloist playback. Retaining another TV input during reboot remains a separate check.

Recorded `/etc/systemd/system/kodi.service`:

```ini
[Unit]
Description=Kodi Media Center
After=systemd-user-sessions.service sound.target
Conflicts=getty@tty1.service

[Service]
Type=simple
User=pi
Group=pi
PAMName=login
Environment=HOME=/home/pi
WorkingDirectory=/home/pi
TTYPath=/dev/tty1
StandardInput=tty
StandardOutput=journal
StandardError=journal
ExecStart=/usr/bin/kodi-standalone --windowing=gbm --audio-backend=alsa
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Install as root; `sudo systemctl daemon-reload; sudo systemctl enable --now kodi.service`. Select the connected HDMI ALSA output in Kodi's audio settings. Check `kodi --help`, `systemctl cat kodi.service`, `systemctl status kodi --no-pager`, and `grep -Ei 'ALSA|PIPEWIRE|AESink' ~/.kodi/temp/kodi.log | tail -60` if necessary. Do not remove HDMI exclusions merely to make Kodi see an audio device.

Desired local file sources (no scraping required): `/media/zeus/movies`, `/media/zeus/series`, `/media/zeus/cartoons`. The desired source settings were discussed; actual Kodi XML was not captured. Do not invent a tested `sources.xml`, `guisettings.xml` or CEC XML schema. Inspect real files before automating and preserve other settings.

### 5.3 DAC and boot parameters

Preserve existing `/boot/firmware/config.txt` and KMS options (reference `dtoverlay=vc4-kms-v3d`, `max_framebuffers=2`, `disable_fw_kms_setup=1`, `arm_64bit=1`, etc.). Back it up. Replace existing `dtparam=audio=on` with `dtparam=audio=off` to disable the onboard analogue headphone interface. For the IQaudIO DAC Plus only, add beneath the existing `[all]`:

```ini
dtoverlay=iqaudio-dacplus,unmute_amp
```

Reboot. This overlay was successful: `aplay -l` showed `IQaudIODAC` device 0, `vc4hdmi0` device 0, `vc4hdmi1` device 0. Card numbers are not stable identifiers. `amixer -c IQaudIODAC scontents` showed Digital and Analogue 100% / 0 dB, no analogue boost, no overclocking, automatic mute enabled. Direct ALSA `speaker-test` was suggested but audible confirmation was through PipeWire.

Do not apply this overlay to USB or unrelated DACs. Disabling onboard analogue is also an installation policy, not mandatory for all users.

### 5.4 PipeWire and WirePlumber

```bash
sudo apt install -y --no-install-recommends pipewire pipewire-bin wireplumber
sudo apt install -y rtkit jq libatomic1
sudo loginctl enable-linger pi
systemctl --user daemon-reload
systemctl --user enable --now pipewire.socket pipewire.service wireplumber.service
```

Run user commands as `pi`, not root. The observed versions are PipeWire 1.4.2, WirePlumber 0.5.8. Both were active and `Linger=yes`. Initially RTKit warnings appeared; installing `rtkit` removed them in the subsequent captured output. `jq` was initially missing and was added. WirePlumber 0.5 uses configuration fragments, not legacy Lua rules.

Reference `/etc/wireplumber/wireplumber.conf.d/51-disable-hdmi.conf`:

```ini
monitor.alsa.rules = [
  {
    matches = [
      { device.name = "alsa_card.platform-fef00700.hdmi" }
      { device.name = "alsa_card.platform-fef05700.hdmi" }
    ]
    actions = {
      update-props = { device.disabled = true }
    }
  }
]
```

`systemctl --user restart pipewire wireplumber` applied the rule. `wpctl status -n` confirmed only one audio device and one default sink:

```text
alsa_card.platform-soc_sound
alsa_output.platform-soc_sound.stereo-fallback
```

Both HDMI cards disappeared from PipeWire; this is intentional and does not disable ALSA/kernel HDMI hardware or CEC. Numeric sink ID was 46 at that moment and changed on earlier runs. Video nodes in `wpctl status` are unrelated to the audio selection.

Audible PipeWire playback was confirmed with the reference node:

```bash
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.25
pw-play --target=alsa_output.platform-soc_sound.stereo-fallback \
  /usr/share/sounds/alsa/Front_Center.wav
```

Keep amplifier volume low during tests. The Kodi ALSA fix and simultaneous independent Kodi HDMI/Spotify DAC playback are confirmed by the owner.

### 5.5 Spotify Soloist

Official resources (check current docs and CLI for future changes):
- https://developer.spotify.com/documentation/soloist
- https://github.com/spotify/soloist
- https://developer.spotify.com/dashboard/soloist
- Native ARM64 archive: https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz

The reference downloaded binary was `soloist 2.0.0.5 build 1796407327 (20261204) (g9ed23c064a) (linux/aarch64)`. This is a recorded version, not a pin. The download URL is mutable. Install under `/usr/local/bin/soloist`. The original temporary `~/soloist-install` directory was only for extraction and may be deleted after installation. Future scripts should use `mktemp -d` and a cleanup trap. Download/extract as an unprivileged user, validate the executable before installation, and do not bundle the binary in Git.

The installed `soloist --help` confirms:
- `-n, --device-name NAME` required.
- `-d, --audio-device DEVICE`: PipeWire node name/ID; `--pipewire-device` is deprecated.
- `-D, --data-dir PATH`: defaults to `$STATE_DIRECTORY`, then `$XDG_DATA_HOME/soloist`, then `~/.local/share/soloist`.
- `-C, --cache-dir PATH`: defaults to `$CACHE_DIRECTORY`, then `$XDG_CACHE_HOME/soloist`, then `~/.cache/soloist`.
- `-z, --cache-size MB`: minimum 100; 0/default means unlimited.
- `-i, --initial-volume N`: 0–100; default 40.
- `-k, --api-key KEY`: one-run override, avoid putting credentials into process arguments.
- `soloist setup-api-key [--data-dir PATH]`: reads key from stdin and stores it.
- `-v, --verbose`; `-V, --version`; `--ws ADDR:PORT`, `--single-track URI`, `--pair`, `soloist ctl` also exist; none of those control/network features are needed for baseline playback.

Use the dedicated Soloist key dashboard, not standard Spotify Web API app creation (no SDK, redirect URI, client ID or secret needed for this workflow). Owner successfully completed authentication. Never ask the owner to share the key with the agent or commit it. The manual command sequence:

```bash
mkdir -p ~/.local/share/soloist ~/.cache/soloist
chmod 700 ~/.local/share/soloist ~/.cache/soloist
read -rsp 'Spotify Soloist API key: ' SOLOIST_API_KEY
echo
printf '%s\n' "$SOLOIST_API_KEY" | soloist setup-api-key
unset SOLOIST_API_KEY
```

Run only for a new key/setup; preserve working credentials. Disable shell xtrace around secrets. Then manual test as `pi` (no sudo):

```bash
soloist --device-name 'New PI' \
  --audio-device alsa_output.platform-soc_sound.stereo-fallback \
  --initial-volume 20 --cache-size 512 --verbose
```

**Verified:** the owner selected `New PI` on iPhone and music played on the DAC using the previously failing account. **Historical issue:** volume was initially low even at 100% on iPhone. The earlier PipeWire sink test left volume at 25%, a plausible cause, not a diagnosis. Owner deferred volume work. On 7 December 2026, the owner subsequently confirmed music works as expected with the current configuration; no specific volume adjustment or diagnosis was recorded. The owner subsequently confirmed unattended boot and simultaneous independent Kodi/Soloist playback on 7 December 2026. Stop foreground Soloist before launching service; do not run two processes with the same state directory.

Recorded `~/.config/systemd/user/soloist.service`:

```ini
[Unit]
Description=Spotify Soloist Connect
Wants=pipewire.service wireplumber.service
After=pipewire.service wireplumber.service

[Service]
Type=simple
ExecStart=/usr/local/bin/soloist \
    --device-name "New PI" \
    --audio-device alsa_output.platform-soc_sound.stereo-fallback \
    --data-dir %h/.local/share/soloist \
    --cache-dir %h/.cache/soloist \
    --initial-volume 20 \
    --cache-size 512
Restart=on-failure
RestartSec=10
UMask=0077

[Install]
WantedBy=default.target
```

Install as `pi`, then `systemctl --user daemon-reload; systemctl --user enable --now soloist.service`. Lingering is enabled. Service ordering alone does not guarantee the selected sink is ready. The owner confirmed the final boot test on 7 December 2026: Soloist appears and plays without an SSH login or re-entering credentials. `New PI`, 20 and 512 MB are reference choices, not compulsory defaults.

### 5.6 Logging and CEC

The owner explicitly dropped persistent logging on 7 December 2026. Its configuration file, installation instructions and acceptance item were removed from the repository. Keep the existing system journal policy; do not reintroduce a persistent logging requirement. Ordinary service journal output remains available for troubleshooting. The agent has not changed the Pi itself; whether the earlier drop-in was installed there is unknown.

The Pi reboot initially caused the TV to switch to Kodi's HDMI input. Desired: reboot is transparent, no TV wake, power-off or source switching, while CEC remote remains available when the user manually selects Pi input. On 7 December 2026, the owner initially reported expected CEC operation with CEC enabled, switch source on startup disabled, shutdown power devices set to None, and inactive source command at shutdown disabled. Subsequent explicit testing exposed a boot-wake issue, resolved on the reference system by `hdmi_ignore_cec_init=1`; the final boot test with Kodi enabled subsequently passed, as did CEC remote control and HDMI/DAC playback.

Installed Kodi is 21.3, Debian/Raspberry Pi package `3:21.3+dfsg-1+rpt3`. The owner initially could not find “Devices to power on during startup”, but its definition and English label were confirmed in installed files. Saved entries in `~/.kodi/userdata/peripheral_data/cec_CEC_Adapter.xml` showed `activate_source=0`, `wake_devices=36037` (TV), and empty `wake_devices_advanced`. The owner subsequently confirmed `wake_devices=231` (None). The advanced-override hiding hypothesis did not fit the captured settings; the UI visibility question was not conclusively resolved.

**Confirmed boot-wake fix (7 December 2026):** the TV woke from standby when the Pi rebooted, even with wake devices set to None and `kodi.service` disabled. The owner then added `hdmi_ignore_cec_init=1` under `[all]` in `/boot/firmware/config.txt` and confirmed it worked. Keep this setting active in the reference boot fragment. The observed setup uses full KMS (`dtoverlay=vc4-kms-v3d`), `disable_fw_kms_setup=1`, and firmware `a86983925695a7e63166327d7c002d64040ed31d` dated 14 September 2026. Raspberry Pi documents the option among [legacy options unsupported on Bookworm and later](https://www.raspberrypi.com/documentation/computers/legacy_config_txt.html#hdmi_ignore_cec_init); nevertheless, it worked in this hardware test. Do not dismiss that result based on the general legacy notice, or assume portability to other boards/firmware.

**Shutdown power-state check passed (7 December 2026):** the owner ran `sudo poweroff` and confirmed the TV stayed on. This does not establish whether the TV input remains unchanged.

Restore Kodi after isolation testing with `sudo systemctl enable --now kodi.service`. The owner subsequently confirmed CEC and remote control work as expected with the current configuration. The owner subsequently confirmed the final boot test: Kodi starts automatically, Soloist appears and plays without SSH, ZEUS mounts, and the TV remains in standby. Retaining another TV input during reboot remains a separate check.

## 6. Installer design decisions and important open question: audio identification

The owner explicitly challenged hardcoded `DAC_NODE`: a new user cannot know it before installation, and `alsa_output.platform-soc_sound.stereo-fallback` is misleading. A generic solution must not assume that string identifies IQaudIO, or make the user learn PipeWire identifiers.

- Ask for hardware model only when needed to configure a HAT overlay; support skipping the overlay/using USB DAC. Device enumeration must happen after the overlay has taken effect on reboot.
- Distinguish physical ALSA cards from PipeWire playback sinks. A card can expose multiple sinks; two similar USB DACs can have indistinguishable friendly names. `node.description` alone may be misleading (e.g. Built-in Audio).
- Join `PipeWire:Interface:Node` where `media.class == Audio/Sink` to `PipeWire:Interface:Device` via `device.id`, and map actual ALSA card names/long names/indexes to `aplay -l` and `/proc/asound/cards`. Inspect real property names from `pw-dump`; not all fields are always present. Do not use enumeration order or the first card as a fallback.
- Present human-readable hardware names and endpoint descriptions, with stable-ish node names available for advanced diagnostics. If multiple sinks are available, prompt for a selection; if only one eligible sink is available, propose it and allow confirmation; if none, report a clear problem. Offer a low-volume audible test and confirm it reaches the intended speakers before saving.
- Persist selected node name for Soloist rather than volatile numeric object ID; validate on re-runs and when hardware changes. Node names can change with hardware/profile changes, so provide reconfiguration (`./install.sh --configure-audio` proposed). Do not silently route music to a different device if the configured DAC is absent.
- Prefer explicit `--audio-device` per application when several outputs exist. Relying on WirePlumber's default sink was discussed as a possible simplification for one sink only, but not tested and not preferred for the generic installer.
- Discover which HDMI devices to reserve for Kodi. The supplied rule contains the exact reference board's names; do not assume these on other boards. The policy of excluding HDMI should be tied to the intended separate-output architecture, not imposed if user wants Spotify through HDMI.
- Actual ALSA/PipeWire output was supplied on 7 December 2026. Node `60` links via `device.id=42` to device `42`; both identify ALSA card `0` as `IQaudIODAC`. Device `alsa.id` is the card identifier; the node's `alsa.id`/`alsa.name` identifies the PCM endpoint (`IQaudIO DAC HiFi pcm512x-hifi-0`). Do not confuse those two IDs. `device.description`/`node.description` misleadingly say Built-in Audio. Both HDMI cards remain in ALSA and are excluded from PipeWire. Spotify was active on the DAC, whose sink volume remained 25%; no volume change was made.
- The owner rejected the embedded Bash/jq application logic as difficult to maintain and approved a standard-library Python replacement. `scripts/audio.py` is the audio entry point, with `discover [--json]`, `configure [--reconfigure]`, `check`, `render`, and `apply [--dry-run]` subcommands. Its service helper is `scripts/soloist.py`; copy both scripts and the `config/` directory together. It requires Python 3.10+ and `pw-dump`, without pip packages or jq. Applying changes also requires the installed user service and systemd tools. The old Bash commands and jq filter were removed. Keep future package/service installation orchestration in Bash.
- `discover` maps one PipeWire snapshot using ordinary Python functions and `AudioOutput` records. It warns on incomplete/conflicting mappings, preserves multiple sinks and never selects a default. The reduced fixture retains only relevant audio properties from the supplied data.
- On 10 December 2026 the owner successfully ran the previous Bash discovery script on the Pi: `IQaudIODAC`, ALSA card `0`, device `alsa_card.platform-soc_sound` (ID `42`), node `alsa_output.platform-soc_sound.stereo-fallback` (ID `60`), no warnings. That live test predates the Python refactor. The owner subsequently confirmed the Python `discover`, `configure` and `check` workflow works on the same Pi on 10 December 2026. Other hardware variations remain untested.
- `configure` prompts for explicit selection/confirmation and atomically saves owner-only `local/audio.json` relative to the parent of the scripts directory. The schema remains compatible with the earlier Bash selection command: version 1, node/device names, ALSA card ID and descriptive labels, without numeric object IDs/card indexes or credentials. Plain `json.load` plus field-specific checks validate existing data. Multiple outputs require a number; even one requires confirmation. Mapping warnings, duplicate node names and hardware changes prevent saving. A second snapshot validates the hardware before writing; a concurrently changed saved selection is not overwritten.
- Normal configure reruns validate an existing selection without rewriting it; `check` never prompts or writes. A missing or changed saved output fails without fallback. `configure --reconfigure` explicitly permits choosing again with confirmation. Cancellation preserves existing configuration. Malformed saved JSON requires inspection instead of being overwritten. Discovery/configuration/check do not change Soloist/routing/volume. Manual listening tests remain available for unfamiliar hardware; an automated audible test is future work.
- Service definitions use template files with explicit placeholders. `config/systemd/soloist.service.in` is the authoritative Soloist unit. `local/soloist.json` (from `config/soloist.json.example`) supplies device name, initial volume and cache size; `local/audio.json` supplies the selected node. `render_service` validates settings, quotes string arguments and calls Python's `string.Template.substitute`. There is no installed-unit parser. Keep credentials/state outside the checkout.
- `render` validates the selected hardware and prints the complete unit, also supporting the manual first-install procedure in SETUP section 7. `apply --dry-run` previews the generated unit for an existing installation. `apply` replaces the whole installed unit from the template and local settings; manually edited unit contents are not merged. Move custom choices into the template/settings before applying. Exact matching contents are a no-op. Drop-ins, symlinks and pending reloads require review. Actual changes are verified with systemd, privately backed up beside the installed unit, and atomically written with original permissions. It reloads systemd but never restarts Soloist. Reload failure reports that the file has changed and points to the backup. This is apply-time validation, not a boot-time hardware guard.
- Forty-two offline tests pass using Python's standard-library unittest: audio discovery/configuration, CLI integration with simulated `pw-dump`, template rendering and settings validation, quoting, dry-run/no-op, overrides, private backups, concurrent edits and verification/write/reload failures. The owner confirmed discovery/configuration/check on the Pi (committed as `5a3dd2a`, `feat: audio detect and configure`). Rendering/application remain unverified on hardware. Next: review local service settings, run `render` and `apply --dry-run`, then test application and playback. Do not copy raw diagnostic dumps or local selections into Git.

## 7. Proposed installer structure (not implemented)

Single user-facing entry point `./install.sh`, internally modular functions and separate configuration templates. Possible supporting scripts `verify.sh` and `update-soloist.sh` and timer/service units. Proposed optional modes `--dry-run`, `--check`, `--kodi-only`, `--spotify-only`, `--configure-audio`; do not implement every mode until needed. Avoid a giant opaque script.

Installation flow: validate platform/target user, install packages, select existing media disk (optional), back up and merge configuration, install Kodi, configure DAC overlay, install PipeWire/Soloist, set up private key, reboot if needed, discover actual audio endpoints, configure routing and start services, verify. Hardware discovery after reboot is essential. A single entry point can have two phases; an interactive stage cannot ask questions from an unattended systemd boot unit. Prefer explicit rerun/resume over a complex automatic continuation unless the owner wants it. Never auto-reboot without consent.

Design constraints:
- Idempotency, backups and careful file merges; no duplicated fstab entries/overlays, no wholesale replacement of firmware or Kodi user settings.
- Use target account's real home and UID; perform `systemctl --user` and PipeWire operations in the correct user context. Do not assume root's environment has the user's session bus.
- Never format storage, recursively alter media permissions or delete existing credentials/cache unless explicitly requested.
- No secrets in tracked files, Git history, command-line args or verbose logs. Active `.gitignore` rules exclude credentials, application state, archives, logs and local artifact directories (`local/`, `diagnostics/`, `downloads/`, `backups/`). Keep credentials outside the checkout and per-machine choices local. Ignore rules are a safeguard, not a substitute for reviewing staged files.
- Make fresh-install path and safe repair path distinct; dry-run must not mutate system. Validate syntax and use static checks where possible; actual Pi acceptance required.
- Preserve scope: native media stack first. No additional application migration or general-purpose server automation in this repository yet.

## 8. Prioritized remaining work

| Priority | Task | Status |
|---|---|---|
| 1 | Review actual `setup` branch and current guide/configs | Reviewed; verified baseline committed by owner as `e44dc4d`. Subsequent cleanup activates `.gitignore` and aligns documentation |
| 2 | Verify Kodi forced ALSA backend, HDMI audio, subtitles and CEC remote | ALSA fix, HDMI audio, subtitles and CEC remote confirmed by owner on 7 December 2026 |
| 3 | Verify silent reboot on TV and persistent storage mount | Final boot test, automatic mount, boot-wake fix and TV staying on after shutdown confirmed; retaining another TV input during reboot still pending |
| 4 | Verify Soloist service cold start without SSH and retained key | Playback after boot without SSH confirmed |
| 5 | Capture real ALSA/PipeWire properties and implement meaningful hardware selection | Python discovery/configuration/check workflow confirmed on reference Pi on 10 December 2026; 42 offline tests pass. Template rendering/apply implemented, live verification and hardware variations pending |
| 6 | Diagnose earlier low Spotify volume if still needed | Deferred; current music reported working as expected, no specific volume diagnosis recorded |
| 7 | Implement/test Soloist updater | Not implemented |
| 8 | Implement safe installer and verification scripts | Not implemented |
| 9 | Investigate sample rate/resampling and lossless support | Deferred; verify eligibility and actual output, no bit-perfect claims |
| 10 | Fresh SD-card acceptance test | Not performed |

Updater context: prior discussion noted official Soloist binary lifetime of 90 days from build date. For the recorded 4 Dec 2026 build that would be 4 Mar 2027; verify current Spotify policy before coding. Proposed weekly systemd timer checks official CDN, compares versions/builds, validates the new executable, installs atomically with rollback, preserves credentials/state/cache, restarts only after successful replacement, logs results. No updater exists yet. Do not schedule unnecessary playback interruptions. Check current distribution/licensing details and archive structure.

Volume diagnostic direction: compare `wpctl get-volume @DEFAULT_AUDIO_SINK@` (or selected sink ID), `wpctl status -n`, `amixer -c IQaudIODAC scontents`, Soloist stream volume, Kodi unaffected. Earlier test set sink to 25%; this may explain the low output. Increase cautiously with amplifier turned down, avoid >100% gain/clipping, distinguish Spotify volume from sink/hardware gain. Verify before persisting a policy.

## 9. Acceptance checklist on real hardware

- [ ] Native OS and architecture correct; no failed system or user units.
- [x] External disk mounts automatically after reboot (owner confirmed final boot test, 7 December 2026).
- [x] Kodi runs automatically and plays local video, HDMI audio and subtitles.
- [x] CEC and TV remote control work as expected with the current configuration (owner confirmation, 7 December 2026).
- [x] TV remains in standby during reboot with Kodi enabled.
- [ ] Verify reboot/shutdown preserves another selected TV input.
- [x] Pi shutdown (`sudo poweroff`) leaves the TV powered on (owner confirmation, 7 December 2026).
- [x] WirePlumber excludes the reference Pi's HDMI devices; selected DAC is available (recorded verification).
- [x] Soloist appears in Spotify Connect after boot without SSH and plays successfully.
- [ ] Explicit track-switching, seeking and volume-control checks recorded.
- [x] Music playback works as expected with the current configuration (owner confirmation, 7 December 2026).
- [x] Kodi HDMI audio and Soloist DAC audio operate simultaneously and independently.
- [ ] Re-run installation without duplicated configuration, replaced secrets or data loss.
- [ ] Hardware variations tested or explicitly documented as untested; missing DAC fails safely.
- [ ] Fresh SD-card installation validated before release.

Useful verification commands (run in correct user context):

```bash
systemctl is-enabled kodi
systemctl is-active kodi
systemctl --user is-enabled soloist
systemctl --user is-active pipewire wireplumber soloist
loginctl show-user pi -p Linger
findmnt /media/zeus
aplay -l
wpctl status -n
soloist --version
sudo journalctl -b _SYSTEMD_USER_UNIT=soloist.service _UID="$(id -u)" -n 50 --no-pager
systemctl --failed
systemctl --user --failed
```

## 10. Separate future server migration (out of scope for pi-media)

The old OSMC host also ran Docker Compose applications Home Assistant, a custom photo gallery and Nginx gateway, plus Samba, backup scripts and other network services. The original SD card is retained. The existing external disk contains irreplaceable media/photos. Do not make media installation depend on these services. If later requested, consult the original audit files/backup privately rather than reconstruct secrets or service configurations from this summary. Preserve old Home Assistant data/image before architecture/version migration; preserve custom gallery image and DB, Nginx configs and private TLS credentials. Ensure gallery cannot write to an unmounted ZEUS path. These tasks have not been performed on the new OS.

## 11. Suggested first instruction to the VS Code agent

> Read this handoff and `SETUP.md`, inspect the local repository and Git status, and compare the documented setup with the actual configuration files. Treat verified hardware results as our baseline and distinguish proposed fixes from confirmed behavior. Do not create a full installer yet. First identify documentation gaps or inconsistencies, then help me verify the current Kodi/CEC/Soloist setup and design reliable ALSA-to-PipeWire hardware discovery. Ask for actual diagnostic output when needed. Make small reviewable source changes as we agree on them. Keep credentials and machine-specific private settings out of Git; do not commit or push without my approval.

