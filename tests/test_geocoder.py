"""Tests for bot.resolver.geocoder and the new bot.resolver.resolve_api.search_text
(task_001, GTG-014, solution I2 seam s9).

Covers:
- ``search_text()``: distinguishes "place_not_found" (Places answered with no
  places) from "resolve_failed" (everything else - auth, network, malformed
  response), and supports an optional ``locationBias`` circle with radius
  5000.0. This is the function ``resolve_via_places()`` (tests/test_resolve_api.py,
  untouched) now wraps.
- ``GooglePlacesGeocoder``: wraps ``search_text()`` behind the ``Geocoder``
  protocol, tagging a resolved point ``provider="apple"``/``point_source="geocoded"``,
  and passing ``place_not_found`` through unchanged (NOT folded into
  ``resolve_failed``, unlike ``resolve_via_places``).
- ``get_geocoder()``: a key-gated factory with no logging side effects.
- ``GeocodeQuery``: frozen, carries only ``text``/``bias`` (no ``source_url``).

RISK (high, `bot/resolver/**`, `GOOGLE_MAPS_API_KEY`): every HTTP-touching test
goes through respx (the real httpx call path, no dubbed-out client), so the
request body/headers asserted here are what actually goes over the wire.
"""

import dataclasses
import json
import logging

import httpx
import pytest
import respx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

PLACES_SEARCH_TEXT_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret
API_KEY = "test-google-maps-api-key-placeholder"  # nosec - not a real secret
SOURCE_URL = "https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi"
TEXT_QUERY = "Rustaveli Ave 12, Tbilisi"
BIAS = (41.7151, 44.8271)

FULL_PLACE_JSON = {
    "places": [
        {
            "location": {"latitude": 59.4372, "longitude": 24.7454},
            "displayName": {"text": "Some Cafe"},
            "formattedAddress": "1 Example St, Tallinn, Estonia",
        }
    ]
}


def _settings_with_key() -> Settings:
    return Settings(TELEGRAM_BOT_TOKEN=PLACEHOLDER_TOKEN, GOOGLE_MAPS_API_KEY=API_KEY, _env_file=None)


def _settings_without_key() -> Settings:
    return Settings(TELEGRAM_BOT_TOKEN=PLACEHOLDER_TOKEN, GOOGLE_MAPS_API_KEY=None, _env_file=None)


# ---------------------------------------------------------------------------
# search_text()
# ---------------------------------------------------------------------------


class TestSearchTextPlaceNotFound:
    """200 with no usable place -> place_not_found (NOT resolve_failed - this
    is exactly the behaviour that distinguishes search_text from
    resolve_via_places, which folds this case back into resolve_failed)."""

    @respx.mock
    async def test_empty_places_list_returns_place_not_found(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json={"places": []}))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("place_not_found")

    @respx.mock
    async def test_no_places_key_in_body_returns_place_not_found(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json={}))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("place_not_found")


class TestSearchTextSuccess:
    @respx.mock
    async def test_full_success_returns_resolved_point_with_source_url(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert result.title == "Some Cafe"
        assert result.address == "1 Example St, Tallinn, Estonia"
        assert result.source_url == SOURCE_URL

    @respx.mock
    async def test_request_carries_text_query_and_the_api_key_in_the_header_only(self):
        route = respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import search_text

        await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert route.called
        request = route.calls.last.request
        assert request.headers["X-Goog-Api-Key"] == API_KEY
        assert API_KEY not in str(request.url)
        assert TEXT_QUERY.encode() in request.content


class TestSearchTextNullDisplayNameStillResolves:
    """POLISH finding (code-review angle A, CONFIRMED): ``displayName: null``
    (key present, JSON null) must not discard already-parsed valid coordinates.
    ``place.get("displayName", {})`` returns ``None`` here (the key IS present,
    so the ``{}`` default never applies), and ``None.get("text")`` used to raise
    ``AttributeError`` - caught by the broad ``except Exception`` - turning a
    perfectly good point into ``resolve_failed``."""

    @respx.mock
    async def test_null_display_name_resolves_with_title_none_not_resolve_failed(self):
        body = {
            "places": [
                {
                    "location": {"latitude": 59.4372, "longitude": 24.7454},
                    "displayName": None,
                    "formattedAddress": "1 Example St, Tallinn, Estonia",
                }
            ]
        }
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=body))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert result.title is None
        assert result.address == "1 Example St, Tallinn, Estonia"


class TestSearchTextLocationBias:
    @respx.mock
    async def test_bias_is_added_to_the_request_body_as_a_circle_with_radius_5000(self):
        route = respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import search_text

        await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key(), bias=BIAS)

        body = json.loads(route.calls.last.request.content)
        assert body["locationBias"] == {
            "circle": {
                "center": {"latitude": BIAS[0], "longitude": BIAS[1]},
                "radius": 5000.0,
            }
        }

    @respx.mock
    async def test_no_bias_means_the_location_bias_key_is_absent_from_the_body(self):
        route = respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import search_text

        await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        body = json.loads(route.calls.last.request.content)
        assert "locationBias" not in body


class TestSearchTextOtherFailuresAreResolveFailed:
    """Everything that is not "200, no places" degrades to resolve_failed -
    same collapsing behaviour that resolve_via_places already has, since this
    body moved out of resolve_via_places unchanged (tests/test_resolve_api.py)."""

    @pytest.mark.parametrize("status_code", [400, 404, 429, 500, 502, 503])
    @respx.mock
    async def test_error_status_returns_resolve_failed(self, status_code):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "x"}))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_timeout_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(side_effect=httpx.TimeoutException("timed out"))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_non_json_body_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(200, content=b"not json at all", headers={"content-type": "text/plain"})
        )

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_partial_schema_missing_longitude_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(200, json={"places": [{"location": {"latitude": 1.0}}]})
        )

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_non_numeric_latitude_returns_resolve_failed_not_raises(self):
        """float("abc") raises ValueError - must be caught, not propagated
        (regression: a prior refactor dropped ValueError from the except tuple)."""
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={"places": [{"location": {"latitude": "abc", "longitude": 24.7454}}]},
            )
        )

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @pytest.mark.parametrize("bad_body", [[], None, "x", {"places": {}}, {"places": 0}, {"places": "x"}])
    @respx.mock
    async def test_non_dict_body_or_malformed_places_type_returns_resolve_failed(self, bad_body):
        """A non-dict JSON body, or a "places" value that is neither
        absent/empty-list nor a proper list, is a malformed/unexpected schema
        (resolve_failed) - not the same as "200, genuinely no places"
        (place_not_found)."""
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=bad_body))

        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @pytest.mark.parametrize("status_code", [401, 403])
    @respx.mock
    async def test_auth_error_returns_resolve_failed_and_logs_warning_without_the_key(self, status_code, caplog):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "denied"}))

        from bot.resolver.resolve_api import search_text

        with caplog.at_level(logging.WARNING):
            result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) >= 1, "expected an extra config-warning log on 401/403"
        for record in caplog.records:
            assert API_KEY not in record.getMessage()

    @respx.mock
    async def test_no_key_returns_resolve_failed_without_any_request(self):
        """No respx route registered: if the guard were missing, respx itself
        raises (AllMockedAssertionError) rather than the test passing on a
        false negative."""
        from bot.resolver.resolve_api import search_text

        result = await search_text(TEXT_QUERY, SOURCE_URL, _settings_without_key())

        assert result == ResolveError("resolve_failed")


# ---------------------------------------------------------------------------
# GeocodeQuery
# ---------------------------------------------------------------------------


class TestGeocodeQuery:
    def test_is_frozen(self):
        from bot.resolver.geocoder import GeocodeQuery

        query = GeocodeQuery(text="Cafe")
        with pytest.raises(dataclasses.FrozenInstanceError):
            query.text = "Other"  # type: ignore[misc]

    def test_has_only_text_and_bias_fields_no_source_url(self):
        from bot.resolver.geocoder import GeocodeQuery

        query = GeocodeQuery(text="Cafe", bias=BIAS)
        field_names = {f.name for f in dataclasses.fields(query)}
        assert field_names == {"text", "bias"}

    def test_bias_defaults_to_none(self):
        from bot.resolver.geocoder import GeocodeQuery

        query = GeocodeQuery(text="Cafe")
        assert query.bias is None


# ---------------------------------------------------------------------------
# GooglePlacesGeocoder
# ---------------------------------------------------------------------------


class TestGooglePlacesGeocoderSuccess:
    @respx.mock
    async def test_success_tags_provider_apple_and_point_source_geocoded(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.geocoder import GeocodeQuery, GooglePlacesGeocoder

        geocoder = GooglePlacesGeocoder(_settings_with_key())
        result = await geocoder.geocode(GeocodeQuery(text=TEXT_QUERY))

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "geocoded"
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)

    @respx.mock
    async def test_bias_from_the_query_reaches_the_request_body(self):
        route = respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.geocoder import GeocodeQuery, GooglePlacesGeocoder

        geocoder = GooglePlacesGeocoder(_settings_with_key())
        await geocoder.geocode(GeocodeQuery(text=TEXT_QUERY, bias=BIAS))

        body = json.loads(route.calls.last.request.content)
        assert body["locationBias"]["circle"]["center"] == {"latitude": BIAS[0], "longitude": BIAS[1]}
        assert body["locationBias"]["circle"]["radius"] == 5000.0


class TestGooglePlacesGeocoderPlaceNotFoundIsNotFoldedIntoResolveFailed:
    """The whole point of GooglePlacesGeocoder calling search_text() directly
    (not resolve_via_places()): place_not_found must reach the caller as-is."""

    @respx.mock
    async def test_empty_places_list_returns_place_not_found(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json={"places": []}))

        from bot.resolver.geocoder import GeocodeQuery, GooglePlacesGeocoder

        geocoder = GooglePlacesGeocoder(_settings_with_key())
        result = await geocoder.geocode(GeocodeQuery(text=TEXT_QUERY))

        assert result == ResolveError("place_not_found")


class TestGooglePlacesGeocoderOtherFailureIsResolveFailed:
    @respx.mock
    async def test_server_error_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(500, json={"error": "x"}))

        from bot.resolver.geocoder import GeocodeQuery, GooglePlacesGeocoder

        geocoder = GooglePlacesGeocoder(_settings_with_key())
        result = await geocoder.geocode(GeocodeQuery(text=TEXT_QUERY))

        assert result == ResolveError("resolve_failed")


# ---------------------------------------------------------------------------
# get_geocoder()
# ---------------------------------------------------------------------------


class TestGetGeocoder:
    def test_without_key_returns_none(self):
        from bot.resolver.geocoder import get_geocoder

        assert get_geocoder(_settings_without_key()) is None

    def test_with_key_returns_a_google_places_geocoder_instance(self):
        from bot.resolver.geocoder import GooglePlacesGeocoder, get_geocoder

        result = get_geocoder(_settings_with_key())

        assert isinstance(result, GooglePlacesGeocoder)

    def test_logs_nothing_either_way(self, caplog):
        from bot.resolver.geocoder import get_geocoder

        with caplog.at_level(logging.DEBUG):
            get_geocoder(_settings_without_key())
            get_geocoder(_settings_with_key())

        assert caplog.records == []
