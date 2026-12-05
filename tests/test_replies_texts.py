"""Tests for bot/replies/texts.py: ONBOARDING_TEXT (S-3) and the S-2/A, S-2/B, S-4 error texts.

Source of truth for S-3 wording: ~/aiDB/products/gmap-tg/definition/ux/screens.md.
Content is checked via key-fragment substring matches, not brittle full equality,
since exact copy may be edited later (see task_003 test strategy).

STUB_REPLY_TEXT and its tests are removed here (task_004, spec.md sec 5.4): the
placeholder is replaced by the real S-2/A, S-2/B, S-4 error texts once
bot/handlers/message.py stops sending it (bot/replies/texts.py still defines
STUB_REPLY_TEXT itself until the task_004 developer step deletes it - removing
its tests here is a deliberate part of the red-test delta, not an omission).
"""

from bot.replies import texts


def test_onboarding_text_exists_and_is_string() -> None:
    assert hasattr(texts, "ONBOARDING_TEXT")
    assert isinstance(texts.ONBOARDING_TEXT, str)


def test_onboarding_text_is_non_empty() -> None:
    assert texts.ONBOARDING_TEXT.strip() != ""


def test_onboarding_text_contains_key_s3_fragments() -> None:
    onboarding_text_lower = texts.ONBOARDING_TEXT.lower()

    assert "google maps" in onboarding_text_lower
    assert "waze" in onboarding_text_lower
    assert "uber" in onboarding_text_lower
    assert "maps.app.goo.gl" in onboarding_text_lower
    assert "paste a link" in onboarding_text_lower


def test_onboarding_text_names_apple_maps() -> None:
    assert "apple maps" in texts.ONBOARDING_TEXT.lower()


def test_onboarding_text_does_not_mention_bolt() -> None:
    # I2 s3: the keyboard only has Waze and Uber buttons, so Bolt leaves the onboarding copy.
    assert "bolt" not in texts.ONBOARDING_TEXT.lower()


def test_onboarding_text_does_not_use_forbidden_framing() -> None:
    # screens.md S-3 explicitly forbids the "Hi, I'm a bot that..." framing.
    assert not texts.ONBOARDING_TEXT.strip().lower().startswith("hi, i'm a bot")


def test_unsupported_format_text_exists_and_is_string() -> None:
    assert hasattr(texts, "UNSUPPORTED_FORMAT_TEXT")
    assert isinstance(texts.UNSUPPORTED_FORMAT_TEXT, str)


def test_unsupported_format_text_is_non_empty() -> None:
    assert texts.UNSUPPORTED_FORMAT_TEXT.strip() != ""


def test_unsupported_format_text_mentions_short_link_domain() -> None:
    unsupported_format_text_lower = texts.UNSUPPORTED_FORMAT_TEXT.lower()

    assert "maps.app.goo.gl" in unsupported_format_text_lower


def test_unsupported_format_text_names_apple_maps() -> None:
    assert "apple maps" in texts.UNSUPPORTED_FORMAT_TEXT.lower()


def test_resolve_failed_text_exists_and_is_string() -> None:
    assert hasattr(texts, "RESOLVE_FAILED_TEXT")
    assert isinstance(texts.RESOLVE_FAILED_TEXT, str)


def test_resolve_failed_text_is_non_empty() -> None:
    assert texts.RESOLVE_FAILED_TEXT.strip() != ""


def test_resolve_failed_text_mentions_broken_or_expired() -> None:
    assert "broken or expired" in texts.RESOLVE_FAILED_TEXT.lower()


def test_resolve_failed_text_has_no_provider_name() -> None:
    resolve_failed_text_lower = texts.RESOLVE_FAILED_TEXT.lower()

    assert "google" not in resolve_failed_text_lower
    assert "apple" not in resolve_failed_text_lower


def test_resolve_failed_text_says_that_map_link() -> None:
    assert "that map link" in texts.RESOLVE_FAILED_TEXT.lower()


def test_no_link_text_exists_and_is_string() -> None:
    assert hasattr(texts, "NO_LINK_TEXT")
    assert isinstance(texts.NO_LINK_TEXT, str)


def test_no_link_text_is_non_empty() -> None:
    assert texts.NO_LINK_TEXT.strip() != ""


def test_no_link_text_names_both_providers() -> None:
    no_link_text_lower = texts.NO_LINK_TEXT.lower()

    assert "apple maps" in no_link_text_lower
    assert "google maps" in no_link_text_lower


def test_no_link_text_no_longer_google_only() -> None:
    # I2 s3: the old Google-only wording "No Google Maps link found" is replaced.
    assert "no google maps link" not in texts.NO_LINK_TEXT.lower()


def test_check_point_mark_is_exact() -> None:
    # Exact copy with the long dash (U+2014): the venue reconciliation line.
    assert texts.CHECK_POINT_MARK == "Found by address \u2014 check the point"


def test_place_not_found_text_starts_with_expected_phrase() -> None:
    assert isinstance(texts.PLACE_NOT_FOUND_TEXT, str)
    assert texts.PLACE_NOT_FOUND_TEXT.startswith("Couldn't find this address")
