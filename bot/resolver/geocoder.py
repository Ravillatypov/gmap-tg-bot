"""Geocoder for Apple-only text/address links (format 3, solution I2 seam s9).

RISK (high, `bot/resolver/**`): calls ``search_text()``, which already carries
the whole httpx/secret-handling risk of ``resolve_api.py``; this module has no
network code and no ``try/except`` of its own.
"""

from dataclasses import dataclass
from typing import Protocol

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.resolve_api import search_text


@dataclass(frozen=True)
class GeocodeQuery:
    """Text to geocode, with an optional bias point (no ``source_url`` -
    kept provider-agnostic so a future caller other than Apple-link
    dispatch, e.g. US-4, can reuse the same ``Geocoder`` protocol)."""

    text: str
    bias: tuple[float, float] | None = None


class Geocoder(Protocol):
    async def geocode(self, query: GeocodeQuery) -> ResolvedPoint | ResolveError: ...


class GooglePlacesGeocoder:
    """``Geocoder`` backed by Places Text Search (New). Tags every resolved
    point ``provider="apple"``/``point_source="geocoded"`` - this geocoder is
    wired only into the Apple-link dispatch path (format 3); Google links are
    not routed through it."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def geocode(self, query: GeocodeQuery) -> ResolvedPoint | ResolveError:
        result = await search_text(query.text, "", self._settings, bias=query.bias)
        if isinstance(result, ResolvedPoint):
            result.provider = "apple"
            result.point_source = "geocoded"
        return result  # place_not_found reaches the caller as-is (not folded)


def get_geocoder(settings: Settings) -> Geocoder | None:
    """``None`` when no Places API key is configured. No logging side
    effects - callers that need to warn on a missing key do so themselves."""
    if not settings.google_maps_api_key:
        return None
    return GooglePlacesGeocoder(settings)
