"""Save merged results to a CSV file."""

import csv
import re
from datetime import datetime
from pathlib import Path

from searchduper.results import MergedResult

COLUMNS = ["Rank", "Title", "URL", "Snippet", "Engine Count", "Engines"]


def default_file_name(query: str, now: datetime) -> str:
    """Build a file name from the query that is valid on Windows, macOS and Linux."""
    safe_query = re.sub(r"[^\w-]+", "_", query)[:20].strip("_") or "search"
    return f"{safe_query}_{now:%Y-%m-%d_%H-%M-%S}.csv"


def save_to_csv(path: Path, results: list[MergedResult]) -> None:
    # Excel only recognises UTF-8 when the file starts with a byte order mark ("utf-8-sig").
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for rank, result in enumerate(results, start=1):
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
    """Stop spreadsheets from running text found on the web as a formula."""
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value
