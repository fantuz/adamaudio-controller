#!/usr/bin/env bash
# Credentials exist only for this reviewed, tag-only step on a fresh hosted Mac.
set +x
set -euo pipefail
umask 077

script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
phase_tool="$script_dir/apple_signing_diagnostic.py"
phase_receipt=${ADAM_SIGNING_RECEIPT:-}
private=
export APPLE_KEYCHAIN=
search_snapshot=
search_list_changed=false
keychain_created=false
mark_phase() {
    python3 "$phase_tool" phase "$phase_receipt" "$1"
}
cleanup() {
    local status=$?
    local receipt_status=0 cleanup_result=completed disposable=true
    trap - EXIT
    set +e
    if [[ -z $phase_receipt ]]; then
        receipt_status=1
    elif [[ $status -eq 0 ]]; then
        if ! python3 "$phase_tool" result "$phase_receipt" passed; then
            status=1
            python3 "$phase_tool" result "$phase_receipt" failed || receipt_status=1
        fi
    else
        python3 "$phase_tool" result "$phase_receipt" failed || receipt_status=1
    fi
    if [[ $keychain_created != true ]]; then
        :
    elif [[ $search_list_changed == true ]]; then
        if ! restore_before_apple_keychain_delete /usr/bin/security python3 \
            "$script_dir/apple_keychain_search.py" "$search_snapshot" \
            "$APPLE_KEYCHAIN"; then
            status=1
            disposable=false
            cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
        fi
    else
        if ! delete_or_lock_apple_keychain /usr/bin/security "$APPLE_KEYCHAIN"; then
            status=1
            disposable=false
            cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
        fi
    fi
    if [[ -n $private ]]; then
        if ! rm -f "$private/identity.p12" "$private/notary.p8" \
            >/dev/null 2>&1; then
            status=1
            disposable=false
            cleanup_result=failed
        fi
        if [[ $disposable == true ]]; then
            if ! rm -f "$private/issuer.cer" "$private/developer-id-probe" \
                "$private/codesign0" "$private/codesign1" "$search_snapshot" \
                "$search_snapshot.listing" "$search_snapshot.restore" \
                >/dev/null 2>&1 ||
               ! rmdir "$private" >/dev/null 2>&1; then
                status=1
                disposable=false
                cleanup_result=failed
            fi
        fi
    fi
    if [[ -n $phase_receipt ]]; then
        python3 "$phase_tool" cleanup "$phase_receipt" "$cleanup_result" || receipt_status=1
    fi
    if [[ $receipt_status -ne 0 ]]; then
        status=1
    fi
    exit "$status"
}
trap cleanup EXIT

[[ -n $phase_receipt ]] || {
    echo 'Protected signing phase receipt is unavailable.' >&2
    exit 1
}
mark_phase release_context
version=$(python3 -c 'from adamcontroller import __version__; print(__version__)')
[[ $(uname -s) == Darwin && ${GITHUB_ACTIONS:-} == true &&
   ${GITHUB_REPOSITORY:-} == fantuz/adamaudio-controller && ${GITHUB_EVENT_NAME:-} == workflow_dispatch &&
   $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${GITHUB_REF:-} == "refs/tags/v$version" &&
   $(git rev-parse HEAD) == "$GITHUB_SHA" && $(git rev-parse "$GITHUB_REF^{commit}") == "$GITHUB_SHA" ]] || {
    echo 'A verified ADAM Controller release tag is required.' >&2
    exit 1
}
mark_phase architecture
[[ ${MACOS_ARCH:-} == x86_64 || ${MACOS_ARCH:-} == arm64 ]] || {
    echo 'MACOS_ARCH must be x86_64 or arm64.' >&2
    exit 1
}
mark_phase secret_presence
if [[ -z ${APPLE_CERTIFICATE_P12:-} || -z ${APPLE_CERTIFICATE_PASSWORD:-} ||
      -z ${APPLE_TEAM_ID:-} || -z ${APPLE_API_ISSUER:-} ||
      -z ${APPLE_API_KEY_ID:-} ||
      -z ${APPLE_API_KEY_P8:-} ]]; then
    echo 'Required protected Apple signing inputs are unavailable.' >&2
    exit 1
fi
source "$script_dir/apple_team_id.sh"
source "$script_dir/apple_keychain_search.sh"
mark_phase team_normalization
normalize_apple_team_id python3
unset ADAM_DEVELOPER_ID_FINGERPRINT PYINSTALLER_CODESIGN_IDENTITY

if ! private=$(mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX" 2>/dev/null); then
    echo 'Unable to create the protected signing workspace.' >&2
    exit 1
fi
export APPLE_KEYCHAIN="$private/adam.keychain-db"
search_snapshot="$private/user-keychains.json"
mark_phase search_snapshot
snapshot_apple_user_keychains /usr/bin/security python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot"

mark_phase credential_materialize
if ! printf '%s' "$APPLE_CERTIFICATE_P12" | base64 -D \
    2>/dev/null > "$private/identity.p12"; then
    echo 'Unable to decode the protected signing identity.' >&2
    exit 1
fi
p12_password=$APPLE_CERTIFICATE_PASSWORD
if ! printf '%s\n' "$APPLE_API_KEY_P8" \
    2>/dev/null > "$private/notary.p8"; then
    echo 'Unable to materialize the protected notarization key.' >&2
    exit 1
fi
mark_phase credential_validate
if ! openssl pkey -in "$private/notary.p8" -noout -check >/dev/null 2>&1; then
    echo 'Unable to validate the protected notarization key.' >&2
    exit 1
fi
unset APPLE_CERTIFICATE_P12 APPLE_CERTIFICATE_PASSWORD APPLE_API_KEY_P8

mark_phase issuer_fetch
curl --fail --silent --show-error --max-time 45 --retry 2 \
    https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer -o "$private/issuer.cer"
mark_phase issuer_digest
(cd "$private" && echo 'f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a  issuer.cer' | shasum -a 256 -c -)
password=$(openssl rand -hex 32)
mark_phase keychain_create
if ! /usr/bin/security create-keychain -p "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to create the temporary signing keychain.' >&2
    exit 1
fi
keychain_created=true
mark_phase keychain_import
if ! /usr/bin/security set-keychain-settings -lut 5400 "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security unlock-keychain -p "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security import "$private/issuer.cer" -k "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security import "$private/identity.p12" -P "$p12_password" \
       -k "$APPLE_KEYCHAIN" -T /usr/bin/codesign >/dev/null 2>&1; then
    echo 'Unable to configure the temporary signing keychain.' >&2
    exit 1
fi
unset p12_password
if ! rm -f "$private/identity.p12" >/dev/null 2>&1; then
    echo 'Unable to remove the imported signing identity file.' >&2
    exit 1
fi
mark_phase key_partition
if ! /usr/bin/security set-key-partition-list -S apple-tool:,apple:,codesign: \
    -s -k "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to authorize the temporary signing key.' >&2
    exit 1
fi
unset password
mark_phase identity_inventory
if ! identity_inventory=$(LC_ALL=C /usr/bin/security find-identity -v -p codesigning \
    "$APPLE_KEYCHAIN" 2>/dev/null); then
    echo 'Unable to inspect the temporary signing keychain.' >&2
    exit 1
fi
mark_phase identity_select
if ! ADAM_DEVELOPER_ID_FINGERPRINT=$(printf '%s\n' "$identity_inventory" |
    python3 "$script_dir/select_apple_identity.py" select); then
    unset identity_inventory
    exit 1
fi
unset identity_inventory
export ADAM_DEVELOPER_ID_FINGERPRINT
mark_phase identity_probe
python3 "$script_dir/select_apple_identity.py" verify-probe \
    --work "$private" --metadata "$script_dir/apple_developer_id.json"

mark_phase notary_profile
if ! xcrun notarytool store-credentials adam-controller-notary \
    --keychain "$APPLE_KEYCHAIN" --key "$private/notary.p8" \
    --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER" >/dev/null 2>&1; then
    echo 'Unable to configure the protected notarization profile.' >&2
    exit 1
fi
if ! rm -f "$private/notary.p8" >/dev/null 2>&1; then
    echo 'Unable to remove the configured notarization key file.' >&2
    exit 1
fi
unset APPLE_API_ISSUER APPLE_API_KEY_ID

mark_phase licenses
python3 -c 'from build import collect_licenses; collect_licenses()'
mark_phase search_activate
search_list_changed=true
activate_apple_user_keychain /usr/bin/security "$APPLE_KEYCHAIN"
export PYINSTALLER_CODESIGN_IDENTITY="$ADAM_DEVELOPER_ID_FINGERPRINT"
mark_phase helper_build
if ! python3 packaging/portable_cli.py >/dev/null 2>&1; then
    echo 'Unable to build the protected native helper.' >&2
    exit 1
fi
unset PYINSTALLER_CODESIGN_IDENTITY
mark_phase search_restore
restore_apple_user_keychains /usr/bin/security python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot"
search_list_changed=false
mark_phase identity_recheck
if ! identity_inventory=$(LC_ALL=C /usr/bin/security find-identity -v -p codesigning \
    "$APPLE_KEYCHAIN" 2>/dev/null); then
    echo 'Unable to recheck the temporary signing keychain.' >&2
    exit 1
fi
if ! printf '%s\n' "$identity_inventory" |
    python3 "$script_dir/select_apple_identity.py" confirm; then
    unset identity_inventory
    exit 1
fi
unset identity_inventory
mark_phase swift_build
if ! ADAM_NATIVE_SIGNING=skip python3 packaging/macos_native.py >/dev/null 2>&1; then
    echo 'Unable to build the protected native preview.' >&2
    exit 1
fi
python3 packaging/notarize_macos_native.py \
    --archive "build/native-preview/ADAM-Controller-Swift-Preview-${version}-macos-${MACOS_ARCH}.zip" \
    --output signed-native --version "$version" --source-sha "$GITHUB_SHA"
