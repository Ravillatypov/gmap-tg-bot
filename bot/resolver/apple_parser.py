"""Parse an Apple Maps URL into a strategy-agnostic shape. No network calls.

Implements seam s5 of ``definition/solutions/I2.md``: ``AppleParse`` is the
pure-data result of parsing a ``maps.apple.com`` URL's query string, and
``choose_strategy``/``geocode_text`` are the pure decision functions that the
(network-bound) resolution pipeline consults to pick how to resolve it. The
coordinate-pair validity and format rules mirror ``url_parser.py``'s
``_valid``/``_COORD_PAIR_RE`` so both Maps parsers agree on what counts as a
usable point.
"""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from bot.models import ResolveError

_DEC = r"-?\d+\.\d+"
_COORD_PAIR_RE = re.compile(rf"^({_DEC}),({_DEC})$")

# s8 id-param set consumed by apple_place_page.lookup.
_PLACE_ID_PARAMS = ("auid", "lsp", "place-id", "_provider")
# Params that identify a place on their own; lsp/_provider are provider codes
# and address nothing without one of these.
_PLACE_IDENTIFIER_PARAMS = ("auid", "place-id")

# Coordinate-bearing params in priority order: ll/coordinate tie for first
# priority, then q=<lat,lng>. sll is handled separately (it is always a weak
# district hint, never competes directly in this list).
_STRONG_COORD_PARAMS = ("ll", "coordinate", "q")


@dataclass(frozen=True)
class AppleParse:
    coords: tuple[float, float] | None
    strength: Literal["strong", "weak"] | None
    place_ref: dict[str, str] | None
    query: str | None
    address: str | None
    title: str | None
    bias: tuple[float, float] | None


def _valid(lat: float, lng: float) -> tuple[float, float] | None:
    if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
        return lat, lng
    return None


def _coord_pair(value: str) -> tuple[float, float] | None:
    m = _COORD_PAIR_RE.match(value.strip())
    if not m:
        return None
    return _valid(float(m.group(1)), float(m.group(2)))


def _strip_or_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def parse_apple_url(url: str) -> AppleParse | ResolveError:
    try:
        split = urlsplit(url)
        if not split.scheme or not split.netloc:
            return ResolveError("unsupported_format")
        params = dict(parse_qsl(split.query, keep_blank_values=False))

        coords: tuple[float, float] | None = None
        strength: Literal["strong", "weak"] | None = None
        for key in _STRONG_COORD_PARAMS:
            raw = params.get(key)
            if raw is None:
                continue
            pair = _coord_pair(raw)
            if pair is not None:
                coords, strength = pair, "strong"
                break

        bias: tuple[float, float] | None = None
        raw_sll = params.get("sll")
        if raw_sll is not None:
            bias = _coord_pair(raw_sll)

        if coords is None and bias is not None:
            coords, strength = bias, "weak"

        raw_q = params.get("q")
        query = None
        # Format check only (not range): an out-of-range pair like "95.0,10.0"
        # is still a coordinate pair and must not fall through to query.
        if raw_q is not None and _COORD_PAIR_RE.match(raw_q.strip()) is None:
            query = _strip_or_none(raw_q)

        title = _strip_or_none(params.get("name"))
        address = _strip_or_none(params.get("address"))

        place_ref: dict[str, str] | None = None
        id_params = {key: stripped for key in _PLACE_ID_PARAMS if (stripped := _strip_or_none(params.get(key))) is not None}
        if any(key in id_params for key in _PLACE_IDENTIFIER_PARAMS):
            place_ref = id_params

        return AppleParse(
            coords=coords,
            strength=strength,
            place_ref=place_ref,
            query=query,
            address=address,
            title=title,
            bias=bias,
        )
    except Exception:
        return ResolveError("unsupported_format")


def choose_strategy(
    p: AppleParse,
) -> Literal["link", "place_page", "geocode", "link_weak", "unsupported"]:
    if p.coords is not None and p.strength == "strong":
        return "link"
    if p.place_ref is not None:
        return "place_page"
    if geocode_text(p) is not None:
        return "geocode"
    if p.coords is not None and p.strength == "weak":
        return "link_weak"
    return "unsupported"


def geocode_text(p: AppleParse) -> str | None:
    if p.title and p.address:
        return f"{p.title}, {p.address}"
    if p.address:
        return p.address
    if p.query:
        return p.query
    return None
