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
  ``"unsupported"``, a parser-level ``ResolveError``, or a not-yet-implemented
  strategy (``"place_page"``, ``"geocode"`` - GTG-013/014) all collapse to
  ``ResolveError("unsupported_format")``.
- ``provider == "apple"``, ``short_link`` (GTG-012, not yet implemented) ->
  ``ResolveError("unsupported_format")``, no network.
- Any other combination -> ``ResolveError("unsupported_format")`` (defensive
  branch, not a crash).

``resolve_via_places``, ``follow_redirect``, ``parse_apple_url`` and
``choose_strategy`` are all imported by name (not via a qualified module
reference) so tests can monkeypatch them directly on ``bot.resolver``, per
spec.md §3's sketched contract.
"""

import asyncio

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.apple_parser import choose_strategy, parse_apple_url
from bot.resolver.detect import DetectedLink, detect
from bot.resolver.resolve_api import resolve_via_places
from bot.resolver.shortlink import follow_redirect
from bot.resolver.url_parser import extract_place_query, parse_full_url

__all__ = ["resolve"]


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
            return _resolve_apple_full_url(detected)
        return ResolveError("unsupported_format")  # short_link, GTG-012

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


def _resolve_apple_full_url(detected: DetectedLink) -> ResolvedPoint | ResolveError:
    """Apple full_url (format 1, solution I2 seam s6): no network involved."""
    parsed = parse_apple_url(detected.url)
    if isinstance(parsed, ResolveError):
        return ResolveError("unsupported_format")

    strategy = choose_strategy(parsed)
    if strategy not in ("link", "link_weak"):
        # "unsupported", or not-yet-implemented "place_page"/"geocode" (GTG-013/014).
        return ResolveError("unsupported_format")

    lat, lng = parsed.coords
    title = parsed.title if parsed.title is not None else parsed.query
    return ResolvedPoint(
        lat=lat,
        lng=lng,
        title=title,
        address=parsed.address,
        source_url=detected.url,
        provider="apple",
        point_source=strategy,
    )
