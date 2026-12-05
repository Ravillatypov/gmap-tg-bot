"""Tests for the finalized domain types in bot/models.py (task_001, GTG-002;
extended in GTG-008 task_001 with provider/point_source and place_not_found).

Covers construction of ResolvedPoint / ResolveError, field access, and the
ResolveErrorKind Literal alias becoming importable (spec: kind is narrowed to
Literal["not_a_link", "unsupported_format", "resolve_failed", "place_not_found"]).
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

    def test_provider_and_point_source_default_values(self) -> None:
        point = ResolvedPoint(
            lat=48.8584,
            lng=2.2945,
            title="Eiffel Tower",
            address="Champ de Mars, Paris",
            source_url="https://maps.google.com/?q=48.8584,2.2945",
        )

        assert point.provider == "google"
        assert point.point_source == "link"

    def test_provider_explicit_apple_value(self) -> None:
        point = ResolvedPoint(
            lat=48.8584,
            lng=2.2945,
            title=None,
            address=None,
            source_url="https://maps.apple/p/AbCdEf12",
            provider="apple",
        )

        assert point.provider == "apple"

    @pytest.mark.parametrize(
        "point_source",
        ["link", "link_weak", "place_page", "geocoded"],
    )
    def test_point_source_explicit_value_for_each_literal(self, point_source: str) -> None:
        point = ResolvedPoint(
            lat=0.0,
            lng=0.0,
            title=None,
            address=None,
            source_url="https://maps.google.com/?q=0,0",
            point_source=point_source,
        )

        assert point.point_source == point_source

    def test_positional_construction_with_five_args_still_works(self) -> None:
        # Pre-existing call sites (url_parser.py, resolve_api.py) construct
        # ResolvedPoint positionally with exactly five arguments; the new
        # fields must stay last and keep defaults so this remains valid.
        point = ResolvedPoint(
            48.8584,
            2.2945,
            "Eiffel Tower",
            "Champ de Mars, Paris",
            "https://maps.google.com/?q=48.8584,2.2945",
        )

        assert point.provider == "google"
        assert point.point_source == "link"


class TestResolveError:
    @pytest.mark.parametrize(
        "kind",
        ["not_a_link", "unsupported_format", "resolve_failed", "place_not_found"],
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

        assert set(members) == {
            "not_a_link",
            "unsupported_format",
            "resolve_failed",
            "place_not_found",
        }
        for member in members:
            assert ResolveError(kind=member).kind == member
