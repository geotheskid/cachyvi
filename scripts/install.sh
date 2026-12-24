#!/bin/bash
# CachyVI installer — sets up dependencies and desktop entry

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/.venv"

echo "╔══════════════════════════════════════╗"
echo "║         CachyVI Installer            ║"
echo "║   NVIDIA · Linux · GTA VI Launcher   ║"
echo "╚══════════════════════════════════════╝"
echo

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] Python 3 not found. Install python3 first."
    exit 1
fi

PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "[✓] Python $PY_VERSION detected"

# Check NVIDIA driver
if command -v nvidia-smi &>/dev/null; then
    DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1)
    echo "[✓] NVIDIA driver $DRIVER detected"
else
    echo "[!] nvidia-smi not found — NVIDIA driver may not be installed"
    echo "    CachyVI requires an NVIDIA GPU with proprietary drivers"
fi

# Check Vulkan
if command -v vulkaninfo &>/dev/null; then
    echo "[✓] Vulkan tools detected"
else
    echo "[!] vulkaninfo not found — install vulkan-tools"
    echo "    sudo pacman -S vulkan-tools    # Arch/CachyOS"
    echo "    sudo apt install vulkan-tools   # Debian/Ubuntu"
fi

# Check Wine/Proton
if command -v wine &>/dev/null || [ -d "$HOME/.steam/steam/steamapps/common/Proton" ]; then
    echo "[✓] Wine/Proton detected"
else
    echo "[!] Neither Wine nor Proton found"
    echo "    Install wine-staging or Proton via Steam"
fi

echo
echo "[*] Creating virtual environment..."
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"

echo "[*] Installing dependencies..."
pip install --upgrade pip -q
pip install -r "$PROJECT_DIR/requirements.txt" -q

echo "[✓] Dependencies installed"

# Desktop entry
DESKTOP_FILE="$HOME/.local/share/applications/cachyvi.desktop"
mkdir -p "$(dirname "$DESKTOP_FILE")"

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Name=CachyVI
Comment=NVIDIA Linux Launcher for GTA VI
Exec=$VENV_DIR/bin/python $PROJECT_DIR/cachyvi.py
Icon=$PROJECT_DIR/assets/icons/cachyvi.png
Terminal=false
Type=Application
Categories=Game;
StartupWMClass=CachyVI
EOF

echo "[✓] Desktop entry created at $DESKTOP_FILE"
echo
echo "════════════════════════════════════════"
echo "  CachyVI installed successfully!"
echo "  Run:  $VENV_DIR/bin/python $PROJECT_DIR/cachyvi.py"
echo "  Or find CachyVI in your application launcher."
echo "════════════════════════════════════════"
