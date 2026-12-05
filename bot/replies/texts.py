"""Product-facing reply texts (English).

S-3 (onboarding) and the error screens (S-2/A, S-2/B, S-4) are defined here.
S-1 (resolved point) has no standalone text — it is rendered via
sendVenue/sendLocation with a keyboard.
"""

# S-3 — Onboarding (/start, /help). Source: ux/screens.md §S-3, updated by I2 s3
# (Apple Maps added, Bolt dropped — the S-1 keyboard only has Waze/Uber/Open in
# Google Maps, see bot/replies/keyboards.py).
ONBOARDING_TEXT = (
    "Send a Google Maps or Apple Maps link — get the place as a Telegram "
    "point with Waze and Uber buttons.\n"
    "\n"
    "Works with full Google Maps links and maps.app.goo.gl short links.\n"
    "\n"
    "Try it: paste a link now."
)

# S-2/A — link present but format unsupported (screens.md §S-2 variant A; I2 s3).
UNSUPPORTED_FORMAT_TEXT = (
    "Can't open this link yet.\nSupported: Google Maps links,\n"
    "maps.app.goo.gl short links, and Apple Maps links.\nSend one of those."
)

# S-2/B — Maps link present but resolve failed/broken/timeout (screens.md §S-2 variant B;
# I2 s3: no longer names a provider, since the link may be from either one).
RESOLVE_FAILED_TEXT = "Couldn't read that map link.\nIt may be broken or expired — send it\nagain, or send a different one."

# S-2/C — link resolved to a search, but no matching place was found (I2 s3, format 3
# geocoding). Distinct from RESOLVE_FAILED_TEXT: the link itself was fine, the address
# text inside it just didn't match any place.
PLACE_NOT_FOUND_TEXT = "Couldn't find this address.\nTry a link that points to a specific\nplace instead of a plain address."

# S-4 — no link found in the message at all (screens.md §S-4; I2 s3).
NO_LINK_TEXT = (
    "No Google Maps or Apple Maps link found.\nPaste a link (full or maps.app.goo.gl)\nand I'll turn it into a point."
)

# I2 s3: prefix on the venue address when the point comes from a weak link or from
# geocoding an address (point_source in {"link_weak", "geocoded"}) — these are not as
# reliable as a direct link/place-page match, so the reply asks the user to double-check.
CHECK_POINT_MARK = "Found by address — check the point"
