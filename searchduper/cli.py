"""Command line interface."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from searchduper import __version__
from searchduper.engines import (
    DEFAULT_ENGINES,
    ENGINES,
    SERPAPI_ENGINES,
    search_all,
    serpapi_searches,
)
from searchduper.export import default_file_name, save_to_csv
from searchduper.results import merge


def print_intro() -> None:
    lines = [
        "",
        f"SearchDuper v.{__version__}",
        "Meta-Search w/out Duplicates",
        "by Roberto Dillon",
        "https://github.com/rdillon73",
        "",
    ]
    print("=" * 41)
    for line in lines:
        print(f"={line:^39}=")
    print("=" * 41)


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def search_text(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return text.strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="searchduper",
        description="Searches several engines and saves the unique results to a CSV file.",
    )
    parser.add_argument(
        "-s", "--search_query", type=search_text, required=True, help="search query string"
    )
    parser.add_argument(
        "-n",
        "--num_results",
        type=positive_int,
        default=20,
        help="maximum number of results per engine; every 10 use one SerpApi search per engine "
        "(default: %(default)s)",
    )
    parser.add_argument(
        "-e",
        "--engines",
        nargs="+",
        choices=ENGINES,
        default=list(DEFAULT_ENGINES),
        metavar="ENGINE",
        help=f"engines to use, from: {', '.join(ENGINES)} (default: {', '.join(DEFAULT_ENGINES)})",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="CSV file to write (default: named after the query)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    engines = list(dict.fromkeys(args.engines))

    print_intro()
    print(f'Searching for "{args.search_query}", up to {args.num_results} results per engine...')
    searches = serpapi_searches(args.num_results) * len(SERPAPI_ENGINES.keys() & set(engines))
    if searches:
        print(f"SerpApi searches this can use: {searches}")
    reports = search_all(engines, args.search_query, args.num_results)

    for report in reports:
        problem = f" - {report.problem}" if report.problem else ""
        print(f"  {report.engine:<11} {len(report.hits):>4} results{problem}")

    results = merge({report.engine: report.hits for report in reports})
    if not results:
        print("No results from any engine, so no file was saved.", file=sys.stderr)
        return 1

    path = args.output or Path(default_file_name(args.search_query, datetime.now()))
    try:
        save_to_csv(path, results)
    except OSError as error:
        print(f"Could not save the results: {error}", file=sys.stderr)
        return 1
    print(f"{len(results)} unique results saved to {path}")
    return 0
