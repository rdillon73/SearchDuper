"""Fetch results from each search engine, through the ddgs library."""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ddgs import DDGS
from ddgs.engines import ENGINES as DDGS_ENGINES
from ddgs.exceptions import DDGSException

from searchduper.results import Hit, canonical_url

# Each engine draws on a different index (Google's, Bing's, and Brave's and Mojeek's own),
# so a link found by several of them is a meaningful signal. Yahoo is left out because it
# serves the same Bing results as DuckDuckGo.
ENGINES = ("startpage", "duckduckgo", "brave", "mojeek")

TIMEOUT_SECONDS = 10
PAUSE_BETWEEN_PAGES_SECONDS = 1.0


@dataclass
class EngineReport:
    """What one engine returned, and what went wrong if anything did."""

    engine: str
    hits: list[Hit] = field(default_factory=list)
    problem: str | None = None


def search_engine(engine: str, query: str, limit: int) -> EngineReport:
    """Collect up to `limit` results from one engine, requesting as many pages as needed."""
    report = EngineReport(engine)

    # Given an engine it doesn't know or has disabled, ddgs silently searches others instead.
    if engine not in DDGS_ENGINES["text"]:
        report.problem = "not available in the installed version of ddgs"
        return report

    seen = set()
    page = 1
    try:
        client = DDGS(timeout=TIMEOUT_SECONDS)
        while len(report.hits) < limit:
            if page > 1:
                time.sleep(PAUSE_BETWEEN_PAGES_SECONDS)
            found_new = False
            for item in client.text(query, backend=engine, page=page, max_results=None):
                key = canonical_url(item["href"])
                if key and key not in seen and len(report.hits) < limit:
                    seen.add(key)
                    found_new = True
                    position = len(report.hits) + 1
                    report.hits.append(Hit(item["title"], item["href"], item["body"], position))
            if not found_new:
                break
            page += 1
    except DDGSException as error:
        if "No results found" not in str(error):
            report.problem = _one_line(error)
        elif not report.hits:
            # ddgs reports a refused request the same way as an empty result page.
            report.problem = "returned nothing (no matches, or the engine refused the request)"
    except Exception as error:  # One broken engine must not lose the results of the others.
        report.problem = _one_line(f"{type(error).__name__}: {error}")

    if not report.hits and not report.problem:
        report.problem = "returned results without usable links (its pages may have changed)"
    return report


def search_all(engines: list[str], query: str, limit: int) -> list[EngineReport]:
    """Query all engines at the same time. Reports come back in the order of `engines`."""
    with ThreadPoolExecutor(max_workers=len(engines)) as executor:
        return list(executor.map(lambda engine: search_engine(engine, query, limit), engines))


def _one_line(error: object, max_length: int = 160) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= max_length else text[: max_length - 3] + "..."
