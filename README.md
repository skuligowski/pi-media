# pi-media

Native Raspberry Pi media setup:

- Kodi uses direct ALSA for HDMI video/audio to the TV.
- Spotify Soloist uses PipeWire and WirePlumber for music through a separate DAC.

Start with [the manual setup guide](SETUP.md). The reference Pi 4 setup has
verified boot, playback, subtitles and CEC results. Hardware-specific settings
and remaining checks are documented there.

[The development handoff](pi-media-agent-handoff.md) records decisions and future
work. An automated installer and Soloist updater have not been implemented.

Keep credentials and application state outside the checkout. The active
`.gitignore` also excludes local configuration, diagnostics, downloads and backups;
use `local/`, `diagnostics/`, `downloads/` and `backups/` for those local artifacts
if needed. Review files before staging them.
