"""Command line interface: reads the options, runs the search and reports what happened."""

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
    """Print the banner shown at the start of every search."""
    # The empty first and last lines leave some space inside the frame.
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
        # "^39" centres the text in 39 characters. With one "=" on each side, that makes 41.
        print(f"={line:^39}=")
    print("=" * 41)


# The next two functions check and convert the value of an option. argparse calls them with the
# text typed by the user. When they raise an error, it shows the message and ends the program.


def positive_int(text: str) -> int:
    """Convert the text to a whole number, accepting only 1 or more."""
    value = int(text)  # argparse also handles the ValueError raised for text like "abc"
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def search_text(text: str) -> str:
    """Return the text without surrounding spaces, refusing it if nothing is left."""
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return text.strip()


def build_parser() -> argparse.ArgumentParser:
    """Define the command line options. argparse also builds the --help text from them."""
    parser = argparse.ArgumentParser(
        # Without a fixed name, "python -m searchduper --help" could show "__main__.py" instead.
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
        # argparse replaces "%(default)s" with the default value above.
        help="maximum number of results per engine; every 10 use one SerpApi search per engine "
        "(default: %(default)s)",
    )
    parser.add_argument(
        "-e",
        "--engines",
        nargs="+",  # One or more names, separated by spaces: -e google yahoo
        choices=ENGINES,
        default=list(DEFAULT_ENGINES),
        metavar="ENGINE",  # Shown in the help instead of repeating every engine name
        help=f"engines to use, from: {', '.join(ENGINES)} (default: {', '.join(DEFAULT_ENGINES)})",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="CSV file to write (default: named after the query)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one search from start to finish.

    `argv` holds the command line options. When it is None, argparse uses the ones the program
    was started with; the tests pass their own.

    Returns the exit code: 0 if a file was saved, 1 if not. Invalid options never get this far,
    because argparse ends the program itself.
    """
    args = build_parser().parse_args(argv)

    # Remove engines that were named twice, so that they aren't searched, or paid for, twice.
    # Dictionary keys are unique and, unlike a set, keep the order in which they were added.
    engines = list(dict.fromkeys(args.engines))

    print_intro()
    print(f'Searching for "{args.search_query}", up to {args.num_results} results per engine...')

    # SerpApi accounts have a monthly allowance, so say how much of it this search can use.
    # "&" keeps only the engines that go through SerpApi: Brave's own API isn't part of it.
    searches = serpapi_searches(args.num_results) * len(SERPAPI_ENGINES.keys() & set(engines))
    if searches:
        print(f"SerpApi searches this can use: {searches}")

    reports = search_all(engines, args.search_query, args.num_results)

    # Show one line per engine, including the reason when something went wrong.
    for report in reports:
        problem = f" - {report.problem}" if report.problem else ""
        # "<11" and ">4" pad the name and the number, so that the lines form columns.
        print(f"  {report.engine:<11} {len(report.hits):>4} results{problem}")

    results = merge({report.engine: report.hits for report in reports})

    # An empty file would look like a successful search, so stop here instead. Error messages go
    # to stderr, which keeps them apart from normal output when that is sent to a file.
    if not results:
        print("No results from any engine, so no file was saved.", file=sys.stderr)
        return 1

    path = args.output or Path(default_file_name(args.search_query, datetime.now()))
    try:
        save_to_csv(path, results)
    except OSError as error:
        # For example: the folder doesn't exist, or the file is open in Excel.
        print(f"Could not save the results: {error}", file=sys.stderr)
        return 1
    print(f"{len(results)} unique results saved to {path}")
    return 0
