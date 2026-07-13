"""Build https universal launch links from a resolved point (US-3, api.md §3).

These are pure, deterministic functions: `(lat, lng) -> https URL`, used to populate
inline URL buttons. Telegram inline URL buttons only accept `http`/`https`/`tg://`
schemes, so every builder in this module emits `https`, never a custom scheme.

`build_bolt` is intentionally NOT implemented here: Bolt was dropped from MVP scope
by an explicit owner decision at the gate (spec.md §4.1, variant B). Bringing Bolt
back is a separate, future task; this module has no placeholder or stub for it.
"""


def _format_coord(value: float) -> str:
    """Format a WGS-84 coordinate for a URL query, no separators.

    Rounds to 7 fractional digits (deterministic, removes float noise such as
    `59.437199999999995`), then strips redundant trailing zeros and a trailing
    dot. The result is only digits, an optional leading `-`, and an optional
    `.` — no thousands separators, no whitespace.
    """
    formatted = f"{value:.7f}".rstrip("0").rstrip(".")
    if formatted in ("-0", ""):
        return "0"
    return formatted


def build_gmaps(lat: float, lng: float) -> str:
    """Build an "open in Google Maps" universal link for the given point."""
    return f"https://www.google.com/maps/search/?api=1&query={_format_coord(lat)},{_format_coord(lng)}"


def build_waze(lat: float, lng: float) -> str:
    """Build a Waze universal link for the given point.

    The comma between `LAT` and `LNG` is literal (built via an f-string), never
    percent-encoded as `%2C`.
    """
    return f"https://waze.com/ul?ll={_format_coord(lat)},{_format_coord(lng)}&navigate=yes"


def build_uber(lat: float, lng: float) -> str:
    """Build an Uber universal link for the given point.

    `dropoff[latitude]`/`dropoff[longitude]` are two separate query
    parameters. The square brackets in those keys are fixed, non-user
    input, so they are baked into the f-string as the literal `%5B`/`%5D`
    percent-encoding directly, never computed via `urllib.parse`. The
    coordinates themselves go through `_format_coord`; there is no comma to
    percent-encode here since each coordinate is its own parameter.
    """
    return (
        "https://m.uber.com/ul/?action=setPickup&pickup=my_location"
        f"&dropoff%5Blatitude%5D={_format_coord(lat)}"
        f"&dropoff%5Blongitude%5D={_format_coord(lng)}"
    )
