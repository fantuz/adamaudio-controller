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
    local encoded item
    local -a command
    encoded="${snapshot}.activate"
    : > "$encoded"
    if ! "$python_tool" "$codec" emit "$snapshot" > "$encoded"; then
        rm -f "$encoded"
        return 1
    fi
    command=("$security_tool" list-keychains -d user -s "$keychain")
    while IFS= read -r -d '' item; do
        if [[ $item != "$keychain" ]]; then
            command[${#command[@]}]=$item
        fi
    done < "$encoded"
    rm -f "$encoded"
    if ! "${command[@]}" >/dev/null 2>&1; then
        echo 'Unable to activate the temporary signing keychain.' >&2
        return 1
    fi
}

restore_apple_user_keychains() {
    local security_tool=$1 python_tool=$2 codec=$3 snapshot=$4 encoded item
    local -a command
    encoded="${snapshot}.restore"
    : > "$encoded"
    if ! "$python_tool" "$codec" emit "$snapshot" > "$encoded"; then
        rm -f "$encoded"
        return 1
    fi
    command=("$security_tool" list-keychains -d user -s)
    while IFS= read -r -d '' item; do
        command[${#command[@]}]=$item
    done < "$encoded"
    rm -f "$encoded"
    if ! "${command[@]}" >/dev/null 2>&1; then
        echo 'Unable to restore the user keychain search list.' >&2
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
