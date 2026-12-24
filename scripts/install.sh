#!/usr/bin/env bash
# Adds this copy of CachyVI to your app list. Run it again after moving the folder.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"

mkdir -p "$HOME/.local/bin" "$data/applications" "$data/icons/hicolor/scalable/apps"
chmod +x "$repo/cachyvi.py"
ln -sf "$repo/cachyvi.py" "$HOME/.local/bin/cachyvi"
cp "$repo/assets/icons/cachyvi.svg" "$data/icons/hicolor/scalable/apps/cachyvi.svg"
sed "s|^Exec=.*|Exec=python3 \"$repo/cachyvi.py\"|" "$repo/cachyvi.desktop" > "$data/applications/cachyvi.desktop"
update-desktop-database "$data/applications" 2>/dev/null || true

python3 "$repo/cachyvi.py" --version >/dev/null && echo "Done. CachyVI is in your app list."
