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

Soloist's service is generated from [a template](config/systemd/soloist.service.in).
Create Git-ignored `local/soloist.json` from [the example](config/soloist.json.example)
and set your device name, initial volume and cache size. The audio node comes from
`local/audio.json`. Then:

```bash
python3 scripts/audio.py render
python3 scripts/audio.py apply --dry-run
python3 scripts/audio.py apply
```

`render` prints the complete unit. `apply` backs up and replaces the installed
unit with the rendered template, then reloads systemd. It does not merge manual
unit edits: put those choices in the template or local settings first.
An identical rendered unit is a no-op; restart Soloist separately when ready.
See [the apply procedure](SETUP.md#apply-the-saved-audio-selection) for installation,
testing and recovery. No command plays sound or adjusts the active volume.

Copy both Python scripts and `config/` when transferring the tool to a Pi,
preserving their directory layout. Discovery/configuration/check are verified on
the reference Pi; template rendering/application have only been tested offline.

Run offline audio tests with `python3 -B -m unittest discover -s tests -v`
(requires only Python 3.10+; no running PipeWire instance is needed).

Keep credentials and application state outside the checkout. The active
`.gitignore` also excludes local configuration, diagnostics, downloads and backups;
use `local/`, `diagnostics/`, `downloads/` and `backups/` for those local artifacts
if needed. Review files before staging them.
