"""Red tests for bot.resolver.apple_place_page.lookup (task_001, GTG-013, solution
I2 seam s8 / ADR-0005 stage 3).

Covers the contract from spec.md "Contract / Design" for
``lookup(place_ref, source_url, settings) -> ResolvedPoint | ResolveError``:
exactly one GET on ``https://maps.apple.com/place`` with only the four allowed
id params, no cookies, no redirect-follow, a streamed read capped at 262144
bytes, a tolerant (no HTML parser) regex over ``og:title`` +
``place:location:latitude``/``longitude``, WGS84 range validation, and every
failure mode (non-200, network error, missing/partial meta, out-of-range or
non-numeric coordinate, oversized body with the meta past the cutoff)
collapsing to ``ResolveError("resolve_failed")`` without ever raising.

Fixtures intentionally cover >=2 markup quirks (single quotes, ``content``
before ``property``) per the lesson that a fake of an undocumented external
protocol must model real quirks, not one idealized tag shape, and both
directions of the 256 KiB cutoff per the lesson on guard branches that are
only ever exercised from one side.

task_001 (GTG-016) adds direct unit tests of ``_find_meta_content`` /
``_parse_meta_attrs`` for a second quadratic-backtracking regex in the same
module, ``_ATTR_RE`` - the sibling of ``_META_TAG_RE`` (closed in GTG-013)
that a round-2 review found still open on a long attr-less ``[\\w:-]`` run
inside an already-found ``<meta ...>`` tag. These are plain sync functions
(no ``respx``/``lookup()``) since the defect lives below the HTTP layer,
per the lesson that review fixes for siblings of the same mechanism must be
tested as a class of inputs, not the one reported shape.

Imports of ``bot.resolver.apple_place_page`` are done lazily inside each test
function (not at module level), matching ``tests/test_shortlink.py``: while
the module does not exist yet, a module-level import would turn every test in
this file into a single collection error instead of clear, individual
``ImportError`` failures per test.
"""

import logging
import time

import httpx
import pytest
import respx

from bot.config import Settings
from bot.models import ResolvedPoint, ResolveError

PLACEHOLDER_TOKEN = "test-token-placeholder"  # nosec - not a real secret

PLACE_PAGE_URL = "https://maps.apple.com/place"
SOURCE_URL = "https://maps.apple.com/place?auid=12345678901234567"

# Mirrors the contract's MAX_BODY_BYTES (spec.md DoD). Not imported from the
# implementation module - it does not exist yet, and the value is itself part
# of what these tests pin down.
MAX_BODY_BYTES = 262_144

_TITLE_TAG = b'<meta property="og:title" content="Cafe Riviera">'
_LAT_TAG = b'<meta property="place:location:latitude" content="41.7151">'
_LNG_TAG = b'<meta property="place:location:longitude" content="44.8271">'


def make_settings(**overrides: object) -> Settings:
    """Build a Settings instance directly (alias kwargs), per test_config.py convention."""
    kwargs: dict[str, object] = {"TELEGRAM_BOT_TOKEN": PLACEHOLDER_TOKEN}
    kwargs.update(overrides)
    return Settings(_env_file=None, **kwargs)


def _meta_tag(prop: str, content: str, *, quote: str = '"', content_first: bool = False) -> str:
    if content_first:
        return f"<meta content={quote}{content}{quote} property={quote}{prop}{quote}>"
    return f"<meta property={quote}{prop}{quote} content={quote}{content}{quote}>"


def _page_html(
    *,
    title: str | None = "Cafe Riviera",
    lat: str | None = "41.7151",
    lng: str | None = "44.8271",
    quote: str = '"',
    content_first: bool = False,
) -> str:
    """Build a minimal OG-meta page. Any of title/lat/lng can be omitted
    entirely (``None``) to model missing/partial meta."""
    tags = ""
    if title is not None:
        tags += _meta_tag("og:title", title, quote=quote, content_first=content_first)
    if lat is not None:
        tags += _meta_tag("place:location:latitude", lat, quote=quote, content_first=content_first)
    if lng is not None:
        tags += _meta_tag("place:location:longitude", lng, quote=quote, content_first=content_first)
    return f"<html><head>{tags}</head><body></body></html>"


def _oversized_page_with_meta_in_prefix(total_size: int) -> bytes:
    """``total_size`` bytes, with the coordinate/title meta right at the start
    of ``<head>`` - well inside any capped read - followed by filler. Models
    "bigger than the cap, but the useful bytes are read before it bites"."""
    head = b"<html><head>" + _TITLE_TAG + _LAT_TAG + _LNG_TAG
    tail = b"</head></html>"
    pad_len = total_size - len(head) - len(tail)
    assert pad_len > 0, "fixture misconfigured: total_size too small to pad"
    return head + b"p" * pad_len + tail


def _oversized_page_with_meta_after_limit(padding_before: int) -> bytes:
    """``padding_before`` bytes of filler, then the meta tags. When
    ``padding_before > MAX_BODY_BYTES`` the capped read never reaches them."""
    return b"<html><head>" + b"p" * padding_before + _TITLE_TAG + _LAT_TAG + _LNG_TAG + b"</head></html>"


def _page_with_latitude_tag_split_at_the_cutoff() -> bytes:
    """Pad so the MAX_BODY_BYTES read boundary lands in the middle of the
    latitude meta tag's own bytes - must return resolve_failed, not raise."""
    prefix = b"<html><head>"
    pad_len = MAX_BODY_BYTES - len(prefix) - len(_LAT_TAG) // 2
    assert pad_len > 0, "fixture misconfigured: negative padding"
    return prefix + b"p" * pad_len + _LAT_TAG + _LNG_TAG + b"</head></html>"


class _CountingAsyncByteStream(httpx.AsyncByteStream):
    """Yields ``body`` in fixed-size chunks and records how many were
    actually pulled by the caller - used to prove the capped read stops
    pulling chunks once ``MAX_BODY_BYTES`` is reached, rather than draining
    the whole stream and merely slicing the result."""

    def __init__(self, body: bytes, chunk_size: int) -> None:
        self.body = body
        self.chunk_size = chunk_size
        self.consumed_chunks = 0

    async def __aiter__(self):  # type: ignore[no-untyped-def]
        for i in range(0, len(self.body), self.chunk_size):
            self.consumed_chunks += 1
            yield self.body[i : i + self.chunk_size]


class TestSuccess:
    @respx.mock
    async def test_success_with_title_returns_the_expected_resolved_point(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html()))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "12345678901234567"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Cafe Riviera"
        assert result.address is None
        assert result.source_url == SOURCE_URL
        assert result.provider == "apple"
        assert result.point_source == "place_page"

    @respx.mock
    async def test_og_title_with_html_entities_is_unescaped(self) -> None:
        html_body = _page_html(title="Barnes &amp; Noble&#39;s")
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=html_body))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "12345678901234567"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.title == "Barnes & Noble's"

    @respx.mock
    async def test_success_without_og_title_meta_has_title_none(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(title=None)))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "12345678901234567"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.title is None
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)


class TestNon200Status:
    @pytest.mark.parametrize("status_code", [404, 500, 403])
    @respx.mock
    async def test_non_200_status_returns_resolve_failed(self, status_code: int) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(status_code, text="nope"))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_3xx_with_location_is_resolve_failed_and_location_is_never_followed(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(301, headers={"Location": "https://attacker.example.com/"}))
        # attacker.example.com is intentionally left unmocked: if lookup() ever
        # read Location and issued a second GET, respx itself would raise
        # AllMockedAssertionError, proving the request never happened.

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")


class TestNetworkErrors:
    """The except branch must close the whole httpx.HTTPError class, not a
    hand-picked list of exception types (engine lesson on security review
    closing classes, not instances) - checked with two unrelated members of
    that hierarchy."""

    @pytest.mark.parametrize("exc", [httpx.ConnectError("connection refused"), httpx.ReadTimeout("timed out")])
    @respx.mock
    async def test_network_error_returns_resolve_failed(self, exc: httpx.HTTPError) -> None:
        respx.get(PLACE_PAGE_URL).mock(side_effect=exc)

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")


class TestMissingOrPartialMeta:
    @respx.mock
    async def test_no_coordinate_meta_at_all_is_resolve_failed(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lat=None, lng=None, title=None)))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_only_latitude_meta_present_is_resolve_failed(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lng=None)))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_only_longitude_meta_present_is_resolve_failed(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lat=None)))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")


class TestOutOfRangeOrNonNumericCoordinate:
    @pytest.mark.parametrize("lat,lng", [("95.0", "44.8271"), ("41.7151", "-181.0")])
    @respx.mock
    async def test_out_of_range_coordinate_is_resolve_failed(self, lat: str, lng: str) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lat=lat, lng=lng)))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_non_numeric_latitude_is_resolve_failed(self) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lat="abc")))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")


class TestBodySizeBoundary:
    """Both directions of the 256 KiB streamed-read cap - not just "page
    smaller than the cap" (lesson on negative/guard branches going untested
    on one side, already repeated twice in this product on GTG-010/012)."""

    @respx.mock
    async def test_oversized_page_with_meta_in_the_prefix_still_succeeds(self) -> None:
        body = _oversized_page_with_meta_in_prefix(MAX_BODY_BYTES * 2)
        assert len(body) > MAX_BODY_BYTES
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, content=body))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Cafe Riviera"

    @respx.mock
    async def test_oversized_page_with_meta_past_the_cutoff_is_resolve_failed(self) -> None:
        body = _oversized_page_with_meta_after_limit(MAX_BODY_BYTES + 10_000)
        assert len(body) > MAX_BODY_BYTES
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, content=body))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_latitude_tag_split_exactly_at_the_cutoff_does_not_crash(self) -> None:
        body = _page_with_latitude_tag_split_at_the_cutoff()
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, content=body))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")

    @respx.mock
    async def test_capped_read_stops_pulling_chunks_once_the_cap_is_reached(self) -> None:
        """The cap must bound how many chunks are *pulled off the wire*, not
        just slice an already-fully-drained buffer afterwards - otherwise a
        slow/hostile server can still force the whole body to be read."""
        body = _oversized_page_with_meta_in_prefix(MAX_BODY_BYTES * 4)
        chunk_size = 4096
        stream = _CountingAsyncByteStream(body, chunk_size)
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, stream=stream))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert stream.consumed_chunks <= MAX_BODY_BYTES // chunk_size + 1


class TestUnterminatedMetaTagIsNotQuadratic:
    """A `<meta` run with no closing `>` anywhere after it - the only `>`
    characters in the body belong to the two tags before it (`<html>`,
    `<head>`), none follow `<meta` itself - must not make the meta-tag regex
    backtrack quadratically - that would block the event loop from inside an
    async handler for longer than any timeout can interrupt (asyncio.timeout
    only ever gets a chance to fire between awaits, never mid-regex).

    task_001 (GTG-016): the body is now `<html><head><meta` followed only by
    filler up to `MAX_BODY_BYTES - 32`, with no other tag at all after it -
    the previous fixture's trailing `<body></body></html>` put a `>` after
    the run too (just one `_META_TAG_RE` could never reach), which review
    found did not actually prove "no `>` after the run"."""

    @respx.mock
    async def test_unterminated_meta_run_resolves_within_a_second(self) -> None:
        body = b"<html><head><meta" + b" " * (MAX_BODY_BYTES - 32)
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, content=body))

        from bot.resolver.apple_place_page import lookup

        start = time.monotonic()
        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())
        elapsed = time.monotonic() - start

        assert result == ResolveError("resolve_failed")
        assert elapsed < 1.0


class TestAttrRegexIsNotQuadratic:
    """``_ATTR_RE`` must not backtrack quadratically on a long ``[\\w:-]``
    run with no ``=`` inside an already-found ``<meta ...>`` tag - the
    sibling of the ``_META_TAG_RE`` defect closed in GTG-013, one regex
    deeper: ``_META_TAG_RE`` finds the tag fine (it is linear), then
    ``_parse_meta_attrs`` -> ``_ATTR_RE`` quadratically backtracks scanning
    the attr-less run for a ``name=value`` pair that never shows up
    (task_001, GTG-016).

    Exercises ``_find_meta_content`` directly (task_001 test strategy): this
    is the level the defect lives at, with no handler-level wrapper (retry,
    executor, timeout, ...) standing between the test and the regex.

    The closed-tag case is red on the current ``_ATTR_RE`` (review's own
    measurement: 32 000 chars -> 7.66 s, quadratic growth) - confirmed red
    by the tester under an external `timeout` wrapper rather than by letting
    this suite hang for minutes on every run until the fix lands. The
    unterminated-tag case is already green on current code: the body still
    has a ``>`` later (in ``</head></html>``), but ``_META_TAG_RE``'s
    ``[^<>]*`` stops dead at the ``<`` of ``</head>`` first, so it never
    reaches that ``>`` and never matches a tag at all - ``_parse_meta_attrs``
    / ``_ATTR_RE`` is never reached. It is included here for parity with the
    closed case, not as proof against ``_ATTR_RE`` (see
    ``TestUnterminatedMetaTagIsNotQuadratic`` for that regex's own coverage,
    at the ``lookup()`` level)."""

    GARBAGE_RUN_LEN = 200_000

    @pytest.mark.parametrize(
        "tail",
        [
            pytest.param(">", id="closed_tag"),
            pytest.param("", id="unterminated_tag"),
        ],
    )
    def test_long_word_run_without_equals_resolves_within_a_second(self, tail: str) -> None:
        body = "<html><head><meta " + "a" * self.GARBAGE_RUN_LEN + tail + "</head></html>"

        from bot.resolver.apple_place_page import _find_meta_content

        start = time.monotonic()
        result = _find_meta_content(body, "og:title")
        elapsed = time.monotonic() - start

        assert result is None
        assert elapsed < 1.0


class TestAttrRegexCoversTheWholeInputClass:
    """The fix must close the whole class of attr-less ``[\\w:-]`` runs
    inside a ``<meta ...>`` tag - mixed with ``:``/``-``, several runs in
    the same tag, a run on either side of an already-matched valid
    attribute - not just the one pure-``\\w`` shape covered by
    ``TestAttrRegexIsNotQuadratic`` (lesson on closing a defect's whole
    *class* of inputs, not the one reported instance, applied here to a
    regex character class rather than an exception hierarchy)."""

    GARBAGE_RUN_LEN = 20_000

    def test_mixed_word_colon_dash_run_without_equals_resolves_within_a_second(self) -> None:
        pattern = "a:b-c:d"
        run = (pattern * (self.GARBAGE_RUN_LEN // len(pattern) + 1))[: self.GARBAGE_RUN_LEN]
        tag = f"<meta {run}>"

        from bot.resolver.apple_place_page import _parse_meta_attrs

        start = time.monotonic()
        attrs = _parse_meta_attrs(tag)
        elapsed = time.monotonic() - start

        assert attrs == {}
        assert elapsed < 1.0

    def test_several_attrless_runs_separated_by_spaces_resolve_within_a_second(self) -> None:
        run = "a" * self.GARBAGE_RUN_LEN
        tag = f"<meta {run} {run} {run}>"

        from bot.resolver.apple_place_page import _parse_meta_attrs

        start = time.monotonic()
        attrs = _parse_meta_attrs(tag)
        elapsed = time.monotonic() - start

        assert attrs == {}
        assert elapsed < 1.0

    def test_valid_attribute_before_the_garbage_run_is_still_found(self) -> None:
        run = "a" * self.GARBAGE_RUN_LEN
        tag = f'<meta property="og:title" content="Cafe Riviera" {run}>'

        from bot.resolver.apple_place_page import _parse_meta_attrs

        start = time.monotonic()
        attrs = _parse_meta_attrs(tag)
        elapsed = time.monotonic() - start

        assert attrs == {"property": "og:title", "content": "Cafe Riviera"}
        assert elapsed < 1.0

    def test_valid_attribute_after_the_garbage_run_is_still_found(self) -> None:
        run = "a" * self.GARBAGE_RUN_LEN
        tag = f'<meta {run} property="og:title" content="Cafe Riviera">'

        from bot.resolver.apple_place_page import _parse_meta_attrs

        start = time.monotonic()
        attrs = _parse_meta_attrs(tag)
        elapsed = time.monotonic() - start

        assert attrs == {"property": "og:title", "content": "Cafe Riviera"}
        assert elapsed < 1.0

    def test_xproperty_attribute_name_is_not_recognized_as_property(self) -> None:
        # Literal edge case from task_001: an attribute literally named
        # "xproperty" must resolve as its own name, never as "property" -
        # true both before and after the fix (lookbehind only restricts
        # where a match may *start*, it never changes which name a match
        # that does start resolves to).
        tag = '<meta xproperty="og:x">'

        from bot.resolver.apple_place_page import _parse_meta_attrs

        attrs = _parse_meta_attrs(tag)

        assert attrs == {"xproperty": "og:x"}
        assert "property" not in attrs

    def test_attribute_name_glued_to_a_preceding_garbage_run_is_not_recognized_as_property(self) -> None:
        # "xproperty" glued (no space) to a preceding run of word
        # characters forms one single [\w:-]+ token - it must still resolve
        # as that one combined name, never as "property" on its own: a
        # lookbehind-based fix must not accidentally turn "almost matches"
        # into "matches" by trying a new start position *inside* the glued
        # run (the lesson on guard conditions going from "almost true" to
        # "formally true").
        tag = '<meta aaaaaxproperty="og:x" property="og:real">'

        from bot.resolver.apple_place_page import _parse_meta_attrs

        attrs = _parse_meta_attrs(tag)

        assert attrs["aaaaaxproperty"] == "og:x"
        assert attrs["property"] == "og:real"


class TestContentEncoding:
    @respx.mock
    async def test_identity_is_requested(self) -> None:
        route = respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html()))

        from bot.resolver.apple_place_page import lookup

        await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        request = route.calls.last.request
        assert request.headers["accept-encoding"] == "identity"

    @respx.mock
    async def test_non_identity_content_encoding_is_resolve_failed(self) -> None:
        # `stream=` (not `text=`/`content=`): with those, httpx.Response.__init__
        # eagerly decodes using the declared Content-Encoding and raises before
        # the mock is even installed. `stream=` defers decoding to the actual
        # `aiter_bytes()` call inside lookup() - but lookup() checks the header
        # and returns before that decode is ever attempted.
        plain_body = _page_html().encode()
        stream = _CountingAsyncByteStream(plain_body, len(plain_body))
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=stream))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")
        assert stream.consumed_chunks == 0


class TestUnexpectedException:
    @respx.mock
    async def test_unexpected_exception_from_meta_parsing_is_resolve_failed_and_logged(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html()))

        import bot.resolver.apple_place_page as apple_place_page

        def _boom(body: str, prop: str) -> str | None:
            raise RuntimeError("boom")

        monkeypatch.setattr(apple_place_page, "_find_meta_content", _boom)

        with caplog.at_level(logging.ERROR):
            result = await apple_place_page.lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")
        assert any(record.levelno == logging.ERROR for record in caplog.records)

    async def test_none_place_ref_is_resolve_failed_not_an_unhandled_exception(self) -> None:
        # Defends the "never raises" contract against a broken caller
        # invariant: choose_strategy() only ever returns "place_page" with a
        # non-None place_ref today, but lookup() must not crash if that ever
        # stops being true (code-review GTG-013 round 3).
        from bot.resolver.apple_place_page import lookup

        result = await lookup(None, SOURCE_URL, make_settings())  # type: ignore[arg-type]

        assert result == ResolveError("resolve_failed")


class TestRequestShape:
    @respx.mock
    async def test_only_the_four_allowed_keys_are_sent_and_foreign_keys_are_dropped(self) -> None:
        route = respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html()))

        from bot.resolver.apple_place_page import lookup

        place_ref = {
            "auid": "12345678901234567",
            "lsp": "9902",
            "place-id": "ChIJ",
            "_provider": "x",
            "evil": "y",
        }
        result = await lookup(place_ref, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        request = route.calls.last.request
        sent_params = dict(httpx.QueryParams(request.url.query))
        assert sent_params == {"auid": "12345678901234567", "lsp": "9902", "place-id": "ChIJ", "_provider": "x"}
        assert request.url.host == "maps.apple.com"
        assert request.url.path == "/place"
        assert "cookie" not in {name.lower() for name in request.headers.keys()}

    @respx.mock
    async def test_foreign_only_place_ref_sends_no_query_params_and_does_not_crash(self) -> None:
        route = respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html()))

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"evil": "y"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint | ResolveError)
        request = route.calls.last.request
        assert request.url.query == b""


class TestMarkupVariants:
    """Apple's OG meta is not a documented contract (ADR-0005): the regex must
    tolerate attribute order and quote style, not just one idealized shape."""

    @pytest.mark.parametrize(
        "quote,content_first",
        [
            ("'", False),  # single-quoted attributes
            ('"', True),  # content= before property=
        ],
    )
    @respx.mock
    async def test_alternate_attribute_order_and_quote_style_are_both_recognized(self, quote: str, content_first: bool) -> None:
        respx.get(PLACE_PAGE_URL).mock(
            return_value=httpx.Response(200, text=_page_html(quote=quote, content_first=content_first))
        )

        from bot.resolver.apple_place_page import lookup

        result = await lookup({"auid": "123"}, SOURCE_URL, make_settings())

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(41.7151)
        assert result.lng == pytest.approx(44.8271)
        assert result.title == "Cafe Riviera"


class TestLoggingDoesNotLeakSecretsOrBody:
    @respx.mock
    async def test_failure_log_has_no_auid_value_and_no_page_fragment(self, caplog: pytest.LogCaptureFixture) -> None:
        respx.get(PLACE_PAGE_URL).mock(return_value=httpx.Response(200, text=_page_html(lat=None, lng=None)))

        from bot.resolver.apple_place_page import lookup

        with caplog.at_level(logging.WARNING):
            result = await lookup({"auid": "12345678901234567"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")
        combined = " ".join(record.getMessage() for record in caplog.records)
        assert "12345678901234567" not in combined
        assert "Cafe Riviera" not in combined
        assert "<head>" not in combined
        assert "<html>" not in combined

    @respx.mock
    async def test_network_error_log_has_no_auid_value(self, caplog: pytest.LogCaptureFixture) -> None:
        respx.get(PLACE_PAGE_URL).mock(side_effect=httpx.ConnectError("connection refused"))

        from bot.resolver.apple_place_page import lookup

        with caplog.at_level(logging.WARNING):
            result = await lookup({"auid": "12345678901234567"}, SOURCE_URL, make_settings())

        assert result == ResolveError("resolve_failed")
        combined = " ".join(record.getMessage() for record in caplog.records)
        assert "12345678901234567" not in combined
