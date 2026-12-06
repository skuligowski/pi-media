# Raspberry Pi media server — manual setup

This guide records the migration from OSMC to Raspberry Pi OS Lite 64-bit, using native Kodi for HDMI video/audio and Spotify Soloist for music through an IQaudIO DAC Plus. It is the baseline for a future installer, not an unattended installation script.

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

Recorded 6 December 2026. Package versions and Soloist download contents can change. Docker, Home Assistant, Gallery, Nginx, Samba and backup migration are outside this guide. The original OSMC SD card is retained as a rollback option. Do not copy its credentials into this repository.

### Verification status

- **Confirmed:** native ARM64 OS, ext4 disk mounted and readable, native Kodi video and HDMI sound before the reboot regression, DAC detected, PipeWire/WirePlumber active, HDMI excluded from PipeWire, audible DAC playback, native Soloist authentication and music playback from the account that failed with Raspotify.
- **Proposed/awaiting final confirmation:** Kodi's explicit ALSA backend fix after reboot, CEC silent startup/shutdown, Soloist and Kodi automatic startup after reboot, persistent user journal fix. Corresponding configuration files record the proposed final configuration rather than claiming an end-to-end fresh-install test.
- **Pending:** low Spotify output volume at 100% on iPhone, lossless/sample-rate optimization, automatic Soloist binary updates, automatic hardware selection and a clean SD-card installation test.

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

Install the [Kodi system service](config/systemd/kodi.service). The first manual test used `--windowing=gbm` alone and succeeded. After PipeWire was added and the Pi rebooted, Kodi exposed only PipeWire and HDMI sound stopped. The recorded service adds `--audio-backend=alsa` as the proposed correction; check the installed Kodi help and validate HDMI playback before treating it as confirmed.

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

Play a video and confirm audio through the television, subtitles and TV remote control. The original video and HDMI sound test succeeded; subtitle and remote-control tests were not explicitly recorded.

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

On a phone, open Spotify and select **New PI** from Spotify Connect. Play several tracks, switch tracks and adjust volume. The reference user's previously failing account played successfully. The user reported low volume even at 100% on the iPhone; this remains unresolved. The earlier PipeWire test set the sink to 25%, which is a possible contributor, not a confirmed diagnosis.

Optional in another SSH session:

```bash
pw-top
```

Stop the foreground Soloist with Ctrl+C before starting the systemd service. Never run two instances using the same state directory.

## 7. Configure Soloist user service

Install the [Soloist user service](config/systemd/soloist.service). It uses the same private state and cache directories as the manual test. Edit the service's device name and node if your confirmed choices differ. The reference node is deliberately included to record the working hardware configuration; it is not a requirement for other installations.

```bash
install -D -m 0644 config/systemd/soloist.service \
  ~/.config/systemd/user/soloist.service
nano ~/.config/systemd/user/soloist.service
systemctl --user daemon-reload
systemctl --user enable --now soloist.service
systemctl --user status soloist.service --no-pager
```

The service starts without an SSH login because lingering was enabled. `After=` orders service startup but does not guarantee that an audio sink is already available; this remains a cold-boot validation item. The final automated service playback after reboot was not explicitly confirmed.

## 8. Configure persistent logging

During manual setup, `journalctl --user -u soloist -f` returned `No journal files were found`. The proposed solution is to enable persistent per-user journals with bounded disk usage. The fix has not been explicitly confirmed.

Install the [journald configuration](config/journald/10-persistent.conf):

```bash
sudo install -D -m 0644 config/journald/10-persistent.conf \
  /etc/systemd/journald.conf.d/10-persistent.conf
sudo systemctl restart systemd-journald
sudo journalctl --flush
systemctl --user restart soloist.service
journalctl --user -u soloist -n 50 --no-pager
sudo journalctl --disk-usage
```

For live logs:

```bash
journalctl --user -u soloist -f
```

If user logs are not accessible, inspect with elevated privileges:

```bash
sudo journalctl _SYSTEMD_USER_UNIT=soloist.service _UID="$(id -u)" -n 50 --no-pager
```

The configured journal limit is 100 MB, with 1 GB kept free and retention of 14 days. Actual usage is managed by journald and may temporarily differ.

## 9. Configure HDMI-CEC for silent startup

The reference Pi rebooted and caused the TV to switch to its HDMI input. The desired behaviour is that a reboot does not wake the TV, switch its input or turn it off, while the TV remote still controls Kodi when its input is manually selected.

In Kodi, open **Settings → System → Input → Peripherals → CEC Adapter**. Use Advanced/Expert settings if needed. Set:

| Setting | Desired value |
| --- | --- |
| Enabled | On |
| Switch source to this device on startup | Off |
| Devices to power on during startup | None |
| Devices to power off during shutdown | None |
| Send inactive source command on shutdown | Off |

Exact UI labels may vary by Kodi/libCEC version. Do not disable CEC entirely. Kodi's local CEC XML was not captured; no unverified XML template is included.

The original OSMC installation also had `hdmi_ignore_cec_init=1`. This is a legacy firmware option, and its effectiveness under current KMS is unverified. If necessary, test it separately under the existing `[all]` section in `/boot/firmware/config.txt`, and retain it only if useful. Test Kodi's CEC settings first to distinguish firmware behaviour from application behaviour.

## 10. Final reboot and acceptance tests

```bash
sudo reboot
```

Reconnect over SSH:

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

- [ ] ZEUS mounts automatically, if configured, and existing files remain intact.
- [ ] Kodi starts automatically and plays local video, HDMI audio and subtitles.
- [ ] TV remote controls Kodi via CEC.
- [ ] Reboot does not change TV input or power state.
- [ ] PipeWire excludes HDMI and exposes the selected DAC.
- [ ] Soloist appears in Spotify Connect after boot without an SSH login.
- [ ] Spotify plays through the DAC with the original user's account; track switching and seeking work.
- [ ] Kodi HDMI audio and Spotify DAC playback operate independently.
- [ ] Soloist logs are available through the user journal.
- [ ] Reboot with no connected TV and later HDMI input selection behave correctly.

## 11. Maintenance and future installer work

The current manual installation does not yet include a tested updater. Soloist binaries have a documented 90-day lifetime; check the current official documentation and download a replacement before expiry. The recorded build date was 4 December 2026 (90 days later is 4 March 2027). Do not assume the download URL is a fixed release. An updater should validate the downloaded binary, avoid replacing a working binary on a failed download, preserve state and keep a rollback copy.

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
| `config/wireplumber/51-disable-hdmi.conf` | `/etc/wireplumber/wireplumber.conf.d/51-disable-hdmi.conf` |
| `config/journald/10-persistent.conf` | `/etc/systemd/journald.conf.d/10-persistent.conf` |
| `config/boot/config.txt.fragment` | Merge selected lines into `/boot/firmware/config.txt` |
| `config/storage/fstab.example` | Merge one verified entry into `/etc/fstab` |
| `.gitignore.pi-media.example` | Optional patterns to merge into the repository's existing `.gitignore` |

The configuration files are intended for a fresh reference setup. On an existing installation, back up and compare any existing destination files before replacing them. Do not copy the full `~/.kodi`, `~/.local/share/soloist` or system backups into Git.
