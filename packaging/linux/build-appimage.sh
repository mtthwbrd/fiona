#!/usr/bin/env bash
# Wraps the PyInstaller build in dist/Fiona into an AppImage in out/.
set -euo pipefail
VERSION="${VERSION:-dev}"
rm -rf AppDir
mkdir -p AppDir/usr/bin out
cp -r dist/Fiona AppDir/usr/bin/
cp build/fiona.png AppDir/fiona.png
cat > AppDir/fiona.desktop <<DESK
[Desktop Entry]
Type=Application
Name=Fiona
Comment=A cat for your desktop
Exec=Fiona
Icon=fiona
Categories=Utility;
DESK
cat > AppDir/AppRun <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/Fiona/Fiona" "$@"
RUN
chmod +x AppDir/AppRun
if [ ! -x appimagetool ]; then
    curl -fsSL -o appimagetool \
        https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x appimagetool
fi
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 ./appimagetool --no-appstream AppDir "out/Fiona-${VERSION}-x86_64.AppImage"
