#!/usr/bin/env bash
# Builds CachyVI-x86_64.AppImage in the repo root. Needs pyinstaller.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf build dist AppDir CachyVI-x86_64.AppImage*
python -m PyInstaller --noconfirm --onedir --windowed --name CachyVI \
  --add-data "assets:assets" --exclude-module tkinter cachyvi.py

mkdir -p AppDir/usr/bin AppDir/usr/share/{applications,icons/hicolor/scalable/apps}
cp -r dist/CachyVI/. AppDir/usr/bin/
sed 's/^Exec=.*/Exec=CachyVI/' cachyvi.desktop > AppDir/usr/share/applications/cachyvi.desktop
cp assets/icons/cachyvi.svg AppDir/usr/share/icons/hicolor/scalable/apps/
cp AppDir/usr/share/applications/cachyvi.desktop assets/icons/cachyvi.png AppDir/
ln -sf cachyvi.png AppDir/.DirIcon
cat > AppDir/AppRun <<'RUN'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/usr/bin/CachyVI" "$@"
RUN
chmod +x AppDir/AppRun

tool=build/appimagetool
curl -fsSL -o "$tool" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x "$tool"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" AppDir CachyVI-x86_64.AppImage
sha256sum CachyVI-x86_64.AppImage > CachyVI-x86_64.AppImage.sha256
