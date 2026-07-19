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


async def resolve_via_places(
    text_query: str, source_url: str, settings: Settings
) -> ResolvedPoint | ResolveError:
    """Resolve ``text_query`` (a place name/address) to a point via Places Text Search.

    ``source_url`` is only carried through to ``ResolvedPoint.source_url`` (the
    original short link), it is not sent upstream. Never raises: a missing API
    key, empty query, upstream error status, network failure, timeout, or
    unexpected/empty/partial response schema all degrade to
    ``ResolveError("resolve_failed")``. On 401/403 an additional config-warning
    is logged for the bot owner (never the key value itself).
    """
    if not settings.google_maps_api_key or not text_query:
        return _RESOLVE_FAILED

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
            response = await client.post(
                PLACES_SEARCH_TEXT_ENDPOINT,
                json={"textQuery": text_query, "maxResultCount": 1},
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": settings.google_maps_api_key,
                    "X-Goog-FieldMask": _FIELD_MASK,
                },
            )
    except httpx.HTTPError:
        logger.warning("Places searchText request failed (network/timeout)")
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
        place = data["places"][0]
        location = place["location"]
        lat = float(location["latitude"])
        lng = float(location["longitude"])
        title = place.get("displayName", {}).get("text")
        address = place.get("formattedAddress")
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return _RESOLVE_FAILED

    return ResolvedPoint(lat=lat, lng=lng, title=title, address=address, source_url=source_url)
