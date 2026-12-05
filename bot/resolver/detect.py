"""Find and classify the first Google or Apple Maps link in free-form message text."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from bot.models import Provider

LinkFormat = Literal["full_url", "short_link", "unsupported_link", "no_link"]


@dataclass
class DetectedLink:
    format: LinkFormat
    url: str | None  # None iff format == "no_link"
    provider: Provider | None = None  # None iff format == "no_link"
    raw_url: str | None = None


_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_TRAILING_PUNCT = ".,;:!?\"')]}"

_SHORT_LINK_HOST = "maps.app.goo.gl"
_LEGACY_SHORT_HOSTS = {"goo.gl"}
_GOOGLE_HOST_RE = re.compile(r"^([a-z0-9-]+\.)*google\.[a-z.]+$", re.IGNORECASE)

_APPLE_SHORT_HOST = "maps.apple"
_APPLE_FULL_HOST = "maps.apple.com"
_APPLE_SHORT_ID_RE = re.compile(r"/p/[A-Za-z0-9._~-]{6,}")
_APPLE_UNSUPPORTED_PREFIXES = ("/guides", "/look-around", "/imagecollection")


def _classify_google_host(host: str, path: str) -> LinkFormat | None:
    """Classify a host/path pair as a Google Maps link, or None if unrelated."""
    if host == _SHORT_LINK_HOST:
        return "short_link"
    if host in _LEGACY_SHORT_HOSTS and path.startswith("/maps"):
        return "unsupported_link"  # legacy goo.gl/maps/... — not an MVP-supported format
    if _GOOGLE_HOST_RE.match(host):
        if path.startswith("/maps") or host.startswith("maps."):
            return "full_url"
        return None  # google.* host but not a maps path -> not a maps link
    return None  # unrelated domain entirely


def _classify_apple_host(host: str, path: str) -> LinkFormat | None:
    """Classify a host/path pair as an Apple Maps link, or None if unrelated."""
    if host == _APPLE_SHORT_HOST:
        if _APPLE_SHORT_ID_RE.fullmatch(path):
            return "short_link"
        return "unsupported_link"
    if host == _APPLE_FULL_HOST:
        if path.startswith(_APPLE_UNSUPPORTED_PREFIXES):
            return "unsupported_link"
        return "full_url"
    return None  # unrelated apple.* domain or an unrelated subdomain


def _classify_host(url: str) -> tuple[LinkFormat, Provider] | None:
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

    google_fmt = _classify_google_host(host, path)
    if google_fmt is not None:
        return google_fmt, "google"
    apple_fmt = _classify_apple_host(host, path)
    if apple_fmt is not None:
        return apple_fmt, "apple"
    return None


def detect(text: str) -> DetectedLink:
    for match in _URL_RE.finditer(text):
        raw_candidate = match.group(0)
        candidate = raw_candidate.rstrip(_TRAILING_PUNCT)
        if not candidate:
            continue
        classified = _classify_host(candidate)
        if classified is not None:
            fmt, provider = classified
            raw_url = raw_candidate if raw_candidate != candidate else None
            return DetectedLink(format=fmt, url=candidate, provider=provider, raw_url=raw_url)
    return DetectedLink(format="no_link", url=None)
