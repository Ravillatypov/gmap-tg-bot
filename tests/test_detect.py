"""Tests for bot/resolver/detect.py: find and classify the first Google Maps link
in free-form message text (task_002, GTG-002, spec §5.2 / §5.7).

detect() must scan URLs left-to-right (order of appearance), classify each candidate
by host/path, and return the first one that qualifies as a Maps link
(full_url | short_link | unsupported_link). Non-Maps URLs are skipped silently and do
not short-circuit the scan. No qualifying link -> DetectedLink("no_link", None).
"""

import dataclasses

from bot.resolver.detect import DetectedLink, detect


class TestFullUrl:
    def test_full_url_detected_among_surrounding_words(self) -> None:
        text = "hey check this out https://www.google.com/maps/place/Eiffel+Tower/@48.8584,2.2945,17z thanks"

        result = detect(text)

        assert result.format == "full_url"
        assert result.url == "https://www.google.com/maps/place/Eiffel+Tower/@48.8584,2.2945,17z"

    def test_full_url_via_maps_subdomain_without_maps_path(self) -> None:
        text = "https://maps.google.com/?ll=35.6586,139.7454&z=16"

        result = detect(text)

        assert result.format == "full_url"
        assert result.url == "https://maps.google.com/?ll=35.6586,139.7454&z=16"


class TestShortLink:
    def test_short_link_detected(self) -> None:
        text = "https://maps.app.goo.gl/abc123"

        result = detect(text)

        assert result.format == "short_link"
        assert result.url == "https://maps.app.goo.gl/abc123"


class TestUnsupportedLink:
    def test_legacy_goo_gl_maps_link_is_unsupported(self) -> None:
        text = "https://goo.gl/maps/xyz"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.url == "https://goo.gl/maps/xyz"


class TestNoLink:
    def test_text_without_any_url(self) -> None:
        text = "let's meet at the usual place tomorrow, no link here"

        result = detect(text)

        assert result.format == "no_link"
        assert result.url is None

    def test_non_maps_url_is_no_link_not_unsupported(self) -> None:
        text = "check out https://example.com for details"

        result = detect(text)

        assert result.format == "no_link"
        assert result.url is None

    def test_google_host_without_maps_path_is_no_link(self) -> None:
        text = "search on https://www.google.com/search?q=hello"

        result = detect(text)

        assert result.format == "no_link"
        assert result.url is None

    def test_empty_text_is_no_link(self) -> None:
        result = detect("")

        assert result.format == "no_link"
        assert result.url is None


class TestMultipleLinksFirstMapsWins:
    def test_first_maps_link_wins_over_later_ones(self) -> None:
        text = (
            "first see https://example.com then "
            "https://maps.app.goo.gl/abc123 and also "
            "https://www.google.com/maps/place/Somewhere/@1.0,2.0,17z"
        )

        result = detect(text)

        assert result.format == "short_link"
        assert result.url == "https://maps.app.goo.gl/abc123"

    def test_non_maps_link_does_not_short_circuit_the_scan(self) -> None:
        text = "https://example.com https://goo.gl/maps/xyz https://maps.app.goo.gl/later"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.url == "https://goo.gl/maps/xyz"


class TestTrailingPunctuationTrimmed:
    def test_trailing_sentence_punctuation_not_included_in_url(self) -> None:
        text = "here you go: https://maps.app.goo.gl/xyz."

        result = detect(text)

        assert result.format == "short_link"
        assert result.url == "https://maps.app.goo.gl/xyz"

    def test_trailing_punctuation_in_parentheses_not_included_in_url(self) -> None:
        text = "(see https://maps.app.goo.gl/xyz)"

        result = detect(text)

        assert result.format == "short_link"
        assert result.url == "https://maps.app.goo.gl/xyz"


class TestMalformedCandidateDoesNotCrash:
    def test_unclosed_ipv6_bracket_candidate_does_not_raise(self) -> None:
        text = "look at http://[unclosed for details"

        result = detect(text)

        assert result.format == "no_link"
        assert result.url is None

    def test_malformed_candidate_before_valid_maps_link_still_finds_it(self) -> None:
        text = "broken one http://[unclosed then a real one https://www.google.com/maps/place/Somewhere/@1.0,2.0,17z"

        result = detect(text)

        assert result.format == "full_url"
        assert result.url == "https://www.google.com/maps/place/Somewhere/@1.0,2.0,17z"


class TestResultInvariants:
    def test_result_is_detected_link_instance(self) -> None:
        result = detect("https://maps.app.goo.gl/abc123")

        assert isinstance(result, DetectedLink)
        assert dataclasses.is_dataclass(result)

    def test_url_is_none_iff_no_link(self) -> None:
        no_link_result = detect("nothing here")
        assert no_link_result.format == "no_link"
        assert no_link_result.url is None

        maps_result = detect("https://maps.app.goo.gl/abc123")
        assert maps_result.format != "no_link"
        assert maps_result.url is not None
