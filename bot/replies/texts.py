"""Product-facing reply texts (English).

S-3 (onboarding) and the error screens (S-2/A, S-2/B, S-4) are defined here.
S-1 (resolved point) has no standalone text — it is rendered via
sendVenue/sendLocation with a keyboard.
"""

# S-3 — Onboarding (/start, /help). Source: ux/screens.md §S-3.
ONBOARDING_TEXT = (
    "Send a Google Maps link — get the place as a Telegram point with Waze, "
    "Uber and Bolt buttons.\n"
    "\n"
    "Works with full Google Maps links and maps.app.goo.gl short links.\n"
    "\n"
    "Try it: paste a link now."
)

# S-2/A — link present but format unsupported / not Google Maps (screens.md §S-2 variant A).
UNSUPPORTED_FORMAT_TEXT = (
    "Can't open this link yet.\nSupported: Google Maps links and\nmaps.app.goo.gl short links.\nSend one of those."
)

# S-2/B — Maps link present but resolve failed/broken/timeout (screens.md §S-2 variant B).
RESOLVE_FAILED_TEXT = (
    "Couldn't read that Google Maps link.\nIt may be broken or expired — send it\nagain, or send a different one."
)

# S-4 — no link found in the message at all (screens.md §S-4).
NO_LINK_TEXT = "No Google Maps link found.\nPaste a link (full or maps.app.goo.gl)\nand I'll turn it into a point."
