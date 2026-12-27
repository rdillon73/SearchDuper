"""SearchDuper: a simple meta-search without duplicates, by Roberto Dillon.

One search goes through the modules of this package in this order:

1. cli.py      reads the command line options and runs the steps below.
2. engines.py  asks each search engine for results, through official search APIs.
3. results.py  recognises duplicate links, merges them and ranks what is left.
4. export.py   saves the merged results to a CSV file.
"""

# The only place where the version is written: pyproject.toml, the banner and --version read it.
__version__ = "0.2.0"
