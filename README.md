# pi-media

Native Raspberry Pi media setup:

- Kodi uses direct ALSA for HDMI video/audio to the TV.
- Spotify Soloist uses PipeWire and WirePlumber for music through a separate DAC.

Start with [the manual setup guide](SETUP.md). The reference Pi 4 setup has
verified boot, playback, subtitles and CEC results. Hardware-specific settings
and remaining checks are documented there.

[The development handoff](pi-media-agent-handoff.md) records decisions and future
work. An automated installer and Soloist updater have not been implemented.

The audio tool uses Python 3.10+ and its standard library, plus `pw-dump` on the
Pi. No pip packages or jq are required. Run as the audio-service user, without sudo:

```bash
python3 scripts/audio.py discover
python3 scripts/audio.py discover --json
python3 scripts/audio.py configure
python3 scripts/audio.py check
```

`discover` lists hardware and playback node names without writing anything.
`configure` asks before saving to Git-ignored `local/audio.json`, even for one
output. Reruns validate the saved selection; `configure --reconfigure` explicitly
chooses again. A missing saved output never triggers automatic fallback.
The tool does not change Soloist, volume or routing, or play sound.

Run offline audio tests with `python3 -B -m unittest discover -s tests -v`
(requires only Python 3.10+; no running PipeWire instance is needed).

Keep credentials and application state outside the checkout. The active
`.gitignore` also excludes local configuration, diagnostics, downloads and backups;
use `local/`, `diagnostics/`, `downloads/` and `backups/` for those local artifacts
if needed. Review files before staging them.
