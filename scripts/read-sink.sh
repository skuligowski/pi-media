#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || ! ${1:-} =~ ^(0|[1-9][0-9]*)$ ]]; then
    printf 'Usage: %s ALSA_CARD_NUMBER\n' "$0" >&2
    exit 2
fi

pw-dump | jq -r --arg card "$1" '
    [ .[] | select(.type == "PipeWire:Interface:Device")
      | select(.id != null)
      | select(((.info.props["api.alsa.card"] // .info.props["alsa.card"]) | tostring) == $card)
      | (.id | tostring)
    ] as $devices
    | [ .[] | select(.type == "PipeWire:Interface:Node")
        | .info.props | select(.["media.class"] == "Audio/Sink")
        | (.["device.id"] | tostring) as $device
        | select($devices | index($device))
        | .["node.name"] // empty
      ] as $sinks
    | if $sinks == [] then error("No playback sink for ALSA card " + $card)
      else $sinks[]
      end
'
