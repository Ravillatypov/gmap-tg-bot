"""Apple place-page lookup strategy (spec.md "Contract / Design", solution I2
seam s8 / ADR-0005 stage 3): resolve an id-only Apple Maps reference (``auid``
/ ``place-id``) to a point by fetching the Apple-hosted place page and reading
its OpenGraph meta tags.

Exactly one GET on ``https://maps.apple.com/place``, no cookies, no redirect
following - a 3xx response is itself a failure, its ``Location`` is never
read. The body is read as a capped stream (``MAX_BODY_BYTES``): once that many
bytes have been collected, reading stops and whatever is left on the wire is
never consumed. The request asks for ``identity`` encoding and a response
carrying any other ``Content-Encoding`` is itself a failure - gzip would let
httpx decompress a chunk to far more bytes than the cap is meant to allow
before the cap ever sees it. Apple's OG meta is not a documented contract, so
the tags are found with a tolerant regex (not an HTML parser) that accepts
``property``/``content`` in either order and either quote style; the
extracted ``og:title`` is HTML-entity-unescaped before it becomes
``ResolvedPoint.title``.

Every failure - non-200, any ``httpx.HTTPError``, missing/partial meta, a
non-numeric or out-of-range coordinate, or any other unexpected exception -
collapses to ``ResolveError("resolve_failed")``; this function never raises.
Logs carry only constant strings and the status code - never the request URL,
``place_ref`` values, or any fragment of the response body.
"""

import html
import logging
import re

import httpx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.shortlink import USER_AGENT

logger = logging.getLogger(__name__)

PLACE_PAGE_URL = "https://maps.apple.com/place"
MAX_BODY_BYTES = 262_144

# Local, deliberately-duplicated allowlist (defense in depth at this
# boundary, per the contract) - apple_parser._PLACE_ID_PARAMS is not imported.
_ALLOWED_PARAMS = ("auid", "lsp", "place-id", "_provider")

_RESOLVE_FAILED = ResolveError("resolve_failed")

# Tolerant of attribute order (property/content either way) and quote style
# (single or double) - Apple's OG meta is not a documented contract
# (ADR-0005). No HTML parser: a plain "find a <meta ...> tag, then pull its
# attributes" regex pair.
#
# `[^<>]*` (not `[^>]*`) after the tag-name boundary: on an unterminated
# `<meta` run (no closing `>` anywhere in the body) `\s+[^>]*` backtracks
# quadratically because the whitespace-class and the "not >" class overlap on
# every space character. Excluding `<` too makes each scan stop dead at the
# next `<`, so the match attempt is linear regardless of how the tag ends.
_META_TAG_RE = re.compile(r"<meta\b[^<>]*>", re.IGNORECASE)

# `(?<![\w:-])` before the name: without it, a long `[\w:-]+` run with no
# `=` (e.g. a garbage attribute-less run inside an already-found `<meta
# ...>` tag) makes `finditer` retry the match at every offset *inside* the
# run - each attempt itself scans the remaining run length, so N start
# positions times O(N) per attempt is quadratic. A possessive `[\w:-]++`
# alone does not fix this: it only stops backtracking *within* one match
# attempt, it does not stop `finditer` from starting a fresh attempt at
# every offset - still O(n^2) (measured: n=8_000 -> 0.09s, n=32_000 -> 1.37s,
# the same ~16x-for-4x quadratic ratio as the unfixed regex). The lookbehind
# instead makes nearly every offset inside the run an invalid match start in
# O(1), so there is effectively one scan of the run, not N - linear
# regardless of run length (measured: n=32_000 -> 0.0009s, n=200_000 ->
# 0.0057s).
_ATTR_RE = re.compile(r'(?<![\w:-])([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


def _parse_meta_attrs(tag: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for m in _ATTR_RE.finditer(tag):
        name = m.group(1).lower()
        value = m.group(2) if m.group(2) is not None else m.group(3)
        attrs[name] = value
    return attrs


def _find_meta_content(body: str, prop: str) -> str | None:
    for tag_match in _META_TAG_RE.finditer(body):
        attrs = _parse_meta_attrs(tag_match.group(0))
        if attrs.get("property") == prop:
            return attrs.get("content")
    return None


def _coord(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


async def lookup(place_ref: dict[str, str], source_url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Fetch the Apple-hosted place page for ``place_ref`` and build a point
    from its OG meta. ``source_url`` is carried through unchanged as the
    resulting ``ResolvedPoint.source_url`` - it is the message's own link (or
    the post-redirect final URL for short links), never ``PLACE_PAGE_URL``."""
    try:
        # Filtering (and the None-guard it implies) lives inside the try: this
        # function must never raise, even if the `place_ref is not None`
        # invariant `choose_strategy` currently guarantees ever breaks.
        params = {key: value for key, value in place_ref.items() if key in _ALLOWED_PARAMS}

        async with httpx.AsyncClient(follow_redirects=False, timeout=settings.http_timeout, cookies=None) as client:
            async with client.stream(
                "GET",
                PLACE_PAGE_URL,
                params=params,
                # identity: httpx otherwise negotiates gzip by default and
                # decompresses each raw chunk in full before MAX_BODY_BYTES
                # ever sees it, so the cap stops bounding memory against the
                # thing it is meant to bound it against - the real page is
                # 30-98 KiB uncompressed (ADR-0005), well inside the cap.
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            ) as response:
                if response.status_code != 200:
                    logger.warning("apple_place_page: non-200 status on place page request, status=%d", response.status_code)
                    return _RESOLVE_FAILED

                content_encoding = response.headers.get("content-encoding", "identity")
                if content_encoding.lower() != "identity":
                    logger.warning("apple_place_page: unexpected content-encoding on place page response")
                    return _RESOLVE_FAILED

                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= MAX_BODY_BYTES:
                        break

            raw = b"".join(chunks)[:MAX_BODY_BYTES]
            body = raw.decode("utf-8", errors="replace")

            raw_title = _find_meta_content(body, "og:title")
            title = html.unescape(raw_title) if raw_title is not None else None
            raw_lat = _find_meta_content(body, "place:location:latitude")
            raw_lng = _find_meta_content(body, "place:location:longitude")

            lat = _coord(raw_lat)
            lng = _coord(raw_lng)

            if lat is None or lng is None:
                logger.warning("apple_place_page: missing or non-numeric coordinate meta")
                return _RESOLVE_FAILED

            if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                logger.warning("apple_place_page: coordinate meta out of WGS84 range")
                return _RESOLVE_FAILED

            return ResolvedPoint(
                lat=lat,
                lng=lng,
                title=title,
                address=None,
                source_url=source_url,
                provider="apple",
                point_source="place_page",
            )
    except httpx.HTTPError:
        logger.warning("apple_place_page: HTTP error while fetching place page", exc_info=True)
        return _RESOLVE_FAILED
    except Exception:
        logger.exception("apple_place_page: unexpected error while fetching place page")
        return _RESOLVE_FAILED
