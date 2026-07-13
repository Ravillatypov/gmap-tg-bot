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
