"""Tests for bot/resolver/detect.py: find and classify the first Google or Apple
Maps link in free-form message text (task_002, GTG-002, spec §5.2 / §5.7; extended
in GTG-008 task_001 with Apple hosts, provider, and raw_url).

detect() must scan URLs left-to-right (order of appearance), classify each candidate
by host/path, and return the first one that qualifies as a Maps link
(full_url | short_link | unsupported_link). Non-Maps URLs are skipped silently and do
not short-circuit the scan. No qualifying link -> DetectedLink("no_link", None, None, None).
Every qualifying link also carries a provider ("google" | "apple") and, when the
trailing-punctuation rstrip trimmed the matched candidate, the untrimmed raw_url.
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

    def test_provider_is_none_iff_no_link(self) -> None:
        no_link_result = detect("nothing here")
        assert no_link_result.provider is None
        assert no_link_result.raw_url is None

        maps_result = detect("https://maps.app.goo.gl/abc123")
        assert maps_result.provider is not None


class TestAppleShortLink:
    def test_apple_short_link_detected_as_is(self) -> None:
        text = "https://maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/AbCdEf12"
        assert result.raw_url is None

    def test_apple_short_link_uppercase_host_is_detected(self) -> None:
        text = "https://MAPS.APPLE/p/AbCdEf12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"

    def test_apple_short_link_id_of_six_chars_is_the_boundary(self) -> None:
        text = "https://maps.apple/p/AbCdEf"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"

    def test_apple_short_link_id_of_five_chars_is_unsupported(self) -> None:
        text = "https://maps.apple/p/AbCdE"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_apple_short_link_id_with_dot_underscore_tilde_hyphen(self) -> None:
        text = "https://maps.apple/p/Ab.Cd_Ef~Gh-12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/Ab.Cd_Ef~Gh-12"


class TestAppleUnsupportedLink:
    def test_maps_apple_root_path_is_unsupported(self) -> None:
        text = "https://maps.apple/"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_without_any_path_is_unsupported(self) -> None:
        text = "https://maps.apple"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_p_id_too_short_is_unsupported(self) -> None:
        text = "https://maps.apple/p/abc"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_p_id_with_extra_trailing_segment_is_unsupported(self) -> None:
        text = "https://maps.apple/p/AbCdEf12/extra"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_with_query_instead_of_p_path_is_unsupported(self) -> None:
        text = "https://maps.apple/?ll=1,2"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_com_guides_is_unsupported(self) -> None:
        text = "https://maps.apple.com/guides"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_com_guides_with_subpath_is_unsupported(self) -> None:
        text = "https://maps.apple.com/guides/xyz"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_com_look_around_with_query_is_unsupported(self) -> None:
        text = "https://maps.apple.com/look-around?id=1"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"

    def test_maps_apple_com_imagecollection_is_unsupported(self) -> None:
        text = "https://maps.apple.com/imagecollection/xyz"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "apple"


class TestAppleFullUrl:
    def test_maps_apple_com_query_ll_and_q_is_full_url(self) -> None:
        text = "https://maps.apple.com/?ll=48.85,2.29&q=Cafe"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple.com/?ll=48.85,2.29&q=Cafe"

    def test_maps_apple_com_place_path_is_full_url(self) -> None:
        text = "https://maps.apple.com/place?auid=123"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "apple"

    def test_maps_apple_com_address_query_is_full_url(self) -> None:
        text = "https://maps.apple.com/?address=1+Infinite+Loop"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "apple"

    def test_maps_apple_com_root_is_full_url(self) -> None:
        text = "https://maps.apple.com/"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "apple"


class TestNotAppleMaps:
    def test_www_apple_com_maps_is_no_link(self) -> None:
        text = "https://www.apple.com/maps"

        result = detect(text)

        assert result.format == "no_link"
        assert result.provider is None

    def test_bare_apple_com_is_no_link(self) -> None:
        text = "https://apple.com/"

        result = detect(text)

        assert result.format == "no_link"
        assert result.provider is None

    def test_unrelated_subdomain_of_maps_apple_is_no_link(self) -> None:
        text = "https://foo.maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "no_link"
        assert result.provider is None

    def test_unrelated_subdomain_www_maps_apple_com_is_no_link(self) -> None:
        text = "https://www.maps.apple.com/?ll=1,2"

        result = detect(text)

        assert result.format == "no_link"
        assert result.provider is None


class TestGoogleProviderField:
    def test_full_url_has_google_provider(self) -> None:
        text = "https://www.google.com/maps/place/Eiffel+Tower/@48.8584,2.2945,17z"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "google"

    def test_short_link_has_google_provider(self) -> None:
        text = "https://maps.app.goo.gl/abc123"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "google"

    def test_legacy_unsupported_link_has_google_provider(self) -> None:
        text = "https://goo.gl/maps/xyz"

        result = detect(text)

        assert result.format == "unsupported_link"
        assert result.provider == "google"

    def test_no_link_has_no_provider_and_no_raw_url(self) -> None:
        result = detect("nothing to see here")

        assert result.format == "no_link"
        assert result.provider is None
        assert result.raw_url is None


class TestRawUrl:
    def test_apple_short_link_trailing_dot_is_part_of_id_in_raw_url_only(self) -> None:
        text = "https://maps.apple/p/Ab.Cd.Ef."

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/Ab.Cd.Ef"
        assert result.raw_url == "https://maps.apple/p/Ab.Cd.Ef."

    def test_apple_short_link_trailing_paren_sets_raw_url(self) -> None:
        text = "(https://maps.apple/p/AbCdEf12)"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/AbCdEf12"
        assert result.raw_url == "https://maps.apple/p/AbCdEf12)"

    def test_google_short_link_trailing_dot_sets_raw_url(self) -> None:
        text = "here you go: https://maps.app.goo.gl/xyz."

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "google"
        assert result.url == "https://maps.app.goo.gl/xyz"
        assert result.raw_url == "https://maps.app.goo.gl/xyz."

    def test_google_short_link_trailing_paren_sets_raw_url(self) -> None:
        text = "(see https://maps.app.goo.gl/xyz)"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "google"
        assert result.url == "https://maps.app.goo.gl/xyz"
        assert result.raw_url == "https://maps.app.goo.gl/xyz)"

    def test_no_trailing_punctuation_means_raw_url_is_none(self) -> None:
        text = "https://maps.app.goo.gl/abc123"

        result = detect(text)

        assert result.format == "short_link"
        assert result.url == "https://maps.app.goo.gl/abc123"
        assert result.raw_url is None


class TestIosShareMessage:
    def test_ios_share_message_apple_short_link_on_its_own_line(self) -> None:
        text = "Cafe de Flore\n172 Boulevard Saint-Germain, Paris\nhttps://maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/AbCdEf12"

    def test_ios_share_message_link_at_end_of_sentence_with_period(self) -> None:
        text = "Cafe de Flore\n172 Boulevard Saint-Germain, Paris\nSee it here: https://maps.apple/p/AbCdEf12."

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple/p/AbCdEf12"
        assert result.raw_url == "https://maps.apple/p/AbCdEf12."


class TestMixedProviders:
    def test_apple_then_google_picks_apple_first(self) -> None:
        text = "https://maps.apple/p/AbCdEf12 and also https://maps.app.goo.gl/abc123"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"

    def test_google_then_apple_picks_google_first(self) -> None:
        text = "https://maps.app.goo.gl/abc123 and also https://maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "google"

    def test_non_maps_url_then_apple_still_finds_apple(self) -> None:
        text = "https://example.com then https://maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "short_link"
        assert result.provider == "apple"


class TestMalformedAppleCandidateDoesNotCrash:
    def test_unclosed_ipv6_bracket_before_apple_host_does_not_raise(self) -> None:
        text = "http://[maps.apple/p/AbCdEf12"

        result = detect(text)

        assert result.format == "no_link"
        assert result.provider is None

    def test_malformed_candidate_before_valid_apple_full_url_still_finds_it(self) -> None:
        text = "http://[maps.apple/p/AbCdEf12 then https://maps.apple.com/?ll=1,2"

        result = detect(text)

        assert result.format == "full_url"
        assert result.provider == "apple"
        assert result.url == "https://maps.apple.com/?ll=1,2"
