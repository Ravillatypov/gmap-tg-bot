"""Find and classify the first Google Maps link in free-form message text."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

LinkFormat = Literal["full_url", "short_link", "unsupported_link", "no_link"]


@dataclass
class DetectedLink:
    format: LinkFormat
    url: str | None  # None iff format == "no_link"


_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_TRAILING_PUNCT = ".,;:!?\"')]}"

_SHORT_LINK_HOST = "maps.app.goo.gl"
_LEGACY_SHORT_HOSTS = {"goo.gl"}
_GOOGLE_HOST_RE = re.compile(r"^([a-z0-9-]+\.)*google\.[a-z.]+$", re.IGNORECASE)


def _classify_host(url: str) -> LinkFormat | None:
    """Classify a candidate URL that may or may not be a Maps link.

    Returns None if the URL is not a Maps link at all (caller keeps scanning).
    """
    try:
        parsed = urlsplit(url)
    except ValueError:
        # Malformed candidate (e.g. unclosed IPv6 bracket) — not a link, keep scanning.
        return None
    host = parsed.netloc.lower().split("@")[-1].split(":")[0]
    path = parsed.path

    if host == _SHORT_LINK_HOST:
        return "short_link"
    if host in _LEGACY_SHORT_HOSTS and path.startswith("/maps"):
        return "unsupported_link"  # legacy goo.gl/maps/... — not an MVP-supported format
    if _GOOGLE_HOST_RE.match(host):
        if path.startswith("/maps") or host.startswith("maps."):
            return "full_url"
        return None  # google.* host but not a maps path -> not a maps link
    return None  # unrelated domain entirely


def detect(text: str) -> DetectedLink:
    for match in _URL_RE.finditer(text):
        candidate = match.group(0).rstrip(_TRAILING_PUNCT)
        if not candidate:
            continue
        fmt = _classify_host(candidate)
        if fmt is not None:
            return DetectedLink(format=fmt, url=candidate)
    return DetectedLink(format="no_link", url=None)
