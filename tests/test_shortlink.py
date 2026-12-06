"""Red tests for bot.resolver.shortlink (task_001, GTG-003).

Covers spec.md section 1 ("bot/resolver/shortlink.py") contract for
``follow_redirect`` and ``resolve_shortlink``: SSRF allowlist re-checked on
every hop, MAX_HOPS=5, non-redirect >=400 status is a failure (not a terminal
success), missing/relative ``Location`` handling, network exceptions and
timeouts collapsing to ``ResolveError("resolve_failed")``, and the
never-raises guarantee. respx registers exactly the hosts the implementation
is allowed to contact; the disallowed-host case leaves the forbidden host
completely unmocked so that, if the implementation were to attempt a request
against it anyway, respx itself would raise ``AllMockedAssertionError`` -
proving the request never left the process.

Imports of ``bot.resolver.shortlink`` are done lazily inside each test
function (not at module level), matching the pattern in ``tests/test_config.py``:
while ``bot/resolver/shortlink.py`` is still a one-line stub (no
``follow_redirect``/``resolve_shortlink`` symbols), a module-level import would
turn every test in this file into a single collection error instead of clear,
individual (Attribute/Import)Error failures per test.
"""

import httpx
import pytest
import respx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret

SHORT_URL = "https://maps.app.goo.gl/abc123"


def make_settings(**overrides: object) -> Settings:
    """Build a Settings instance directly (alias kwargs), per test_config.py convention."""
    kwargs: dict[str, object] = {"TELEGRAM_BOT_TOKEN": PLACEHOLDER_TOKEN}
    kwargs.update(overrides)
    return Settings(_env_file=None, **kwargs)


class TestSuccessfulResolve:
    """Case 1: maps.app.goo.gl -> 302 -> google.com/maps/@lat,lng,z (200) -> ResolvedPoint."""

    FINAL_URL = "https://www.google.com/maps/@59.4372,24.7454,17z"

    @respx.mock
    async def test_resolve_shortlink_returns_resolved_point_with_expected_coordinates(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.FINAL_URL}))
        respx.get(self.FINAL_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)

    @respx.mock
    async def test_resolve_shortlink_source_url_is_the_final_url_not_the_short_one(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.FINAL_URL}))
        respx.get(self.FINAL_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.FINAL_URL

    @respx.mock
    async def test_every_hop_sends_a_non_empty_user_agent_header(self) -> None:
        short_route = respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.FINAL_URL}))
        final_route = respx.get(self.FINAL_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        for route in (short_route, final_route):
            user_agent = route.calls.last.request.headers.get("user-agent", "")
            assert user_agent != ""


class TestFinalUrlWithoutCoordinatesFails:
    """Case 2: redirect completes, but the final URL has no parsable coordinates."""

    FINAL_URL = "https://www.google.com/maps/place/SomeName/"

    @respx.mock
    async def test_resolve_shortlink_returns_resolve_failed(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.FINAL_URL}))
        respx.get(self.FINAL_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestTimeoutOnAnyHopFails:
    """Case 3: an httpx.TimeoutException while GETting a hop -> resolve_failed, never raises."""

    @respx.mock
    async def test_resolve_shortlink_returns_resolve_failed_on_timeout(self) -> None:
        respx.get(SHORT_URL).mock(side_effect=httpx.TimeoutException("timed out"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_follow_redirect_returns_resolve_failed_on_timeout(self) -> None:
        respx.get(SHORT_URL).mock(side_effect=httpx.TimeoutException("timed out"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestDisallowedHostRedirectFails:
    """Case 4: Location points at a non-allowlisted host -> resolve_failed.

    ``evil.example.com`` is intentionally left unregistered in respx. If
    ``follow_redirect`` were to (incorrectly) issue a GET to it anyway, respx
    would raise ``AllMockedAssertionError`` for the unmocked request, which
    would surface as a test error rather than a clean assertion failure -
    proving no such request escaped the allowlist check.
    """

    EVIL_URL = "https://evil.example.com/steal"

    @respx.mock
    async def test_resolve_shortlink_returns_resolve_failed_without_contacting_evil_host(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.EVIL_URL}))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_disallowed_start_host_also_fails_without_any_request(self) -> None:
        """Defense in depth: the very first URL itself may be on a disallowed host."""
        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.EVIL_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestExceedsMaxHopsFails:
    """Case 5: a chain of 6 redirects on allowed hosts, never reaching a terminal
    response, must fail once MAX_HOPS (5) is exceeded - not loop forever / hang.

    ``assert_all_called=False`` because how many of the 6 mocked hops actually
    get requested is an implementation boundary detail (whether the initial
    request counts toward the limit before or after being made); what matters
    is that hop 7 (unregistered) is never reached and the overall result is a
    clean failure.
    """

    HOPS = [SHORT_URL] + [f"https://www.google.com/r{i}" for i in range(1, 7)]

    @respx.mock(assert_all_called=False)
    async def test_resolve_shortlink_returns_resolve_failed(self) -> None:
        for current_url, next_url in zip(self.HOPS, self.HOPS[1:]):
            respx.get(current_url).mock(return_value=httpx.Response(302, headers={"Location": next_url}))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestNetworkExceptionFails:
    """Case 6: a generic network exception (httpx.ConnectError) -> resolve_failed."""

    @respx.mock
    async def test_resolve_shortlink_returns_resolve_failed_on_connect_error(self) -> None:
        respx.get(SHORT_URL).mock(side_effect=httpx.ConnectError("connection refused"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestFollowRedirectNonRedirectErrorStatusFails:
    """Case 7 (optional): a final, non-redirect response with status >= 400 is a
    failure, not a terminal success - checked directly via follow_redirect."""

    @respx.mock
    async def test_follow_redirect_returns_resolve_failed_on_4xx(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(404, text="not found"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_follow_redirect_returns_resolve_failed_on_5xx_after_a_redirect(self) -> None:
        intermediate_url = "https://www.google.com/maps/oops"
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": intermediate_url}))
        respx.get(intermediate_url).mock(return_value=httpx.Response(503, text="unavailable"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestMissingOrUnparsableLocationFails:
    """Edge case: a redirect-status response with an empty/missing Location header
    must not crash - it must degrade to resolve_failed."""

    @respx.mock
    async def test_follow_redirect_returns_resolve_failed_when_location_header_is_absent(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302))  # no Location header at all

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_follow_redirect_returns_resolve_failed_when_location_header_is_empty(self) -> None:
        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": ""}))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings())

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestAppleProviderReachesComHostWithoutGettingIt:
    """provider="apple" (task_001, GTG-012): a redirect from maps.apple onto
    maps.apple.com is returned as the success value without ever issuing a GET
    on maps.apple.com itself (spec.md "Contract and design" section 1)."""

    APPLE_SHORT_URL = "https://maps.apple/p/AbCdEf123456"
    APPLE_COM_URL = "https://maps.apple.com/place?coordinate=52.47,13.4&name=Cafe"

    @respx.mock
    async def test_redirect_to_maps_apple_com_is_returned_as_is(self) -> None:
        respx.get(self.APPLE_SHORT_URL).mock(return_value=httpx.Response(301, headers={"Location": self.APPLE_COM_URL}))
        # maps.apple.com is intentionally left unmocked: a GET on it would raise
        # respx.AllMockedAssertionError, proving follow_redirect never issues it.

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert result == self.APPLE_COM_URL

    @respx.mock
    async def test_starting_url_already_on_maps_apple_com_costs_zero_requests(self) -> None:
        # No respx routes registered at all: any request at all would raise
        # respx.AllMockedAssertionError.
        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_COM_URL, make_settings(), provider="apple")

        assert result == self.APPLE_COM_URL

    @respx.mock
    async def test_route_on_maps_apple_com_has_zero_calls_even_when_mocked(self) -> None:
        """Belt-and-braces version of the above: mock the forbidden host too and
        assert directly on its call count, instead of relying only on respx's
        default assert-all-mocked behavior."""
        redirect_route = respx.get(self.APPLE_SHORT_URL).mock(
            return_value=httpx.Response(301, headers={"Location": self.APPLE_COM_URL})
        )
        com_route = respx.get(self.APPLE_COM_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert result == self.APPLE_COM_URL
        assert redirect_route.call_count == 1
        assert com_route.call_count == 0


class TestAppleProviderSendsNoCookies:
    APPLE_SHORT_URL = "https://maps.apple/p/AbCdEf123456"
    APPLE_COM_URL = "https://maps.apple.com/place?coordinate=52.47,13.4"

    @respx.mock
    async def test_get_on_maps_apple_carries_no_cookie_header_at_all(self) -> None:
        route = respx.get(self.APPLE_SHORT_URL).mock(return_value=httpx.Response(301, headers={"Location": self.APPLE_COM_URL}))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert result == self.APPLE_COM_URL
        sent_cookie = route.calls.last.request.headers.get("cookie", "")
        assert sent_cookie == "", "apple provider must not send Google's CONSENT/SOCS cookies (or any others)"

    @respx.mock
    async def test_a_set_cookie_on_hop_one_is_not_replayed_on_hop_two(self) -> None:
        """Regression for the cookie-jar-persists-across-hops finding: httpx's
        AsyncClient(cookies=None) only means an empty *starting* jar, not "no
        cookies ever" - it keeps accumulating Set-Cookie into client.cookies
        across the client's lifetime unless the implementation clears it
        before each hop. Two allowed maps.apple hosts in a row (maps.apple ->
        maps.apple -> maps.apple.com) is the only shape that can expose this:
        a single-hop chain can never replay anything."""
        second_hop_url = "https://maps.apple/p/SecondHop654321"
        first_route = respx.get(self.APPLE_SHORT_URL).mock(
            return_value=httpx.Response(301, headers={"Location": second_hop_url, "Set-Cookie": "session=leaked; Path=/"})
        )
        second_route = respx.get(second_hop_url).mock(
            return_value=httpx.Response(301, headers={"Location": self.APPLE_COM_URL})
        )

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert result == self.APPLE_COM_URL
        assert first_route.call_count == 1
        assert second_route.call_count == 1
        second_hop_cookie = second_route.calls.last.request.headers.get("cookie", "")
        assert second_hop_cookie == "", "Set-Cookie from hop 1 must not be replayed on hop 2"


class TestAppleProviderDisallowedHostFails:
    @respx.mock
    @pytest.mark.parametrize(
        "url",
        [
            "https://evil.example/steal",
            "https://foo.maps.apple.com/x",  # subdomain of maps.apple.com - exact match only, no suffix rule
            "https://apple.com/maps",
        ],
    )
    async def test_disallowed_start_host_fails_without_any_request(self, url: str) -> None:
        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(url, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_redirect_to_a_foreign_host_fails_without_contacting_it(self) -> None:
        apple_short_url = "https://maps.apple/p/AbCdEf123456"
        evil_url = "https://evil.example/steal"
        respx.get(apple_short_url).mock(return_value=httpx.Response(301, headers={"Location": evil_url}))
        # evil.example is intentionally left unmocked.

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(apple_short_url, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestAppleProviderErrorStatusFails:
    APPLE_SHORT_URL = "https://maps.apple/p/AbCdEf123456"

    @respx.mock
    @pytest.mark.parametrize("status", [404, 500])
    async def test_non_redirect_error_status_on_maps_apple_fails(self, status: int) -> None:
        respx.get(self.APPLE_SHORT_URL).mock(return_value=httpx.Response(status, text="error"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"

    @respx.mock
    async def test_terminal_200_on_maps_apple_without_a_redirect_fails(self) -> None:
        """Success is defined only as "reached maps.apple.com" - a terminal, non-
        redirect, <400 response on maps.apple itself is not a success."""
        respx.get(self.APPLE_SHORT_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestAppleProviderNetworkExceptionFails:
    APPLE_SHORT_URL = "https://maps.apple/p/AbCdEf123456"

    @respx.mock
    @pytest.mark.parametrize("exc", [httpx.ConnectError("connection refused"), httpx.ReadTimeout("timed out")])
    async def test_network_exception_or_timeout_fails(self, exc: Exception) -> None:
        respx.get(self.APPLE_SHORT_URL).mock(side_effect=exc)

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestAppleProviderExceedsMaxHopsFails:
    HOPS = ["https://maps.apple/p/AbCdEf123456"] + [f"https://maps.apple/p/hop{i}aaaaa" for i in range(1, 7)]

    @respx.mock(assert_all_called=False)
    async def test_chain_of_redirects_on_maps_apple_exceeding_max_hops_fails(self) -> None:
        for current_url, next_url in zip(self.HOPS, self.HOPS[1:]):
            respx.get(current_url).mock(return_value=httpx.Response(301, headers={"Location": next_url}))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.HOPS[0], make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestAppleProviderMissingLocationFails:
    APPLE_SHORT_URL = "https://maps.apple/p/AbCdEf123456"

    @respx.mock
    async def test_redirect_without_location_header_fails(self) -> None:
        respx.get(self.APPLE_SHORT_URL).mock(return_value=httpx.Response(301))  # no Location header at all

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(self.APPLE_SHORT_URL, make_settings(), provider="apple")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestExplicitGoogleProviderMatchesTheDefault:
    """Regression guard (spec.md "Risks and test pointers"): follow_redirect's
    two-provider refactor must not change a single byte of Google behavior -
    an explicit provider="google" call behaves exactly like the no-argument
    default (cookies sent, Google allowlist enforced), and the Apple host is
    rejected under the Google allowlist."""

    FINAL_URL = "https://www.google.com/maps/@59.4372,24.7454,17z"

    @respx.mock
    async def test_explicit_google_provider_sends_consent_cookies_and_resolves(self) -> None:
        short_route = respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": self.FINAL_URL}))
        respx.get(self.FINAL_URL).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect(SHORT_URL, make_settings(), provider="google")

        assert result == self.FINAL_URL
        sent_cookie = short_route.calls.last.request.headers.get("cookie", "")
        assert "CONSENT" in sent_cookie

    @respx.mock
    async def test_explicit_google_provider_rejects_the_apple_host(self) -> None:
        from bot.resolver.shortlink import follow_redirect

        result = await follow_redirect("https://maps.apple.com/place?coordinate=1.0,2.0", make_settings(), provider="google")

        assert isinstance(result, ResolveError)
        assert result.kind == "resolve_failed"


class TestRelativeLocationIsJoinedAgainstCurrentUrl:
    """Edge case: a relative (path-absolute) Location must be resolved relative to
    the current hop's URL, not treated as invalid."""

    @respx.mock
    async def test_resolve_shortlink_follows_relative_location_to_a_resolved_point(self) -> None:
        intermediate_url = "https://www.google.com/intermediate/step"
        final_url = "https://www.google.com/maps/@40.0,-73.0,17z"

        respx.get(SHORT_URL).mock(return_value=httpx.Response(302, headers={"Location": intermediate_url}))
        # Relative (path-absolute) Location: no scheme/host, only a path.
        respx.get(intermediate_url).mock(return_value=httpx.Response(302, headers={"Location": "/maps/@40.0,-73.0,17z"}))
        respx.get(final_url).mock(return_value=httpx.Response(200, text="<html></html>"))

        from bot.resolver.shortlink import resolve_shortlink

        result = await resolve_shortlink(SHORT_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(40.0)
        assert result.lng == pytest.approx(-73.0)
