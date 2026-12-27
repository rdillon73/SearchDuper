import io
import json
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from ddgs.engines import ENGINES as DDGS_ENGINES
from ddgs.exceptions import DDGSException
from ddgs.http_client import HttpClient
from ddgs.results import TextResult

from searchduper import engines


def page_of(*urls):
    return [TextResult(title="T", href=url, body="B") for url in urls]


@pytest.fixture
def fake_ddgs(monkeypatch):
    """Replace the ddgs engines with canned pages: {engine: [page or exception, ...]}."""
    pages = {}
    calls = []

    def fake_engine(name):
        class FakeEngine:
            def __init__(self, timeout):
                assert timeout

            def search(self, query, page):
                calls.append((query, name, page))
                canned = pages[name]
                result = canned[page - 1] if page <= len(canned) else []
                if isinstance(result, Exception):
                    raise result
                return result

        return FakeEngine

    fakes = {name: fake_engine(name) for name in engines.DDGS_ENGINE_NAMES}
    monkeypatch.setitem(DDGS_ENGINES, "text", fakes)
    monkeypatch.setattr(engines, "PAUSE_BETWEEN_PAGES_SECONDS", 0)
    return pages, calls


def test_all_our_engines_are_enabled_in_ddgs():
    # Fails when a new ddgs release disables an engine we rely on.
    assert set(engines.DDGS_ENGINE_NAMES) <= set(DDGS_ENGINES["text"])


def test_requests_pages_until_the_limit(fake_ddgs):
    pages, calls = fake_ddgs
    pages["brave"] = [
        page_of("https://a.com", "https://b.com"),
        page_of("https://c.com", "https://d.com"),
    ]

    report = engines.search_engine("brave", "C# & R&D", 3)

    assert [(h.url, h.position) for h in report.hits] == [
        ("https://a.com", 1),
        ("https://b.com", 2),
        ("https://c.com", 3),
    ]
    assert report.problem is None
    assert calls == [("C# & R&D", "brave", 1), ("C# & R&D", "brave", 2)]


def test_stops_when_a_page_repeats(fake_ddgs):
    pages, calls = fake_ddgs
    pages["brave"] = [page_of("https://a.com")] * 5

    assert len(engines.search_engine("brave", "q", 50).hits) == 1
    assert len(calls) == 2


def test_running_out_of_results_is_not_a_problem(fake_ddgs):
    pages, _ = fake_ddgs
    pages["brave"] = [page_of("https://a.com")]

    report = engines.search_engine("brave", "q", 50)

    assert len(report.hits) == 1
    assert report.problem is None


def test_an_empty_first_page_is_reported(fake_ddgs):
    pages, _ = fake_ddgs
    pages["brave"] = []

    assert "bot check" in engines.search_engine("brave", "q", 50).problem


def test_a_later_failure_keeps_earlier_results(fake_ddgs):
    pages, _ = fake_ddgs
    pages["brave"] = [page_of("https://a.com"), DDGSException("timed out")]

    report = engines.search_engine("brave", "q", 50)

    assert len(report.hits) == 1
    assert report.problem == "timed out"


def test_one_failing_engine_does_not_affect_the_others(fake_ddgs):
    pages, _ = fake_ddgs
    pages["brave"] = [RuntimeError("boom")]
    pages["mojeek"] = [page_of("https://a.com")]

    brave, mojeek = engines.search_all(["brave", "mojeek"], "q", 1)

    assert (brave.engine, brave.problem) == ("brave", "RuntimeError: boom")
    assert (mojeek.engine, len(mojeek.hits)) == ("mojeek", 1)


def test_an_engine_disabled_in_ddgs_is_reported(fake_ddgs, monkeypatch):
    monkeypatch.delitem(DDGS_ENGINES["text"], "mojeek")

    assert "not available" in engines.search_engine("mojeek", "q", 1).problem


def test_results_without_usable_links_are_reported(fake_ddgs):
    # Brave has been seen returning relative redirects instead of the real links.
    pages, _ = fake_ddgs
    pages["brave"] = [page_of("/go/v1/abc", "/go/v1/def")]

    report = engines.search_engine("brave", "q", 50)

    assert report.hits == []
    assert "without usable links" in report.problem


def test_works_with_the_real_ddgs_library(monkeypatch):
    html = """<ul class="results-standard">
        <li><h2><a href="https://a.com/1">First</a></h2><p class="s">Text one</p></li>
        <li><h2><a href="https://a.com/2">Second</a></h2><p class="s">Text two</p></li>
    </ul>"""
    requests = []

    def fake_request(self, method, url, params):
        requests.append((url, params))
        return SimpleNamespace(status_code=200, text=html)

    monkeypatch.setattr(HttpClient, "request", fake_request)

    report = engines.search_engine("mojeek", "C# & R&D", 2)

    assert report.problem is None
    assert [(h.title, h.url, h.snippet) for h in report.hits] == [
        ("First", "https://a.com/1", "Text one"),
        ("Second", "https://a.com/2", "Text two"),
    ]
    assert requests == [("https://www.mojeek.com/search", {"q": "C# & R&D"})]


@pytest.mark.parametrize("engine", ["duckduckgo", "mojeek"])
def test_a_refused_request_shows_the_http_status(monkeypatch, engine):
    refusal = SimpleNamespace(status_code=403, text="Forbidden")
    monkeypatch.setattr(HttpClient, "request", lambda *args, **kwargs: refusal)

    assert engines.search_engine(engine, "q", 2).problem == "refused the search (HTTP 403)"


@pytest.fixture
def fake_brave_api(monkeypatch):
    """Replace Brave's API with canned responses: (status, body) in the order of requests."""
    responses = []
    requests = []

    def fake_urlopen(request, timeout):
        assert timeout
        requests.append(request)
        status, body = responses[len(requests) - 1]
        content = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
        if status != 200:
            raise HTTPError(request.full_url, status, "Reason", {}, content)
        return content

    monkeypatch.setattr(engines, "urlopen", fake_urlopen)
    monkeypatch.setattr(engines, "PAUSE_BETWEEN_PAGES_SECONDS", 0)
    monkeypatch.setenv("BRAVE_API_KEY", " secret-key\n")
    return responses, requests


def brave_page(*urls, more):
    results = [{"title": "Q&amp;A", "url": url, "description": "It&#x27;s"} for url in urls]
    return 200, {"query": {"more_results_available": more}, "web": {"results": results}}


def test_brave_api_reads_every_page(fake_brave_api):
    responses, requests = fake_brave_api
    responses += [brave_page("https://a.com", more=True), brave_page("https://b.com", more=False)]

    report = engines.search_engine("brave-api", "C# & R&D", 50)

    assert report.problem is None
    assert [(h.title, h.url, h.snippet) for h in report.hits] == [
        ("Q&A", "https://a.com", "It's"),
        ("Q&A", "https://b.com", "It's"),
    ]
    sent = [parse_qs(urlsplit(r.full_url).query) for r in requests]
    assert [(p["q"], p["count"], p["offset"]) for p in sent] == [
        (["C# & R&D"], ["20"], ["0"]),
        (["C# & R&D"], ["20"], ["1"]),
    ]
    assert requests[0].get_header("X-subscription-token") == "secret-key"


def test_brave_api_makes_no_more_paid_requests_than_needed(fake_brave_api):
    responses, requests = fake_brave_api
    responses += [brave_page("https://a.com", "https://b.com", more=True)] * 2

    assert len(engines.search_engine("brave-api", "q", 2).hits) == 2
    assert len(requests) == 1


def test_brave_api_stops_at_the_last_page_brave_allows(fake_brave_api):
    responses, requests = fake_brave_api
    responses += [brave_page(f"https://site{i}.com", more=True) for i in range(20)]

    assert len(engines.search_engine("brave-api", "q", 1000).hits) == 10
    assert len(requests) == 10


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (422, {"error": {"detail": "The token is invalid."}}, "HTTP 422: The token is invalid."),
        (429, {"unexpected": "shape"}, "HTTP 429: Reason"),
        (502, b"<html>not json</html>", "HTTP 502: Reason"),
    ],
)
def test_brave_api_errors_are_explained(fake_brave_api, status, body, expected):
    responses, _ = fake_brave_api
    responses.append((status, body))

    assert engines.search_engine("brave-api", "q", 5).problem == expected


def test_brave_api_without_matches(fake_brave_api):
    responses, _ = fake_brave_api
    responses.append((200, {"query": {"more_results_available": False}}))

    assert engines.search_engine("brave-api", "q", 5).problem == "found no matches"


@pytest.mark.parametrize("key", ["", "  ", "secret\nkey", "s\u00e9cret"])
def test_brave_api_needs_a_valid_key_and_never_shows_it(fake_brave_api, monkeypatch, key):
    _, requests = fake_brave_api
    monkeypatch.setenv("BRAVE_API_KEY", key)

    problem = engines.search_engine("brave-api", "q", 5).problem

    assert "BRAVE_API_KEY" in problem
    assert "cret" not in problem
    assert requests == []
