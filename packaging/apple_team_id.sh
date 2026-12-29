#!/usr/bin/env bash
# Ignore only Unicode whitespace and format marks in the Team ID. Keep xtrace off.

normalize_apple_team_id() {
    : "${APPLE_TEAM_ID:?}"

    local team normalized interpreter
    interpreter=${1:-python3}
    if ! normalized=$("$interpreter" - 2>/dev/null <<'PY'
import os
import sys
import unicodedata


def copied_identity_text(value):
    kept = (
        character
        for character in value
        if not character.isspace()
        and unicodedata.category(character) != "Cf"
    )
    return "".join(kept)


team = copied_identity_text(os.environ["APPLE_TEAM_ID"])
sys.stdout.write(team)
PY
    ); then
        echo 'Unable to normalize Apple signing identity text.' >&2
        return 1
    fi
    team=$normalized
    if [[ ! $team =~ ^[A-Z0-9]{10}$ ]]; then
        echo 'APPLE_TEAM_ID must be 10 uppercase alphanumeric characters; only whitespace and Unicode format marks are ignored.' >&2
        return 1
    fi

    APPLE_TEAM_ID=$team
    export APPLE_TEAM_ID
}
