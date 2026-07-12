"""Minimal domain type stubs (spec §5.7). No logic - populated in GTG-002+."""

from dataclasses import dataclass


@dataclass
class ResolvedPoint:
    lat: float
    lng: float
    title: str | None
    address: str | None
    source_url: str


@dataclass
class ResolveError:
    kind: str  # 'not_a_link' | 'unsupported_format' | 'resolve_failed'
