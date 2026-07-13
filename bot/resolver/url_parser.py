"""Extract coordinates (+ best-effort title) from a full Google Maps URL. No network calls."""

import re
from urllib.parse import parse_qsl, unquote_plus, urlsplit

from bot.models import ResolvedPoint, ResolveError

_DEC = r"-?\d+\.\d+"
_AT_RE = re.compile(rf"@({_DEC}),({_DEC})")
_3D4D_RE = re.compile(rf"!3d({_DEC})!4d({_DEC})")
_COORD_PAIR_RE = re.compile(rf"^({_DEC}),({_DEC})$")
_PLACE_RE = re.compile(r"/place/([^/]+)/")


def _valid(lat: float, lng: float) -> tuple[float, float] | None:
    if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
        return lat, lng
    return None


def _from_at(url: str) -> tuple[float, float] | None:
    m = _AT_RE.search(url)
    if not m:
        return None
    return _valid(float(m.group(1)), float(m.group(2)))


def _from_3d4d(url: str) -> tuple[float, float] | None:
    m = _3D4D_RE.search(url)
    if not m:
        return None
    return _valid(float(m.group(1)), float(m.group(2)))


def _query_params(url: str) -> dict[str, str]:
    query = urlsplit(url).query
    return dict(parse_qsl(query, keep_blank_values=False))


def _from_q_query_ll(params: dict[str, str]) -> tuple[float, float] | None:
    for key in ("q", "query", "ll"):
        value = params.get(key)
        if value is None:
            continue
        m = _COORD_PAIR_RE.match(value.strip())
        if m:
            result = _valid(float(m.group(1)), float(m.group(2)))
            if result:
                return result
    return None


def _from_destination(params: dict[str, str]) -> tuple[float, float] | None:
    value = params.get("destination")
    if value is None:
        return None
    m = _COORD_PAIR_RE.match(value.strip())
    if not m:
        return None
    return _valid(float(m.group(1)), float(m.group(2)))


def _extract_title(url: str, params: dict[str, str]) -> str | None:
    path = urlsplit(url).path
    place_match = _PLACE_RE.search(path)
    if place_match:
        name = unquote_plus(place_match.group(1)).strip()
        if name and not _COORD_PAIR_RE.match(name):
            return name
    q_value = params.get("q")
    if q_value is not None:
        name = unquote_plus(q_value).strip()
        if name and not _COORD_PAIR_RE.match(name):
            return name
    return None


def parse_full_url(url: str) -> ResolvedPoint | ResolveError:
    try:
        params = _query_params(url)
        coords = _from_at(url) or _from_3d4d(url) or _from_q_query_ll(params) or _from_destination(params)
        if coords is None:
            return ResolveError("unsupported_format")
        lat, lng = coords
        title = _extract_title(url, params)
        return ResolvedPoint(lat=lat, lng=lng, title=title, address=None, source_url=url)
    except Exception:
        return ResolveError("unsupported_format")
