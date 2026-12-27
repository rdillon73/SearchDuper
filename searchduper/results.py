"""Recognise duplicate links and merge the results of several engines."""

from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit

# Parameters that websites and advertisers add to links to follow visitors around. They don't
# change which page opens, so they are ignored when comparing links. The "utm_" family, such as
# "utm_source", is handled separately in canonical_url().
TRACKING_PARAMETERS = {"fbclid", "gclid", "dclid", "msclkid", "yclid", "mc_cid", "mc_eid", "igshid"}

# The kinds of link we accept, with the port each one uses when the link doesn't mention any.
DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass
class Hit:
    """One result as returned by one engine."""

    title: str
    url: str
    snippet: str  # The short description that engines show below the title
    position: int  # Place in the engine's own list, where 1 is the first result


@dataclass
class MergedResult:
    """One unique link, with its position in each engine that returned it."""

    title: str
    url: str
    snippet: str
    # For example {"google": 2, "bing": 1}. default_factory gives each result its own dictionary;
    # a plain "= {}" would be shared by all of them, so dataclasses don't allow it.
    positions: dict[str, int] = field(default_factory=dict)


def canonical_url(url: str) -> str | None:
    """Return a key that is equal for links to the same page, or None if it isn't a web link.

    The key is only for comparing links: it is not itself a valid URL. For example, these links
    all have the key "example.com/a?id=1":

        https://example.com/a?id=1
        http://www.example.com/a/?id=1&utm_source=newsletter
        https://EXAMPLE.com:443/a?id=1#comments
    """
    # Split the link into its parts:  https://example.com:443/a?id=1#comments
    #                                 scheme  hostname    port path query fragment
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:  # Malformed, such as "http://[bad" or a port that isn't a number
        return None

    # Skip anything that isn't a complete web link, such as "javascript:..." or "/relative".
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
        return None

    # The scheme is left out of the key, so "http" and "https" links match. `hostname` is already
    # in lower case, because capitals make no difference there. They can in the path, so the path
    # is kept as it is.
    host = parts.hostname.removeprefix("www.")
    if port and port != DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"

    # Drop the tracking parameters and sort the others, so that "?a=1&b=2" matches "?b=2&a=1".
    # keep_blank_values keeps parameters without a value, such as "?print=".
    parameters = sorted(
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if name.lower() not in TRACKING_PARAMETERS and not name.lower().startswith("utm_")
    )

    key = host + parts.path.rstrip("/")
    if parameters:
        key += "?" + urlencode(parameters)

    # The fragment is the part after "#". It usually just scrolls to a place in the same page, so
    # it is ignored. Some sites, however, use it to open different pages ("#/page" or "#!page").
    if parts.fragment.startswith(("/", "!")):
        key += "#" + parts.fragment
    return key


def merge(hits_by_engine: dict[str, list[Hit]]) -> list[MergedResult]:
    """Combine the results of all engines into one ranked list without duplicates.

    Links found by more engines come first, because separate engines agreeing on a link is a good
    sign. Links found by the same number of engines are ordered by their average position.
    """
    merged: dict[str, MergedResult] = {}  # The canonical link, and the result it belongs to
    for engine, hits in hits_by_engine.items():
        for hit in hits:
            key = canonical_url(hit.url)
            if key is None:
                continue

            # setdefault() returns the result already stored for this link. If there is none, it
            # stores the new one and returns that.
            result = merged.setdefault(key, MergedResult(hit.title, hit.url, hit.snippet))

            # If the first engine had no title or snippet, use the one from this engine.
            result.title = result.title or hit.title
            result.snippet = result.snippet or hit.snippet

            # If the same engine returned the link twice, keep its first, and so best, position.
            result.positions.setdefault(engine, hit.position)

    # sorted() compares the first value and uses the second one only for ties. It puts low values
    # first, so the minus sign is what brings links with more engines to the top.
    return sorted(
        merged.values(),
        key=lambda r: (-len(r.positions), sum(r.positions.values()) / len(r.positions)),
    )
