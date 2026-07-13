"""Tests for bot/resolver/url_parser.py::parse_full_url (task_003, GTG-002).

Covers the mandatory 10-case table from spec §5.6: all 4 coordinate sources in
priority order (`@lat,lng` > `!3d!4d` > `q=/query=/ll=` > `destination=`), the
range-validation fallback-to-next-source rule, best-effort `title` extraction
(from `/place/<Name>/` or a `q=<name>` fallback), the no-coordinates ->
unsupported_format rule (US-4 geocoding is out of MVP scope), and the
never-raises guarantee on garbage input.
"""

import pytest

from bot.models import ResolvedPoint, ResolveError
from bot.resolver.url_parser import parse_full_url


class TestAtHasPriorityOverThreeDFourD:
    """Case 1: `@lat,lng` wins over `!3d!4d` in the same URL; title decoded from /place/."""

    URL = (
        "https://www.google.com/maps/place/Some+Caf%C3%A9/@59.4372,24.7454,17z/"
        "data=!3m1!4b1!4m5!3m4!1s0x0:0x0!8m2!3d59.4372!4d24.7454"
    )

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_at_not_3d4d(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(59.4372)
        assert result.lng == pytest.approx(24.7454)

    def test_title_is_decoded_from_place_segment(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title == "Some Café"

    def test_address_is_none(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.address is None

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestOnly3d4dNoAt:
    """Case 2: only `!3d!4d` present (no `@`); title from /place/."""

    URL = "https://www.google.com/maps/place/Unnamed+Point/data=!4m5!3m4!1s0x0:0x0!8m2!3d51.5074!4d-0.1278"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_3d4d(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(51.5074)
        assert result.lng == pytest.approx(-0.1278)

    def test_title_is_decoded_from_place_segment(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title == "Unnamed Point"

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestQParamCoordinateNoTitle:
    """Case 3: `q=lat,lng` (a coordinate, not a name) -> title is None."""

    URL = "https://www.google.com/maps?q=48.8584,2.2945"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_q(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(48.8584)
        assert result.lng == pytest.approx(2.2945)

    def test_title_is_none_because_q_is_a_coordinate(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title is None

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestQueryParam:
    """Case 4: `query=lat,lng`."""

    URL = "https://www.google.com/maps/search/?api=1&query=40.6892,-74.0445"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_query(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(40.6892)
        assert result.lng == pytest.approx(-74.0445)

    def test_title_is_none(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title is None

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestLlParam:
    """Case 5: `ll=lat,lng`."""

    URL = "https://maps.google.com/maps?ll=35.6586,139.7454&z=16"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_ll(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(35.6586)
        assert result.lng == pytest.approx(139.7454)

    def test_title_is_none(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title is None

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestDestinationParam:
    """Case 6: `destination=lat,lng`."""

    URL = "https://www.google.com/maps/dir/?api=1&destination=37.8199,-122.4783"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_destination(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(37.8199)
        assert result.lng == pytest.approx(-122.4783)

    def test_title_is_none(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title is None

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestQNameWithLlCoordinatesFallbackTitle:
    """Case 7: `q=<name>&ll=lat,lng` -> coordinates from `ll`, title fallback from `q`."""

    URL = "https://www.google.com/maps?q=Statue+of+Liberty&ll=40.6892,-74.0445"

    def test_returns_resolved_point(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)

    def test_coordinates_come_from_ll(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.lat == pytest.approx(40.6892)
        assert result.lng == pytest.approx(-74.0445)

    def test_title_falls_back_to_decoded_q(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.title == "Statue of Liberty"

    def test_source_url_equals_input(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolvedPoint)
        assert result.source_url == self.URL


class TestNameOnlyNoCoordinatesIsUnsupportedFormat:
    """Case 8: `q=<name>` only, no coordinates in any source -> unsupported_format."""

    URL = "https://www.google.com/maps?q=Eiffel+Tower+Paris"

    def test_returns_resolve_error(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolveError)

    def test_error_kind_is_unsupported_format(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolveError)
        assert result.kind == "unsupported_format"


class TestInvalidLatRangeWithNoOtherSourceIsUnsupportedFormat:
    """Case 9: `@lat,lng` with lat out of [-90, 90] and no other source -> unsupported_format.

    The out-of-range `@` match must be discarded rather than accepted, and no
    fallback source is present in this URL, so parsing fails end to end.
    """

    URL = "https://www.google.com/maps/@999.123,24.7454,17z"

    def test_returns_resolve_error(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolveError)

    def test_error_kind_is_unsupported_format(self) -> None:
        result = parse_full_url(self.URL)

        assert isinstance(result, ResolveError)
        assert result.kind == "unsupported_format"


class TestGarbageInputNeverRaises:
    """Case 10: non-URL garbage input -> unsupported_format, no exception escapes."""

    INPUT = "not a url at all"

    def test_returns_resolve_error_without_raising(self) -> None:
        result = parse_full_url(self.INPUT)

        assert isinstance(result, ResolveError)

    def test_error_kind_is_unsupported_format(self) -> None:
        result = parse_full_url(self.INPUT)

        assert isinstance(result, ResolveError)
        assert result.kind == "unsupported_format"
