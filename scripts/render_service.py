#!/usr/bin/env python3
"""Render the Soloist service template; no installation or external commands."""

import argparse
import json
from pathlib import Path
from string import Template
import sys


class RenderError(Exception):
    """Invalid template values or placeholders."""


def load_settings(path: Path) -> dict:
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise RenderError(
            "Create local/soloist.json from config/soloist.json.example and review its values."
        ) from error
    except (ValueError, UnicodeError) as error:
        raise RenderError(f"Invalid JSON in {path}.") from error
    if not isinstance(settings, dict) or set(settings) != {"device_name", "initial_volume", "cache_size"}:
        raise RenderError("Soloist settings require device_name, initial_volume and cache_size only.")
    name = settings["device_name"]
    if not isinstance(name, str) or not name.strip():
        raise RenderError("device_name must be a non-empty string.")
    volume, cache = settings["initial_volume"], settings["cache_size"]
    if type(volume) is not int or not 0 <= volume <= 100:
        raise RenderError("initial_volume must be an integer from 0 to 100.")
    if type(cache) is not int or cache <= 0:
        raise RenderError("cache_size must be a positive integer in MB.")
    return settings


def quote_argument(value: str) -> str:
    """Keep a value literal in a systemd ExecStart argument."""
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise RenderError("Service arguments must be non-empty and contain no control characters.")
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("%", "%%").replace("$", "$$")
    return '"' + escaped + '"'


def render_service(template_path: Path, settings_path: Path, node_name: str) -> str:
    settings = load_settings(settings_path)
    template = Template(template_path.read_text(encoding="utf-8"))
    try:
        return template.substitute(
            audio_device=quote_argument(node_name),
            device_name=quote_argument(settings["device_name"]),
            initial_volume=settings["initial_volume"],
            cache_size=settings["cache_size"],
        )
    except (KeyError, ValueError) as error:
        raise RenderError(f"Invalid or unknown placeholder in {template_path}.") from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("settings", type=Path)
    parser.add_argument("--audio-device", required=True)
    args = parser.parse_args()
    try:
        print(render_service(args.template, args.settings, args.audio_device), end="")
    except (RenderError, OSError, UnicodeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
