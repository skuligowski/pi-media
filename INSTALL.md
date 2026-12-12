# Install pi-media on a Raspberry Pi

Use a Raspberry Pi 4, Raspberry Pi OS Lite 64-bit (Debian Trixie), an HDMI TV, and an IQaudIO DAC Plus. Use a Spotify Premium account and a phone or computer on the same network for Spotify Connect.

## 1. Prepare the Pi

1. Write Raspberry Pi OS Lite **64-bit** to an SD card with Raspberry Pi Imager.
2. Set the username to `pi`, enable SSH, and configure the network and local time zone.
3. Boot the Pi. From your computer, replace `PI_IP` with the Pi's address and connect:

   ```bash
   ssh pi@PI_IP
   ```

Run the remaining commands on the Pi as `pi`. Check that the architecture is `arm64` and the local time zone is correct.

```bash
dpkg --print-architecture
timedatectl
sudo apt update
sudo apt install -y ca-certificates curl git nano jq kodi alsa-utils rtkit libatomic1
sudo apt install -y --no-install-recommends pipewire pipewire-bin wireplumber
git clone --branch setup https://github.com/skuligowski/pi-media.git ~/pi-media
cd ~/pi-media
```

### Configure the DAC and HDMI boot behavior

```bash
sudo cp -n /boot/firmware/config.txt /boot/firmware/config.txt.before-pi-media
sudo nano /boot/firmware/config.txt
```

1. Set the existing `dtparam=audio` line to `dtparam=audio=off`.
2. Keep the existing KMS graphics settings. Add the following lines under the existing `[all]` section, once each.

   ```ini
   dtoverlay=iqaudio-dacplus,unmute_amp
   hdmi_ignore_cec_init=1
   ```

3. Save, run `sudo reboot`, and reconnect over SSH.

## 2. Set up PipeWire for music through the DAC

Start PipeWire and list the HDMI device names.

```bash
cd ~/pi-media
sudo loginctl enable-linger pi
systemctl --user enable --now pipewire.socket pipewire.service wireplumber.service &&
  bash scripts/list-hdmi-devices.sh
```

Open [51-disable-hdmi.conf](config/wireplumber/51-disable-hdmi.conf). Make one `device.name` match entry for each printed HDMI name and remove any example entries that do not match your Pi. If the list is empty because HDMI is already excluded and the DAC is visible, skip this step.

```bash
nano config/wireplumber/51-disable-hdmi.conf
```

Save and install the edited rule, then restart WirePlumber.

```bash
sudo install -D -b -m 0644 config/wireplumber/51-disable-hdmi.conf \
  /etc/wireplumber/wireplumber.conf.d/51-disable-hdmi.conf &&
  systemctl --user restart wireplumber
wpctl status -n
```

Confirm PipeWire lists the DAC and no HDMI sinks.

## 3. Install Kodi and configure the TV

```bash
sudo install -D -m 0644 config/systemd/kodi.service /etc/systemd/system/kodi.service
sudo systemctl daemon-reload
sudo systemctl enable --now kodi.service
```

1. In Kodi, open **Settings → System → Audio → Audio output device** and select the HDMI ALSA output connected to your TV.
2. Open **Settings → System → Input → Peripherals → CEC Adapter**. Enable the adapter, turn off startup source switching and the inactive-source command on shutdown, and set devices to power on at startup and power off at shutdown to **None**.
3. If you have an existing media disk, follow [Mount an existing media disk](#mount-an-existing-media-disk-optional).

## 4. Install and configure Soloist

Download and install the Linux ARM64 executable from [Spotify's downloads page](https://developer.spotify.com/personal/documentation/soloist/reference/downloads-and-updates).

```bash
(
  set -e
  temp_dir=$(mktemp -d)
  trap 'rm -rf -- "$temp_dir"' EXIT
  cd "$temp_dir"
  curl -fL --connect-timeout 10 --max-time 120 \
    https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz \
    -o soloist.tar.gz
  tar -xzf soloist.tar.gz
  ./soloist --version
  sudo install -m 0755 soloist /usr/local/bin/soloist
)
```

Generate a key in the [Spotify Soloist API Key dashboard](https://developer.spotify.com/dashboard/soloist) and store it as `pi`.

```bash
mkdir -p ~/.local/share/soloist
chmod 700 ~/.local/share/soloist
read -rsp 'Spotify Soloist API key: ' soloist_key
printf '\n'
printf '%s\n' "$soloist_key" | /usr/local/bin/soloist setup-api-key
unset soloist_key
```

Run `aplay -l` and find the card number beside `IQaudIODAC`. If it says `card 0:`, read the sink name with:

```bash
./scripts/read-sink.sh 0
```

Use the card number on your Pi. If the script prints more than one name, choose the sink for your playback profile.

Copy and edit the unit. Set the device name you want in Spotify and paste the sink name from the previous command. Keep `--audio-device` if your build lists it in `--help`. Otherwise, use `--pipewire-device` if listed.

```bash
/usr/local/bin/soloist --help
install -D -m 0644 config/systemd/soloist.service ~/.config/systemd/user/soloist.service
nano ~/.config/systemd/user/soloist.service
```

Before starting Soloist, check the runtime filesystem as `pi`.

```bash
df -hT "$XDG_RUNTIME_DIR"
```

Confirm the filesystem is `tmpfs` and has at least 128 MiB available for the 100 MB playback cache and some headroom. Resolve any shortage before continuing.

Save the unit and start Soloist. Systemd creates the cache directory when Soloist starts and removes it when Soloist stops.

```bash
systemctl --user daemon-reload
systemctl --user enable --now soloist.service
systemctl --user is-active soloist.service
stat -c '%a %U %n' "$XDG_RUNTIME_DIR/soloist-cache"
```

Confirm the directory mode is `700` and the owner is `pi`. Open Spotify on the same network, select your device in Spotify Connect, and start a track through the DAC.

## 5. Install the updater and verify after reboot

```bash
sudo bash scripts/soloist-update-install.sh && sudo reboot
```

Reconnect over SSH and check the services and timer.

```bash
systemctl is-active kodi
systemctl --user is-active pipewire wireplumber soloist
systemctl list-timers soloist-update.timer
```

- The timer should show its next run at 04:00 Pi local time.
- Play a video in Kodi through HDMI and a track in Spotify through the DAC.
- If you configured the disk, run `findmnt /media/zeus` to confirm it mounted.

## Mount an existing media disk (optional)

Connect the disk, identify its ext4 partition and UUID, and leave the filesystem and file ownership intact.

```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS
sudo mkdir -p /media/zeus
sudo cp -n /etc/fstab /etc/fstab.before-pi-media
sudo nano /etc/fstab
```

Add this entry once. Replace `YOUR_EXT4_UUID` with the UUID from `lsblk`.

```fstab
UUID=YOUR_EXT4_UUID /media/zeus ext4 defaults,nofail 0 2
```

Save the file and mount the disk.

```bash
sudo systemctl daemon-reload
sudo findmnt --verify --verbose && sudo mount /media/zeus
findmnt /media/zeus
```

In Kodi, open **Videos → Files → Add videos** and add your media folders under `/media/zeus`.
