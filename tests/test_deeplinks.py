"""Tests for bot/deeplinks/builders.py::build_gmaps/build_waze/build_uber and
_format_coord (task_001, task_002 and task_003, GTG-004).

Covers the "open in Google Maps" universal link builder (US-3, api.md §3): exact
template match for the reference coordinate pair, `_format_coord` edge cases
(integer coordinate, >7 fraction digits rounding) exercised only through the
public `build_gmaps` entry point, a non-tautological formatting invariant on the
resulting URL, and the https-only scheme guarantee. It also covers the Waze
universal link builder `build_waze` (spec.md §5.2 cases 1, 4, part of 9): exact
template match for the reference coordinate pair, sign preservation for
negative-hemisphere coordinates, and the https-only scheme guarantee. It also
covers the Uber universal link builder `build_uber` (spec.md §5.2 cases 2, 5,
part of 9): exact template match for the reference coordinate pair with the two
separate query parameters and literal `%5B`/`%5D` encoding of the
`dropoff[latitude]`/`dropoff[longitude]` keys, the presence of that literal
encoding (and absence of raw `[`/`]`) for a second coordinate pair, and the
https-only scheme guarantee. `build_bolt` is intentionally out of scope for the
whole of GTG-004 (spec.md §4.1, decision variant B) and has no test here.
"""

import re

import pytest

from bot.deeplinks.builders import build_gmaps, build_uber, build_waze

# Matches a decimal number with more than 7 digits after the dot, or a decimal
# number whose fractional part ends in a redundant trailing zero (i.e. is not
# in lowest/minimal representation). Used to assert the formatting invariant
# without recomputing the expected string through _format_coord itself.
_TOO_MANY_FRACTION_DIGITS_RE = re.compile(r"\.\d{8,}(?:[,&]|$)")
_TRAILING_ZERO_FRACTION_RE = re.compile(r"\.\d*0(?:[,&]|$)")


class TestBuildGmapsExactTemplate:
    """Case 3 (spec.md §5.2): exact template match for the reference point."""

    def test_reference_coordinates_produce_exact_url(self) -> None:
        result = build_gmaps(59.4372, 24.7454)

        assert result == ("https://www.google.com/maps/search/?api=1&query=59.4372,24.7454")


class TestFormatCoordIntegerCoordinate:
    """Case 6: an integer-valued float coordinate must not carry a `.0` suffix."""

    def test_integer_latitude_has_no_trailing_dot_zero(self) -> None:
        result = build_gmaps(45.0, 24.7454)

        assert "query=45,24.7454" in result

    def test_integer_longitude_has_no_trailing_dot_zero(self) -> None:
        result = build_gmaps(59.4372, 45.0)

        assert "query=59.4372,45" in result


class TestFormatCoordRoundingToSevenDigits:
    """Case 7: fractions longer than 7 digits are rounded, not truncated."""

    def test_long_fraction_is_rounded_to_seven_digits(self) -> None:
        result = build_gmaps(59.437212345, 24.7454)

        assert "query=59.4372123,24.7454" in result


class TestFormattingInvariant:
    """Case 8: property-based check on the emitted URL, not a tautological string
    comparison recomputed via _format_coord. No fractional part may have more
    than 7 digits after the dot, and no fractional part may end in a redundant
    trailing zero (which would mean _format_coord failed to strip it).
    """

    @pytest.mark.parametrize(
        ("lat", "lng"),
        [
            (59.4372, 24.7454),
            (45.0, 24.7454),
            (59.4372, 45.0),
            (59.437212345, 24.7454),
            (-59.4372, -24.7454),
            (0.1, 0.2),
        ],
    )
    def test_no_more_than_seven_fraction_digits(self, lat: float, lng: float) -> None:
        result = build_gmaps(lat, lng)

        assert not _TOO_MANY_FRACTION_DIGITS_RE.search(result)

    @pytest.mark.parametrize(
        ("lat", "lng"),
        [
            (59.4372, 24.7454),
            (45.0, 24.7454),
            (59.4372, 45.0),
            (59.437212345, 24.7454),
            (-59.4372, -24.7454),
        ],
    )
    def test_no_redundant_trailing_zero_in_fraction(self, lat: float, lng: float) -> None:
        result = build_gmaps(lat, lng)

        assert not _TRAILING_ZERO_FRACTION_RE.search(result)


class TestBuildGmapsSchemeIsHttps:
    """Part of case 9: inline URL buttons only accept http/https/tg://, and
    every builder in this module must emit https, never a custom scheme.
    """

    def test_starts_with_https_scheme(self) -> None:
        result = build_gmaps(59.4372, 24.7454)

        assert result.startswith("https://")

    def test_starts_with_https_scheme_for_negative_coordinates(self) -> None:
        result = build_gmaps(-59.4372, -24.7454)

        assert result.startswith("https://")


class TestBuildWazeExactTemplate:
    """Case 1 (spec.md §5.2): exact template match for the reference point.

    The comma between `LAT` and `LNG` in `ll=LAT,LNG` must be literal (built via
    an f-string), never percent-encoded as `%2C`.
    """

    def test_reference_coordinates_produce_exact_url(self) -> None:
        result = build_waze(59.4372, 24.7454)

        assert result == "https://waze.com/ul?ll=59.4372,24.7454&navigate=yes"


class TestBuildWazeNegativeCoordinates:
    """Case 4 (spec.md §5.2): southern/western hemisphere coordinates must not
    have their `-` sign stripped or otherwise mangled by _format_coord.
    """

    def test_negative_latitude_and_longitude_preserve_sign(self) -> None:
        result = build_waze(-33.8688, -151.2093)

        assert result == "https://waze.com/ul?ll=-33.8688,-151.2093&navigate=yes"


class TestBuildWazeSchemeIsHttps:
    """Part of case 9 (spec.md §5.2): build_waze must always emit a universal
    `https://` link, never the native `waze://` scheme nor plain `http://`.
    """

    def test_starts_with_https_scheme(self) -> None:
        result = build_waze(59.4372, 24.7454)

        assert result.startswith("https://")

    def test_starts_with_https_scheme_for_negative_coordinates(self) -> None:
        result = build_waze(-33.8688, -151.2093)

        assert result.startswith("https://")

    def test_does_not_use_native_waze_scheme(self) -> None:
        result = build_waze(59.4372, 24.7454)

        assert not result.startswith("waze://")

    def test_does_not_use_plain_http_scheme(self) -> None:
        result = build_waze(59.4372, 24.7454)

        assert not result.startswith("http://")


class TestBuildUberExactTemplate:
    """Case 2 (spec.md §5.2): exact template match for the reference point.

    Two separate query parameters (`dropoff[latitude]`, `dropoff[longitude]`),
    with the square brackets in the keys encoded literally as `%5B`/`%5D` (never
    left as raw `[`/`]`, never percent-decoded, never run through
    `urllib.parse`-style encoding of the whole query string).
    """

    def test_reference_coordinates_produce_exact_url(self) -> None:
        result = build_uber(59.4372, 24.7454)

        assert result == (
            "https://m.uber.com/ul/?action=setPickup&pickup=my_location"
            "&dropoff%5Blatitude%5D=59.4372&dropoff%5Blongitude%5D=24.7454"
        )


class TestBuildUberBracketEncoding:
    """Case 5 (spec.md §5.2): a second coordinate pair, including a negative
    longitude, must still carry the literal `%5B`/`%5D` encoding, and the raw
    `[`/`]` characters must never appear in the output.
    """

    def test_literal_percent_encoded_brackets_are_present(self) -> None:
        result = build_uber(51.5074, -0.1278)

        assert "%5B" in result
        assert "%5D" in result

    def test_raw_square_brackets_are_absent(self) -> None:
        result = build_uber(51.5074, -0.1278)

        assert "[" not in result
        assert "]" not in result

    def test_dropoff_keys_are_bracket_encoded_for_this_pair(self) -> None:
        result = build_uber(51.5074, -0.1278)

        assert "dropoff%5Blatitude%5D=51.5074" in result
        assert "dropoff%5Blongitude%5D=-0.1278" in result


class TestBuildUberSchemeIsHttps:
    """Part of case 9 (spec.md §5.2): build_uber must always emit a universal
    `https://` link, never the native `uber://` scheme nor plain `http://`.
    """

    def test_starts_with_https_scheme(self) -> None:
        result = build_uber(59.4372, 24.7454)

        assert result.startswith("https://")

    def test_starts_with_https_scheme_for_negative_coordinates(self) -> None:
        result = build_uber(51.5074, -0.1278)

        assert result.startswith("https://")

    def test_does_not_use_native_uber_scheme(self) -> None:
        result = build_uber(59.4372, 24.7454)

        assert not result.startswith("uber://")

    def test_does_not_use_plain_http_scheme(self) -> None:
        result = build_uber(59.4372, 24.7454)

        assert not result.startswith("http://")
