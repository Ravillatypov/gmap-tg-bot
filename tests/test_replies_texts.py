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
    assert "bolt" in onboarding_text_lower
    assert "maps.app.goo.gl" in onboarding_text_lower
    assert "paste a link" in onboarding_text_lower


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


def test_resolve_failed_text_exists_and_is_string() -> None:
    assert hasattr(texts, "RESOLVE_FAILED_TEXT")
    assert isinstance(texts.RESOLVE_FAILED_TEXT, str)


def test_resolve_failed_text_is_non_empty() -> None:
    assert texts.RESOLVE_FAILED_TEXT.strip() != ""


def test_resolve_failed_text_mentions_broken_or_expired() -> None:
    assert "broken or expired" in texts.RESOLVE_FAILED_TEXT.lower()


def test_no_link_text_exists_and_is_string() -> None:
    assert hasattr(texts, "NO_LINK_TEXT")
    assert isinstance(texts.NO_LINK_TEXT, str)


def test_no_link_text_is_non_empty() -> None:
    assert texts.NO_LINK_TEXT.strip() != ""


def test_no_link_text_mentions_no_google_maps_link() -> None:
    assert "no google maps link" in texts.NO_LINK_TEXT.lower()
