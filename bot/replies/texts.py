"""Product-facing reply texts (English).

Only S-3 (onboarding) and the temporary stub-reply text are defined here.
S-1/S-2/S-4 (resolved point / cannot resolve / no link found) are introduced
in GTG-005 once the resolver pipeline is implemented.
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

# Temporary reply for any non-command message until the resolver pipeline
# (GTG-002+) is wired up. Signals explicitly that this is not the final behavior.
STUB_REPLY_TEXT = (
    "Link resolving isn't wired up yet — this is a placeholder reply. "
    "The real Google Maps resolving logic lands in a follow-up task."
)
