"""Top-level resolve() orchestration (spec.md §3, solution I2 seam s6).

Dispatches by ``(provider, format)`` as classified by ``detect()``, under a
single overall deadline: the whole call - ``detect()``, any branch, any
``await`` - runs inside ``asyncio.timeout(settings.resolve_deadline)``; a
``TimeoutError`` (whether raised by the timeout itself expiring, or by
something inside the branch) collapses to ``ResolveError("resolve_failed")``
and never propagates.

Branches:

- ``no_link`` / ``unsupported_link`` -> immediate ``ResolveError``, no network,
  regardless of provider.
- ``provider == "google"`` -> ``_resolve_google()``, the pre-GTG-011 body,
  unchanged:
  - ``full_url`` -> ``parse_full_url()`` directly, no network.
  - ``short_link`` -> ``follow_redirect()`` (SSRF-safe hop-by-hop resolution),
    then ``parse_full_url()`` on the final URL. The optional Places Text
    Search fallback (``resolve_via_places``) is attempted ONLY when
    ``follow_redirect`` reached a final URL that has no parsable coordinates
    but does carry a free-text place name/address (``ftid`` place links) AND
    ``settings.google_maps_api_key`` is set - never when ``follow_redirect``
    itself already failed (timeout, disallowed host, >5 hops, network
    exception - all already collapsed to ``ResolveError`` by
    ``follow_redirect`` and returned here as-is; api.md §1 "Outcome mapping").
- ``provider == "apple"``, ``full_url`` -> ``parse_apple_url()`` then
  ``choose_strategy()``: ``"link"``/``"link_weak"`` resolve to a
  ``ResolvedPoint(provider="apple", ...)`` without touching the network;
  ``"place_page"`` (task_001, GTG-013) dispatches to
  ``apple_place_page.lookup()`` - a lookup-stage failure (missing meta,
  network error) collapses to ``ResolveError("resolve_failed")``, not
  ``"unsupported_format"`` (the strategy itself was recognized); ``"geocode"``
  (format 3, task_001, GTG-014) dispatches to ``_resolve_apple_geocode()``:
  with ``settings.google_maps_api_key`` configured, geocodes
  ``geocode_text(parsed)`` (biased by ``parsed.bias``) through the
  ``Geocoder`` from ``get_geocoder()``, tagging the result
  ``point_source="geocoded"``; without a key, logs a WARN (never the key
  value) and degrades to ``ResolveError("unsupported_format")`` - there is no
  coordinateless point to silently fall back to, unlike the Google
  ``ftid``-fallback. ``"unsupported"`` or a parser-level ``ResolveError``
  collapse to ``ResolveError("unsupported_format")``.
- ``provider == "apple"``, ``short_link`` (task_001, GTG-012) ->
  ``_resolve_apple_short_link()``: ``follow_redirect(provider="apple")`` to the
  final ``maps.apple.com`` URL (with a single trailing-dot retry on
  ``detected.raw_url`` if the first attempt fails), then the same
  ``parse_apple_url`` -> ``choose_strategy`` pipeline as ``full_url``, on the
  final URL.
- Any other combination -> ``ResolveError("unsupported_format")`` (defensive
  branch, not a crash).

``resolve_via_places``, ``follow_redirect``, ``parse_apple_url``,
``choose_strategy``, ``lookup`` and ``get_geocoder`` are all imported by name
(not via a qualified module reference) so tests can monkeypatch them directly
on ``bot.resolver``, per spec.md §3's sketched contract.
"""

import asyncio
import logging

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.apple_parser import AppleParse, choose_strategy, geocode_text, parse_apple_url
from bot.resolver.apple_place_page import lookup
from bot.resolver.detect import DetectedLink, detect
from bot.resolver.geocoder import GeocodeQuery, get_geocoder
from bot.resolver.resolve_api import resolve_via_places
from bot.resolver.shortlink import follow_redirect
from bot.resolver.url_parser import extract_place_query, parse_full_url

__all__ = ["resolve"]

logger = logging.getLogger(__name__)


async def resolve(text: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Resolve the first Google or Apple Maps link found in ``text`` to a point.

    Never raises: the whole call runs under ``asyncio.timeout`` and every
    strategy reached from here already collapses its own failures to
    ``ResolveError``.
    """
    try:
        async with asyncio.timeout(settings.resolve_deadline):
            return await _dispatch(text, settings)
    except TimeoutError:
        return ResolveError("resolve_failed")


async def _dispatch(text: str, settings: Settings) -> ResolvedPoint | ResolveError:
    detected = detect(text)

    if detected.format == "no_link":
        return ResolveError("not_a_link")
    if detected.format == "unsupported_link":
        return ResolveError("unsupported_format")

    if detected.provider == "google":
        return await _resolve_google(detected, settings)
    if detected.provider == "apple":
        if detected.format == "full_url":
            return await _resolve_apple_full_url(detected, settings)
        return await _resolve_apple_short_link(detected, settings)

    return ResolveError("unsupported_format")  # defensive: unknown combination


async def _resolve_google(detected: DetectedLink, settings: Settings) -> ResolvedPoint | ResolveError:
    """Google branch, unchanged body from before GTG-011 (spec.md §3)."""
    if detected.format == "full_url":
        return parse_full_url(detected.url)

    # detected.format == "short_link"
    final = await follow_redirect(detected.url, settings)
    if isinstance(final, ResolveError):
        return final  # redirect-level failure -> never attempt the fallback

    result = parse_full_url(final)
    if isinstance(result, ResolvedPoint):
        return result

    if settings.google_maps_api_key:
        text_query = extract_place_query(final)
        if text_query:
            fallback = await resolve_via_places(text_query, detected.url, settings)
            if isinstance(fallback, ResolvedPoint):
                return fallback

    return ResolveError("resolve_failed")


async def _apple_point_from_url(url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Shared tail of the Apple pipeline: parse + choose_strategy on ``url``,
    building a ``ResolvedPoint`` with ``url`` as its source. Used by both
    ``full_url`` (``url`` is the message's own link, no redirect happened) and
    ``short_link`` (``url`` is the post-redirect final URL, task_001).
    """
    parsed = parse_apple_url(url)
    if isinstance(parsed, ResolveError):
        return ResolveError("unsupported_format")

    strategy = choose_strategy(parsed)

    if strategy == "place_page":
        return await lookup(parsed.place_ref, url, settings)

    if strategy == "geocode":
        return await _resolve_apple_geocode(parsed, url, settings)

    if strategy not in ("link", "link_weak"):
        # Only "unsupported" remains here.
        return ResolveError("unsupported_format")

    lat, lng = parsed.coords
    title = parsed.title if parsed.title is not None else parsed.query
    return ResolvedPoint(
        lat=lat,
        lng=lng,
        title=title,
        address=parsed.address,
        source_url=url,
        provider="apple",
        point_source=strategy,
    )


async def _resolve_apple_geocode(parsed: AppleParse, url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Apple geocode strategy (format 3, task_001, GTG-014, solution I2 seam s9).

    No key configured -> WARN (never the key value) + ``ResolveError("unsupported_format")``
    (S-2/A); unlike the Google ``ftid``-fallback, there is no coordinateless
    point to silently degrade to here.
    """
    geocoder = get_geocoder(settings)
    if geocoder is None:
        logger.warning("Apple geocode strategy chosen but GOOGLE_MAPS_API_KEY is not configured")
        return ResolveError("unsupported_format")

    text = geocode_text(parsed)
    if text is None:
        # Defensive: choose_strategy() already guarantees this is not None for "geocode".
        return ResolveError("unsupported_format")

    result = await geocoder.geocode(GeocodeQuery(text=text, bias=parsed.bias))
    if isinstance(result, ResolvedPoint):
        result.source_url = url
        result.provider = "apple"
        result.point_source = "geocoded"
    return result


async def _resolve_apple_full_url(detected: DetectedLink, settings: Settings) -> ResolvedPoint | ResolveError:
    """Apple full_url (format 1, solution I2 seam s6; place_page, task_001)."""
    return await _apple_point_from_url(detected.url, settings)


async def _resolve_apple_short_link(detected: DetectedLink, settings: Settings) -> ResolvedPoint | ResolveError:
    """Apple short_link (format 2, task_001/GTG-012): follow the redirect via
    ``follow_redirect(provider="apple")``, with a single trailing-dot retry
    driven by ``detected.raw_url`` (not HTTP status - spec.md §3 "Repeat of a
    truncated id") when ``detect()``'s punctuation-stripping corrupted the
    short id, then feed the final URL through the same
    ``parse_apple_url`` -> ``choose_strategy`` pipeline as ``full_url``.
    """
    final = await follow_redirect(detected.url, settings, provider="apple")

    retry_url = detected.url + "."
    if isinstance(final, ResolveError) and detected.raw_url is not None and detected.raw_url.startswith(retry_url):
        # Exactly one retry - its result (success or failure) is final.
        final = await follow_redirect(retry_url, settings, provider="apple")

    if isinstance(final, ResolveError):
        return final

    return await _apple_point_from_url(final, settings)
