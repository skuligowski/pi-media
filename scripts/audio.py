#!/usr/bin/env python3
"""Discover, select and report an audio output. Python 3.10+."""

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


CONFIG_PATH = Path(__file__).resolve().parent.parent / "local/audio.json"


class AudioError(Exception):
    """An actionable discovery or configuration error."""


class OutputUnavailable(AudioError):
    """No usable output, or a saved output is missing or changed."""


@dataclass
class AudioOutput:
    node_id: int | None
    node_name: str | None
    device_id: int | None
    device_name: str | None
    alsa_card_index: int | None
    alsa_card_id: str | None
    card_name: str | None
    endpoint_name: str | None
    warnings: list[str]

    @property
    def usable(self) -> bool:
        return not self.warnings and bool(self.node_name) and bool(self.device_name)


@dataclass
class Selection:
    node_name: str
    device_name: str
    alsa_card_id: str | None = None
    card_name: str | None = None
    endpoint_name: str | None = None
    schema_version: int = 1


def first_text(*values) -> str | None:
    return next((value for value in values if isinstance(value, str) and value.strip()), None)


def first_index(*values) -> int | None:
    """PipeWire can represent indexes and IDs as either numbers or strings."""
    for value in values:
        if isinstance(value, str) and value.isdecimal():
            value = int(value)
        if type(value) is int and value >= 0:
            return value
    return None


def properties(obj: dict) -> dict:
    info = obj.get("info") or {}
    if not isinstance(info, dict):
        raise AudioError("Invalid object info in PipeWire snapshot.")
    props = info.get("props") or {}
    if not isinstance(props, dict):
        raise AudioError("Invalid object properties in PipeWire snapshot.")
    return props


def read_pipewire_snapshot() -> list:
    try:
        result = subprocess.run(
            ["pw-dump"], capture_output=True, text=True, check=True, timeout=10,
        )
    except FileNotFoundError as error:
        raise AudioError("Missing pw-dump; install pipewire-bin.") from error
    except subprocess.TimeoutExpired as error:
        raise AudioError("PipeWire did not respond within 10 seconds.") from error
    except subprocess.CalledProcessError as error:
        raise AudioError(
            "Cannot read PipeWire. Run as the audio-service user and check PipeWire/WirePlumber."
        ) from error
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise AudioError("pw-dump did not return a valid JSON snapshot.") from error


def discover_outputs(snapshot: list) -> list[AudioOutput]:
    if not isinstance(snapshot, list) or any(not isinstance(obj, dict) for obj in snapshot):
        raise AudioError("Expected a PipeWire JSON array of objects.")

    devices = {}
    for obj in snapshot:
        if obj.get("type") == "PipeWire:Interface:Device":
            device_id = first_index(obj.get("id"))
            if device_id is not None:
                if device_id in devices:
                    raise AudioError("Duplicate device ID in PipeWire snapshot.")
                devices[device_id] = obj

    outputs = []
    for obj in snapshot:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        node = properties(obj)
        if node.get("media.class") != "Audio/Sink":
            continue
        device_id = first_index(node.get("device.id"))
        device = devices.get(device_id)
        card = properties(device) if device else {}
        if node.get("device.api") != "alsa" and card.get("device.api") != "alsa":
            continue

        node_card = first_index(node.get("api.alsa.pcm.card"), node.get("alsa.card"))
        device_card = first_index(card.get("api.alsa.card"), card.get("alsa.card"))
        card_index = node_card if node_card is not None else device_card
        node_name = first_text(node.get("node.name"))
        warnings = []
        if device is None:
            warnings.append("Linked PipeWire device is missing")
        if card_index is None:
            warnings.append("ALSA card index is unavailable")
        if node_card is not None and device_card is not None and node_card != device_card:
            warnings.append("Node and device disagree on ALSA card index")
        if node_name is None:
            warnings.append("PipeWire node name is unavailable")

        outputs.append(AudioOutput(
            node_id=first_index(obj.get("id")),
            node_name=node_name,
            device_id=device_id if device else None,
            device_name=first_text(card.get("device.name")),
            alsa_card_index=card_index,
            # Node alsa.id is a PCM endpoint ID, not the physical card ID.
            alsa_card_id=first_text(card.get("alsa.id")),
            card_name=first_text(
                card.get("alsa.card_name"), card.get("api.alsa.card.name"),
                node.get("alsa.card_name"), node.get("api.alsa.card.name"), card.get("device.nick"),
            ),
            endpoint_name=first_text(
                node.get("alsa.name"), node.get("node.nick"),
                node.get("device.profile.description"), node.get("node.description"),
            ),
            warnings=warnings,
        ))
    return sorted(outputs, key=lambda output: (output.node_name or "", output.node_id or 0))


def check_config_path(path: Path) -> None:
    if path.parent.is_symlink() or path.is_symlink():
        raise AudioError("Refusing a symlink for local/ or local/audio.json.")
    if path.exists() and not path.is_file():
        raise AudioError(f"Expected a regular file: {path}")


def load_selection(path: Path) -> Selection | None:
    check_config_path(path)
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8") as source:
            data = json.load(source)
    except (json.JSONDecodeError, UnicodeError) as error:
        raise AudioError(f"Invalid JSON in {path}; inspect it before reconfiguring.") from error

    if not isinstance(data, dict):
        raise AudioError("Audio selection must be a JSON object.")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise AudioError("Unsupported audio selection schema_version; expected 1.")
    for name in ("node_name", "device_name"):
        if not first_text(data.get(name)):
            raise AudioError(f"Audio selection requires a non-empty {name} string.")
    for name in ("alsa_card_id", "card_name", "endpoint_name"):
        if data.get(name) is not None and not first_text(data[name]):
            raise AudioError(f"Audio selection {name} must be a non-empty string or null.")

    return Selection(
        node_name=data["node_name"], device_name=data["device_name"],
        alsa_card_id=data.get("alsa_card_id"), card_name=data.get("card_name"),
        endpoint_name=data.get("endpoint_name"),
    )


def selection_for(output: AudioOutput) -> Selection:
    if not output.usable:
        raise OutputUnavailable("Output has incomplete or conflicting hardware mapping.")
    return Selection(
        node_name=output.node_name, device_name=output.device_name,
        alsa_card_id=output.alsa_card_id, card_name=output.card_name,
        endpoint_name=output.endpoint_name,
    )


def validate_selection(selection: Selection, outputs: list[AudioOutput]) -> AudioOutput:
    matches = [output for output in outputs if output.node_name == selection.node_name]
    if len(matches) != 1:
        raise OutputUnavailable("Selected node is missing or ambiguous; no fallback selected.")
    output = matches[0]
    if not output.usable:
        raise OutputUnavailable("Selected output has incomplete or conflicting hardware mapping.")
    if output.device_name != selection.device_name or output.alsa_card_id != selection.alsa_card_id:
        raise OutputUnavailable("Selected output identifies different hardware; selection unchanged.")
    return output


def save_selection(path: Path, selection: Selection) -> None:
    """Replace only after the complete JSON file has been written successfully."""
    check_config_path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".audio.json.", delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
        try:
            # NamedTemporaryFile creates an owner-only file (0600).
            json.dump(asdict(selection), temporary, indent=2)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def print_output(output: AudioOutput, prefix: str = "") -> None:
    print(f"{prefix}{output.card_name or 'Unknown ALSA card'} — "
          f"{output.endpoint_name or 'Unknown endpoint'}")
    card_index = output.alsa_card_index if output.alsa_card_index is not None else "unknown"
    print(f"  ALSA: card {card_index}, ID {output.alsa_card_id or 'unknown'}")
    print(f"  PipeWire device: {output.device_name or 'unknown'} (ID {output.device_id})")
    print(f"  Playback node: {output.node_name or 'unknown'} (ID {output.node_id})")
    for warning in output.warnings:
        print(f"  Warning: {warning}")


def prompt(message: str) -> str:
    try:
        return input(message).strip()
    except EOFError:
        return ""


def choose_output(outputs: list[AudioOutput]) -> AudioOutput | None:
    usable = [output for output in outputs if output.usable]
    if len(usable) != len(outputs):
        print("Skipping outputs with incomplete mappings; inspect 'audio.py discover'.")
    if not usable:
        raise OutputUnavailable("No usable ALSA playback outputs. Nothing saved.")
    choices = {str(index): output for index, output in enumerate(usable, start=1)}
    for number, output in choices.items():
        print_output(output, prefix=f"{number}. ")
    if len(usable) == 1:
        return usable[0]
    choice = prompt("Select an output number (blank cancels): ")
    if not choice:
        return None
    if choice not in choices:
        raise AudioError("Invalid output number. Nothing saved.")
    return choices[choice]


def confirm_selection(output: AudioOutput) -> bool:
    print("\nSelected output:")
    print_output(output)
    return prompt("Save this output for Spotify? [y/N]: ").lower() in ("y", "yes")


def configure_audio(path: Path, reconfigure: bool = False) -> None:
    saved = load_selection(path)
    outputs = discover_outputs(read_pipewire_snapshot())
    if saved is not None and not reconfigure:
        validate_selection(saved, outputs)
        print(f"Saved output is available: {saved.node_name}")
        print("Selection unchanged. Use 'configure --reconfigure' to choose again.")
        return

    selected = choose_output(outputs)
    if saved is not None:
        print(f"This will replace the saved selection: {saved.node_name}")
    if selected is None or not confirm_selection(selected):
        print("Cancelled. Nothing saved.")
        return

    # Hardware may have changed while the user was answering the prompt.
    refreshed = discover_outputs(read_pipewire_snapshot())
    confirmed = validate_selection(selection_for(selected), refreshed)
    if load_selection(path) != saved:
        raise AudioError("Saved configuration changed during confirmation; nothing written.")
    save_selection(path, selection_for(confirmed))
    print(f"Saved selection to {path}")
    print("Soloist is unchanged. Preview installation with './install.sh --dry-run'.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Discover and select ALSA outputs as the audio-service user, without sudo.",
        epilog="No service, playback or volume changes. Python 3.10+ and pw-dump required.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover", help="List PipeWire ALSA playback outputs")
    discover.add_argument("--json", action="store_true", help="Print structured output")
    configure = commands.add_parser("configure", help="Confirm and save local/audio.json")
    configure.add_argument("--reconfigure", action="store_true", help="Explicitly choose again")
    commands.add_parser("check", help="Validate the saved output without prompting or writing")
    commands.add_parser("selected-node", help="Print only the validated saved node name for scripts")
    args = parser.parse_args(argv)

    try:
        if args.command == "configure":
            configure_audio(CONFIG_PATH, reconfigure=args.reconfigure)
        elif args.command in ("check", "selected-node"):
            saved = load_selection(CONFIG_PATH)
            if saved is None:
                raise AudioError("No saved selection. Run 'audio.py configure' first.")
            validate_selection(saved, discover_outputs(read_pipewire_snapshot()))
            if args.command == "selected-node":
                print(saved.node_name)
            else:
                print(f"Saved output is available: {saved.node_name}")
        else:
            outputs = discover_outputs(read_pipewire_snapshot())
            if args.json:
                print(json.dumps([asdict(output) for output in outputs], indent=2))
            else:
                for output in outputs:
                    print_output(output)
            if not outputs:
                raise OutputUnavailable("No ALSA playback sinks found. Check the DAC and WirePlumber.")
    except OutputUnavailable as error:
        print(error, file=sys.stderr)
        return 2
    except (AudioError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
