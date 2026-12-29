#!/usr/bin/env bash
# Ignore only separators, Unicode whitespace and format marks. Keep xtrace off.

normalize_apple_signing_ids() {
    : "${APPLE_SIGN_ID:?}" "${APPLE_TEAM_ID:?}"

    local fingerprint team normalized interpreter
    interpreter=${APPLE_SIGNING_PYTHON:-python3}
    if ! normalized=$("$interpreter" - 2>/dev/null <<'PY'
import os
import sys
import unicodedata


def copied_identity_text(value, *, separators=""):
    kept = (
        character
        for character in value
        if character not in separators
        and not character.isspace()
        and unicodedata.category(character) != "Cf"
    )
    return "".join(kept)


fingerprint = copied_identity_text(os.environ["APPLE_SIGN_ID"], separators=":-")
fingerprint = fingerprint.translate(str.maketrans("abcdef", "ABCDEF"))
team = copied_identity_text(os.environ["APPLE_TEAM_ID"])
sys.stdout.write(f"{fingerprint}\t{team}")
PY
    ); then
        echo 'Unable to normalize Apple signing identity text.' >&2
        return 1
    fi
    if [[ $normalized != *$'\t'* ]]; then
        echo 'Unable to normalize Apple signing identity text.' >&2
        return 1
    fi
    fingerprint=${normalized%%$'\t'*}
    team=${normalized#*$'\t'}

    if [[ ! $fingerprint =~ ^[0-9A-F]{40}$ ]]; then
        echo 'APPLE_SIGN_ID must be a 40-hex SHA-1 fingerprint; only whitespace, Unicode format marks, colons and hyphens are ignored.' >&2
        return 1
    fi
    if [[ ! $team =~ ^[A-Z0-9]{10}$ ]]; then
        echo 'APPLE_TEAM_ID must be 10 uppercase alphanumeric characters; only whitespace and Unicode format marks are ignored.' >&2
        return 1
    fi

    APPLE_SIGN_ID=$fingerprint
    APPLE_TEAM_ID=$team
    export APPLE_SIGN_ID APPLE_TEAM_ID
}
