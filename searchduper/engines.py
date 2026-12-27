"""Fetch results from each search engine, through official search APIs."""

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

# SerpApi searches these engines for us. The value is the parameter each one uses for the query.
SERPAPI_ENGINES = {"google": "q", "bing": "q", "duckduckgo": "q", "yahoo": "p"}
SERPAPI_URL = "https://serpapi.com/search.json"
SERPAPI_KEY_VARIABLE = "SERPAPI_KEY"
SERPAPI_RESULTS_PER_SEARCH = 10  # Typical, but engines can return a few more or fewer

# Brave's official API, which has its own key and charges.
BRAVE_API = "brave-api"
BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"
BRAVE_API_KEY_VARIABLE = "BRAVE_API_KEY"
BRAVE_API_PAGE_SIZE = 20  # The most that Brave allows
BRAVE_API_MAX_PAGES = 10  # The most that Brave allows
BRAVE_API_PAUSE_SECONDS = 1.0

ENGINES = (*SERPAPI_ENGINES, BRAVE_API)

# Yahoo and DuckDuckGo mostly repeat Bing's results, so by default they aren't worth a search.
DEFAULT_ENGINES = ("google", "bing")

TIMEOUT_SECONDS = 60  # SerpApi answers once the engine has, which can take a while

Page = list[dict[str, str]]  # Results with the keys "title", "href" and "body"


class EngineError(Exception):
    """An engine could not be searched. The message is shown to the user."""


@dataclass
class EngineReport:
    """What one engine returned, and what went wrong if anything did."""

    engine: str
    hits: list[Hit] = field(default_factory=list)
    problem: str | None = None


def search_all(engines: list[str], query: str, limit: int) -> list[EngineReport]:
    """Query all engines at the same time. Reports come back in the order of `engines`."""
    with ThreadPoolExecutor(max_workers=len(engines)) as executor:
        return list(executor.map(lambda engine: search_engine(engine, query, limit), engines))


def search_engine(engine: str, query: str, limit: int) -> EngineReport:
    """Collect up to `limit` results from one engine, requesting as many pages as needed."""
    report = EngineReport(engine)
    if engine == BRAVE_API:
        pages = brave_api_pages(query)
    else:
        pages = serpapi_pages(engine, query, serpapi_searches(limit))
    seen = set()
    try:
        for page in pages:
            found_new = False
            for item in page:
                key = canonical_url(item["href"])
                if key and key not in seen and len(report.hits) < limit:
                    seen.add(key)
                    found_new = True
                    position = len(report.hits) + 1
                    report.hits.append(Hit(item["title"], item["href"], item["body"], position))
            # Stopping here means the next page is never requested, or paid for.
            if not found_new or len(report.hits) >= limit:
                break
    except EngineError as error:
        report.problem = _one_line(error)
    except Exception as error:  # One broken engine must not lose the results of the others.
        report.problem = _one_line(f"{type(error).__name__}: {error}")

    if not report.hits and not report.problem:
        report.problem = "found no matches"
    return report


def serpapi_searches(limit: int) -> int:
    """Return the most SerpApi searches that one engine may use to find `limit` results.

    Without this cap, an engine returning 9 results instead of 10 would cost another search.
    """
    return math.ceil(limit / SERPAPI_RESULTS_PER_SEARCH)


def serpapi_pages(engine: str, query: str, max_pages: int) -> Iterator[Page]:
    """Yield pages of results from SerpApi. Each page is one search from the monthly allowance."""
    key = _read_key(SERPAPI_KEY_VARIABLE)
    url = f"{SERPAPI_URL}?{urlencode({'engine': engine, SERPAPI_ENGINES[engine]: query})}"

    for _ in range(max_pages):
        data = _get_json(f"{url}&{urlencode({'api_key': key})}")
        error = data.get("error")
        if error and "hasn't returned any results" not in error:
            raise EngineError(error)
        yield [
            {
                "title": item.get("title") or "",
                "href": item.get("link") or "",
                "body": item.get("snippet") or "",
            }
            for item in data.get("organic_results") or []
        ]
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
            "result_filter": "web,query",
            "text_decorations": "false",
        }
        data = _get_json(f"{BRAVE_API_URL}?{urlencode(parameters)}", {"X-Subscription-Token": key})
        yield [
            {
                "title": html.unescape(item.get("title") or ""),
                "href": item.get("url") or "",
                "body": html.unescape(item.get("description") or ""),
            }
            for item in (data.get("web") or {}).get("results") or []
        ]
        if not (data.get("query") or {}).get("more_results_available"):
            return


def _read_key(variable: str) -> str:
    key = os.environ.get(variable, "").strip()
    if not key:
        raise EngineError(f"needs an API key in the {variable} environment variable (see README)")
    # Python would print a malformed key as part of its own error message.
    if not key.isascii() or not key.isprintable():
        raise EngineError(f"{variable} doesn't contain a valid key")
    return key


def _get_json(url: str, headers: dict[str, str] | None = None) -> dict:
    request = Request(url, headers={"Accept": "application/json", **(headers or {})})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except HTTPError as error:
        raise EngineError(_describe(error)) from error


def _describe(error: HTTPError) -> str:
    """Describe a refused request, with the API's own explanation when there is one."""
    try:
        reason = json.load(error)["error"]  # Text from SerpApi, an object from Brave
        reason = reason if isinstance(reason, str) else reason["detail"]
    except (ValueError, KeyError, TypeError, OSError):
        reason = error.reason
    return f"HTTP {error.code}: {reason}"


def _one_line(error: object, max_length: int = 160) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= max_length else text[: max_length - 3] + "..."
