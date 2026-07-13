"""Tests for bot.resolver.resolve_api.resolve_via_api (task_004, GTG-003).

Covers the Google `ResolveMapsUrls` fallback contract from spec.md §2: HTTP GET to
RESOLVE_MAPS_URLS_ENDPOINT with `url`/`key` query params, response field mapping
(``location`` -> lat/lng, ``displayName.text`` -> title, ``formattedAddress`` ->
address), collapsing every upstream failure mode (missing location, 4xx/5xx status,
timeout, network exception, non-JSON body, partial schema, missing API key) to
``ResolveError("resolve_failed")`` without ever raising, and an extra config-warning
log (without leaking the key value) on 401/403.

RISK (high, `bot/resolver/**`, `bot/config.py`): GOOGLE_MAPS_API_KEY must never
appear in logs. Every caplog assertion in this file checks both presence of the
expected warning message and absence of the literal key value.

Imports of ``bot.resolver.resolve_api`` are done lazily inside each test function
(the module is currently a 1-line TODO stub with no ``resolve_via_api`` symbol) so
pytest reports a clear per-test ImportError instead of one collection error hiding
every other test in this file.
"""

import logging

import httpx
import pytest
import respx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

RESOLVE_MAPS_URLS_ENDPOINT = "https://routes.googleapis.com/v1:resolveMapsUrls"
PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret
API_KEY = "test-google-maps-api-key-placeholder"  # nosec - not a real secret
SHORT_URL = "https://maps.app.goo.gl/abc123XYZ"

FULL_PLACE_JSON = {
    "place": {
        "location": {"latitude": 59.4372, "longitude": 24.7454},
        "displayName": {"text": "Some Cafe"},
        "formattedAddress": "1 Example St, Tallinn, Estonia",
    }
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
    """Case 1: 200 with the full documented schema maps to a ResolvedPoint."""

    @respx.mock
    async def test_returns_resolved_point_with_full_mapping(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert result.title == "Some Cafe"
        assert result.address == "1 Example St, Tallinn, Estonia"
        assert result.source_url == SHORT_URL

    @respx.mock
    async def test_request_uses_expected_endpoint_and_params(self):
        route = respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(200, json=FULL_PLACE_JSON))

        from bot.resolver.resolve_api import resolve_via_api

        await resolve_via_api(SHORT_URL, _settings_with_key())

        assert route.called
        request = route.calls.last.request
        assert request.url.params["url"] == SHORT_URL
        assert request.url.params["key"] == API_KEY


class TestPartialSuccessOptionalFieldsMissing:
    """200 with location only (no displayName/formattedAddress) -> None title/address."""

    @respx.mock
    async def test_location_only_returns_resolved_point_with_none_title_and_address(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={"place": {"location": {"latitude": 1.23, "longitude": 4.56}}},
            )
        )

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(1.23)
        assert result.lng == pytest.approx(4.56)
        assert result.title is None
        assert result.address is None
        assert result.source_url == SHORT_URL


class TestSuccessStatusWithoutLocation:
    """Case 2: 200 but ``place`` has no ``location`` -> resolve_failed."""

    @respx.mock
    async def test_no_location_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={
                    "place": {
                        "displayName": {"text": "Some Cafe"},
                        "formattedAddress": "1 Example St",
                    }
                },
            )
        )

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestClientErrorStatuses:
    """Case 3: 400/404 -> resolve_failed, no special handling required."""

    @pytest.mark.parametrize("status_code", [400, 404])
    @respx.mock
    async def test_returns_resolve_failed(self, status_code):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "bad request"}))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestAuthErrorStatuses:
    """Case 4: 401/403 -> resolve_failed + extra config-warning log, key never leaked."""

    @pytest.mark.parametrize("status_code", [401, 403])
    @respx.mock
    async def test_returns_resolve_failed_and_logs_config_warning(self, status_code, caplog):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(
            return_value=httpx.Response(status_code, json={"error": {"message": "denied"}})
        )

        from bot.resolver.resolve_api import resolve_via_api

        with caplog.at_level(logging.WARNING):
            result = await resolve_via_api(SHORT_URL, _settings_with_key())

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
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(status_code, json={"error": "server error"}))

        from bot.resolver.resolve_api import resolve_via_api

        with caplog.at_level(logging.WARNING):
            result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warning_records == []


class TestNetworkFailures:
    """Case 6: timeout / network exception -> resolve_failed, function never raises."""

    @respx.mock
    async def test_timeout_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(side_effect=httpx.TimeoutException("timed out"))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_connect_error_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(side_effect=httpx.ConnectError("connection refused"))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestMissingApiKeyGuard:
    """Case 7: defensive guard - no GOOGLE_MAPS_API_KEY -> resolve_failed, no HTTP call made.

    No respx route is registered for the endpoint here: if the guard is missing and
    the implementation tries to make the request anyway, respx itself raises an
    assertion error (proving the network was never touched), rather than the test
    silently passing on a false negative.
    """

    @respx.mock
    async def test_no_key_returns_resolve_failed_without_request(self):
        from bot.resolver.resolve_api import resolve_via_api

        settings = _settings_without_key()
        assert settings.google_maps_api_key is None

        result = await resolve_via_api(SHORT_URL, settings)

        assert result == ResolveError("resolve_failed")


class TestMalformedResponseBodyNeverRaises:
    """Edge cases: non-JSON body / 200 with a partial schema -> resolve_failed, never KeyError/TypeError."""

    @respx.mock
    async def test_non_json_body_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(
            return_value=httpx.Response(200, content=b"not json at all", headers={"content-type": "text/plain"})
        )

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_empty_json_object_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(200, json={}))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_place_present_but_empty_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(return_value=httpx.Response(200, json={"place": {}}))

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_location_missing_longitude_returns_resolve_failed(self):
        respx.get(RESOLVE_MAPS_URLS_ENDPOINT).mock(
            return_value=httpx.Response(200, json={"place": {"location": {"latitude": 59.4372}}})
        )

        from bot.resolver.resolve_api import resolve_via_api

        result = await resolve_via_api(SHORT_URL, _settings_with_key())

        assert result == ResolveError("resolve_failed")
