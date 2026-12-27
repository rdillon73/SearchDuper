"""Fetch results from each search engine, through official search APIs.

SearchDuper used to read the engines' web pages directly. That stopped working, because they now
refuse automated searches or answer them with unrelated results. Two services are used instead:

- SerpApi (https://serpapi.com) searches Google, Bing, DuckDuckGo and Yahoo for us, with one key.
- Brave's own API is an optional extra, with a separate key.

How the functions fit together:

    search_all()             runs all the engines at the same time
      search_engine()        collects the results of one engine, page by page
        serpapi_pages()      requests pages from SerpApi
        brave_api_pages()    requests pages from Brave
"""

import html
import json
import math
import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from searchduper.results import Hit, canonical_url

# --- SerpApi settings ---

# The engines that SerpApi searches for us. The value is the name of the parameter that holds the
# query, which isn't the same for all of them.
SERPAPI_ENGINES = {"google": "q", "bing": "q", "duckduckgo": "q", "yahoo": "p"}
SERPAPI_URL = "https://serpapi.com/search.json"
SERPAPI_KEY_VARIABLE = "SERPAPI_KEY"  # The environment variable that holds the user's key
SERPAPI_RESULTS_PER_SEARCH = 10  # Typical, but engines can return a few more or fewer

# --- Brave settings ---

# The name that selects Brave's official API, which has its own key and charges.
BRAVE_API = "brave-api"
BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"
BRAVE_API_KEY_VARIABLE = "BRAVE_API_KEY"
BRAVE_API_PAGE_SIZE = 20  # The most that Brave allows
BRAVE_API_MAX_PAGES = 10  # The most that Brave allows
BRAVE_API_PAUSE_SECONDS = 1.0  # Wait between pages, to stay within Brave's rate limits

# --- General settings ---

# Every engine that can be chosen with --engines.
ENGINES = (*SERPAPI_ENGINES, BRAVE_API)

# Yahoo and DuckDuckGo mostly repeat Bing's results, so by default they aren't worth a search.
DEFAULT_ENGINES = ("google", "bing")

TIMEOUT_SECONDS = 60  # SerpApi answers once the engine has, which can take a while

# One page of results. Each result is a dictionary with the keys "title", "href" (the link) and
# "body" (the description). Both services are converted to this format, so that the rest of the
# program doesn't need to know where a result came from.
Page = list[dict[str, str]]


class EngineError(Exception):
    """An engine could not be searched. The message is shown to the user."""


@dataclass
class EngineReport:
    """What one engine returned, and what went wrong if anything did."""

    engine: str
    hits: list[Hit] = field(default_factory=list)
    problem: str | None = None  # Can be set even when there are hits, if a later page failed


def search_all(engines: list[str], query: str, limit: int) -> list[EngineReport]:
    """Query all engines at the same time. Reports come back in the order of `engines`."""
    # Most of the time is spent waiting for answers. With one thread per engine, the whole search
    # takes about as long as the slowest engine, instead of all of them added together.
    with ThreadPoolExecutor(max_workers=len(engines)) as executor:
        return list(executor.map(lambda engine: search_engine(engine, query, limit), engines))


def search_engine(engine: str, query: str, limit: int) -> EngineReport:
    """Collect up to `limit` results from one engine, requesting as many pages as needed.

    This never raises an error. Problems are described in the report instead, together with any
    results that were found before the problem.
    """
    report = EngineReport(engine)

    # These functions are generators: calling them doesn't request anything yet. Each page is only
    # requested when the loop below asks for it.
    if engine == BRAVE_API:
        pages = brave_api_pages(query)
    else:
        pages = serpapi_pages(engine, query, serpapi_searches(limit))
    seen = set()  # Links already collected from this engine, in canonical form
    try:
        for page in pages:
            found_new = False
            for item in page:
                # Skip links that aren't web pages, that this engine already gave us (pages can
                # overlap), or that go over the limit.
                key = canonical_url(item["href"])
                if key and key not in seen and len(report.hits) < limit:
                    seen.add(key)
                    found_new = True
                    position = len(report.hits) + 1
                    report.hits.append(Hit(item["title"], item["href"], item["body"], position))

            # A page without anything new means that the engine has run out of results. Stopping
            # here means the next page is never requested, or paid for.
            if not found_new or len(report.hits) >= limit:
                break
    except EngineError as error:
        report.problem = _one_line(error)
    except Exception as error:
        # Anything unexpected, such as a lost connection. Catching every kind of error is usually
        # a bad idea, but here one broken engine must not lose the results of the others.
        report.problem = _one_line(f"{type(error).__name__}: {error}")

    if not report.hits and not report.problem:
        report.problem = "found no matches"
    return report


def serpapi_searches(limit: int) -> int:
    """Return the most SerpApi searches that one engine may use to find `limit` results.

    That is one search for every 10 results, rounded up: 1 for 10 results, 2 for 11.

    Without this cap, an engine returning 9 results instead of 10 would cost another search.
    """
    return math.ceil(limit / SERPAPI_RESULTS_PER_SEARCH)


def serpapi_pages(engine: str, query: str, max_pages: int) -> Iterator[Page]:
    """Yield pages of results from SerpApi. Each page is one search from the monthly allowance."""
    key = _read_key(SERPAPI_KEY_VARIABLE)

    # urlencode() converts characters that have a special meaning in links. Without it, a search
    # for "C# & R&D" would arrive as just "C".
    url = f"{SERPAPI_URL}?{urlencode({'engine': engine, SERPAPI_ENGINES[engine]: query})}"

    for _ in range(max_pages):
        # SerpApi expects the key in the link itself, not in a header.
        data = _get_json(f"{url}&{urlencode({'api_key': key})}")

        # SerpApi also uses "error" to say that there are no results. That isn't a failure: the
        # page is just empty.
        error = data.get("error")
        if error and "hasn't returned any results" not in error:
            raise EngineError(error)

        # `or ""` and `or []` cover information that is missing as well as information that is
        # there but empty (null).
        yield [
            {
                "title": item.get("title") or "",
                "href": item.get("link") or "",
                "body": item.get("snippet") or "",
            }
            for item in data.get("organic_results") or []
        ]

        # SerpApi provides the link to the next page, so we don't need to know how each engine
        # numbers its pages. There is no link on the last page.
        url = (data.get("serpapi_pagination") or {}).get("next") or ""
        # The key is added to this link, so make sure that it only ever goes to SerpApi.
        if not url.startswith(f"{SERPAPI_URL}?"):
            return


def brave_api_pages(query: str) -> Iterator[Page]:
    """Yield pages of results from Brave's official API. Each page is one paid request."""
    key = _read_key(BRAVE_API_KEY_VARIABLE)
    for page in range(BRAVE_API_MAX_PAGES):
        if page > 0:
            time.sleep(BRAVE_API_PAUSE_SECONDS)
        parameters = {
            "q": query,
            "count": BRAVE_API_PAGE_SIZE,
            "offset": page,  # Counts pages, not results
            "result_filter": "web,query",  # Leave out news, videos and so on
            "text_decorations": "false",  # Don't add highlighting marks to the text
        }
        data = _get_json(f"{BRAVE_API_URL}?{urlencode(parameters)}", {"X-Subscription-Token": key})

        # Brave's text contains HTML codes: html.unescape() turns "Q&amp;A" back into "Q&A".
        yield [
            {
                "title": html.unescape(item.get("title") or ""),
                "href": item.get("url") or "",
                "body": html.unescape(item.get("description") or ""),
            }
            for item in (data.get("web") or {}).get("results") or []
        ]
        # Brave says whether there is another page, which saves paying for an empty one.
        if not (data.get("query") or {}).get("more_results_available"):
            return


def _read_key(variable: str) -> str:
    """Return the API key stored in an environment variable.

    Keys are kept out of the code and the command line, so that they don't end up on GitHub or in
    the history of the terminal.
    """
    key = os.environ.get(variable, "").strip()
    if not key:
        raise EngineError(f"needs an API key in the {variable} environment variable (see README)")
    # Python would print a malformed key as part of its own error message.
    if not key.isascii() or not key.isprintable():
        raise EngineError(f"{variable} doesn't contain a valid key")
    return key


def _get_json(url: str, headers: dict[str, str] | None = None) -> dict:
    """Request a link and return its JSON answer as a dictionary."""
    request = Request(url, headers={"Accept": "application/json", **(headers or {})})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except HTTPError as error:  # The service answered, but refused the request
        raise EngineError(_describe(error)) from error


def _describe(error: HTTPError) -> str:
    """Describe a refused request, with the API's own explanation when there is one."""
    try:
        reason = json.load(error)["error"]  # Text from SerpApi, an object from Brave
        reason = reason if isinstance(reason, str) else reason["detail"]
    except (ValueError, KeyError, TypeError, OSError):
        # The answer wasn't JSON, or not in the form we expected. Use the standard explanation of
        # the HTTP status instead, such as "Too Many Requests".
        reason = error.reason
    return f"HTTP {error.code}: {reason}"


def _one_line(error: object, max_length: int = 160) -> str:
    """Shorten an error message so that it fits on the engine's line in the output."""
    # split() without arguments splits on any white space, so this also removes line breaks.
    text = " ".join(str(error).split())
    return text if len(text) <= max_length else text[: max_length - 3] + "..."
