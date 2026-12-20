#!/usr/bin/env bash
# Builds dist/watex_<version>_amd64.deb and dist/WaTex-<version>-x86_64.AppImage
# from the PyInstaller output in dist/WaTex.   Usage: packaging/linux/build.sh 0.1.0
set -euo pipefail
VERSION="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
cd "$ROOT"
WORK="build/linux-pkg"
rm -rf "$WORK" && mkdir -p "$WORK"

# ---------- .deb (Debian, Ubuntu, Mint…)
DEB="$WORK/deb"
mkdir -p "$DEB/DEBIAN" "$DEB/opt" "$DEB/usr/bin" "$DEB/usr/share/applications" \
         "$DEB/usr/share/icons/hicolor/512x512/apps"
cp -r dist/WaTex "$DEB/opt/watex"
ln -s /opt/watex/WaTex "$DEB/usr/bin/watex"
cp "$HERE/watex.desktop" "$DEB/usr/share/applications/watex.desktop"
python3 -c "from PIL import Image; Image.open('watex/icon.png').resize((512,512)).save('$DEB/usr/share/icons/hicolor/512x512/apps/watex.png')"
cat > "$DEB/DEBIAN/control" <<CONTROL
Package: watex
Version: $VERSION
Section: editors
Priority: optional
Architecture: amd64
Maintainer: starssa <https://github.com/starssa>
Homepage: https://github.com/starssa/watex
Installed-Size: $(du -sk "$DEB" | cut -f1)
Depends: libegl1, libgl1, libfontconfig1, libxkbcommon-x11-0, libxcb-cursor0, libdbus-1-3
Suggests: texlive-latex-recommended, texlive-latex-extra, latexmk
Description: LaTeX editor with a built-in PDF viewer
 WaTex edits LaTeX with completion and a structure view, compiles with
 TeX Live (Quick Build with bibliography and reruns), shows the PDF next
 to the source with SyncTeX, and includes a compare view and an AI assistant.
CONTROL
dpkg-deb --root-owner-group --build "$DEB" "dist/watex_${VERSION}_amd64.deb"

# ---------- AppImage (any distribution, no install needed)
APPDIR="$WORK/WaTex.AppDir"
mkdir -p "$APPDIR/usr/lib"
cp -r dist/WaTex "$APPDIR/usr/lib/watex"
cp "$HERE/watex.desktop" "$APPDIR/watex.desktop"
cp "$DEB/usr/share/icons/hicolor/512x512/apps/watex.png" "$APPDIR/watex.png"
cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/watex/WaTex" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"
TOOL="$WORK/appimagetool"
curl -fsSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x "$TOOL"
# CI machines have no FUSE: let the tool unpack itself instead of mounting
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" "dist/WaTex-${VERSION}-x86_64.AppImage"
ls -lh dist/*.deb dist/*.AppImage
