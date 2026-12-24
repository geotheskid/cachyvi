#!/usr/bin/env bash
# CachyVI — local AppImage build script
# Usage: ./scripts/build-appimage.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BUILD_DIR="$PROJECT_DIR/build"
APPDIR="$BUILD_DIR/AppDir"

echo "=== CachyVI AppImage Builder ==="
echo "Project: $PROJECT_DIR"

# Clean previous build
rm -rf "$BUILD_DIR"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"

# Install deps and build with PyInstaller
echo "[1/5] Installing dependencies..."
pip install -q -r "$PROJECT_DIR/requirements.txt" pyinstaller

echo "[2/5] Building with PyInstaller..."
cd "$PROJECT_DIR"
pyinstaller \
    --name CachyVI \
    --onedir \
    --windowed \
    --add-data "assets:assets" \
    --hidden-import PySide6.QtSvg \
    --hidden-import PySide6.QtSvgWidgets \
    --distpath "$BUILD_DIR/dist" \
    --workpath "$BUILD_DIR/work" \
    --specpath "$BUILD_DIR" \
    cachyvi.py

echo "[3/5] Assembling AppDir..."
cp -r "$BUILD_DIR/dist/CachyVI/"* "$APPDIR/usr/bin/"

cat > "$APPDIR/usr/share/applications/cachyvi.desktop" << 'EOF'
[Desktop Entry]
Name=CachyVI
Comment=GTA VI Linux Launcher for NVIDIA GPUs
Exec=CachyVI
Icon=cachyvi
Type=Application
Categories=Game;
Terminal=false
EOF

# Icon
if [ -f "$PROJECT_DIR/assets/icons/cachyvi.png" ]; then
    cp "$PROJECT_DIR/assets/icons/cachyvi.png" \
       "$APPDIR/usr/share/icons/hicolor/256x256/apps/cachyvi.png"
else
    echo "  Warning: No icon at assets/icons/cachyvi.png — using placeholder"
    python3 -c "
from PIL import Image, ImageDraw
img = Image.new('RGBA', (256, 256), (10, 10, 15, 255))
d = ImageDraw.Draw(img)
d.rounded_rectangle([10,10,246,246], radius=32, fill=(26,26,40,255), outline=(99,102,241,255), width=3)
img.save('$APPDIR/usr/share/icons/hicolor/256x256/apps/cachyvi.png')
"
fi

cp "$APPDIR/usr/share/icons/hicolor/256x256/apps/cachyvi.png" "$APPDIR/cachyvi.png"
cp "$APPDIR/usr/share/applications/cachyvi.desktop" "$APPDIR/cachyvi.desktop"

# AppRun
cat > "$APPDIR/AppRun" << 'EOF'
#!/bin/bash
SELF=$(readlink -f "$0")
HERE=${SELF%/*}
export PATH="${HERE}/usr/bin:${PATH}"
export LD_LIBRARY_PATH="${HERE}/usr/lib:${LD_LIBRARY_PATH}"
exec "${HERE}/usr/bin/CachyVI" "$@"
EOF
chmod +x "$APPDIR/AppRun"

echo "[4/5] Building AppImage..."
APPIMAGETOOL="$BUILD_DIR/appimagetool-x86_64.AppImage"
if [ ! -f "$APPIMAGETOOL" ]; then
    wget -q -O "$APPIMAGETOOL" \
        https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$APPIMAGETOOL"
fi

cd "$BUILD_DIR"
ARCH=x86_64 "$APPIMAGETOOL" AppDir "CachyVI-x86_64.AppImage"

echo "[5/5] Generating checksum..."
sha256sum "CachyVI-x86_64.AppImage" > "CachyVI-x86_64.AppImage.sha256"

echo ""
echo "=== Build Complete ==="
echo "AppImage: $BUILD_DIR/CachyVI-x86_64.AppImage"
echo "Checksum: $BUILD_DIR/CachyVI-x86_64.AppImage.sha256"
