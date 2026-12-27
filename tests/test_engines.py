"""Tests for searching the engines, from engines.py.

Nothing here uses the network or real keys: the function that opens links is replaced with one that
returns canned responses.
"""

import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from searchduper import engines


@pytest.fixture
def fake_api(monkeypatch):
    """Replace the network with canned (status, body) responses, used in order.

    Returns the responses, to fill in, and the requests that were made. Tests use the requests to
    check what would have been sent, and how many searches it would have cost.
    """
    responses = []
    requests = []

    def fake_urlopen(request, timeout):
        assert timeout
        requests.append(request)
        status, body = responses[len(requests) - 1]
        # BytesIO acts like an open file, which is how urlopen() returns an answer.
        content = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
        if status != 200:
            raise HTTPError(request.full_url, status, "Reason", {}, content)
        return content

    monkeypatch.setattr(engines, "urlopen", fake_urlopen)
    monkeypatch.setattr(engines, "BRAVE_API_PAUSE_SECONDS", 0)
    # The extra white space checks that keys are cleaned up, as it is easily copied by accident.
    monkeypatch.setenv("SERPAPI_KEY", " serp-key\n")
    monkeypatch.setenv("BRAVE_API_KEY", " brave-key\n")
    return responses, requests


def parameters(request):
    """Return the parameters in the link of a request, for example {"q": "coffee"}."""
    # parse_qs() returns a list for each parameter. [value] checks that it has just one item.
    return {name: value for name, [value] in parse_qs(urlsplit(request.full_url).query).items()}


def serpapi_page(*urls, following=None):
    """Build a response like SerpApi's. `following` is the link to the next page, if any."""
    results = [{"position": 1, "title": "T", "link": url, "snippet": "S"} for url in urls]
    pagination = {"next": following} if following else {}
    return 200, {"organic_results": results, "serpapi_pagination": pagination}


def brave_page(*urls, more):
    """Build a response like Brave's. `more` says whether there is another page."""
    results = [{"title": "Q&amp;A", "url": url, "description": "It&#x27;s"} for url in urls]
    return 200, {"query": {"more_results_available": more}, "web": {"results": results}}


# A link to a second page, as SerpApi provides it: without the key.
NEXT = "https://serpapi.com/search.json?engine=google&q=q&start=10"


def test_serpapi_follows_the_next_page(fake_api):
    """Results come from both pages, and the link that is on both is counted once."""
    responses, requests = fake_api
    responses += [
        serpapi_page("https://a.com", "https://b.com", following=NEXT),
        serpapi_page("https://b.com/", "https://c.com"),
    ]

    report = engines.search_engine("google", "C# & R&D", 20)

    assert report.problem is None
    assert [(h.title, h.url, h.snippet, h.position) for h in report.hits] == [
        ("T", "https://a.com", "S", 1),
        ("T", "https://b.com", "S", 2),
        ("T", "https://c.com", "S", 3),
    ]
    assert [parameters(r) for r in requests] == [
        {"engine": "google", "q": "C# & R&D", "api_key": "serp-key"},
        {"engine": "google", "q": "q", "start": "10", "api_key": "serp-key"},
    ]


def test_yahoo_has_its_own_query_parameter(fake_api):
    """Yahoo expects the query in "p", while the other engines use "q"."""
    responses, requests = fake_api
    responses.append(serpapi_page("https://a.com"))

    engines.search_engine("yahoo", "query", 10)

    assert parameters(requests[0]) == {"engine": "yahoo", "p": "query", "api_key": "serp-key"}


@pytest.mark.parametrize(("limit", "searches"), [(1, 1), (10, 1), (11, 2), (30, 3)])
def test_serpapi_uses_one_search_for_every_ten_results(fake_api, limit, searches):
    """The number of searches never goes over what the program announced."""
    # Each page has a single result here, so the cap is what stops the search.
    responses, requests = fake_api
    responses += [serpapi_page(f"https://site{i}.com", following=NEXT) for i in range(9)]

    engines.search_engine("google", "q", limit)

    assert len(requests) == searches


def test_the_key_is_never_sent_to_another_site(fake_api):
    """A next page on another site is ignored, even if its address starts like SerpApi's."""
    responses, requests = fake_api
    responses.append(serpapi_page("https://a.com", following="https://serpapi.com.evil.com/?q=q"))

    assert len(engines.search_engine("google", "q", 50).hits) == 1
    assert len(requests) == 1


def test_running_out_of_results_keeps_earlier_ones(fake_api):
    """Reaching the end of the results is normal, so it isn't reported as a problem."""
    responses, _ = fake_api
    nothing = {"error": "Google hasn't returned any results for this query."}
    responses += [serpapi_page("https://a.com", following=NEXT), (200, nothing)]

    report = engines.search_engine("google", "q", 50)

    assert len(report.hits) == 1
    assert report.problem is None


def test_a_later_failure_keeps_earlier_results(fake_api):
    """If the second page fails, the first one is kept and the problem is still reported."""
    responses, _ = fake_api
    exhausted = {"error": "Your account has run out of searches."}
    responses += [serpapi_page("https://a.com", following=NEXT), (429, exhausted)]

    report = engines.search_engine("google", "q", 50)

    assert len(report.hits) == 1
    assert report.problem == "HTTP 429: Your account has run out of searches."


@pytest.mark.parametrize(
    ("engine", "status", "body", "expected"),
    [
        ("google", 401, {"error": "Invalid API key."}, "HTTP 401: Invalid API key."),
        ("google", 200, {"error": "Temporary failure."}, "Temporary failure."),
        ("google", 200, {"error": "Google hasn't returned any results."}, "found no matches"),
        ("google", 200, {}, "found no matches"),
        ("brave-api", 422, {"error": {"detail": "Bad token."}}, "HTTP 422: Bad token."),
        ("brave-api", 429, {"unexpected": "shape"}, "HTTP 429: Reason"),
        ("brave-api", 502, b"<html>not json</html>", "HTTP 502: Reason"),
        ("brave-api", 200, {"query": {"more_results_available": False}}, "found no matches"),
    ],
)
def test_problems_are_explained(fake_api, engine, status, body, expected):
    """Every kind of failure gives a clear message, whatever the service answers."""
    responses, _ = fake_api
    responses.append((status, body))

    assert engines.search_engine(engine, "q", 5).problem == expected


@pytest.mark.parametrize(
    ("engine", "variable"), [("google", "SERPAPI_KEY"), ("brave-api", "BRAVE_API_KEY")]
)
@pytest.mark.parametrize("key", ["", "  ", "secret\nkey", "s\u00e9cret"])
def test_a_missing_or_malformed_key_is_reported_but_not_shown(
    fake_api, monkeypatch, engine, variable, key
):
    """Without a usable key nothing is sent, and the message doesn't reveal what the key was."""
    _, requests = fake_api
    monkeypatch.setenv(variable, key)

    problem = engines.search_engine(engine, "q", 5).problem

    assert variable in problem
    assert "cret" not in problem  # Part of both malformed keys
    assert requests == []


def test_one_failing_engine_does_not_affect_the_others(monkeypatch):
    """Even an unexpected error in one engine leaves the results of the others intact."""

    def pages(engine, query, max_pages):
        if engine == "bing":
            raise RuntimeError("boom")
        yield [{"title": "T", "href": "https://a.com", "body": ""}]

    monkeypatch.setattr(engines, "serpapi_pages", pages)
    monkeypatch.setattr(engines, "brave_api_pages", lambda query: iter([[]]))

    google, bing, brave = engines.search_all(["google", "bing", "brave-api"], "q", 1)

    assert (google.engine, len(google.hits), google.problem) == ("google", 1, None)
    assert (bing.engine, bing.problem) == ("bing", "RuntimeError: boom")
    assert (brave.engine, brave.problem) == ("brave-api", "found no matches")


def test_brave_api_reads_every_page(fake_api):
    """Brave numbers its pages from 0, and the HTML codes in its text are converted."""
    responses, requests = fake_api
    responses += [brave_page("https://a.com", more=True), brave_page("https://b.com", more=False)]

    report = engines.search_engine("brave-api", "C# & R&D", 50)

    assert report.problem is None
    assert [(h.title, h.url, h.snippet) for h in report.hits] == [
        ("Q&A", "https://a.com", "It's"),
        ("Q&A", "https://b.com", "It's"),
    ]
    sent = [parameters(r) for r in requests]
    assert [(p["q"], p["count"], p["offset"]) for p in sent] == [
        ("C# & R&D", "20", "0"),
        ("C# & R&D", "20", "1"),
    ]
    # Brave expects the key in a header. urllib changes the capitals in the header's name.
    assert requests[0].get_header("X-subscription-token") == "brave-key"


def test_brave_api_stops_at_the_last_page_brave_allows(fake_api):
    """Brave refuses requests after the tenth page, so they aren't sent."""
    responses, requests = fake_api
    responses += [brave_page(f"https://site{i}.com", more=True) for i in range(20)]

    assert len(engines.search_engine("brave-api", "q", 1000).hits) == 10
    assert len(requests) == 10
