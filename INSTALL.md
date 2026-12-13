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

## Install Docker, Caddy and Image Gallery (optional)

Complete [Mount an existing media disk](#mount-an-existing-media-disk-optional) first. Have the existing Gallery database backup and a public domain ready. Run commands on the Pi as `pi` unless specified otherwise. Docker and containerd use their default storage on the SD card. Gallery reads the photos directly from ZEUS.

### 1. Install Docker Engine and Compose

Use Docker's [official Debian package repository](https://docs.docker.com/engine/install/debian/). Verify that ZEUS is mounted before proceeding.

```bash
mountpoint /media/zeus
cd ~/pi-media
sudo apt update
sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg \
  -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<'EOF_APT'
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: trixie
Components: stable
Architectures: arm64
Signed-By: /etc/apt/keyrings/docker.asc
EOF_APT

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
```

Run Docker commands with `sudo`. Keep `pi` out of the `docker` group.

### 2. Configure Docker logging and the ZEUS dependency

On a fresh system, install [daemon.json](config/docker/daemon.json). If `/etc/docker/daemon.json` already contains settings, use `sudo nano /etc/docker/daemon.json` to merge the logging settings. Keep Docker's default storage locations.

```bash
sudo install -D -m 0644 config/docker/daemon.json /etc/docker/daemon.json
```

The `local` logging driver rotates logs at 5 MB and retains up to three files per container. These defaults apply to newly created containers.

Install the drop-in that makes Docker require `/media/zeus` at startup. Keep `nofail` in `/etc/fstab` so the Pi itself can boot if the disk is unavailable.

```bash
sudo install -D -m 0644 config/systemd/docker.service.d/override.conf \
  /etc/systemd/system/docker.service.d/override.conf
sudo systemctl daemon-reload
sudo systemctl enable docker.service
sudo systemctl restart docker.service
sudo docker info --format '{{.LoggingDriver}}'
systemctl show docker.service -p RequiresMountsFor -p Requires -p After
sudo docker version
sudo docker compose version
sudo docker run --rm hello-world
```

Confirm the logging driver is `local` and `media-zeus.mount` appears in both `Requires` and `After`.

### 3. Restore the Gallery database

```bash
findmnt /media/zeus
ls -ld /media/zeus/photos
sudo docker pull caddy:2-alpine
sudo docker pull --platform linux/arm64 skuligowski/image-gallery:2.0.0_rc1
sudo docker images
```

Restore the existing `gallery_db` directory to `/home/pi/gallery_db`. Use a copy of the backup and keep that backup separately. For example, from your computer, replace the backup path and `PI_IP` in this command:

```bash
scp -rp /path/to/backup/gallery_db pi@PI_IP:/home/pi/
```

Back on the Pi, verify the restored data and check that TCP ports 8080 and 443 are available.

```bash
ls -lah ~/gallery_db
du -sh ~/gallery_db
mountpoint /media/zeus
sudo ss -ltnp '( sport = :80 or sport = :443 or sport = :8080 )'
```

### 4. Configure and start Caddy and Gallery

Copy [compose.yaml](config/gallery/compose.yaml) and [Caddyfile](config/gallery/Caddyfile) into the same local directory.

```bash
mkdir -p ~/pi-server
cp ~/pi-media/config/gallery/compose.yaml ~/pi-media/config/gallery/Caddyfile ~/pi-server/
cd ~/pi-server
```

The Caddyfile uses `zdjecia.kuligowski.pl`. If you use another domain, edit the hostname directly in `Caddyfile` and use it in the HTTPS checks below. Point the domain's public DNS record to your internet connection. Forward public TCP port 80 to Pi port 8080 and public TCP port 443 to Pi port 443.

Caddy proxies requests to `gallery:3000` on the Compose network and manages Let's Encrypt certificates. Gallery has no published host port. Compose requires the database and photo directories to exist before starting Gallery. Keep Caddy's `caddy_data` and `caddy_config` volumes for certificates and configuration. Do not copy the database, certificates, private keys or credentials into the repository.

```bash
sudo docker compose config --quiet
sudo docker compose run --rm --no-deps caddy \
  caddy validate --config /etc/caddy/Caddyfile
mountpoint -q /media/zeus && sudo docker compose up -d
sudo docker compose ps
sudo docker compose logs --tail=100 caddy
```

Check HTTPS. Open the Gallery from outside your home network too, for example on a phone using mobile data.

```bash
curl -I https://zdjecia.kuligowski.pl
```

### 5. Verify startup after reboot

Run `sudo reboot`, reconnect over SSH, and check the mount and containers:

```bash
findmnt /media/zeus
systemctl is-active docker.service
systemctl show docker.service -p RequiresMountsFor -p Requires -p After
systemctl show media-zeus.mount docker.service -p Id -p ActiveState -p ActiveEnterTimestamp
systemd-analyze critical-chain docker.service
cd ~/pi-server
sudo docker compose ps
sudo docker inspect --format '{{.Name}}: {{.HostConfig.RestartPolicy.Name}}' \
  $(sudo docker compose ps -q)
curl -I https://zdjecia.kuligowski.pl
sudo docker stats --no-stream
free -h
df -h /
```

Confirm ZEUS mounted before Docker, both containers are running with `unless-stopped`, and the Gallery responds over HTTPS at your hostname. The mount may be absent from the critical chain if it completed before another dependency. If the mount failed, restore it before running `sudo systemctl start docker.service`.

Keep the Gallery database and Caddy volumes in separate backups. Avoid `sudo docker compose down -v` during routine maintenance because it deletes the project's named volumes.

## Install Samba (optional)

Use Samba to access the Pi home directory, the photo library, and ZEUS from the local network. Complete [Mount an existing media disk](#mount-an-existing-media-disk-optional) first. Use the existing `pi` account and keep the current filesystem permissions and ownership.

### 1. Install and configure Samba

```bash
cd ~/pi-media
mountpoint /media/zeus
sudo apt update
sudo apt install -y samba
smbd --version
sudo systemctl stop smbd.service
sudo systemctl disable --now nmbd.service
sudo cp -n /etc/samba/smb.conf /etc/samba/smb.conf.original
sudo install -m 0644 config/samba/smb.conf /etc/samba/smb.conf
```

The [Samba configuration](config/samba/smb.conf) allows loopback and the `192.168.0.0/24` LAN through `eth0`. If your interface or subnet differs, edit `interfaces` and `hosts allow` with `sudo nano /etc/samba/smb.conf` before starting Samba. The three shares are browsable and writable by `pi`, subject to filesystem permissions. Samba logs to `/var/log/samba/log.%m` with a rotation threshold of 1000 KB per log file.

The `pi` share includes the home directory's private files. Use a strong Samba password and keep SMB ports off the internet. Validate the configuration, then set the password interactively:

```bash
sudo testparm -s && sudo smbpasswd -a pi
sudo pdbedit -L
```

The Samba password is separate from the Linux login password. Keep credentials, the Samba password database, and private user files outside the repository.

### 2. Start Samba after ZEUS mounts

Install the [systemd drop-in](config/systemd/smbd.service.d/override.conf). If an override already contains other settings, merge the `RequiresMountsFor=/media/zeus` line into its `[Unit]` section using `sudo systemctl edit smbd.service` instead.

```bash
sudo install -D -m 0644 config/systemd/smbd.service.d/override.conf \
  /etc/systemd/system/smbd.service.d/override.conf
sudo systemctl daemon-reload
sudo systemctl enable --now smbd.service
systemctl is-active smbd.service
systemctl show smbd.service -p RequiresMountsFor -p Requires -p After
sudo ss -ltnp '( sport = :445 or sport = :139 )'
```

Confirm `media-zeus.mount` appears in both `Requires` and `After`, and Samba is listening on the intended interfaces. If ZEUS cannot mount, none of the shares will be available, including `pi`. With NetBIOS discovery disabled, connect directly using an SMB address.

### 3. Check access and startup

In macOS Finder, press **Command+K** and connect as the registered user `pi`. Use your Pi's LAN address if it differs.

| Share | Address |
| --- | --- |
| Home directory | `smb://192.168.0.30/pi` |
| Photos | `smb://192.168.0.30/photos` |
| Entire ZEUS disk | `smb://192.168.0.30/hdd` |

Open each share and check write access by creating, renaming, and deleting a temporary file. Leave existing photos untouched. Run `sudo reboot`, reconnect over SSH, and check the mount and service:

```bash
findmnt /media/zeus
systemctl is-active smbd.service kodi.service
systemctl is-enabled smbd.service
systemctl show smbd.service -p RequiresMountsFor -p Requires -p After
```

If you installed Docker, also run `systemctl is-active docker.service`. Reconnect to the shares from Finder. If ZEUS failed to mount, restore the mount before running `sudo systemctl start smbd.service`.
