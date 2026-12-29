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
source "$script_dir/apple_signing_ids.sh"
normalize_apple_signing_ids

private=$(mktemp -d "$RUNNER_TEMP/adam-signing.XXXXXXXX")
export APPLE_KEYCHAIN="$private/adam.keychain-db"
cleanup() {
    security delete-keychain "$APPLE_KEYCHAIN" >/dev/null 2>&1 || true
    rm -f "$private/identity.p12" "$private/issuer.cer" "$private/notary.p8"
    rmdir "$private" || true
}
trap cleanup EXIT

printf '%s' "$APPLE_CERTIFICATE_P12" | base64 -D > "$private/identity.p12"
p12_password=$APPLE_CERTIFICATE_PASSWORD
printf '%s\n' "$APPLE_API_KEY_P8" > "$private/notary.p8"
openssl pkey -in "$private/notary.p8" -noout -check >/dev/null
unset APPLE_CERTIFICATE_P12 APPLE_CERTIFICATE_PASSWORD APPLE_API_KEY_P8

curl --fail --silent --show-error --max-time 45 --retry 2 \
    https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer -o "$private/issuer.cer"
(cd "$private" && echo 'f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a  issuer.cer' | shasum -a 256 -c -)
password=$(openssl rand -hex 32)
security create-keychain -p "$password" "$APPLE_KEYCHAIN"
security set-keychain-settings -lut 5400 "$APPLE_KEYCHAIN"
security unlock-keychain -p "$password" "$APPLE_KEYCHAIN"
security import "$private/issuer.cer" -k "$APPLE_KEYCHAIN"
security import "$private/identity.p12" -P "$p12_password" -k "$APPLE_KEYCHAIN" -T /usr/bin/codesign
unset p12_password
rm -f "$private/identity.p12"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$APPLE_KEYCHAIN" >/dev/null
unset password
security find-identity -v -p codesigning "$APPLE_KEYCHAIN" |
    awk -v id="$APPLE_SIGN_ID" -v team="$APPLE_TEAM_ID" '
        BEGIN { suffix="(" team ")\"" }
        toupper($2) == toupper(id) && /"Developer ID Application: / && index($0, suffix) { found=1 }
        END { exit !found }' || {
    echo 'No matching Developer ID Application identity in the temporary keychain.' >&2
    exit 1
}

xcrun notarytool store-credentials adam-controller-notary --keychain "$APPLE_KEYCHAIN" \
    --key "$private/notary.p8" --key-id "$APPLE_API_KEY_ID" --issuer "$APPLE_API_ISSUER"
rm -f "$private/notary.p8"
unset APPLE_API_ISSUER APPLE_API_KEY_ID

python3 -c 'from build import collect_licenses; collect_licenses()'
export PYINSTALLER_CODESIGN_IDENTITY="$APPLE_SIGN_ID"
python3 packaging/portable_cli.py
unset PYINSTALLER_CODESIGN_IDENTITY
ADAM_NATIVE_SIGNING=skip python3 packaging/macos_native.py
python3 packaging/notarize_macos_native.py \
    --archive "build/native-preview/ADAM-Controller-Swift-Preview-${version}-macos-${MACOS_ARCH}.zip" \
    --output signed-native --version "$version" --source-sha "$GITHUB_SHA"
