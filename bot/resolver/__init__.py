"""Top-level resolve() orchestration (spec.md §3).

Dispatches on ``detect()``'s classification of the link found in free-form
message text, then picks a strategy:

- ``no_link`` / ``unsupported_link`` -> immediate ``ResolveError``, no network.
- ``full_url`` -> ``parse_full_url()`` directly, no network.
- ``short_link`` -> ``follow_redirect()`` (SSRF-safe hop-by-hop resolution),
  then ``parse_full_url()`` on the final URL. The optional Places Text Search
  fallback (``resolve_via_places``) is attempted ONLY when ``follow_redirect``
  reached a final URL that has no parsable coordinates but does carry a
  free-text place name/address (``ftid`` place links) AND
  ``settings.google_maps_api_key`` is set - never when ``follow_redirect``
  itself already failed (timeout, disallowed host, >5 hops, network
  exception - all already collapsed to ``ResolveError`` by ``follow_redirect``
  and returned here as-is; api.md §1 "Outcome mapping").

``resolve_via_places`` is imported by name (not via a qualified module
reference) so tests can monkeypatch ``bot.resolver.resolve_via_places``
directly, per spec.md §3's sketched contract.
"""

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.detect import detect
from bot.resolver.resolve_api import resolve_via_places
from bot.resolver.shortlink import follow_redirect
from bot.resolver.url_parser import extract_place_query, parse_full_url

__all__ = ["resolve"]


async def resolve(text: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Resolve the first Google Maps link found in ``text`` to a point.

    Never raises: every strategy called here (``follow_redirect``,
    ``parse_full_url``, ``resolve_via_places``) already collapses its own
    failures to ``ResolveError``.
    """
    detected = detect(text)

    if detected.format == "no_link":
        return ResolveError("not_a_link")
    if detected.format == "unsupported_link":
        return ResolveError("unsupported_format")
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
