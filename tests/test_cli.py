"""Tests for the command line and the CSV file, from cli.py and export.py.

Nothing here uses the network: search_all() is replaced with a function that returns canned results.
"""

import csv
from datetime import datetime

import pytest

from searchduper import cli
from searchduper.engines import EngineReport
from searchduper.export import COLUMNS, default_file_name
from searchduper.results import Hit

# A fixed date and time, so that file names are the same every time the tests run.
NOW = datetime(2026, 1, 2, 3, 4, 5)


@pytest.fixture
def reports(monkeypatch, tmp_path):
    """Run in an empty folder, with canned engine reports.

    Tests add the reports they need to the returned list.
    """
    canned = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "search_all", lambda engines, query, limit: canned)
    return canned


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("TCP/IP basics", "TCP_IP_basics"),
        ("what is a CSV?", "what_is_a_CSV"),
        ('a:b*c"<d>|e\\f', "a_b_c_d_e_f"),
        ("../../etc", "etc"),
        ("caffè 東京", "caffè_東京"),
        ("???", "search"),
        ("a very long search query indeed", "a_very_long_search_q"),
    ],
)
def test_file_name_is_safe(query, expected):
    """Characters that aren't allowed in file names are replaced, and long queries are cut."""
    assert default_file_name(query, NOW) == f"{expected}_2026-01-02_03-04-05.csv"


def test_saves_merged_results(reports, tmp_path, capsys):
    """A normal search: one link found by two engines, and a third engine that fails."""
    reports += [
        EngineReport("brave", [Hit("=1+1", "https://a.com", "Größe", 1)]),
        EngineReport("mojeek", [Hit("A", "http://www.a.com/", "", 4)]),
        EngineReport("startpage", problem="timed out"),
    ]

    assert cli.main(["-s", "TCP/IP"]) == 0

    # This line also checks that there is exactly one file: otherwise, it raises an error.
    [path] = tmp_path.iterdir()
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.reader(file))
    # The duplicates share one row, and "=1+1" is marked as text so Excel won't calculate it.
    assert rows == [
        COLUMNS,
        ["1", "'=1+1", "https://a.com", "Größe", "2", "brave #1; mojeek #4"],
    ]
    # The user is told about the engine that failed.
    assert "timed out" in capsys.readouterr().out


def test_no_results_means_no_file_and_an_error(reports, tmp_path):
    """An empty file would look like a successful search."""
    reports.append(EngineReport("brave", problem="timed out"))

    assert cli.main(["-s", "q"]) == 1
    assert list(tmp_path.iterdir()) == []


def test_unwritable_output_is_an_error(reports, capsys):
    """Saving to a folder that doesn't exist shows a message instead of crashing."""
    reports.append(EngineReport("brave", [Hit("A", "https://a.com", "", 1)]))

    assert cli.main(["-s", "q", "-o", "missing/folder/out.csv"]) == 1
    assert "Could not save" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args", [["-s", " "], ["-s", "q", "-n", "0"], ["-s", "q", "-e", "altavista"]]
)
def test_invalid_arguments_are_rejected(args):
    """An empty query, zero results and an unknown engine are all refused by argparse."""
    with pytest.raises(SystemExit):
        cli.main(args)


def test_default_engines_and_announced_cost(monkeypatch, capsys):
    """The program searches the right engines and says how many SerpApi searches that can use."""
    # Record what search_all() is called with. append() returns None, so `or []` makes the
    # replacement return an empty list of reports.
    used = []
    monkeypatch.setattr(cli, "search_all", lambda *args: used.append(args) or [])

    # The defaults: 20 results from 2 engines, at 10 results per search.
    cli.main(["-s", "q"])
    assert used == [(["google", "bing"], "q", 20)]
    assert "SerpApi searches this can use: 4" in capsys.readouterr().out

    # Yahoo is named twice but searched once, and Brave doesn't use SerpApi.
    cli.main(["-s", "q", "-n", "11", "-e", "yahoo", "brave-api", "yahoo"])
    assert used[1] == (["yahoo", "brave-api"], "q", 11)
    assert "SerpApi searches this can use: 2" in capsys.readouterr().out

    # SerpApi isn't mentioned when it isn't used.
    cli.main(["-s", "q", "-e", "brave-api"])
    assert "SerpApi" not in capsys.readouterr().out
