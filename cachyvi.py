#!/usr/bin/env python3
"""CachyVI — NVIDIA Linux Launcher for GTA VI."""

import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def _check_dependencies():
    """Check required Python packages before launch."""
    missing = []
    for pkg, import_name in [
        ("PySide6", "PySide6.QtWidgets"),
        ("psutil", "psutil"),
        ("GPUtil", "GPUtil"),
        ("py-cpuinfo", "cpuinfo"),
        ("Pillow", "PIL"),
        ("toml", "toml"),
        ("requests", "requests"),
        ("packaging", "packaging"),
    ]:
        try:
            __import__(import_name)
        except ImportError:
            missing.append(pkg)
    return missing


if __name__ == "__main__":
    missing = _check_dependencies()
    if missing:
        print("=" * 60)
        print("  CachyVI — Missing Dependencies")
        print("=" * 60)
        print()
        print("  The following packages are required but not installed:")
        print()
        for pkg in missing:
            print(f"    - {pkg}")
        print()
        print("  Install them with:")
        print(f"    pip install {' '.join(missing)}")
        print()
        print("  Or install all at once:")
        print("    pip install -r requirements.txt")
        print("=" * 60)
        sys.exit(1)

    try:
        from src.launcher.gui import main
        main()
    except Exception as e:
        print("=" * 60)
        print("  CachyVI — Fatal Error")
        print("=" * 60)
        traceback.print_exc()
        print("=" * 60)
        print("  If this persists, file an issue at:")
        print("  https://github.com/geotheskid/cachyvi/issues")
        print("=" * 60)
        sys.exit(1)
