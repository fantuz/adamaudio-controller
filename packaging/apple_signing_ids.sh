#!/usr/bin/env bash
# Normalize only conventional copied identity formatting. Callers keep xtrace off.

normalize_apple_signing_ids() {
    : "${APPLE_SIGN_ID:?}" "${APPLE_TEAM_ID:?}"

    local fingerprint team
    fingerprint=$(printf '%s' "$APPLE_SIGN_ID" |
        tr -d '[:space:]' | tr -d ':-' | tr '[:lower:]' '[:upper:]')
    team=$(printf '%s' "$APPLE_TEAM_ID" | tr -d '[:space:]')

    if [[ ! $fingerprint =~ ^[0-9A-F]{40}$ ]]; then
        echo 'APPLE_SIGN_ID must be a 40-hex SHA-1 fingerprint; only whitespace, colons and hyphens are ignored.' >&2
        return 1
    fi
    if [[ ! $team =~ ^[A-Z0-9]{10}$ ]]; then
        echo 'APPLE_TEAM_ID must be 10 uppercase alphanumeric characters; only whitespace is ignored.' >&2
        return 1
    fi

    APPLE_SIGN_ID=$fingerprint
    APPLE_TEAM_ID=$team
    export APPLE_SIGN_ID APPLE_TEAM_ID
}
