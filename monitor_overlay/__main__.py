import os
import sys

# Allows the scheduled task and Run key to launch this file by path.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from monitor_overlay.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
