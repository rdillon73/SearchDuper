"""Fetch results from each search engine."""

import html
import json
import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ddgs import DDGS
from ddgs.engines import ENGINES as DDGS_ENGINES
from ddgs.exceptions import DDGSException

from searchduper.results import Hit, canonical_url

# Searched by default, through the ddgs library. Each engine draws on a different index
# (Google's, Bing's, and Brave's and Mojeek's own), so a link found by several of them is a
# meaningful signal. Yahoo is left out because it serves the same Bing results as DuckDuckGo.
FREE_ENGINES = ("startpage", "duckduckgo", "brave", "mojeek")

# Brave's official API. Brave charges for each request, so it is only used when asked for.
BRAVE_API = "brave-api"
BRAVE_API_URL = "https://api.search.brave.com/res/v1/web/search"
BRAVE_API_KEY_VARIABLE = "BRAVE_API_KEY"
BRAVE_API_PAGE_SIZE = 20  # The most that Brave allows
BRAVE_API_MAX_PAGES = 10  # The most that Brave allows

ENGINES = (*FREE_ENGINES, BRAVE_API)

TIMEOUT_SECONDS = 10
PAUSE_BETWEEN_PAGES_SECONDS = 1.0

Page = list[dict[str, str]]  # Results with the keys "title", "href" and "body"


class EngineError(Exception):
    """An engine could not be searched. The message is shown to the user."""


@dataclass
class EngineReport:
    """What one engine returned, and what went wrong if anything did."""

    engine: str
    hits: list[Hit] = field(default_factory=list)
    problem: str | None = None


def search_engine(engine: str, query: str, limit: int) -> EngineReport:
    """Collect up to `limit` results from one engine, requesting as many pages as needed."""
    report = EngineReport(engine)
    pages = brave_api_pages(query) if engine == BRAVE_API else ddgs_pages(engine, query)
    seen = set()
    received_any = False
    try:
        for page in pages:
            received_any = received_any or bool(page)
            found_new = False
            for item in page:
                key = canonical_url(item["href"])
                if key and key not in seen and len(report.hits) < limit:
                    seen.add(key)
                    found_new = True
                    position = len(report.hits) + 1
                    report.hits.append(Hit(item["title"], item["href"], item["body"], position))
            # Stopping here means the next page is never requested.
            if not found_new or len(report.hits) >= limit:
                break
    except EngineError as error:
        report.problem = _one_line(error)
    except Exception as error:  # One broken engine must not lose the results of the others.
        report.problem = _one_line(f"{type(error).__name__}: {error}")

    if not report.hits and not report.problem:
        report.problem = (
            "returned results without usable links (its pages may have changed)"
            if received_any
            else "found no matches"
        )
    return report


def ddgs_pages(engine: str, query: str) -> Iterator[Page]:
    """Yield pages of results from one of the free engines."""
    # Given an engine it doesn't know or has disabled, ddgs silently searches others instead.
    if engine not in DDGS_ENGINES["text"]:
        raise EngineError("not available in the installed version of ddgs")

    client = DDGS(timeout=TIMEOUT_SECONDS)
    page = 1
    while True:
        try:
            yield client.text(query, backend=engine, page=page, max_results=None)
        except DDGSException as error:
            if "No results found" not in str(error):
                raise EngineError(str(error)) from error
            if page == 1:
                # ddgs reports a refused request the same way as an empty result page.
                raise EngineError(
                    "returned nothing (no matches, or the engine refused the request)"
                ) from error
            return
        page += 1
        time.sleep(PAUSE_BETWEEN_PAGES_SECONDS)


def brave_api_pages(query: str) -> Iterator[Page]:
    """Yield pages of results from Brave's official API. Each page is one paid request."""
    key = os.environ.get(BRAVE_API_KEY_VARIABLE, "").strip()
    if not key:
        raise EngineError(f"needs an API key in the {BRAVE_API_KEY_VARIABLE} environment variable")
    # Python would print a malformed key as part of its own error message.
    if not key.isascii() or not key.isprintable():
        raise EngineError(f"{BRAVE_API_KEY_VARIABLE} doesn't contain a valid key")

    for page in range(BRAVE_API_MAX_PAGES):
        if page > 0:
            time.sleep(PAUSE_BETWEEN_PAGES_SECONDS)
        parameters = {
            "q": query,
            "count": BRAVE_API_PAGE_SIZE,
            "offset": page,  # Counts pages, not results
            "result_filter": "web,query",
            "text_decorations": "false",
        }
        request = Request(
            f"{BRAVE_API_URL}?{urlencode(parameters)}",
            headers={"Accept": "application/json", "X-Subscription-Token": key},
        )
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                data = json.load(response)
        except HTTPError as error:
            raise EngineError(_brave_api_error(error)) from error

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


def _brave_api_error(error: HTTPError) -> str:
    """Describe a refused request, with Brave's own explanation when there is one."""
    message = f"HTTP {error.code}"
    try:
        detail = json.load(error)["error"]["detail"]
    except (ValueError, KeyError, TypeError, OSError):
        detail = error.reason
    return f"{message}: {detail}" if detail else message


def search_all(engines: list[str], query: str, limit: int) -> list[EngineReport]:
    """Query all engines at the same time. Reports come back in the order of `engines`."""
    with ThreadPoolExecutor(max_workers=len(engines)) as executor:
        return list(executor.map(lambda engine: search_engine(engine, query, limit), engines))


def _one_line(error: object, max_length: int = 160) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= max_length else text[: max_length - 3] + "..."
