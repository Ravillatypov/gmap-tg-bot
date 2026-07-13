"""Tests for the finalized domain types in bot/models.py (task_001, GTG-002).

Covers construction of ResolvedPoint / ResolveError, field access, and the
ResolveErrorKind Literal alias becoming importable (spec: kind is narrowed to
Literal["not_a_link", "unsupported_format", "resolve_failed"]).
"""

import dataclasses

import pytest

from bot.models import ResolvedPoint, ResolveError, ResolveErrorKind


class TestResolvedPoint:
    def test_construction_with_all_fields(self) -> None:
        point = ResolvedPoint(
            lat=48.8584,
            lng=2.2945,
            title="Eiffel Tower",
            address="Champ de Mars, Paris",
            source_url="https://maps.google.com/?q=48.8584,2.2945",
        )

        assert point.lat == 48.8584
        assert point.lng == 2.2945
        assert point.title == "Eiffel Tower"
        assert point.address == "Champ de Mars, Paris"
        assert point.source_url == "https://maps.google.com/?q=48.8584,2.2945"

    def test_construction_with_none_title_and_address(self) -> None:
        point = ResolvedPoint(
            lat=0.0,
            lng=0.0,
            title=None,
            address=None,
            source_url="https://maps.google.com/?q=0,0",
        )

        assert point.title is None
        assert point.address is None

    def test_is_a_dataclass(self) -> None:
        assert dataclasses.is_dataclass(ResolvedPoint)


class TestResolveError:
    @pytest.mark.parametrize(
        "kind",
        ["not_a_link", "unsupported_format", "resolve_failed"],
    )
    def test_construction_with_each_valid_kind(self, kind: str) -> None:
        error = ResolveError(kind=kind)

        assert error.kind == kind

    def test_is_a_dataclass(self) -> None:
        assert dataclasses.is_dataclass(ResolveError)


class TestResolveErrorKind:
    def test_resolve_error_kind_is_importable(self) -> None:
        # ResolveErrorKind is a Literal type alias; runtime construction with a
        # valid member is the only feasible check (Literal itself is checked
        # statically by a typechecker, absent from this repo's toolchain).
        assert ResolveErrorKind is not None

    def test_resolve_error_kind_members_construct_resolve_error(self) -> None:
        import typing

        members = typing.get_args(ResolveErrorKind)

        assert set(members) == {"not_a_link", "unsupported_format", "resolve_failed"}
        for member in members:
            assert ResolveError(kind=member).kind == member
