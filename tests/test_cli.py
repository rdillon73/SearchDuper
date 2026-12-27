import csv
from datetime import datetime

import pytest

from searchduper import cli
from searchduper.engines import EngineReport
from searchduper.export import COLUMNS, default_file_name
from searchduper.results import Hit

NOW = datetime(2026, 1, 2, 3, 4, 5)


@pytest.fixture
def reports(monkeypatch, tmp_path):
    """Run in an empty folder, with canned engine reports."""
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
    assert default_file_name(query, NOW) == f"{expected}_2026-01-02_03-04-05.csv"


def test_saves_merged_results(reports, tmp_path, capsys):
    reports += [
        EngineReport("brave", [Hit("=1+1", "https://a.com", "Größe", 1)]),
        EngineReport("mojeek", [Hit("A", "http://www.a.com/", "", 4)]),
        EngineReport("startpage", problem="timed out"),
    ]

    assert cli.main(["-s", "TCP/IP"]) == 0

    [path] = tmp_path.iterdir()
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.reader(file))
    assert rows == [
        COLUMNS,
        ["1", "'=1+1", "https://a.com", "Größe", "2", "brave #1; mojeek #4"],
    ]
    assert "timed out" in capsys.readouterr().out


def test_no_results_means_no_file_and_an_error(reports, tmp_path):
    reports.append(EngineReport("brave", problem="timed out"))

    assert cli.main(["-s", "q"]) == 1
    assert list(tmp_path.iterdir()) == []


def test_unwritable_output_is_an_error(reports, capsys):
    reports.append(EngineReport("brave", [Hit("A", "https://a.com", "", 1)]))

    assert cli.main(["-s", "q", "-o", "missing/folder/out.csv"]) == 1
    assert "Could not save" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args", [["-s", " "], ["-s", "q", "-n", "0"], ["-s", "q", "-e", "altavista"]]
)
def test_invalid_arguments_are_rejected(args):
    with pytest.raises(SystemExit):
        cli.main(args)


def test_default_engines_and_announced_cost(monkeypatch, capsys):
    used = []
    monkeypatch.setattr(cli, "search_all", lambda *args: used.append(args) or [])

    cli.main(["-s", "q"])
    assert used == [(["google", "bing"], "q", 20)]
    assert "SerpApi searches this can use: 4" in capsys.readouterr().out

    cli.main(["-s", "q", "-n", "11", "-e", "yahoo", "brave-api", "yahoo"])
    assert used[1] == (["yahoo", "brave-api"], "q", 11)
    assert "SerpApi searches this can use: 2" in capsys.readouterr().out

    cli.main(["-s", "q", "-e", "brave-api"])
    assert "SerpApi" not in capsys.readouterr().out
