"""
Entry point:  python -m ui.main  [--scenario WAO1|WAO2|WAO3|WAO5|WAO6|WAO1-SCRIPT|DRILL-TRANSIT|DRILL-CONFLICT] [--difficulty NORMAL] [--ai]
"""

import sys

from ui.app import main

if __name__ == "__main__":
    main(sys.argv[1:])
