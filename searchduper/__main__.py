"""Entry point for "python -m searchduper": Python runs this file for that command."""

import sys

from searchduper.cli import main

# main() returns 0 for success and 1 for failure. Passing it on as the exit code lets scripts
# that call SearchDuper know whether it worked.
sys.exit(main())
