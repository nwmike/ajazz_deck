#!/bin/bash
# Build dist/Ajazz Deck.app and a zip of it.
#
#     bash packaging/mac/build.sh
#
# SIGN_ID="Apple Development: …" signs with your certificate, so macOS remembers the app's
# permissions across rebuilds. It puts the certificate's name in the app, so don't share that
# build. Without SIGN_ID the app is signed ad hoc.
#
# For a build to share: SIGN_ID="Developer ID Application: …" NOTARY_PROFILE=ajazz-notary
# also has Apple check (notarize) it, so it opens without a warning. The profile comes from
# `xcrun notarytool store-credentials`.
set -euo pipefail
cd "$(dirname "$0")/../.."
VENV=.venv
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --disable-pip-version-check -r requirements.txt pyinstaller
export AJAZZ_VERSION="${AJAZZ_VERSION:-$(git describe --tags --abbrev=0 2>/dev/null | sed 's/^v//' || true)}"
AJAZZ_VERSION="${AJAZZ_VERSION:-0.1.0}"
mkdir -p build
export AJAZZ_ICON="$PWD/build/AjazzDeck.icns"
"$VENV/bin/python" packaging/mac/make_icon.py "$AJAZZ_ICON"
"$VENV/bin/pyinstaller" --noconfirm --log-level WARN --distpath dist --workpath build packaging/mac/AjazzDeck.spec
APP="dist/Ajazz Deck.app"
if [ -n "${SIGN_ID:-}" ]; then
  # Hardened runtime + timestamp: required for notarization.
  codesign --force --deep --options runtime --timestamp \
    --entitlements packaging/mac/entitlements.plist --sign "$SIGN_ID" "$APP"
else
  codesign --force --deep --sign - "$APP"
fi
codesign --verify --deep --strict "$APP"
ZIP="dist/Ajazz-Deck-$AJAZZ_VERSION-$(uname -m).zip"
rm -f "$ZIP"
ditto -c -k --keepParent "$APP" "$ZIP"
if [ -n "${NOTARY_PROFILE:-}" ]; then
  xcrun notarytool submit "$ZIP" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$APP"      # fails if Apple rejected it
  spctl --assess --type execute --verbose "$APP"
  rm -f "$ZIP"
  ditto -c -k --keepParent "$APP" "$ZIP"
fi
echo "Built $APP ($(du -sh "$APP" | cut -f1)) and $ZIP"
