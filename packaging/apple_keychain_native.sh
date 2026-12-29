#!/usr/bin/env bash
# Credentials exist only for this reviewed, tag-only step on a fresh hosted Mac.
set +x
set -euo pipefail
umask 077

version=$(python3 -c 'from adamcontroller import __version__; print(__version__)')
[[ $(uname -s) == Darwin && ${GITHUB_ACTIONS:-} == true &&
   ${GITHUB_REPOSITORY:-} == fantuz/adamaudio-controller && ${GITHUB_EVENT_NAME:-} == workflow_dispatch &&
   $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${GITHUB_REF:-} == "refs/tags/v$version" &&
   $(git rev-parse HEAD) == "$GITHUB_SHA" && $(git rev-parse "$GITHUB_REF^{commit}") == "$GITHUB_SHA" ]] || {
    echo 'A verified ADAM Controller release tag is required.' >&2
    exit 1
}
[[ ${MACOS_ARCH:-} == x86_64 || ${MACOS_ARCH:-} == arm64 ]] || {
    echo 'MACOS_ARCH must be x86_64 or arm64.' >&2
    exit 1
}
: "${APPLE_CERTIFICATE_P12:?}" "${APPLE_CERTIFICATE_PASSWORD:?}"
: "${APPLE_API_ISSUER:?}" "${APPLE_API_KEY_ID:?}" "${APPLE_API_KEY_P8:?}"
script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$script_dir/apple_team_id.sh"
source "$script_dir/apple_keychain_search.sh"
normalize_apple_team_id python3
unset ADAM_DEVELOPER_ID_FINGERPRINT PYINSTALLER_CODESIGN_IDENTITY

private=$(mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX")
export APPLE_KEYCHAIN="$private/adam.keychain-db"
search_snapshot="$private/user-keychains.json"
search_list_changed=false
keychain_created=false
cleanup() {
    local status=$?
    local disposable=true
    trap - EXIT
    set +e
    if [[ $keychain_created != true ]]; then
        :
    elif [[ $search_list_changed == true ]]; then
        if ! restore_before_apple_keychain_delete /usr/bin/security python3 \
            "$script_dir/apple_keychain_search.py" "$search_snapshot" \
            "$APPLE_KEYCHAIN"; then
            status=1
            disposable=false
        fi
    else
        if ! delete_or_lock_apple_keychain /usr/bin/security "$APPLE_KEYCHAIN"; then
            status=1
            disposable=false
        fi
    fi
    rm -f "$private/identity.p12" "$private/notary.p8"
    if [[ $disposable == true ]]; then
        rm -f "$private/issuer.cer" "$private/developer-id-probe" \
            "$private/codesign0" "$private/codesign1" "$search_snapshot" \
            "$search_snapshot.listing" "$search_snapshot.restore"
        rmdir "$private" || true
    fi
    exit "$status"
}
trap cleanup EXIT
snapshot_apple_user_keychains /usr/bin/security python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot"

printf '%s' "$APPLE_CERTIFICATE_P12" | base64 -D > "$private/identity.p12"
p12_password=$APPLE_CERTIFICATE_PASSWORD
printf '%s\n' "$APPLE_API_KEY_P8" > "$private/notary.p8"
openssl pkey -in "$private/notary.p8" -noout -check >/dev/null
unset APPLE_CERTIFICATE_P12 APPLE_CERTIFICATE_PASSWORD APPLE_API_KEY_P8

curl --fail --silent --show-error --max-time 45 --retry 2 \
    https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer -o "$private/issuer.cer"
(cd "$private" && echo 'f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a  issuer.cer' | shasum -a 256 -c -)
password=$(openssl rand -hex 32)
if ! /usr/bin/security create-keychain -p "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to create the temporary signing keychain.' >&2
    exit 1
fi
keychain_created=true
if ! /usr/bin/security set-keychain-settings -lut 5400 "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security unlock-keychain -p "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security import "$private/issuer.cer" -k "$APPLE_KEYCHAIN" >/dev/null 2>&1 ||
   ! /usr/bin/security import "$private/identity.p12" -P "$p12_password" \
       -k "$APPLE_KEYCHAIN" -T /usr/bin/codesign >/dev/null 2>&1; then
    echo 'Unable to configure the temporary signing keychain.' >&2
    exit 1
fi
unset p12_password
rm -f "$private/identity.p12"
if ! /usr/bin/security set-key-partition-list -S apple-tool:,apple:,codesign: \
    -s -k "$password" "$APPLE_KEYCHAIN" >/dev/null 2>&1; then
    echo 'Unable to authorize the temporary signing key.' >&2
    exit 1
fi
unset password
if ! identity_inventory=$(LC_ALL=C /usr/bin/security find-identity -v -p codesigning \
    "$APPLE_KEYCHAIN" 2>/dev/null); then
    echo 'Unable to inspect the temporary signing keychain.' >&2
    exit 1
fi
if ! ADAM_DEVELOPER_ID_FINGERPRINT=$(printf '%s\n' "$identity_inventory" |
    python3 "$script_dir/select_apple_identity.py" select); then
    unset identity_inventory
    exit 1
fi
unset identity_inventory
export ADAM_DEVELOPER_ID_FINGERPRINT
python3 "$script_dir/select_apple_identity.py" verify-probe \
    --work "$private" --metadata "$script_dir/apple_developer_id.json"

xcrun notarytool store-credentials adam-controller-notary --keychain "$APPLE_KEYCHAIN" \
    --key "$private/notary.p8" --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER"
rm -f "$private/notary.p8"
unset APPLE_API_ISSUER APPLE_API_KEY_ID

python3 -c 'from build import collect_licenses; collect_licenses()'
search_list_changed=true
activate_apple_user_keychain /usr/bin/security "$APPLE_KEYCHAIN"
export PYINSTALLER_CODESIGN_IDENTITY="$ADAM_DEVELOPER_ID_FINGERPRINT"
python3 packaging/portable_cli.py
unset PYINSTALLER_CODESIGN_IDENTITY
restore_apple_user_keychains /usr/bin/security python3 \
    "$script_dir/apple_keychain_search.py" "$search_snapshot"
search_list_changed=false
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
ADAM_NATIVE_SIGNING=skip python3 packaging/macos_native.py
python3 packaging/notarize_macos_native.py \
    --archive "build/native-preview/ADAM-Controller-Swift-Preview-${version}-macos-${MACOS_ARCH}.zip" \
    --output signed-native --version "$version" --source-sha "$GITHUB_SHA"
