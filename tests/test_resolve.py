"""Red tests for bot.resolver.resolve (task_005, GTG-003 orchestration).

Covers spec.md section 3 ("bot/resolver/__init__.py") contract for
``resolve(text, settings) -> ResolvedPoint | ResolveError``: dispatch by
``detect()`` format, delegation to ``parse_full_url`` for ``full_url``,
delegation to the real (respx-mocked) ``follow_redirect``/``resolve_via_places``
for ``short_link``, and - the one non-obvious branch in the whole task - that
the Places Text Search fallback is attempted ONLY when ``follow_redirect``
reached a final URL with no parsable coordinates but a usable place name, never
when ``follow_redirect`` itself already failed (timeout / disallowed host / >5
hops / network exception), per api.md §1's "Outcome mapping" table.

Every ``short_link`` test uses the *real* ``follow_redirect``/``resolve_via_places``
implementations through respx-mocked HTTP, never simplified fakes - so these
tests double as an integration check of the whole chain. Where a test needs to
prove "the fallback was/was not attempted" without depending on respx's
host-allowlist side effects, it monkeypatches the ``resolve_via_places`` name in
``bot.resolver``'s own namespace with a call-recording spy - this only works
because ``resolve()`` imports the symbol directly (``from
bot.resolver.resolve_api import resolve_via_places``).

Imports of ``bot.resolver.resolve`` are done lazily inside each test function
(not at module level), matching the pattern in ``tests/test_shortlink.py`` /
``tests/test_resolve_api.py``: while ``bot/resolver/__init__.py`` is still a
one-line TODO stub (no ``resolve`` symbol at all), a module-level import would
turn every test in this file into a single collection error instead of clear,
individual ``ImportError`` failures per test.
"""

import httpx
import pytest
import respx

import bot.resolver as resolver_module
from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.url_parser import parse_full_url

PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret
API_KEY = "test-google-maps-api-key-placeholder"  # nosec - not a real secret

PLACES_SEARCH_TEXT_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"

SHORT_URL = "https://maps.app.goo.gl/abc123"
FINAL_URL_WITH_COORDS = "https://www.google.com/maps/@59.4372,24.7454,17z"
FINAL_URL_NO_COORDS = "https://www.google.com/maps/place/SomeName/"

FALLBACK_SUCCESS_JSON = {
    "places": [
        {
            "location": {"latitude": 1.23, "longitude": 4.56},
            "displayName": {"text": "Some Cafe"},
            "formattedAddress": "1 Example St, Tallinn, Estonia",
        }
    ]
}


def make_settings(**overrides: object) -> Settings:
    """Build a Settings instance directly (alias kwargs), per test_config.py convention."""
    kwargs: dict[str, object] = {"TELEGRAM_BOT_TOKEN": PLACEHOLDER_TOKEN}
    kwargs.update(overrides)
    return Settings(_env_file=None, **kwargs)


def settings_without_key() -> Settings:
    return make_settings(GOOGLE_MAPS_API_KEY=None)


def settings_with_key() -> Settings:
    return make_settings(GOOGLE_MAPS_API_KEY=API_KEY)


def _install_never_call_spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, Settings]]:
    """Replace ``bot.resolver.resolve_via_places`` with a call-recording spy.

    Returns the (empty, growing) list of recorded ``(text_query, source_url,
    settings)`` calls so the caller can assert it stayed empty.
    """
    calls: list[tuple[str, str, Settings]] = []

    async def _spy(text_query: str, source_url: str, settings: Settings) -> ResolveError:
        calls.append((text_query, source_url, settings))
        return ResolveError("resolve_failed")

    monkeypatch.setattr(resolver_module, "resolve_via_places", _spy, raising=False)
    return calls


class TestNoLinkInText:
    """Case 1: detect() == no_link -> ResolveError('not_a_link'), no network touched."""

    @respx.mock
    async def test_returns_not_a_link_without_any_network_call(self) -> None:
        from bot.resolver import resolve

        result = await resolve("just chatting, no links here today", settings_without_key())

        assert result == ResolveError("not_a_link")


class TestUnsupportedLegacyShortLink:
    """Case 2: detect() == unsupported_link (legacy goo.gl/maps/...) -> unsupported_format,
    no network touched."""

    @respx.mock
    async def test_returns_unsupported_format_without_any_network_call(self) -> None:
        from bot.resolver import resolve

        result = await resolve("check this out https://goo.gl/maps/abcDEF123", settings_without_key())

        assert result == ResolveError("unsupported_format")


class TestFullUrlDelegatesToUrlParser:
    """Case 3: detect() == full_url -> delegates straight to parse_full_url(), no network."""

    URL = "https://www.google.com/maps/@59.4372,24.7454,17z"

    @respx.mock
    async def test_result_matches_parse_full_url_directly(self) -> None:
        from bot.resolver import resolve

        expected = parse_full_url(self.URL)
        assert isinstance(expected, ResolvedPoint)  # sanity: fixture URL is actually parsable

        result = await resolve(self.URL, settings_without_key())

        assert result == expected


class TestShortLinkSuccessfulRedirectSkipsFallback:
    """Case 4: short_link, redirect resolves to coordinates directly -> ResolvedPoint,
    resolve_via_places is NEVER called - checked both without and with an API key set."""

    @respx.mock
    async def test_returns_resolved_point_and_skips_fallback_without_api_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_WITH_COORDS}))
        respx.get(FINAL_URL_WITH_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))
        fallback_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert fallback_calls == []

    @respx.mock
    async def test_returns_resolved_point_and_skips_fallback_with_api_key_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_WITH_COORDS}))
        respx.get(FINAL_URL_WITH_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))
        fallback_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)
        assert fallback_calls == [], "resolve_via_places must not be attempted when the redirect already succeeded"


class TestShortLinkNoCoordinatesWithoutApiKey:
    """Case 5: short_link, redirect completes but final URL has no coordinates, no
    API key set -> resolve_failed, resolve_via_places is never called."""

    @respx.mock
    async def test_returns_resolve_failed_without_attempting_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_NO_COORDS}))
        respx.get(FINAL_URL_NO_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))
        fallback_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_without_key())

        assert result == ResolveError("resolve_failed")
        assert fallback_calls == []


class TestShortLinkNoCoordinatesFallbackSucceeds:
    """Case 6: short_link, redirect completes without coordinates but with a place
    name, API key set, Places Text Search fallback succeeds -> ResolvedPoint."""

    @respx.mock
    async def test_returns_resolved_point_from_fallback(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_NO_COORDS}))
        respx.get(FINAL_URL_NO_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(200, json=FALLBACK_SUCCESS_JSON))

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(1.23)
        assert result.lng == pytest.approx(4.56)
        assert result.title == "Some Cafe"
        assert result.address == "1 Example St, Tallinn, Estonia"
        # source_url carried through is the original short link, not the final one.
        assert result.source_url == SHORT_URL

    @respx.mock
    async def test_fallback_is_queried_with_the_place_name_from_the_final_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_NO_COORDS}))
        respx.get(FINAL_URL_NO_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))

        calls: list[tuple[str, str]] = []

        async def _spy(text_query: str, source_url: str, settings: Settings) -> ResolvedPoint:
            calls.append((text_query, source_url))
            return ResolvedPoint(lat=1.23, lng=4.56, title="Some Cafe", address=None, source_url=source_url)

        monkeypatch.setattr(resolver_module, "resolve_via_places", _spy, raising=False)

        from bot.resolver import resolve

        await resolve(SHORT_URL, settings_with_key())

        # Queried by the place name extracted from the final URL, carrying the original short link.
        assert calls == [("SomeName", SHORT_URL)]


class TestShortLinkNoCoordinatesFallbackAlsoFails:
    """Case 7: short_link, redirect completes without coordinates, API key set,
    Places Text Search fallback also fails (e.g. 404) -> resolve_failed."""

    @respx.mock
    async def test_returns_resolve_failed(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": FINAL_URL_NO_COORDS}))
        respx.get(FINAL_URL_NO_COORDS).mock(return_value=httpx.Response(200, text="<html></html>"))
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(return_value=httpx.Response(404, json={"error": "not found"}))

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_with_key())

        assert result == ResolveError("resolve_failed")


class TestRedirectLevelFailureNeverAttemptsFallback:
    """Case 8 (the key design fork, spec.md §3 / api.md §1): when follow_redirect
    itself already returns ResolveError('resolve_failed') - e.g. a timeout or a
    disallowed host on some hop - resolve() must return that failure as-is and
    must NEVER attempt the Places Text Search fallback, even though an API key is
    set. This is the one branch that distinguishes "redirect-level failure"
    from "redirect succeeded but no coordinates" (case 5/6/7 above), and it is
    the whole reason resolve() cannot simply reuse resolve_shortlink()'s
    collapsed return value.
    """

    @respx.mock
    async def test_timeout_on_the_shortlink_hop_does_not_attempt_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        respx.get(SHORT_URL).mock(side_effect=httpx.TimeoutException("timed out"))
        fallback_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_with_key())

        assert result == ResolveError("resolve_failed")
        assert fallback_calls == [], "fallback must not be attempted on a redirect-level failure"

    @respx.mock
    async def test_disallowed_host_redirect_does_not_attempt_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        evil_url = "https://evil.example.com/steal"
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": evil_url}))
        fallback_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_with_key())

        assert result == ResolveError("resolve_failed")
        assert fallback_calls == [], "fallback must not be attempted on a redirect-level failure"
