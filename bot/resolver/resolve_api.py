"""Optional Google ``ResolveMapsUrls`` fallback (spec.md §2, ADR-0001).

RISK (high, `bot/resolver/**`): outbound HTTP to a Google pre-GA endpoint using
``GOOGLE_MAPS_API_KEY``. Only called by ``resolve()`` when the SSRF-safe
follow-redirect strategy (``shortlink.py``) reached a final URL that has no
parsable coordinates. The API key must never be logged (not even on
401/403 config-warnings).
"""

import logging

import httpx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

RESOLVE_MAPS_URLS_ENDPOINT = "https://routes.googleapis.com/v1:resolveMapsUrls"

logger = logging.getLogger(__name__)

_RESOLVE_FAILED = ResolveError("resolve_failed")


async def resolve_via_api(short_url: str, settings: Settings) -> ResolvedPoint | ResolveError:
    """Resolve ``short_url`` via Google's ``ResolveMapsUrls`` endpoint.

    Never raises: any missing API key, upstream error status, network failure,
    timeout, or unexpected/partial response schema degrades to
    ``ResolveError("resolve_failed")``. On 401/403 an additional config-warning
    is logged for the bot owner (never the key value itself).
    """
    if not settings.google_maps_api_key:
        return _RESOLVE_FAILED

    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
            response = await client.get(
                RESOLVE_MAPS_URLS_ENDPOINT,
                params={"url": short_url, "key": settings.google_maps_api_key},
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError:
        logger.warning("ResolveMapsUrls request failed (network/timeout)")
        return _RESOLVE_FAILED

    if response.status_code in (401, 403):
        logger.warning(
            "ResolveMapsUrls returned %s - check GOOGLE_MAPS_API_KEY config",
            response.status_code,
        )
        return _RESOLVE_FAILED

    if response.status_code >= 400:
        return _RESOLVE_FAILED

    try:
        data = response.json()
        place = data["place"]
        location = place["location"]
        lat = float(location["latitude"])
        lng = float(location["longitude"])
        title = place.get("displayName", {}).get("text")
        address = place.get("formattedAddress")
    except (ValueError, KeyError, TypeError, AttributeError):
        return _RESOLVE_FAILED

    return ResolvedPoint(lat=lat, lng=lng, title=title, address=address, source_url=short_url)
