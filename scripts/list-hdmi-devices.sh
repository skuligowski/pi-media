#!/usr/bin/env bash
set -euo pipefail

pw-dump | jq -r '
    .[] | select(.type == "PipeWire:Interface:Device")
    | .info.props["device.name"] // empty
    | select(test("^alsa_card[.]platform-.*[.]hdmi[0-9]*$"))
'
