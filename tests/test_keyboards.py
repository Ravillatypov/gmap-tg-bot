"""Tests for bot/replies/keyboards.py::build_s1_keyboard (task_001, GTG-005).

Covers the S-1 inline keyboard contract (US-3, api.md §3; GTG-004 spec.md §4.1
decision variant B — Bolt dropped from MVP scope, so row 2 carries exactly one
button, not `[Uber, Bolt]`): exact row layout (3 rows, one button each), exact
button texts ("Waze", "Uber", "Open in Google Maps"), and `url` values delegated
verbatim to the real GTG-004 builders (`build_waze`/`build_uber`/`build_gmaps`)
rather than any ad-hoc coordinate formatting reimplemented in the keyboard layer.
"""

from aiogram.types import InlineKeyboardMarkup

from bot.deeplinks.builders import build_gmaps, build_uber, build_waze
from bot.replies.keyboards import build_s1_keyboard

# Reference coordinate pair used across bot/deeplinks tests (tests/test_deeplinks.py).
_REF_LAT = 59.4372
_REF_LNG = 24.7454

# Southern/western hemisphere pair, to prove negative coordinates are forwarded
# to the builders unchanged rather than mangled by any keyboard-level formatting.
_NEG_LAT = -33.8688
_NEG_LNG = -151.2093


class TestBuildS1KeyboardReturnType:
    """The function must return a real aiogram InlineKeyboardMarkup instance."""

    def test_returns_inline_keyboard_markup(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert isinstance(result, InlineKeyboardMarkup)


class TestBuildS1KeyboardLayout:
    """Exactly 3 rows, one button per row (Bolt dropped — GTG-004 §4.1 variant B,
    so row 2 must be `[Uber]`, never `[Uber, Bolt]` nor an empty second slot).
    """

    def test_has_exactly_three_rows(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert len(result.inline_keyboard) == 3

    def test_each_row_has_exactly_one_button(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        for row in result.inline_keyboard:
            assert len(row) == 1

    def test_row_two_is_uber_only_not_uber_and_bolt(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)
        row_two = result.inline_keyboard[1]

        assert len(row_two) == 1
        assert row_two[0].text == "Uber"


class TestBuildS1KeyboardButtonTexts:
    """Button texts must match screens.md/api.md §3 exactly, no paraphrasing."""

    def test_row_one_text_is_waze(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[0][0].text == "Waze"

    def test_row_two_text_is_uber(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[1][0].text == "Uber"

    def test_row_three_text_is_open_in_google_maps(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[2][0].text == "Open in Google Maps"


class TestBuildS1KeyboardUrlsDelegateToRealBuilders:
    """Every button `url` must equal the corresponding GTG-004 builder's output
    for the same coordinates — no independent coordinate formatting in the
    keyboard layer. Checked for both the reference pair and a negative-hemisphere
    pair, so sign handling passed through unchanged is also covered.
    """

    def test_waze_button_url_matches_build_waze_for_reference_point(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[0][0].url == build_waze(_REF_LAT, _REF_LNG)

    def test_uber_button_url_matches_build_uber_for_reference_point(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[1][0].url == build_uber(_REF_LAT, _REF_LNG)

    def test_gmaps_button_url_matches_build_gmaps_for_reference_point(self) -> None:
        result = build_s1_keyboard(_REF_LAT, _REF_LNG)

        assert result.inline_keyboard[2][0].url == build_gmaps(_REF_LAT, _REF_LNG)

    def test_waze_button_url_matches_build_waze_for_negative_coordinates(self) -> None:
        result = build_s1_keyboard(_NEG_LAT, _NEG_LNG)

        assert result.inline_keyboard[0][0].url == build_waze(_NEG_LAT, _NEG_LNG)

    def test_uber_button_url_matches_build_uber_for_negative_coordinates(self) -> None:
        result = build_s1_keyboard(_NEG_LAT, _NEG_LNG)

        assert result.inline_keyboard[1][0].url == build_uber(_NEG_LAT, _NEG_LNG)

    def test_gmaps_button_url_matches_build_gmaps_for_negative_coordinates(self) -> None:
        result = build_s1_keyboard(_NEG_LAT, _NEG_LNG)

        assert result.inline_keyboard[2][0].url == build_gmaps(_NEG_LAT, _NEG_LNG)
