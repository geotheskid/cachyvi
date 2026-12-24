"""CachyVI entry point — launches the PySide6 GUI."""

import sys
import traceback

if __name__ == "__main__":
    try:
        from src.launcher.gui import main
        main()
    except ImportError as e:
        print(f"CachyVI failed to start: {e}")
        print("Run: pip install -r requirements.txt")
        sys.exit(1)
    except Exception as e:
        traceback.print_exc()
        sys.exit(1)
