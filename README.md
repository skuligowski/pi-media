# pi-media

Native Raspberry Pi media setup:

- Kodi uses direct ALSA for HDMI video/audio to the TV.
- Spotify Soloist uses PipeWire and WirePlumber for music through a separate DAC.

Follow [INSTALL.md](INSTALL.md) to set up a new Pi. [SETUP.md](SETUP.md) records
the commands used, manual tests and results on the reference Pi.

[The development handoff](pi-media-agent-handoff.md) records decisions and future
work. The installation guide includes the Soloist updater.

Keep credentials and application state outside the checkout. The active
`.gitignore` also excludes local configuration, diagnostics, downloads and backups;
use `local/`, `diagnostics/`, `downloads/` and `backups/` for those local artifacts
if needed. Review files before staging them.
