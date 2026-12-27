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
    assert canonical_url(url) != canonical_url("https://example.com/a")


def test_parameter_order_does_not_matter():
    assert canonical_url("https://e.com/?a=1&b=2") == canonical_url("https://e.com/?b=2&a=1")


@pytest.mark.parametrize("url", ["", "/relative", "javascript:void(0)", "https://", "http://[bad"])
def test_non_web_links_have_no_key(url):
    assert canonical_url(url) is None


def test_merge_ranks_shared_links_first_then_by_average_position():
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
    assert (merged[0].title, merged[0].snippet) == ("Both", "Text")


def test_links_that_mention_an_engine_are_kept():
    hits = [Hit("Bing vs Brave", "https://climbing.com/a", "", 1)]
    assert len(merge({"brave": hits})) == 1
