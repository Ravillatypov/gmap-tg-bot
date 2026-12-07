"""Google Places Text Search fallback (spec.md §2, ADR-0001).

RISK (high, `bot/resolver/**`): outbound HTTP to Google's Places API (New) using
``GOOGLE_MAPS_API_KEY``. Only called by ``resolve()`` when the SSRF-safe
follow-redirect strategy (``shortlink.py``) reached a final URL that carries a
place name/address but no parsable coordinates (typical ``ftid`` place links,
whose coordinates live behind the feature id and never appear in any URL).

The API key is sent in the ``X-Goog-Api-Key`` header, never in the query string,
so it cannot leak into httpx's request logs; it must never be logged elsewhere
either (not even on 401/403 config-warnings).
"""

import logging

import httpx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

PLACES_SEARCH_TEXT_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
_FIELD_MASK = "places.location,places.displayName,places.formattedAddress"

logger = logging.getLogger(__name__)

_RESOLVE_FAILED = ResolveError("resolve_failed")
_PLACE_NOT_FOUND = ResolveError("place_not_found")


async def search_text(
    text_query: str,
    source_url: str,
    settings: Settings,
    *,
    bias: tuple[float, float] | None = None,
) -> ResolvedPoint | ResolveError:
    """Resolve ``text_query`` (a place name/address) to a point via Places Text Search.

    ``source_url`` is only carried through to ``ResolvedPoint.source_url`` (the
    original short link), it is not sent upstream. ``bias`` (lat, lng), when
    given, is sent as a ``locationBias`` circle (radius 5000.0) to bias the
    search toward a known area (solution I2 seam s9).

    Never raises. A 200 response with no usable place (missing ``"places"``
    key, or an empty list) degrades to ``ResolveError("place_not_found")`` -
    the request succeeded, but Places genuinely found nothing. Every other
    failure - missing API key, empty query, upstream error status, network
    failure, timeout, a non-dict JSON body, a ``"places"`` value that is
    neither absent/empty nor a list, or an unexpected/partial place schema
    (including non-numeric coordinates) - degrades to
    ``ResolveError("resolve_failed")``. On 401/403 an additional config-warning
    is logged for the bot owner (never the key value itself).
    """
    if not settings.google_maps_api_key or not text_query:
        return _RESOLVE_FAILED

    body: dict[str, object] = {"textQuery": text_query, "maxResultCount": 1}
    if bias is not None:
        body["locationBias"] = {
            "circle": {
                "center": {"latitude": bias[0], "longitude": bias[1]},
                "radius": 5000.0,
            }
        }

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
            response = await client.post(
                PLACES_SEARCH_TEXT_ENDPOINT,
                json=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": settings.google_maps_api_key,
                    "X-Goog-FieldMask": _FIELD_MASK,
                },
            )
    except Exception:
        # Whole "the request itself blew up" family: httpx.HTTPError covers
        # network/timeout, but httpx's own json= encoding (encode_json, called
        # before any network I/O) can also raise ValueError (NaN in locationBias)
        # or UnicodeEncodeError (a lone surrogate in text_query) outside that
        # hierarchy. Static message only - never the exception's own text, it
        # may echo request content.
        logger.warning("Places searchText request failed (network/timeout/encoding)")
        return _RESOLVE_FAILED

    if response.status_code in (401, 403):
        logger.warning(
            "Places searchText returned %s - check GOOGLE_MAPS_API_KEY config",
            response.status_code,
        )
        return _RESOLVE_FAILED

    if response.status_code >= 400:
        return _RESOLVE_FAILED

    try:
        data = response.json()
    except Exception:
        # Covers the whole "can't parse this body" family: json.loads raises
        # ValueError on malformed JSON, but also RecursionError on pathologically
        # deep nesting - neither is a trusted-shape problem, both degrade the same.
        return _RESOLVE_FAILED

    if not isinstance(data, dict):
        return _RESOLVE_FAILED

    places = data.get("places")
    if places is None or places == []:
        return _PLACE_NOT_FOUND
    if not isinstance(places, list):
        return _RESOLVE_FAILED

    try:
        place = places[0]
        location = place["location"]
        lat = float(location["latitude"])
        lng = float(location["longitude"])
        title = (place.get("displayName") or {}).get("text")
        address = place.get("formattedAddress")
    except Exception:
        # Whole "this place schema is unusable" family: besides the enumerated
        # KeyError/TypeError/AttributeError/IndexError on a malformed dict shape,
        # float() also raises OverflowError on a huge numeric string.
        return _RESOLVE_FAILED

    return ResolvedPoint(lat=lat, lng=lng, title=title, address=address, source_url=source_url)


async def resolve_via_places(text_query: str, source_url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Resolve ``text_query`` via ``search_text()``, folding ``place_not_found``
    back into ``resolve_failed`` (prior behaviour kept for the Google
    ``ftid``-fallback caller, which cannot distinguish the two - solution I2
    seam s9's "search_text vs resolve_via_places split" decision).
    """
    result = await search_text(text_query, source_url, settings)
    if result == _PLACE_NOT_FOUND:
        return _RESOLVE_FAILED
    return result
