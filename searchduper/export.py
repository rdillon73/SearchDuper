"""Save merged results to a CSV file."""

import csv
import re
from datetime import datetime
from pathlib import Path

from searchduper.results import MergedResult

# The first row of the file. save_to_csv() must write its values in this same order.
COLUMNS = ["Rank", "Title", "URL", "Snippet", "Engine Count", "Engines"]


def default_file_name(query: str, now: datetime) -> str:
    """Build a file name from the query that is valid on Windows, macOS and Linux.

    For example, "TCP/IP basics" becomes "TCP_IP_basics_2026-01-31_09-30-00.csv".
    """
    # Replace each run of characters that aren't letters, digits, "_" or "-" with a single "_".
    # This removes the ones that file names can't contain, such as / \ : * ? " < > and |. "\w"
    # includes letters of every alphabet, so queries in other languages stay readable.
    # Then keep 20 characters at most, and use "search" if nothing is left of the query.
    safe_query = re.sub(r"[^\w-]+", "_", query)[:20].strip("_") or "search"

    # The date and time stop a repeated search from replacing the earlier file.
    return f"{safe_query}_{now:%Y-%m-%d_%H-%M-%S}.csv"


def save_to_csv(path: Path, results: list[MergedResult]) -> None:
    """Write the results to `path`, best first, replacing the file if it already exists."""
    # Excel only recognises UTF-8 when the file starts with a byte order mark ("utf-8-sig").
    # The csv module writes its own line endings: without newline="", Windows would double them.
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for rank, result in enumerate(results, start=1):
            # List the position in each engine, for example "google #2; bing #1".
            engines = "; ".join(f"{name} #{pos}" for name, pos in result.positions.items())
            writer.writerow(
                [
                    rank,
                    _as_text(result.title),
                    result.url,
                    _as_text(result.snippet),
                    len(result.positions),
                    engines,
                ]
            )


def _as_text(value: str) -> str:
    """Stop spreadsheets from running text found on the web as a formula.

    Excel and similar programs treat a cell starting with one of these characters as a formula,
    which a malicious page title could take advantage of. An apostrophe in front marks it as text.
    Links don't need this, because only those starting with "http" get this far.
    """
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value
