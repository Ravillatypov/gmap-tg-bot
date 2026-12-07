"""Tests for bot.resolver.resolve_api.resolve_via_places (GTG-003, updated GTG-00x).

Covers the Google Places Text Search fallback contract from spec.md §2: HTTP POST
to PLACES_SEARCH_TEXT_ENDPOINT with a ``textQuery`` body and the API key in the
``X-Goog-Api-Key`` header (never the query string), response field mapping
(``places[0].location`` -> lat/lng, ``displayName.text`` -> title,
``formattedAddress`` -> address), collapsing every upstream failure mode (empty
result list, missing location, 4xx/5xx status, timeout, network exception,
non-JSON body, partial schema, missing API key, empty query) to
``ResolveError("resolve_failed")`` without ever raising, and an extra
config-warning log (without leaking the key value) on 401/403.

RISK (high, `bot/resolver/**`, `bot/config.py`): GOOGLE_MAPS_API_KEY must never
appear in logs, and must go in the request header, not the URL. Assertions here
check both the warning-without-key on 401/403 and that the key is absent from the
request URL entirely.
"""

import logging

import httpx
import pytest
import respx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

PLACES_SEARCH_TEXT_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret
API_KEY = "test-google-maps-api-key-placeholder"  # nosec - not a real secret
SHORT_URL = "https://maps.app.goo.gl/abc123XYZ"
TEXT_QUERY = "Parque de Merendas do Magoito, Estr. de Santa Maria 124"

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
    return Settings(
        TELEGRAM_BOT_TOKEN=PLACEHOLDER_TOKEN,
        GOOGLE_MAPS_API_KEY=API_KEY,
        _env_file=None,
    )


def _settings_without_key() -> Settings:
    return Settings(
        TELEGRAM_BOT_TOKEN=PLACEHOLDER_TOKEN,
        GOOGLE_MAPS_API_KEY=None,
        _env_file=None,
    )


class TestFullSuccessResponse:
    """Case 1: 200 with a full place maps to a ResolvedPoint carrying the source_url."""

    @respx.mock
    async def test_returns_resolved_point_with_full_mapping(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert result.title == "Some Cafe"
        assert result.address == "1 Example St, Tallinn, Estonia"
        assert result.source_url == SHORT_URL

    @respx.mock
    async def test_request_uses_expected_endpoint_body_and_header_key(self):
        route = respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import resolve_via_places

        await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert route.called
        request = route.calls.last.request
        # Key in the header, never in the URL (secret must not leak into request logs).
        assert request.headers["X-Goog-Api-Key"] == API_KEY
        assert API_KEY not in str(request.url)
        assert TEXT_QUERY.encode() in request.content


class TestPartialSuccessOptionalFieldsMissing:
    """200 with location only (no displayName/formattedAddress) -> None title/address."""

    @respx.mock
    async def test_location_only_returns_resolved_point_with_none_title_and_address(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={"places": [{"location": {"latitude": 1.23, "longitude": 4.56}}]},
            )
        )

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(1.23)
        assert result.lng == pytest.approx(4.56)
        assert result.title is None
        assert result.address is None
        assert result.source_url == SHORT_URL


class TestEmptyOrLocationlessResults:
    """200 but no usable place -> resolve_failed."""

    @respx.mock
    async def test_empty_places_list_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json={"places": []}))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_no_places_key_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json={}))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_place_without_location_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={"places": [{"displayName": {"text": "Some Cafe"}, "formattedAddress": "1 Example St"}]},
            )
        )

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestClientErrorStatuses:
    """Case 3: 400/404 -> resolve_failed, no special handling required."""

    @pytest.mark.parametrize("status_code", [400, 404])
    @respx.mock
    async def test_returns_resolve_failed(self, status_code):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "bad request"}))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestAuthErrorStatuses:
    """Case 4: 401/403 -> resolve_failed + extra config-warning log, key never leaked."""

    @pytest.mark.parametrize("status_code", [401, 403])
    @respx.mock
    async def test_returns_resolve_failed_and_logs_config_warning(self, status_code, caplog):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(status_code, json={"error": {"message": "denied"}})
        )

        from bot.resolver.resolve_api import resolve_via_places

        with caplog.at_level(logging.WARNING):
            result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) >= 1, "expected an extra config-warning log on 401/403"

        combined_text = " ".join(r.getMessage() for r in warning_records).lower()
        assert "config" in combined_text or "key" in combined_text
        for record in caplog.records:
            assert API_KEY not in record.getMessage()


class TestRateLimitAndServerErrorStatuses:
    """Case 5: 429/5xx -> resolve_failed, no additional warning log (unlike 401/403)."""

    @pytest.mark.parametrize("status_code", [429, 500, 502, 503])
    @respx.mock
    async def test_returns_resolve_failed_without_warning_log(self, status_code, caplog):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "server error"}))

        from bot.resolver.resolve_api import resolve_via_places

        with caplog.at_level(logging.WARNING):
            result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warning_records == []


class TestNetworkFailures:
    """Case 6: timeout / network exception -> resolve_failed, function never raises."""

    @respx.mock
    async def test_timeout_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(side_effect=httpx.TimeoutException("timed out"))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_connect_error_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(side_effect=httpx.ConnectError("connection refused"))

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestMissingApiKeyOrQueryGuard:
    """Case 7: defensive guards - no key or empty query -> resolve_failed, no HTTP call.

    No respx route is registered: if a guard is missing and the implementation
    makes the request anyway, respx itself raises (proving the network was never
    touched), rather than the test silently passing on a false negative.
    """

    @respx.mock
    async def test_no_key_returns_resolve_failed_without_request(self):
        from bot.resolver.resolve_api import resolve_via_places

        settings = _settings_without_key()
        assert settings.google_maps_api_key is None

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, settings)

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_empty_query_returns_resolve_failed_without_request(self):
        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places("", SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestMalformedResponseBodyNeverRaises:
    """Edge cases: non-JSON body / partial schema -> resolve_failed, never KeyError/TypeError."""

    @respx.mock
    async def test_non_json_body_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(200, content=b"not json at all", headers={"content-type": "text/plain"})
        )

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_location_missing_longitude_returns_resolve_failed(self):
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(200, json={"places": [{"location": {"latitude": 59.4372}}]})
        )

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_non_numeric_coordinate_returns_resolve_failed_not_raises(self):
        """float("abc") raises ValueError - must degrade to resolve_failed, not
        propagate (regression: a prior refactor dropped ValueError from the
        except tuple in bot.resolver.resolve_api.search_text)."""
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={"places": [{"location": {"latitude": "abc", "longitude": 24.7454}}]},
            )
        )

        from bot.resolver.resolve_api import resolve_via_places

        result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestExceptionFamilySiblingsNeverEscape:
    """Security review round 2 (finding class ``incomplete-error-family-mapping``,
    a repeat of the class already found on round 1 for ``ValueError`` at the
    ``float(location[...])`` site - see
    ``20261206-security-review-must-close-exception-classes-not-instances``):
    every sibling exception in the same three families must degrade to
    ``resolve_failed`` too, not just the one instance a reviewer happened to
    name first. Each case below raises a *different* exception type than the
    one already covered by an existing test, from the same ``except`` clause.
    """

    @respx.mock
    @pytest.mark.parametrize(
        "case",
        [
            "huge_integer_coordinate",  # float(10**400) -> OverflowError, not ValueError
            "deeply_nested_json_body",  # json.loads(...) -> RecursionError, not ValueError
            "nan_in_location_bias",  # httpx encode_json(allow_nan=False) -> ValueError, not httpx.HTTPError
            "lone_surrogate_in_text_query",  # body.encode("utf-8") -> UnicodeEncodeError, not httpx.HTTPError
        ],
    )
    async def test_sibling_exception_returns_resolve_failed(self, case):
        from bot.resolver.resolve_api import resolve_via_places, search_text

        if case == "huge_integer_coordinate":
            respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
                return_value=httpx.Response(
                    200,
                    json={"places": [{"location": {"latitude": 10**400, "longitude": 24.7454}}]},
                )
            )
            result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())
        elif case == "deeply_nested_json_body":
            depth = 20000
            nested_array = ("[" * depth) + ("]" * depth)
            respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
                return_value=httpx.Response(200, content=nested_array.encode(), headers={"content-type": "application/json"})
            )
            result = await resolve_via_places(TEXT_QUERY, SHORT_URL, _settings_with_key())
        elif case == "nan_in_location_bias":
            # No respx route needed: httpx's json= encoding raises before any
            # network I/O is attempted.
            result = await search_text(TEXT_QUERY, SHORT_URL, _settings_with_key(), bias=(float("nan"), 24.7454))
        else:
            # Same guarantee: the surrogate blows up request encoding, not the
            # network layer.
            result = await resolve_via_places("\ud800", SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")
