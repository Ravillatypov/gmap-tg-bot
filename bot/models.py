"""Domain types for the resolve pipeline (spec §5.7 of GTG-001, finalized in GTG-002)."""

from dataclasses import dataclass
from typing import Literal

ResolveErrorKind = Literal["not_a_link", "unsupported_format", "resolve_failed", "place_not_found"]

Provider = Literal["google", "apple"]


@dataclass
class ResolvedPoint:
    lat: float
    lng: float
    title: str | None
    address: str | None
    source_url: str
    provider: Provider = "google"
    point_source: Literal["link", "link_weak", "place_page", "geocoded"] = "link"


@dataclass
class ResolveError:
    kind: ResolveErrorKind
