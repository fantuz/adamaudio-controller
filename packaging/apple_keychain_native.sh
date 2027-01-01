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
keychain_created=false
search_snapshot=
search_list_changed=false
security_tool=/usr/bin/security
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
        if ! restore_before_apple_keychain_delete "$security_tool" python3 \
            "$script_dir/apple_keychain_search.py" "$search_snapshot" \
            "$APPLE_KEYCHAIN"; then
            status=1
            disposable=false
            cleanup_result=${APPLE_KEYCHAIN_CLEANUP_RESULT:-failed}
        fi
    else
        if ! delete_or_lock_apple_keychain "$security_tool" "$APPLE_KEYCHAIN"; then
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
                "$private/codesign0" "$private/codesign1" \
                "$search_snapshot" "$search_snapshot.listing" \
                "$search_snapshot.activate" "$search_snapshot.restore" \
                "$search_snapshot.active" "$search_snapshot.active.emit" \
                "$search_snapshot.active.expected" \
                "$search_snapshot.active.listing" \
                "$search_snapshot.restore.active" \
                "$search_snapshot.restore.emit" \
                "$search_snapshot.restore.listing" \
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
if ! version=$(python3 -c 'from adamcontroller import __version__; print(__version__)' 2>/dev/null) ||
   ! platform=$(uname -s 2>/dev/null) ||
   ! release_head=$(git rev-parse HEAD 2>/dev/null) ||
   ! release_tag=$(git rev-parse "${GITHUB_REF:-}^{commit}" 2>/dev/null); then
    echo 'Unable to verify the ADAM Controller release context.' >&2
    exit 1
fi
[[ $platform == Darwin && ${GITHUB_ACTIONS:-} == true &&
   ${GITHUB_REPOSITORY:-} == fantuz/adamaudio-controller && ${GITHUB_EVENT_NAME:-} == workflow_dispatch &&
   $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${GITHUB_REF:-} == "refs/tags/v$version" &&
   $release_head == ${GITHUB_SHA:-} && $release_tag == ${GITHUB_SHA:-} ]] || {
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
mark_phase identifier_validation
if ! python3 "$script_dir/apple_secret_material.py" identifiers >/dev/null 2>&1; then
    echo 'Protected notarization identifiers are invalid.' >&2
    exit 1
fi
unset ADAM_DEVELOPER_ID_FINGERPRINT

mark_phase workspace_create
if [[ -z ${RUNNER_TEMP:-} ]] ||
   ! private=$(mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX" 2>/dev/null); then
    echo 'Unable to create the protected signing workspace.' >&2
    exit 1
fi
export APPLE_KEYCHAIN="$private/adam.keychain-db"
search_snapshot="$private/user-keychains.json"
mark_phase p12_decode
if ! python3 "$script_dir/apple_secret_material.py" p12 \
    "$private/identity.p12" >/dev/null 2>&1; then
    echo 'Unable to decode the protected signing identity.' >&2
    exit 1
fi
p12_password=$APPLE_CERTIFICATE_PASSWORD
unset APPLE_CERTIFICATE_P12 APPLE_CERTIFICATE_PASSWORD
mark_phase p8_decode
if ! python3 "$script_dir/apple_secret_material.py" p8 \
    "$private/notary.p8" >/dev/null 2>&1; then
    echo 'Unable to materialize the protected notarization key.' >&2
    exit 1
fi
mark_phase p8_validate
if ! openssl pkey -in "$private/notary.p8" -noout -check >/dev/null 2>&1; then
    echo 'Unable to validate the protected notarization key.' >&2
    exit 1
fi
unset APPLE_API_KEY_P8

mark_phase issuer_fetch
if ! curl --fail --silent --max-time 45 --retry 2 \
    https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer \
    -o "$private/issuer.cer" >/dev/null 2>&1; then
    echo 'Unable to fetch the pinned Apple intermediate.' >&2
    exit 1
fi
mark_phase issuer_digest
if ! (cd "$private" && \
    echo 'f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a  issuer.cer' | \
    shasum -a 256 -c - >/dev/null 2>&1); then
    echo 'Pinned Apple intermediate verification failed.' >&2
    exit 1
fi
mark_phase keychain_create
if ! password=$(openssl rand -hex 32 2>/dev/null) ||
   [[ ! $password =~ ^[0-9a-f]{64}$ ]]; then
    echo 'Unable to create the temporary keychain password.' >&2
    exit 1
fi
if ! "$security_tool" create-keychain -p "$password" \
    "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    if [[ -e $APPLE_KEYCHAIN ]]; then
        keychain_created=true
    fi
    echo 'Unable to create the temporary signing keychain.' >&2
    exit 1
fi
keychain_created=true
if ! "$security_tool" set-keychain-settings -lut 5400 \
    "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! "$security_tool" unlock-keychain -p "$password" \
    "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to configure the temporary signing keychain.' >&2
    exit 1
fi
mark_phase issuer_import
if ! "$security_tool" import "$private/issuer.cer" \
    -k "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to import the pinned Apple intermediate.' >&2
    exit 1
fi
mark_phase identity_import
if ! "$security_tool" import "$private/identity.p12" -f pkcs12 \
       -P "$p12_password" \
       -k "$APPLE_KEYCHAIN" -T /usr/bin/codesign >/dev/null 2>&1; then
    echo 'Unable to import the protected signing identity.' >&2
    exit 1
fi
unset p12_password
if ! rm -f "$private/identity.p12" >/dev/null 2>&1; then
    echo 'Unable to remove the imported signing identity file.' >&2
    exit 1
fi
mark_phase key_partition
if ! "$security_tool" set-key-partition-list -S apple-tool:,apple:,codesign: \
    -s -k "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to authorize the temporary signing key.' >&2
    exit 1
fi
unset password
mark_phase identity_inventory
if ! identity_inventory=$(LC_ALL=C "$security_tool" find-identity -v -p codesigning \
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
mark_phase search_snapshot
if ! snapshot_apple_user_keychains "$security_tool" python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot"; then
    exit 1
fi
search_list_changed=true
mark_phase search_activate
if ! activate_apple_user_keychain "$security_tool" python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot" \
    "$APPLE_KEYCHAIN"; then
    exit 1
fi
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
python3 packaging/notarize_macos_native.py \
    --archive "build/native-preview/ADAM-Controller-Swift-Preview-${version}-macos-${MACOS_ARCH}.zip" \
    --output signed-native --version "$version" --source-sha "$GITHUB_SHA" \
    --expected-architecture "$MACOS_ARCH"
