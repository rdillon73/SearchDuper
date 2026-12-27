"""Recognise duplicate links and merge the results of several engines."""

from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit

TRACKING_PARAMETERS = {"fbclid", "gclid", "dclid", "msclkid", "yclid", "mc_cid", "mc_eid", "igshid"}
DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass
class Hit:
    """One result as returned by one engine."""

    title: str
    url: str
    snippet: str
    position: int


@dataclass
class MergedResult:
    """One unique link, with its position in each engine that returned it."""

    title: str
    url: str
    snippet: str
    positions: dict[str, int] = field(default_factory=dict)


def canonical_url(url: str) -> str | None:
    """Return a key that is equal for links to the same page, or None if it isn't a web link.

    The key is only for comparing links: it is not itself a valid URL.
    """
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
        return None

    host = parts.hostname.removeprefix("www.")
    if port and port != DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"

    parameters = sorted(
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if name.lower() not in TRACKING_PARAMETERS and not name.lower().startswith("utm_")
    )
    key = host + parts.path.rstrip("/")
    if parameters:
        key += "?" + urlencode(parameters)
    # Some sites route pages through the fragment ("#/page" or "#!page"); others only scroll.
    if parts.fragment.startswith(("/", "!")):
        key += "#" + parts.fragment
    return key


def merge(hits_by_engine: dict[str, list[Hit]]) -> list[MergedResult]:
    """Combine duplicates, ranking links found by more engines first, then by average position."""
    merged: dict[str, MergedResult] = {}
    for engine, hits in hits_by_engine.items():
        for hit in hits:
            key = canonical_url(hit.url)
            if key is None:
                continue
            result = merged.setdefault(key, MergedResult(hit.title, hit.url, hit.snippet))
            result.title = result.title or hit.title
            result.snippet = result.snippet or hit.snippet
            result.positions.setdefault(engine, hit.position)

    return sorted(
        merged.values(),
        key=lambda r: (-len(r.positions), sum(r.positions.values()) / len(r.positions)),
    )
