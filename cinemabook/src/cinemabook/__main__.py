"""Allow `python -m cinemabook`."""

import sys

from cinemabook.cli import main

if __name__ == "__main__":
    sys.exit(main())
