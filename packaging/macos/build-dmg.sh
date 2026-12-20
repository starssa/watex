#!/usr/bin/env bash
# Wraps dist/WaTex.app into dist/WaTex-<version>-<name>.dmg with an Applications shortcut.
# Usage: packaging/macos/build-dmg.sh 0.1.0 macos-arm64
set -euo pipefail
VERSION="$1"; NAME="$2"
cd "$(dirname "$0")/../.."
STAGE="build/dmg"
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R dist/WaTex.app "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "WaTex" -srcfolder "$STAGE" -ov -format UDZO "dist/WaTex-${VERSION}-${NAME}.dmg"
