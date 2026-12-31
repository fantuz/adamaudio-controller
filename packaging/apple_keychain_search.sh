#!/usr/bin/env bash
# Manage the user keychain search list with argument arrays and lossless parsing.

APPLE_KEYCHAIN_CLEANUP_RESULT=not_started

snapshot_apple_user_keychains() {
    local security_tool=$1 python_tool=$2 codec=$3 snapshot=$4 listing
    listing="${snapshot}.listing"
    : > "$snapshot"
    if ! "$security_tool" list-keychains -d user > "$listing" 2>/dev/null; then
        rm -f "$listing"
        echo 'Unable to preserve the user keychain search list.' >&2
        return 1
    fi
    if ! "$python_tool" "$codec" capture "$snapshot" < "$listing" >/dev/null; then
        rm -f "$listing"
        return 1
    fi
    rm -f "$listing"
}

activate_apple_user_keychain() {
    local security_tool=$1 python_tool=$2 codec=$3 snapshot=$4 keychain=$5
    local encoded item active_listing active_snapshot active_encoded expected
    local -a command
    encoded="${snapshot}.activate"
    active_listing="${snapshot}.active.listing"
    active_snapshot="${snapshot}.active"
    active_encoded="${snapshot}.active.emit"
    expected="${snapshot}.active.expected"
    rm -f "$encoded" "$active_listing" "$active_snapshot" \
        "$active_encoded" "$expected" >/dev/null 2>&1 || {
        echo 'Unable to activate the temporary signing keychain.' >&2
        return 1
    }
    if ! : > "$encoded"; then
        echo 'Unable to activate the temporary signing keychain.' >&2
        return 1
    fi
    if ! "$python_tool" "$codec" emit "$snapshot" > "$encoded"; then
        rm -f "$encoded"
        return 1
    fi
    command=("$security_tool" list-keychains -d user -s "$keychain")
    if ! printf '%s\0' "$keychain" > "$expected"; then
        rm -f "$encoded" "$expected"
        echo 'Unable to activate the temporary signing keychain.' >&2
        return 1
    fi
    while IFS= read -r -d '' item; do
        if [[ $item != "$keychain" ]]; then
            command[${#command[@]}]=$item
            if ! printf '%s\0' "$item" >> "$expected"; then
                rm -f "$encoded" "$expected"
                echo 'Unable to activate the temporary signing keychain.' >&2
                return 1
            fi
        fi
    done < "$encoded"
    rm -f "$encoded"
    if ! "${command[@]}" >/dev/null 2>&1; then
        rm -f "$expected"
        echo 'Unable to activate the temporary signing keychain.' >&2
        return 1
    fi
    if ! : > "$active_snapshot" ||
       ! "$security_tool" list-keychains -d user > "$active_listing" 2>/dev/null ||
       ! "$python_tool" "$codec" capture "$active_snapshot" \
            < "$active_listing" >/dev/null ||
       ! "$python_tool" "$codec" emit "$active_snapshot" \
            > "$active_encoded" ||
       ! /usr/bin/cmp -s "$expected" "$active_encoded"; then
        rm -f "$active_listing" "$active_snapshot" "$active_encoded" "$expected"
        echo 'Unable to verify the temporary signing keychain activation.' >&2
        return 1
    fi
    if ! rm -f "$active_listing" "$active_snapshot" "$active_encoded" \
        "$expected" >/dev/null 2>&1; then
        echo 'Unable to verify the temporary signing keychain activation.' >&2
        return 1
    fi
}

restore_apple_user_keychains() {
    local security_tool=$1 python_tool=$2 codec=$3 snapshot=$4 encoded item
    local restored_listing restored_snapshot restored_encoded
    local -a command
    encoded="${snapshot}.restore"
    restored_listing="${snapshot}.restore.listing"
    restored_snapshot="${snapshot}.restore.active"
    restored_encoded="${snapshot}.restore.emit"
    rm -f "$encoded" "$restored_listing" "$restored_snapshot" \
        "$restored_encoded" >/dev/null 2>&1 || {
        echo 'Unable to restore the user keychain search list.' >&2
        return 1
    }
    if ! : > "$encoded"; then
        echo 'Unable to restore the user keychain search list.' >&2
        return 1
    fi
    if ! "$python_tool" "$codec" emit "$snapshot" > "$encoded"; then
        rm -f "$encoded"
        return 1
    fi
    command=("$security_tool" list-keychains -d user -s)
    while IFS= read -r -d '' item; do
        command[${#command[@]}]=$item
    done < "$encoded"
    if ! "${command[@]}" >/dev/null 2>&1; then
        rm -f "$encoded"
        echo 'Unable to restore the user keychain search list.' >&2
        return 1
    fi
    if ! : > "$restored_snapshot" ||
       ! "$security_tool" list-keychains -d user \
            > "$restored_listing" 2>/dev/null ||
       ! "$python_tool" "$codec" capture "$restored_snapshot" \
            < "$restored_listing" >/dev/null ||
       ! "$python_tool" "$codec" emit "$restored_snapshot" \
            > "$restored_encoded" ||
       ! /usr/bin/cmp -s "$encoded" "$restored_encoded"; then
        rm -f "$encoded" "$restored_listing" "$restored_snapshot" \
            "$restored_encoded"
        echo 'Unable to verify the restored user keychain search list.' >&2
        return 1
    fi
    if ! rm -f "$encoded" "$restored_listing" "$restored_snapshot" \
        "$restored_encoded" >/dev/null 2>&1; then
        echo 'Unable to verify the restored user keychain search list.' >&2
        return 1
    fi
}

restore_before_apple_keychain_delete() {
    local security_tool=$1 python_tool=$2 codec=$3 snapshot=$4 keychain=$5
    if ! restore_apple_user_keychains \
        "$security_tool" "$python_tool" "$codec" "$snapshot"; then
        lock_retained_apple_keychain "$security_tool" "$keychain"
        return 1
    fi
    delete_or_lock_apple_keychain "$security_tool" "$keychain"
}

delete_or_lock_apple_keychain() {
    local security_tool=$1 keychain=$2
    if "$security_tool" delete-keychain "$keychain" >/dev/null 2>&1; then
        APPLE_KEYCHAIN_CLEANUP_RESULT=completed
        return 0
    fi
    lock_retained_apple_keychain "$security_tool" "$keychain"
    return 1
}

lock_retained_apple_keychain() {
    local security_tool=$1 keychain=$2
    if "$security_tool" lock-keychain "$keychain" >/dev/null 2>&1; then
        APPLE_KEYCHAIN_CLEANUP_RESULT=retained_locked
        echo 'Temporary signing keychain retained and locked for runner teardown.' >&2
    else
        APPLE_KEYCHAIN_CLEANUP_RESULT=failed
        echo 'Temporary signing keychain retained; the lock attempt also failed.' >&2
    fi
    return 1
}
