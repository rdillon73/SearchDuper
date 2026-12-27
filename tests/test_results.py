"""Tests for recognising duplicates and ranking results, from results.py."""

import pytest

from searchduper.results import Hit, canonical_url, merge


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a",
        "http://example.com/a",
        "https://www.example.com/a/",
        "https://EXAMPLE.com:443/a",
        "https://example.com/a#top",
        "https://example.com/a?utm_source=x&gclid=1",
    ],
)
def test_links_to_the_same_page_share_a_key(url):
    """Each link differs from https://example.com/a in a way that doesn't matter."""
    assert canonical_url(url) == canonical_url("https://example.com/a")


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/A",
        "https://example.com/a?id=1",
        "https://example.com:8080/a",
        "https://docs.example.com/a",
        "https://example.com/a#/settings",
    ],
)
def test_links_to_different_pages_have_different_keys(url):
    """Each link differs from https://example.com/a in a way that can open another page."""
    assert canonical_url(url) != canonical_url("https://example.com/a")


def test_parameter_order_does_not_matter():
    """Websites read parameters by name, so their order makes no difference."""
    assert canonical_url("https://e.com/?a=1&b=2") == canonical_url("https://e.com/?b=2&a=1")


@pytest.mark.parametrize("url", ["", "/relative", "javascript:void(0)", "https://", "http://[bad"])
def test_non_web_links_have_no_key(url):
    """Anything that isn't a complete http or https link is ignored, without an error."""
    assert canonical_url(url) is None


def test_merge_ranks_shared_links_first_then_by_average_position():
    """A link found by both engines wins, even with worse positions than the others."""
    merged = merge(
        {
            "brave": [Hit("Only", "https://only.com", "", 1), Hit("", "https://both.com/", "", 2)],
            "mojeek": [
                Hit("Other", "https://other.com", "", 2),
                Hit("Both", "http://www.both.com", "Text", 9),
            ],
        }
    )

    assert [r.url for r in merged] == ["https://both.com/", "https://only.com", "https://other.com"]
    assert merged[0].positions == {"brave": 2, "mojeek": 9}
    # The first engine gave no title or snippet, so they come from the second one.
    assert (merged[0].title, merged[0].snippet) == ("Both", "Text")


def test_links_that_mention_an_engine_are_kept():
    """The original script dropped results like this one: "climbing.com" contains "bing.com"."""
    hits = [Hit("Bing vs Brave", "https://climbing.com/a", "", 1)]
    assert len(merge({"brave": hits})) == 1
