"""Start Rongon's Download Manager (used by PyInstaller and for running from source)."""
import sys

from rdm.app import main

if __name__ == "__main__":
    sys.exit(main())
