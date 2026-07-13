"""Build the S-1 inline keyboard for a resolved point (US-3, api.md §3).

Row layout, one URL button per row:
    row 1: Waze
    row 2: Uber
    row 3: Open in Google Maps

Bolt is intentionally absent from row 2 (`[Uber, Bolt]` was the original
screens.md sketch, now stale): Bolt was dropped from MVP scope by an explicit
owner decision at the gate (GTG-004 spec.md §4.1, variant B), so row 2 carries
exactly one button, not an empty second slot.

This module only lays buttons out; it does not format coordinates itself —
every `url` is delegated verbatim to the corresponding GTG-004 builder in
`bot.deeplinks.builders`.
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.deeplinks.builders import build_gmaps, build_uber, build_waze


def build_s1_keyboard(lat: float, lng: float) -> InlineKeyboardMarkup:
    """Build the S-1 inline keyboard (Waze / Uber / Open in Google Maps) for a point."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Waze", url=build_waze(lat, lng))],
            [InlineKeyboardButton(text="Uber", url=build_uber(lat, lng))],
            [InlineKeyboardButton(text="Open in Google Maps", url=build_gmaps(lat, lng))],
        ]
    )
