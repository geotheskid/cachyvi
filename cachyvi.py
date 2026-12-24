#!/usr/bin/env python3
"""CachyVI — NVIDIA Linux Launcher for GTA VI."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.launcher.gui import main

if __name__ == "__main__":
    main()
