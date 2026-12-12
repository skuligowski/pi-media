# Raspberry Pi media server — manual setup and test notes

For a fresh installation, follow [INSTALL.md](INSTALL.md). This notebook records the migration from OSMC to Raspberry Pi OS Lite 64-bit, including the commands used and results observed with Kodi over HDMI and Spotify Soloist through the IQaudIO DAC Plus.

## Reference system and scope

| Component | Reference configuration |
| --- | --- |
| Hardware | Raspberry Pi 4 Model B Rev 1.1, 4 GB RAM |
| OS | Raspberry Pi OS Lite 64-bit, Debian 13 (Trixie) |
| User | `pi` (UID/GID 1000 on reference system) |
| Hostname | `pi` |
| Storage | 32 GB SD card; existing 2 TB ext4 disk mounted at `/media/zeus` |
| Video | Kodi standalone using GBM/KMS, HDMI to TV |
| Music | IQaudIO DAC Plus via PipeWire and WirePlumber |
| PipeWire / WirePlumber | 1.4.2 / 0.5.8 observed |
| Soloist | 2.0.0.5, build 1796407327 (20261204), linux/aarch64 observed |
| Time zone | Europe/Warsaw on reference system |

Initially recorded 6 December 2026; verification updated 7 December 2026. Package versions and Soloist download contents can change. Docker, Home Assistant, Gallery, Nginx, Samba and backup migration are outside this guide. The original OSMC SD card is retained as a rollback option. Do not copy its credentials into this repository.

### Verification status

- **Confirmed:** native ARM64 OS, ext4 disk mounted and readable, native Kodi video and HDMI sound, Kodi's explicit ALSA backend fix (owner confirmation, 7 December 2026), DAC detected, PipeWire/WirePlumber active, HDMI excluded from PipeWire, audible DAC playback, native Soloist authentication and music playback from the account that failed with Raspotify.
- **CEC boot-wake fix confirmed (7 December 2026):** the TV woke on Pi reboot even with Kodi disabled and saved `wake_devices=231` (None). The owner confirmed that adding `hdmi_ignore_cec_init=1` fixed the unwanted wake on the reference Pi 4 with full KMS. CEC/remote control and the final boot test with Kodi enabled subsequently passed.
- **Final boot and playback confirmed (7 December 2026):** Kodi starts automatically, Soloist appears and plays without an SSH login, ZEUS mounts automatically, and the TV stays in standby during boot. The owner also confirmed independent simultaneous HDMI/DAC playback and subtitles.
- **Shutdown confirmed (7 December 2026):** the owner ran `sudo poweroff` and the TV stayed on, as intended.
- **TV input check confirmed (12 December 2026):** rebooting the Pi preserved the TV's other selected input. The remote still controlled Kodi after switching back.
- **Remaining checks:** booting with the TV disconnected and an end-to-end fresh-install test.
- **Pending:** lossless/sample-rate optimization, a live Soloist binary update, automatic hardware selection and a clean SD-card installation test. The earlier low-volume report has no recorded diagnosis; current music playback is reported to work as expected.

## 1. Prepare Raspberry Pi OS

Use Raspberry Pi Imager to write Raspberry Pi OS Lite **64-bit** to a new SD card. Configure username `pi`, SSH access, network and local settings. Use Ethernet if available. Boot the Pi and connect over SSH, for example `ssh pi@<PI_IP>`.

Run the following on the Pi as `pi`; use `sudo` only where shown. The commands assume Bash. If another username is used, adapt the Kodi service, home paths and lingering command. Clone this repository and run the file-copy commands from its root (after each reboot, return to that directory).

```bash
cat /etc/os-release
uname -m
dpkg --print-architecture
id
hostnamectl
free -h
df -h /
```

Expected: Debian Trixie, `aarch64`, `arm64`. Install packages:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo apt install -y curl wget git nano vim-tiny htop tree jq rsync \
  unzip zip ca-certificates dnsutils screen lsof smartmontools
```

The full utility list is a recommended baseline; not every utility is required or was independently confirmed in the manual session.

## 2. Mount existing media storage

Discover the filesystem and confirm the correct partition before proceeding. This step is optional for installations without external media storage.

```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS
sudo blkid
```

The reference disk is an existing 2 TB ext4 filesystem. **Do not format it.** Its UUID is specific to the machine and is intentionally not hardcoded here. The old OSMC files owned by UID 1000 map to user `pi` on the reference installation. Do not recursively change file ownership or permissions.

```bash
sudo mkdir -p /media/zeus
sudo cp -n /etc/fstab /etc/fstab.before-pi-media
sudo nano /etc/fstab
```

Add one entry, substituting the verified UUID, if the mount is not already configured. See [fstab example](config/storage/fstab.example).

```fstab
UUID=YOUR_EXT4_UUID /media/zeus ext4 defaults,nofail 0 2
```

```bash
sudo systemctl daemon-reload
sudo findmnt --verify --verbose
sudo mount /media/zeus
findmnt /media/zeus
df -h /media/zeus
ls -la /media/zeus
```

If already mounted, skip the mount command. `nofail` permits boot without the disk, so verify the mount before using media paths. Future services that write to the disk should explicitly require the mount.

## 3. Install native Kodi

```bash
sudo apt install -y kodi cec-utils alsa-utils
kodi --version
kodi --help
ls -l /dev/dri /dev/cec*
aplay -l
```

Install the [Kodi system service](config/systemd/kodi.service). The first manual test used `--windowing=gbm` alone and succeeded. After PipeWire was added and the Pi rebooted, Kodi exposed only PipeWire and HDMI sound stopped. The recorded service adds `--audio-backend=alsa` to restore direct ALSA access to HDMI. The owner confirmed this fix, automatic startup after reboot, and simultaneous Kodi/Soloist playback on 7 December 2026.

```bash
sudo install -D -m 0644 config/systemd/kodi.service \
  /etc/systemd/system/kodi.service
sudo systemctl daemon-reload
sudo systemctl enable --now kodi.service
systemctl status kodi --no-pager
```

This service runs as `pi` and occupies tty1. Use SSH for administration. On the TV, open **Settings → System → Audio → Audio output device** and select the connected HDMI ALSA output. Do not use the IQaudIO DAC for Kodi in this architecture.

In **Videos → Files → Add videos**, add the available media directories (no library scraping required for ordinary file browsing):

- `/media/zeus/movies`
- `/media/zeus/series`
- `/media/zeus/cartoons`

Play a video and confirm audio through the television, subtitles and TV remote control. The owner confirmed all of these work on the reference setup on 7 December 2026.

## 4. Configure the IQaudIO DAC Plus

This section is hardware-specific. Do not apply this overlay to an unrelated DAC. For another HAT, consult its overlay documentation. USB DACs normally do not require this overlay.

```bash
dtoverlay -h iqaudio-dacplus
sudo cp -n /boot/firmware/config.txt /boot/firmware/config.txt.before-dac
sudo nano /boot/firmware/config.txt
```

Change the existing `dtparam=audio=on` to `dtparam=audio=off` to disable the onboard analogue headphone interface. This does not disable KMS HDMI audio. Preserve the existing KMS configuration and other options. Under the existing `[all]` section, add:

```ini
dtoverlay=iqaudio-dacplus,unmute_amp
```

See the [boot configuration fragment](config/boot/config.txt.fragment). Do not replace the whole boot configuration with this fragment. Avoid duplicate overlays or duplicate contradictory parameters.

```bash
sudo reboot
```

Reconnect using SSH. Return to the repository root before using relative paths again.

```bash
aplay -l
amixer -c IQaudIODAC scontrols
amixer -c IQaudIODAC scontents
findmnt /media/zeus
systemctl is-active kodi
```

Reference ALSA devices: `IQaudIODAC` device 0, `vc4hdmi0` device 0, `vc4hdmi1` device 0. Card numbers may vary. Reference mixer showed Digital and Analogue at 0 dB (100%), no boost and no overclocking. Leave those settings unchanged initially.

Optional direct ALSA test, before PipeWire or Soloist takes the DAC. Lower the amplifier volume first:

```bash
speaker-test -D plughw:CARD=IQaudIODAC,DEV=0 -c 2 -r 44100 -t sine -l 1
```

The direct test was suggested; audible playback was subsequently confirmed through PipeWire.

## 5. Install PipeWire and WirePlumber

The goal is to leave HDMI available to Kodi through ALSA and route Soloist to the separate DAC. No PulseAudio compatibility layer or PipeWire ALSA replacement is required for the recorded setup.

```bash
sudo apt install -y --no-install-recommends pipewire pipewire-bin wireplumber
sudo apt install -y rtkit jq libatomic1
sudo loginctl enable-linger pi
systemctl --user daemon-reload
systemctl --user enable --now pipewire.socket pipewire.service wireplumber.service
```

Run `systemctl --user`, `wpctl` and `pw-dump` as `pi`, not root. Lingering allows user services to run without an interactive SSH session. RTKit was added after missing-service warnings; the warnings disappeared in the next captured status.

```bash
pipewire --version
wireplumber --version
systemctl --user is-active pipewire wireplumber
loginctl show-user pi -p Linger
wpctl status -n
pw-dump | jq '.[] | select(.type == "PipeWire:Interface:Device") | {id, properties: .info.props}'
```

On the reference Pi, the HDMI cards are `alsa_card.platform-fef00700.hdmi` and `alsa_card.platform-fef05700.hdmi`. The DAC device is `alsa_card.platform-soc_sound`. Verify these names before using the provided WirePlumber 0.5 configuration; do not assume they are portable to different boards.

Install the [HDMI exclusion rule](config/wireplumber/51-disable-hdmi.conf):

```bash
sudo install -D -m 0644 config/wireplumber/51-disable-hdmi.conf \
  /etc/wireplumber/wireplumber.conf.d/51-disable-hdmi.conf
systemctl --user restart pipewire wireplumber
wpctl status -n
```

Only the DAC should remain in the reference machine's PipeWire Audio section. The rule does not disable the kernel's HDMI audio hardware. The observed DAC node is `alsa_output.platform-soc_sound.stereo-fallback`.

### Identify the correct playback endpoint

Do not assume the reference node name is meaningful or portable. Compare PipeWire sink properties with physical ALSA names. This is diagnostic only; automatic mapping has not been implemented or verified.

```bash
aplay -l
cat /proc/asound/cards
pw-dump | jq '
  . as $objects
  | .[]
  | select(.type == "PipeWire:Interface:Node")
  | .info.props as $p
  | select($p["media.class"] == "Audio/Sink")
  | ($objects | map(select(.type == "PipeWire:Interface:Device" and
      ((.id | tostring) == ($p["device.id"] | tostring))))
      | first | .info.props // {}) as $d
  | {id, node: $p["node.name"], description: $p["node.description"],
     alsa_card: ($p["alsa.card"] // $d["api.alsa.card"]),
     alsa_name: ($p["alsa.card_name"] // $d["api.alsa.card.name"]),
     alsa_long_name: ($p["alsa.long_card_name"] // $d["api.alsa.card.longname"]),
     device_name: $d["device.name"]}
'
```

Properties can be absent, and a sound card can provide multiple sinks. Use the actual hardware name where available, and confirm the endpoint by listening. If several endpoints exist, select one explicitly instead of assuming the first or the current default is correct.

Lower the amplifier volume before playing the test. The next command uses the **reference** DAC node; replace it if necessary. Inspect the sink's numeric ID in `wpctl status -n` and use `wpctl set-volume ID 0.25` with that ID if it is not the default sink.

```bash
wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.25
pw-play --target=alsa_output.platform-soc_sound.stereo-fallback \
  /usr/share/sounds/alsa/Front_Center.wav
```

The reference test produced audible sound through the Hi-Fi system. Start a Kodi movie and verify that TV audio and DAC audio can coexist. This is particularly important after changing Kodi's backend.

## 6. Install Spotify Soloist (native ARM64)

Official resources: [Soloist documentation](https://developer.spotify.com/documentation/soloist), [Soloist project](https://github.com/spotify/soloist), [API key dashboard](https://developer.spotify.com/dashboard/soloist).

The native binary downloaded in the reference installation was `2.0.0.5`, build `1796407327 (20261204)`, `linux/aarch64`. Do not commit the downloaded binary or bundle it with this repository. The URL points to a moving build, not a pinned version.

Use a temporary download directory. The original session used `~/soloist-install`; this equivalent version uses `mktemp` and cleans up on exit. This cleanup variation has not been tested on the Pi.

```bash
(
  set -e
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT
  cd "$tmp"
  curl -fL https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz \
    -o soloist.tar.gz
  tar -xzf soloist.tar.gz
  ./soloist --version
  sudo install -m 0755 soloist /usr/local/bin/soloist
)
soloist --version
soloist --help
ldd /usr/local/bin/soloist
```

Confirm the native ARM64 version and no missing shared libraries. In the observed build, `--audio-device` replaces deprecated `--pipewire-device`, and `setup-api-key` is available. If a later build changes CLI options, adapt the service accordingly.

### Configure credentials

Generate a dedicated Soloist key through the [Spotify Soloist API Key dashboard](https://developer.spotify.com/dashboard/soloist). A standard Spotify Web API app, SDK selection, client secret and redirect URI are not needed for this recorded workflow.

```bash
mkdir -p ~/.local/share/soloist ~/.cache/soloist
chmod 700 ~/.local/share/soloist ~/.cache/soloist
```

For a new installation only, enter the key without putting it into command history or command-line arguments:

```bash
read -rsp 'Spotify Soloist API key: ' SOLOIST_API_KEY
echo
printf '%s\n' "$SOLOIST_API_KEY" | soloist setup-api-key
unset SOLOIST_API_KEY
```

Never commit the API key, account credentials or the Soloist state directory. Preserve existing state on reinstall; do not regenerate or replace a working key unnecessarily.

### Test Spotify manually

Use the node confirmed in Section 5. The device name, initial volume and cache limit are reference choices rather than universal defaults.

```bash
soloist \
  --device-name 'New PI' \
  --audio-device alsa_output.platform-soc_sound.stereo-fallback \
  --initial-volume 20 \
  --cache-size 512 \
  --verbose
```

On a phone, open Spotify and select **New PI** from Spotify Connect. Play several tracks, switch tracks and adjust volume. The reference user's previously failing account played successfully. The user initially reported low volume even at 100% on the iPhone. The earlier PipeWire test set the sink to 25%, which is a possible contributor, not a confirmed diagnosis. On 7 December 2026, the owner subsequently confirmed music works as expected; no specific volume adjustment or diagnosis was recorded.

Optional in another SSH session:

```bash
pw-top
```

Stop the foreground Soloist with Ctrl+C before starting the systemd service. Never run two instances using the same state directory.

## 7. Configure Soloist user service

Install the [Soloist user service](config/systemd/soloist.service). It uses the same persistent state directory as the manual test. The earlier test used an SD-card cache. The current unit uses a 100 MB playback cache under `$XDG_RUNTIME_DIR/soloist-cache`. Systemd creates it with mode `0700` and removes it when Soloist stops. Edit the device name and node to match your Pi.

```bash
install -D -m 0644 config/systemd/soloist.service \
  ~/.config/systemd/user/soloist.service
nano ~/.config/systemd/user/soloist.service
systemctl --user daemon-reload
systemctl --user enable --now soloist.service
systemctl --user status soloist.service --no-pager
```

The owner confirmed Soloist appears and plays after boot without an SSH login on 7 December 2026. Lingering is enabled. `After=` orders service startup but does not guarantee that an audio sink is already available; validate cold-boot playback on other hardware too.

### Verify the runtime cache

On an existing Pi, copy only the two runtime directory settings and the two cache arguments from the repository unit into the installed unit. Keep your existing device name, audio node, and data directory. Before starting or restarting Soloist, use `df -hT "$XDG_RUNTIME_DIR"` to confirm `tmpfs` and at least 128 MiB available. Then run these commands as `pi`:

```bash
systemctl --user daemon-reload
systemctl --user restart soloist.service
systemctl --user is-active soloist.service
df -hT "$XDG_RUNTIME_DIR/soloist-cache"
stat -c '%a %U %n' "$XDG_RUNTIME_DIR/soloist-cache"
```

Confirm the cache is on `tmpfs`, mode `700`, and owned by `pi`. Play a Spotify track through the DAC. The owner applied the runtime-cache change on the reference Pi and reported that it worked as expected. Any previous cache at `~/.cache/soloist` remains on disk for review.

The project uses the existing system journal policy and does not configure persistent logging. For troubleshooting Soloist during the current boot, run as the target user:

```bash
sudo journalctl -b _SYSTEMD_USER_UNIT=soloist.service _UID="$(id -u)" -n 50 --no-pager
```

### Install the Soloist updater

After confirming Soloist is running, install the updater from the repository root on the Pi. This step assumes the reference `pi` user and the ARM64 executable at `/usr/local/bin/soloist`. If you adapted either of those earlier, review the values in [the updater script](scripts/update-soloist.sh) before installing.

```bash
sudo bash scripts/soloist-update-install.sh
systemctl is-enabled soloist-update.timer
systemctl list-timers soloist-update.timer
```

Confirm the timer is enabled and its next check is scheduled for 04:00 Pi local time. It catches up after boot if the Pi missed a scheduled check. The updater attempts a download once the installed build is at least 75 days old.

## 8. Configure HDMI-CEC for silent startup

The reference Pi rebooted and caused the TV to switch to its HDMI input. The desired behaviour is that a reboot does not wake the TV, switch its input or turn it off, while the TV remote still controls Kodi when its input is manually selected.

In Kodi, open **Settings → System → Input → Peripherals → CEC Adapter**. Set:

| Setting | Desired value |
| --- | --- |
| Enabled | On |
| Switch source to this device on startup | Off |
| Devices to power on during startup | None |
| Devices to power off during shutdown | None |
| Send inactive source command on shutdown | Off |

On 7 December 2026, the owner initially reported expected CEC operation but could not find “Devices to power on during startup”. Inspection confirmed Kodi 21.3 (`3:21.3+dfsg-1+rpt3`) includes that setting and its English label. In `~/.kodi/userdata/peripheral_data/cec_CEC_Adapter.xml`, `activate_source=0` and an empty `wake_devices_advanced` were observed; `wake_devices` was initially `36037` (TV), then confirmed changed to `231` (None).

**Boot-wake fix confirmed:** setting Kodi's wake devices to None did not prevent the TV waking on Pi reboot. The TV also woke with `kodi.service` disabled, ruling out Kodi startup as a necessary trigger. The owner then added `hdmi_ignore_cec_init=1` and confirmed it worked on 7 December 2026.

Exact UI labels may vary by Kodi/libCEC version. Preserve CEC remote control in the final configuration. Only selected local CEC XML entries were captured; inspect the full existing configuration before automating edits.

Back up `/boot/firmware/config.txt`, then add the following under the existing `[all]` section, preserving the DAC overlay and other settings:

```ini
hdmi_ignore_cec_init=1
```

This setting is now active in the repository's boot fragment. The observed working configuration uses `dtoverlay=vc4-kms-v3d` and `disable_fw_kms_setup=1`, with firmware `a86983925695a7e63166327d7c002d64040ed31d` dated 14 September 2026. Raspberry Pi lists the option among [legacy options unsupported on Bookworm and later](https://www.raspberrypi.com/documentation/computers/legacy_config_txt.html#hdmi_ignore_cec_init), but the owner's test confirms effectiveness on this reference system. Do not generalize that result to other boards or firmware versions without testing.

The owner also confirmed on 7 December 2026 that `sudo poweroff` leaves the TV powered on, as intended. This confirms the shutdown power-state check; it does not establish whether the TV input remains unchanged.

Restore normal Kodi startup after isolation testing with `sudo systemctl enable --now kodi.service`. The owner confirmed CEC remote control and the TV-standby boot test with Kodi enabled, and later confirmed that rebooting preserved another selected TV input.

## 9. Final reboot and acceptance tests

```bash
sudo reboot
```

Reconnect over SSH:

```bash
systemctl is-enabled kodi
systemctl is-active kodi
systemctl --user is-enabled soloist
systemctl --user is-active pipewire wireplumber soloist
systemctl is-enabled soloist-update.timer
systemctl list-timers soloist-update.timer
loginctl show-user pi -p Linger
findmnt /media/zeus
aplay -l
wpctl status -n
soloist --version
systemctl --failed
systemctl --user --failed
```

If Kodi offers only PipeWire or has no HDMI audio, verify the installed service and log:

```bash
systemctl cat kodi.service
systemctl status kodi.service --no-pager
grep -Ei 'ALSA|PIPEWIRE|AESink' ~/.kodi/temp/kodi.log | tail -60
```

The intended Kodi command is `/usr/bin/kodi-standalone --windowing=gbm --audio-backend=alsa`. Confirm the actual installed build accepts it, then choose the connected HDMI ALSA device in Kodi. If the service fails, inspect the logs rather than removing the HDMI exclusion and reintroducing audio contention.

Acceptance checklist (complete on real hardware):

- [x] ZEUS mounts automatically (final boot test confirmed by owner, 7 December 2026).
- [x] Kodi starts automatically and plays local video, HDMI audio and subtitles.
- [x] TV remote controls Kodi via CEC (owner confirmation, 7 December 2026).
- [x] TV remains in standby during reboot with Kodi enabled.
- [x] Reboot preserves another selected TV input (owner confirmation, 12 December 2026).
- [x] Pi shutdown (`sudo poweroff`) leaves the TV powered on (owner confirmation, 7 December 2026).
- [x] PipeWire excludes HDMI and exposes the selected DAC (recorded reference-machine verification).
- [x] Soloist appears in Spotify Connect and plays after boot without an SSH login.
- [x] Soloist update timer schedules the next daily check at 04:00 local time (observed on the reference Pi, 12 December 2026).
- [x] Music playback works as expected with the current configuration (owner confirmation, 7 December 2026).
- [ ] Spotify plays through the DAC with the original user's account; track switching and seeking work.
- [x] Kodi HDMI audio and Spotify DAC playback operate simultaneously and independently.
- [ ] Reboot with no connected TV and later HDMI input selection behave correctly.

## 10. Maintenance and future installer work

The [Soloist updater](#install-the-soloist-updater) checks daily for builds that are at least 75 days old. Soloist builds expire 90 days after their build date. The recorded build date was 4 December 2026, so that build expires on 4 March 2027. The updater keeps a backup at `/usr/local/bin/soloist.previous` after replacement. On 12 December 2026, the reference Pi completed a manual check and showed the next timer run at 04:00 CET. Binary replacement and rollback have been tested with simulated commands. A live update on the Pi is still pending.

To see updater activity or errors:

```bash
sudo journalctl -u soloist-update.service -n 30 --no-pager
```

For future automation:

- Discover attached media partitions and ask for confirmation; never format or recursively change permissions.
- Ask for the DAC hardware model or skip overlays for USB audio. After reboot, discover and map PipeWire sinks to ALSA hardware; provide an audible confirmation and store the chosen node rather than its transient numeric ID.
- Discover which HDMI endpoints to exclude, where separate TV and music outputs are desired.
- Preserve existing config and credentials; make repeated installation safe.
- Generate Kodi source and CEC configuration only after the actual local XML schema and settings are verified.
- Investigate volume and sample-rate/lossless behaviour after the basic setup is stable.
- Validate a clean installation on a spare SD card before calling it production-ready.

## Configuration files in this repository

| File | Destination / usage |
| --- | --- |
| `config/systemd/kodi.service` | `/etc/systemd/system/kodi.service` |
| `config/systemd/soloist.service` | `~/.config/systemd/user/soloist.service` |
| `scripts/soloist-update-install.sh` | Installs the updater and enables its system timer |
| `scripts/update-soloist.sh` | `/usr/local/sbin/update-soloist.sh` |
| `scripts/list-hdmi-devices.sh` | Prints PipeWire HDMI device names |
| `scripts/read-sink.sh` | Prints playback sink names for an ALSA card number |
| `config/systemd/soloist-update.service`, `config/systemd/soloist-update.timer` | `/etc/systemd/system/` |
| `config/wireplumber/51-disable-hdmi.conf` | `/etc/wireplumber/wireplumber.conf.d/51-disable-hdmi.conf` |
| `config/boot/config.txt.fragment` | Merge selected lines into `/boot/firmware/config.txt` |
| `config/storage/fstab.example` | Merge one verified entry into `/etc/fstab` |
| `.gitignore` | Active exclusions for credentials, application state, local configuration, diagnostics, downloads and backups |

The configuration files are intended for a fresh reference setup. On an existing installation, back up and compare any existing destination files before replacing them. Do not copy the full `~/.kodi`, `~/.local/share/soloist` or system backups into Git.
