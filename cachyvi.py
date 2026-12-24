#!/usr/bin/env python3
"""CachyVI launcher script. Also the PyInstaller entry point."""

import importlib.util
import os
import sys

# realpath, so it works through a symlink such as ~/.local/bin/cachyvi
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

PACKAGES = {"PySide6": "pyside6", "psutil": "python-psutil", "packaging": "python-packaging"}


def main() -> int:
    missing = [] if getattr(sys, "frozen", False) else [pkg for name, pkg in PACKAGES.items() if importlib.util.find_spec(name) is None]
    if missing:
        print("CachyVI needs a few packages. On CachyOS or Arch, run:\n"
              f"  sudo pacman -S {' '.join(missing)}\n"
              "Or use the AppImage, which includes everything:\n"
              "  https://github.com/geotheskid/cachyvi/releases/latest", file=sys.stderr)
        return 1
    if "--version" in sys.argv:
        from src import APP_VERSION
        print(APP_VERSION)
        return 0
    from src.ui.app import main as run
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
