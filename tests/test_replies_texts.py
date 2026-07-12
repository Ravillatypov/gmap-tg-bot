"""Tests for bot/replies/texts.py: ONBOARDING_TEXT (S-3) and STUB_REPLY_TEXT.

Source of truth for S-3 wording: ~/aiDB/products/gmap-tg/definition/ux/screens.md.
Content is checked via key-fragment substring matches, not brittle full equality,
since exact copy may be edited later (see task_003 test strategy).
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


def test_stub_reply_text_exists_and_is_string() -> None:
    assert hasattr(texts, "STUB_REPLY_TEXT")
    assert isinstance(texts.STUB_REPLY_TEXT, str)


def test_stub_reply_text_is_non_empty() -> None:
    assert texts.STUB_REPLY_TEXT.strip() != ""


def test_stub_reply_text_signals_temporary_state() -> None:
    stub_reply_text_lower = texts.STUB_REPLY_TEXT.lower()
    temporary_state_markers = ("not", "yet", "soon", "coming", "todo")

    assert any(marker in stub_reply_text_lower for marker in temporary_state_markers)
