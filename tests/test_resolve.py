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

import asyncio
import logging
import time

import httpx
import pytest
import respx

import bot.resolver as resolver_module
from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError
from bot.resolver.apple_parser import AppleParse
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


# ---------------------------------------------------------------------------
# GTG-011: dispatcher by (provider, format) + overall RESOLVE_DEADLINE
# ---------------------------------------------------------------------------

APPLE_LL = (41.7151, 44.8271)


def _install_follow_redirect_spy(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace ``bot.resolver.follow_redirect`` with a recorder; any call is a test failure signal."""
    calls: list[str] = []

    async def _spy(url: str, settings: Settings) -> ResolveError:
        calls.append(url)
        return ResolveError("resolve_failed")

    monkeypatch.setattr(resolver_module, "follow_redirect", _spy)
    return calls


class TestResolveDeadline:
    """The whole resolve() path runs under asyncio.timeout(settings.resolve_deadline);
    a timeout collapses to ResolveError('resolve_failed') and never propagates."""

    @respx.mock
    async def test_slow_google_short_link_hits_deadline_and_returns_resolve_failed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _slow_follow_redirect(url: str, settings: Settings) -> str:
            await asyncio.sleep(1)
            # Would be a perfectly valid point if the deadline did not cut the call short.
            return FINAL_URL_WITH_COORDS

        monkeypatch.setattr(resolver_module, "follow_redirect", _slow_follow_redirect)

        from bot.resolver import resolve

        started = time.monotonic()
        result = await resolve(SHORT_URL, make_settings(RESOLVE_DEADLINE=0.05))
        elapsed = time.monotonic() - started

        assert result == ResolveError("resolve_failed")
        assert elapsed < 0.6, "resolve() must be cut off by the deadline, not wait for the slow call"

    @respx.mock
    async def test_fast_google_short_link_within_deadline_is_unaffected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _fast_follow_redirect(url: str, settings: Settings) -> str:
            await asyncio.sleep(0)
            return FINAL_URL_WITH_COORDS

        monkeypatch.setattr(resolver_module, "follow_redirect", _fast_follow_redirect)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, make_settings(RESOLVE_DEADLINE=5))

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)

    @respx.mock
    async def test_timeout_error_raised_inside_the_branch_maps_to_resolve_failed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _raising_follow_redirect(url: str, settings: Settings) -> str:
            raise TimeoutError

        monkeypatch.setattr(resolver_module, "follow_redirect", _raising_follow_redirect)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, settings_without_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_slow_places_fallback_hits_deadline_and_returns_resolve_failed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _redirect_to_no_coords(url: str, settings: Settings) -> str:
            return FINAL_URL_NO_COORDS

        async def _slow_places(text_query: str, source_url: str, settings: Settings) -> ResolvedPoint:
            await asyncio.sleep(1)
            return ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url=source_url)

        monkeypatch.setattr(resolver_module, "follow_redirect", _redirect_to_no_coords)
        monkeypatch.setattr(resolver_module, "resolve_via_places", _slow_places)

        from bot.resolver import resolve

        result = await resolve(SHORT_URL, make_settings(GOOGLE_MAPS_API_KEY=API_KEY, RESOLVE_DEADLINE=0.05))

        assert result == ResolveError("resolve_failed")


class TestAppleFullUrlLink:
    """Apple full_url with strong coordinates -> ResolvedPoint(provider='apple', point_source='link'), no network."""

    @respx.mock
    async def test_ll_and_q_name_gives_venue_titled_with_q(self) -> None:
        from bot.resolver import resolve

        url = "https://maps.apple.com/?ll=41.7151,44.8271&q=Cafe"

        result = await resolve(url, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(APPLE_LL[0])
        assert result.lng == pytest.approx(APPLE_LL[1])
        assert result.title == "Cafe"
        assert result.provider == "apple"
        assert result.point_source == "link"
        assert result.source_url == url

    @respx.mock
    async def test_ll_with_name_and_address_keeps_both(self) -> None:
        from bot.resolver import resolve

        url = "https://maps.apple.com/?ll=41.7151,44.8271&name=X&address=Y"

        result = await resolve(url, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.title == "X"
        assert result.address == "Y"
        assert result.provider == "apple"
        assert result.point_source == "link"
        assert result.source_url == url

    @respx.mock
    async def test_name_param_wins_over_q_for_title(self) -> None:
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271&name=Named&q=Other", settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.title == "Named"

    @respx.mock
    async def test_ll_with_address_still_resolves_as_link_not_geocode(self) -> None:
        """Strategy 'link' has priority over 'geocode' when both strong coords and address are present."""
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271&address=Rustaveli+Ave", settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.point_source == "link"
        assert result.address == "Rustaveli Ave"

    @respx.mock
    async def test_coordinates_only_link_has_no_title_or_address(self) -> None:
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.title is None
        assert result.address is None
        assert result.point_source == "link"

    @respx.mock
    async def test_q_holding_coordinates_resolves_without_using_them_as_title(self) -> None:
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?q=41.7151,44.8271", settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(APPLE_LL[0])
        assert result.lng == pytest.approx(APPLE_LL[1])
        assert result.title is None
        assert result.point_source == "link"

    @respx.mock
    async def test_link_resolution_does_not_touch_network_or_google_pipeline(self, monkeypatch: pytest.MonkeyPatch) -> None:
        redirect_calls = _install_follow_redirect_spy(monkeypatch)
        places_calls = _install_never_call_spy(monkeypatch)

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271&q=Cafe", settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert redirect_calls == []
        assert places_calls == []


class TestAppleFullUrlLinkWeak:
    """Apple full_url with only a weak hint (sll) -> point_source='link_weak'."""

    @respx.mock
    async def test_sll_only_gives_link_weak_point(self) -> None:
        from bot.resolver import resolve

        url = "https://maps.apple.com/?sll=41.7151,44.8271"

        result = await resolve(url, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(APPLE_LL[0])
        assert result.lng == pytest.approx(APPLE_LL[1])
        assert result.provider == "apple"
        assert result.point_source == "link_weak"
        assert result.source_url == url


class TestAppleFullUrlPlacePage:
    """Apple full_url whose place_ref carries an id (auid) -> dispatches to
    apple_place_page.lookup() for the place_page strategy (task_001, GTG-013).
    A failure at the lookup stage (missing meta, network error) must still
    collapse to resolve_failed, not unsupported_format - the strategy itself
    was recognized, only the network step failed."""

    URL = "https://maps.apple.com/place?auid=12345678901234567"
    PLACE_PAGE_URL = "https://maps.apple.com/place"
    PAGE_HTML = (
        '<html><head>'
        '<meta property="og:title" content="Cafe Riviera">'
        '<meta property="place:location:latitude" content="41.7151">'
        '<meta property="place:location:longitude" content="44.8271">'
        "</head></html>"
    )

    @respx.mock
    async def test_auid_only_full_url_resolves_via_place_page_lookup(self) -> None:
        respx.get(self.PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=self.PAGE_HTML))

        from bot.resolver import resolve

        result = await resolve(self.URL, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "place_page"
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Cafe Riviera"
        assert result.source_url == self.URL

    @respx.mock
    async def test_missing_meta_is_resolve_failed_not_unsupported_format(self) -> None:
        respx.get(self.PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text="<html><head></head></html>"))

        from bot.resolver import resolve

        result = await resolve(self.URL, settings_without_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_network_error_is_resolve_failed_not_unsupported_format(self) -> None:
        respx.get(self.PLACE_PAGE_URL).mock(side_effect=httpx.ConnectError("connection refused"))

        from bot.resolver import resolve

        result = await resolve(self.URL, settings_without_key())

        assert result == ResolveError("resolve_failed")


class TestAppleFullUrlUnsupportedOrNotYetImplemented:
    """unsupported / parser error / place_page / geocode all collapse to unsupported_format (no crash)."""

    @respx.mock
    @pytest.mark.parametrize(
        "url",
        [
            "https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi",  # geocode: not implemented until GTG-014
            "https://maps.apple.com/?q=Cafe",  # geocode via query text
            "https://maps.apple.com/?ll=95.0,10.0&name=X",  # out-of-range coords + title only: no usable data
            "https://maps.apple.com/?t=m",  # nothing usable at all
            "https://maps.apple.com/",  # bare host
        ],
    )
    async def test_returns_unsupported_format(self, url: str) -> None:
        from bot.resolver import resolve

        result = await resolve(url, settings_without_key())

        assert result == ResolveError("unsupported_format")

    @respx.mock
    async def test_out_of_range_strong_coordinates_are_not_resolved_as_link(self) -> None:
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=95.0,10.0", settings_without_key())

        assert result == ResolveError("unsupported_format")

    @respx.mock
    async def test_parser_error_maps_to_unsupported_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(resolver_module, "parse_apple_url", lambda url: ResolveError("resolve_failed"))

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")

    @respx.mock
    async def test_unsupported_strategy_maps_to_unsupported_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """choose_strategy is imported by name and consulted: 'unsupported' wins even if coords parsed."""
        monkeypatch.setattr(resolver_module, "choose_strategy", lambda p: "unsupported")

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")

    @respx.mock
    @pytest.mark.parametrize("strategy", ["geocode"])
    async def test_not_yet_implemented_strategies_map_to_unsupported_format(
        self, monkeypatch: pytest.MonkeyPatch, strategy: str
    ) -> None:
        seen: list[AppleParse] = []

        def _choose(p: AppleParse) -> str:
            seen.append(p)
            return strategy

        monkeypatch.setattr(resolver_module, "choose_strategy", _choose)

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")
        assert len(seen) == 1, "choose_strategy must be consulted with the parsed AppleParse"

    @respx.mock
    async def test_unsupported_apple_path_is_unsupported_format(self) -> None:
        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/guides?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")


class TestAppleShortLinkRedirectResolvesToAVenue:
    """Apple short_link (task_001, GTG-012): the dispatcher's short_link branch
    now actually follows the redirect (provider="apple") and feeds the final
    URL through the same parse_apple_url -> choose_strategy pipeline as
    full_url (spec.md "Contract and design" section 2). Supersedes the former
    TestAppleShortLinkNotYetSupported, which fixed the temporary
    unsupported_format-without-network stub this task replaces."""

    SHORT = "https://maps.apple/p/AbCdEf123456"
    FINAL_STRONG = "https://maps.apple.com/place?coordinate=52.47,13.4&name=Cafe"

    @respx.mock
    async def test_strong_coordinate_redirect_gives_a_link_point_with_the_final_url_as_source(self) -> None:
        respx.get(self.SHORT).mock(return_value=httpx.Response(301, headers={"Location": self.FINAL_STRONG}))
        # maps.apple.com is intentionally left unmocked: follow_redirect must not GET it.

        from bot.resolver import resolve

        result = await resolve(self.SHORT, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "link"
        assert result.lat == pytest.approx(52.47)
        assert result.lng == pytest.approx(13.4)
        assert result.title == "Cafe"
        assert result.source_url == self.FINAL_STRONG

    @respx.mock
    async def test_weak_sll_redirect_gives_a_link_weak_point(self) -> None:
        final = "https://maps.apple.com/place?sll=41.7151,44.8271"
        respx.get(self.SHORT).mock(return_value=httpx.Response(301, headers={"Location": final}))

        from bot.resolver import resolve

        result = await resolve(self.SHORT, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "link_weak"
        assert result.source_url == final

    @respx.mock
    async def test_final_url_with_only_a_place_id_resolves_via_place_page_lookup(self) -> None:
        """Full round-trip (task_001): the redirect lands on an id-only
        maps.apple.com/place URL, which choose_strategy maps to "place_page",
        which dispatches to a (respx-mocked) apple_place_page.lookup() call -
        the same source_url pattern already established for link/link_weak in
        this class, now carried through the network-backed strategy too."""
        final = "https://maps.apple.com/place?auid=12345678901234567"
        respx.get(self.SHORT).mock(return_value=httpx.Response(301, headers={"Location": final}))
        respx.get("https://maps.apple.com/place").mock(
            return_value=httpx.Response(
                200,
                text=(
                    '<html><head>'
                    '<meta property="og:title" content="Cafe Riviera">'
                    '<meta property="place:location:latitude" content="41.7151">'
                    '<meta property="place:location:longitude" content="44.8271">'
                    "</head></html>"
                ),
            )
        )

        from bot.resolver import resolve

        result = await resolve(self.SHORT, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "place_page"
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Cafe Riviera"
        assert result.source_url == final


class TestAppleShortLinkRedirectFailureWithoutTrailingDot:
    """No raw_url (detect()'s rstrip did not touch the id) -> exactly one
    request is made, and the trailing-dot retry route is never contacted."""

    SHORT = "https://maps.apple/p/AbCdEf123456"

    @respx.mock
    async def test_redirect_failure_returns_resolve_failed_with_a_single_request(self) -> None:
        failing_route = respx.get(self.SHORT).mock(return_value=httpx.Response(404, text="not found"))
        retry_route = respx.get(self.SHORT + ".").mock(
            return_value=httpx.Response(301, headers={"Location": "https://maps.apple.com/place?coordinate=1.0,2.0"})
        )

        from bot.resolver import resolve

        result = await resolve(self.SHORT, settings_without_key())

        assert result == ResolveError("resolve_failed")
        assert failing_route.call_count == 1
        assert retry_route.call_count == 0, "no raw_url -> the trailing-dot retry must never fire"

    @respx.mock
    async def test_raw_url_trimmed_by_a_non_dot_character_never_retries(self) -> None:
        """detect()'s rstrip() can strip punctuation other than ".' (comma,
        closing paren, etc.) into raw_url too. The retry guard is
        ``raw_url.startswith(url + ".")`` specifically - not just "raw_url is
        not None" - so a trailing comma must not trigger a retry on
        ``url + "."``, a URL that was never actually in the message."""
        url = self.SHORT
        text = f"see {url}, ok"
        first_route = respx.get(url).mock(return_value=httpx.Response(404, text="not found"))
        retry_route = respx.get(url + ".").mock(
            return_value=httpx.Response(301, headers={"Location": "https://maps.apple.com/place?coordinate=1.0,2.0"})
        )

        from bot.resolver import resolve

        result = await resolve(text, settings_without_key())

        assert result == ResolveError("resolve_failed")
        assert first_route.call_count == 1
        assert retry_route.call_count == 0, "trailing comma, not a dot, must never trigger the trailing-dot retry"


class TestAppleShortLinkTrailingDotRetry:
    """detect() strips a trailing '.' id-punctuation character into raw_url;
    resolve() must retry exactly once on url + "." when the first attempt
    fails (spec.md §3; lesson 20260722-retry-loop-mock-must-model-replay: two
    independent respx routes on two different URLs, not one disjoint happy
    path reused for both requests)."""

    URL_WITHOUT_DOT = "https://maps.apple/p/AbCdEf"
    URL_WITH_DOT = "https://maps.apple/p/AbCdEf."
    TEXT = f"check this out: {URL_WITH_DOT} thanks"
    FINAL_STRONG = "https://maps.apple.com/place?coordinate=52.47,13.4&name=Cafe"

    @respx.mock
    async def test_retry_succeeds_after_the_first_attempt_is_404(self) -> None:
        first_route = respx.get(self.URL_WITHOUT_DOT).mock(return_value=httpx.Response(404, text="not found"))
        retry_route = respx.get(self.URL_WITH_DOT).mock(
            return_value=httpx.Response(301, headers={"Location": self.FINAL_STRONG})
        )

        from bot.resolver import resolve

        result = await resolve(self.TEXT, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "link"
        assert result.source_url == self.FINAL_STRONG
        assert first_route.call_count == 1
        assert retry_route.call_count == 1

    @respx.mock
    async def test_retry_also_failing_returns_resolve_failed_with_exactly_two_requests(self) -> None:
        first_route = respx.get(self.URL_WITHOUT_DOT).mock(return_value=httpx.Response(404, text="not found"))
        retry_route = respx.get(self.URL_WITH_DOT).mock(return_value=httpx.Response(404, text="still not found"))

        from bot.resolver import resolve

        result = await resolve(self.TEXT, settings_without_key())

        assert result == ResolveError("resolve_failed")
        assert first_route.call_count == 1
        assert retry_route.call_count == 1

    @respx.mock
    async def test_no_retry_when_the_first_attempt_already_succeeds(self) -> None:
        first_route = respx.get(self.URL_WITHOUT_DOT).mock(
            return_value=httpx.Response(301, headers={"Location": self.FINAL_STRONG})
        )
        retry_route = respx.get(self.URL_WITH_DOT).mock(
            return_value=httpx.Response(301, headers={"Location": self.FINAL_STRONG})
        )

        from bot.resolver import resolve

        result = await resolve(self.TEXT, settings_without_key())

        assert isinstance(result, ResolvedPoint)
        assert first_route.call_count == 1
        assert retry_route.call_count == 0, "first attempt already succeeded -> no trailing-dot retry"


class TestResolveNeverRaises:
    @respx.mock
    @pytest.mark.parametrize(
        "text",
        [
            "no link at all",
            "https://goo.gl/maps/abcDEF123",
            "https://maps.apple.com/?ll=41.7151,44.8271&q=Cafe",
            "https://maps.apple.com/?auid=12345678901234567",
            "https://maps.apple/p/AbCdEf123456",
            "https://maps.apple/whatever",
        ],
    )
    async def test_returns_result_or_error_for_every_input_kind(self, text: str) -> None:
        from bot.resolver import resolve

        result = await resolve(text, settings_without_key())

        assert isinstance(result, ResolvedPoint | ResolveError)


# ---------------------------------------------------------------------------
# GTG-014 (task_001): Apple geocode strategy (format 3) - address/text-query-only
# Apple links, dispatched through a new ``_resolve_apple_geocode`` helper in
# ``_apple_point_from_url``. ``bot.resolver.geocoder.get_geocoder``/``GeocodeQuery``
# are imported by name into ``bot.resolver`` (solution I2 seam s9), so tests
# monkeypatch ``resolver_module.get_geocoder`` - never
# ``bot.resolver.geocoder.get_geocoder`` - per lesson
# 20261124-guard-test-must-check-consumer-namespace-not-patch-source.
# ---------------------------------------------------------------------------


class _RecordingGeocoder:
    """Protocol-shaped double (lesson 20261119-fake-external-api-must-model-
    protocol-sentinels): same async ``geocode(self, query) -> ResolvedPoint |
    ResolveError`` shape as the real ``Geocoder``, returns real ``ResolveError``
    sentinels (never a bare string/None), and records every ``GeocodeQuery`` it
    receives for the caller to inspect.
    """

    def __init__(self, result: ResolvedPoint | ResolveError) -> None:
        self._result = result
        self.received: list[object] = []

    async def geocode(self, query: object) -> ResolvedPoint | ResolveError:
        self.received.append(query)
        return self._result


class TestAppleFullUrlGeocode:
    """Apple full_url with only an address/text query (format 3, task_001,
    GTG-014): choose_strategy() == "geocode" dispatches through the new
    ``_resolve_apple_geocode`` helper to the (monkeypatched) ``get_geocoder()``'s
    ``Geocoder``, tagging the result ``provider="apple"``/``point_source="geocoded"``
    and setting the original ``url`` as ``source_url`` - the same pattern already
    used for ``"link"``/``"link_weak"``.
    """

    @respx.mock
    async def test_address_only_with_key_resolves_via_the_geocoder(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from bot.resolver.apple_parser import geocode_text, parse_apple_url

        url = "https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi"
        parsed = parse_apple_url(url)
        assert not isinstance(parsed, ResolveError)  # sanity: fixture URL is actually parsable

        geocoder = _RecordingGeocoder(ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url=""))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        result = await resolve(url, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.point_source == "geocoded"
        assert result.provider == "apple"
        assert result.source_url == url
        assert len(geocoder.received) == 1
        assert geocoder.received[0].text == geocode_text(parsed)

    @respx.mock
    async def test_sll_bias_reaches_the_geocode_query_and_strategy_is_geocode_not_link_weak(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        url = "https://maps.apple.com/?sll=41.7151,44.8271&address=Rustaveli+Ave"
        geocoder = _RecordingGeocoder(ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url=""))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        result = await resolve(url, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.point_source == "geocoded", "geocode_text(p) is checked before the weak-coords fallback"
        assert len(geocoder.received) == 1
        assert geocoder.received[0].bias == APPLE_LL

    @respx.mock
    async def test_geocoder_place_not_found_propagates_as_place_not_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        geocoder = _RecordingGeocoder(ResolveError("place_not_found"))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?address=Nowhere+At+All", settings_with_key())

        assert result == ResolveError("place_not_found")

    @respx.mock
    async def test_geocoder_resolve_failed_propagates_as_resolve_failed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        geocoder = _RecordingGeocoder(ResolveError("resolve_failed"))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?address=Rustaveli+Ave", settings_with_key())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_address_only_without_key_is_unsupported_format_with_warning_and_no_http(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """No respx route is registered: a stray HTTP call would raise respx's
        own AllMockedAssertionError rather than the test silently passing."""
        from bot.resolver import resolve

        with caplog.at_level(logging.WARNING):
            result = await resolve("https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi", settings_without_key())

        assert result == ResolveError("unsupported_format")
        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) >= 1
        for record in caplog.records:
            assert API_KEY not in record.getMessage()


class TestAppleGeocodeDefensiveTextIsNoneBranch:
    """Defensive branch (spec.md contract, negative-branch-coverage-gap lesson
    20261206): choose_strategy() only ever returns "geocode" when
    geocode_text(p) is not None, but _resolve_apple_geocode still guards for a
    forced/mocked "geocode" strategy with no usable text, degrading to
    unsupported_format instead of calling the geocoder with an empty query."""

    @respx.mock
    async def test_forced_geocode_strategy_without_usable_text_is_unsupported_format(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(resolver_module, "choose_strategy", lambda p: "geocode")
        geocoder = _RecordingGeocoder(ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url=""))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        # Coordinates-only URL: AppleParse has no title/address/query -> geocode_text(p) is None.
        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_with_key())

        assert result == ResolveError("unsupported_format")
        assert geocoder.received == [], "the geocoder must not be called when geocode_text(p) is None"


class TestAppleGeocodeCrossKeyToggle:
    """Lesson 20260730-review-fixes-must-cross-test-each-other: WARN-without-key
    and successful-geocode-with-key are two independent outcomes gated by the
    same ``settings.google_maps_api_key`` on the SAME url/strategy - toggling
    only the key (not the URL) proves the two branches share one gate that a
    future fix to either side cannot silently break for the other."""

    URL = "https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi"

    @respx.mock
    async def test_without_key_is_unsupported_format_without_any_http_or_geocoder_call(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        from bot.resolver import resolve

        with caplog.at_level(logging.WARNING):
            result = await resolve(self.URL, settings_without_key())

        assert result == ResolveError("unsupported_format")
        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) >= 1
        for record in caplog.records:
            assert API_KEY not in record.getMessage()

    @respx.mock
    async def test_with_key_resolves_through_the_geocoder(self, monkeypatch: pytest.MonkeyPatch) -> None:
        geocoder = _RecordingGeocoder(ResolvedPoint(lat=1.0, lng=2.0, title=None, address=None, source_url=""))
        monkeypatch.setattr(resolver_module, "get_geocoder", lambda settings: geocoder)

        from bot.resolver import resolve

        result = await resolve(self.URL, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.point_source == "geocoded"
        assert result.provider == "apple"
        assert result.source_url == self.URL
        assert len(geocoder.received) == 1


class TestAppleGeocodeEndToEndThroughRealGeocoder:
    """No monkeypatch of get_geocoder at all: proves the real
    bot.resolver.geocoder.get_geocoder/GooglePlacesGeocoder are actually wired
    into the dispatcher (through respx-mocked HTTP), not just a name that
    every other test in this file patches over."""

    @respx.mock
    async def test_address_with_key_resolves_through_the_real_places_geocoder(self) -> None:
        respx.post(PLACES_SEARCH_TEXT_ENDPOINT).mock(
            return_value=httpx.Response(
                200,
                json={
                    "places": [
                        {
                            "location": {"latitude": 41.7151, "longitude": 44.8271},
                            "displayName": {"text": "Rustaveli Cafe"},
                            "formattedAddress": "Rustaveli Ave 12, Tbilisi",
                        }
                    ]
                },
            )
        )

        from bot.resolver import resolve

        url = "https://maps.apple.com/?address=Rustaveli+Ave+12,+Tbilisi"
        result = await resolve(url, settings_with_key())

        assert isinstance(result, ResolvedPoint)
        assert result.provider == "apple"
        assert result.point_source == "geocoded"
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Rustaveli Cafe"
        assert result.source_url == url


class TestAppleGeocodeNegativeBranchesStillGreen:
    """Lesson 20261206-negative-branch-coverage-gap-on-condition-removal:
    inserting the new "geocode" branch ahead of
    ``if strategy not in ("link", "link_weak")`` must not quietly change what
    the remaining negative branches (unsupported strategy, parser error) map
    to. These re-run the existing, unmodified assertions explicitly as part of
    this task's own test file, rather than relying on "the whole suite stayed
    green" to notice a regression here.
    """

    @respx.mock
    async def test_unsupported_strategy_still_maps_to_unsupported_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(resolver_module, "choose_strategy", lambda p: "unsupported")

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")

    @respx.mock
    async def test_parser_error_still_maps_to_unsupported_format(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(resolver_module, "parse_apple_url", lambda url: ResolveError("resolve_failed"))

        from bot.resolver import resolve

        result = await resolve("https://maps.apple.com/?ll=41.7151,44.8271", settings_without_key())

        assert result == ResolveError("unsupported_format")
