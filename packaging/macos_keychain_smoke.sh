#!/usr/bin/env bash
# Secret-free integration smoke for the production temporary-keychain lifecycle.
set +x
set -euo pipefail
umask 077

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
security_tool=/usr/bin/security
codesign_tool=/usr/bin/codesign
phase=preflight
private=
keychain=
keychain_created=false
search_list_changed=false
cleanup_result=not_started

# shellcheck source=packaging/apple_keychain_search.sh
source "$script_dir/apple_keychain_search.sh"

finish() {
    local status=$? disposable=true
    trap - EXIT
    set +e
    if [[ $keychain_created == true ]]; then
        if [[ $search_list_changed == true ]]; then
            if ! restore_before_apple_keychain_delete "$security_tool" python3 \
                "$script_dir/apple_keychain_search.py" \
                "$private/search-before.json" "$keychain"; then
                status=1
                disposable=false
            fi
        elif ! delete_or_lock_apple_keychain "$security_tool" "$keychain"; then
            status=1
            disposable=false
        fi
        cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
    elif [[ $cleanup_result == not_started ]]; then
        cleanup_result=completed
    fi
    if [[ $cleanup_result != completed ]]; then
        disposable=false
    fi
    if [[ -n $private ]]; then
        rm -f "$private/identity.p12" "$private/identity.json" \
            "$private/imported.pem" "$private/identity-inventory.txt" \
            "$private/probe" "$private/codesign0" "$private/codesign1" \
            "$private/default-before.txt" "$private/default-after.txt" \
            "$private/search-before.json" "$private/search-before.json.listing" \
            "$private/search-before.json.activate" "$private/search-before.json.restore" \
            "$private/search-before.json.active.listing" \
            "$private/search-before.json.active" \
            "$private/search-before.json.active.emit" \
            "$private/search-before.json.active.expected" \
            "$private/search-before.json.restore.active" \
            "$private/search-before.json.restore.emit" \
            "$private/search-before.json.restore.listing" \
            "$private/search-active.json" "$private/search-active.listing" \
            "$private/search-after.json" "$private/search-after.listing" \
            >/dev/null 2>&1 || status=1
        if [[ $disposable == true && -d $private ]] && \
           ! rmdir "$private" >/dev/null 2>&1; then
            status=1
            cleanup_result=failed
        fi
    fi
    if [[ $status -eq 0 && $phase == complete && $cleanup_result == completed ]]; then
        printf '%s\n' \
            'ADAM_MACOS_KEYCHAIN_SMOKE phase=complete predicate=passed cleanup=completed'
    else
        [[ $cleanup_result != not_started ]] || cleanup_result=failed
        printf 'ADAM_MACOS_KEYCHAIN_SMOKE phase=%s predicate=failed cleanup=%s\n' \
            "$phase" "$cleanup_result"
        status=1
    fi
    exit "$status"
}
trap finish EXIT

[[ $(uname -s 2>/dev/null) == Darwin && ${GITHUB_ACTIONS:-} == true && \
   -n ${RUNNER_TEMP:-} ]] || exit 1

phase=workspace
private=$(mktemp -d "$RUNNER_TEMP/adam-keychain-smoke.XXXXXXXX")
keychain="$private/smoke.keychain-db"
"$security_tool" default-keychain -d user > "$private/default-before.txt" 2>/dev/null
snapshot_apple_user_keychains "$security_tool" python3 \
    "$script_dir/apple_keychain_search.py" "$private/search-before.json"

phase=identity_generate
p12_password=$(python3 -c 'import secrets; print(secrets.token_hex(32))' 2>/dev/null)
keychain_password=$(python3 -c 'import secrets; print(secrets.token_hex(32))' 2>/dev/null)
[[ $p12_password =~ ^[0-9a-f]{64}$ && \
   $keychain_password =~ ^[0-9a-f]{64}$ ]] || exit 1
ADAM_SMOKE_P12_PASSWORD=$p12_password python3 \
    "$script_dir/macos_keychain_smoke.py" generate \
    "$private/identity.p12" "$private/identity.json" >/dev/null 2>&1
fingerprint=$(python3 "$script_dir/macos_keychain_smoke.py" field \
    "$private/identity.json" sha1 2>/dev/null)
[[ $fingerprint =~ ^[0-9A-F]{40}$ ]] || exit 1

phase=keychain_import
if ! "$security_tool" create-keychain -p "$keychain_password" \
    "$keychain" >/dev/null 2>&1; then
    [[ -e $keychain ]] && keychain_created=true
    exit 1
fi
keychain_created=true
"$security_tool" set-keychain-settings -lut 900 "$keychain" >/dev/null 2>&1
"$security_tool" unlock-keychain -p "$keychain_password" \
    "$keychain" >/dev/null 2>&1
"$security_tool" import "$private/identity.p12" -f pkcs12 \
    -P "$p12_password" -k "$keychain" -T /usr/bin/codesign >/dev/null 2>&1
unset p12_password
rm -f "$private/identity.p12"
"$security_tool" set-key-partition-list -S apple-tool:,apple:,codesign: \
    -s -k "$keychain_password" "$keychain" >/dev/null 2>&1
unset keychain_password

phase=search_activate
search_list_changed=true
activate_apple_user_keychain "$security_tool" python3 \
    "$script_dir/apple_keychain_search.py" "$private/search-before.json" "$keychain"
"$security_tool" list-keychains -d user > "$private/search-active.listing" 2>/dev/null
: > "$private/search-active.json"
python3 "$script_dir/apple_keychain_search.py" capture \
    "$private/search-active.json" < "$private/search-active.listing" >/dev/null 2>&1
python3 "$script_dir/macos_keychain_smoke.py" verify-search \
    "$private/search-before.json" "$private/search-active.json" "$keychain" \
    >/dev/null 2>&1
"$security_tool" default-keychain -d user > "$private/default-after.txt" 2>/dev/null
cmp -s "$private/default-before.txt" "$private/default-after.txt"

phase=identity_readback
LC_ALL=C "$security_tool" find-identity -p codesigning "$keychain" \
    > "$private/identity-inventory.txt" 2>/dev/null
python3 "$script_dir/macos_keychain_smoke.py" verify-inventory \
    "$private/identity.json" "$private/identity-inventory.txt" >/dev/null 2>&1
"$security_tool" find-certificate -a -p "$keychain" \
    > "$private/imported.pem" 2>/dev/null
python3 "$script_dir/macos_keychain_smoke.py" verify-certificate \
    "$private/identity.json" "$private/imported.pem" --encoding pem >/dev/null 2>&1

phase=probe_materialize
python3 "$script_dir/select_apple_identity.py" materialize-probe \
    --source /usr/bin/true --destination "$private/probe" >/dev/null 2>&1
python3 "$script_dir/macos_keychain_smoke.py" verify-materialized \
    /usr/bin/true "$private/probe" >/dev/null 2>&1

phase=probe_adhoc
"$codesign_tool" --force --sign - --timestamp=none \
    --identifier io.github.fantuz.adamcontroller.keychain-smoke.adhoc \
    "$private/probe" >/dev/null 2>&1
"$codesign_tool" --verify --strict "$private/probe" >/dev/null 2>&1

phase=probe_identity
"$codesign_tool" --force --sign "$fingerprint" --keychain "$keychain" \
    --timestamp=none \
    --identifier io.github.fantuz.adamcontroller.keychain-smoke.identity \
    "$private/probe" >/dev/null 2>&1
"$codesign_tool" --verify --strict "$private/probe" >/dev/null 2>&1
(cd "$private" && "$codesign_tool" -d --extract-certificates probe \
    >/dev/null 2>&1)
python3 "$script_dir/macos_keychain_smoke.py" verify-certificate \
    "$private/identity.json" "$private/codesign0" --encoding der >/dev/null 2>&1
rm -f "$private/codesign0" "$private/codesign1"

phase=restore
if ! restore_before_apple_keychain_delete "$security_tool" python3 \
    "$script_dir/apple_keychain_search.py" "$private/search-before.json" "$keychain"; then
    cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
    keychain_created=false
    search_list_changed=false
    exit 1
fi
cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
[[ $cleanup_result == completed ]]
keychain_created=false
search_list_changed=false

"$security_tool" list-keychains -d user > "$private/search-after.listing" 2>/dev/null
: > "$private/search-after.json"
python3 "$script_dir/apple_keychain_search.py" capture \
    "$private/search-after.json" < "$private/search-after.listing" >/dev/null 2>&1
cmp -s "$private/search-before.json" "$private/search-after.json"
"$security_tool" default-keychain -d user > "$private/default-after.txt" 2>/dev/null
cmp -s "$private/default-before.txt" "$private/default-after.txt"

phase=complete
