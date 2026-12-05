"""Tests for bot/resolver/apple_parser.py (task_001, GTG-010).

Covers seam s5 of I2.md: `AppleParse`, `parse_apple_url`, `choose_strategy`,
`geocode_text` — all pure, no network. Table-driven coverage of: coordinate
source priority (`ll`/`coordinate` -> `q=<lat,lng>` -> `sll`) and strength
(strong vs weak), out-of-range coordinates falling through to the next
source, text field extraction (`title`/`query`/`address`), `place_ref`
assembly from the s8 id-param set, every branch (and priority order) of
`choose_strategy`, every branch of `geocode_text`, malformed URLs never
raising, and the module staying network-free (no `httpx` import).
"""

import ast
import inspect

import pytest

from bot.models import ResolveError
from bot.resolver.apple_parser import AppleParse, choose_strategy, geocode_text, parse_apple_url

# ---------------------------------------------------------------------------
# Coordinate sources: ll / coordinate / q=<pair> -> strong; sll only -> weak
# ---------------------------------------------------------------------------


class TestStrongCoordinateSources:
    """Each of ll, coordinate, q=<lat,lng> alone yields coords + strength='strong'."""

    @pytest.mark.parametrize(
        "url,expected_coords",
        [
            ("https://maps.apple.com/?ll=52.5200,13.4050", (52.5200, 13.4050)),
            ("https://maps.apple.com/?coordinate=48.8566,2.3522", (48.8566, 2.3522)),
            ("https://maps.apple.com/?q=40.7128,-74.0060", (40.7128, -74.0060)),
        ],
    )
    def test_coords_extracted(self, url: str, expected_coords: tuple[float, float]) -> None:
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx(expected_coords)

    @pytest.mark.parametrize(
        "url",
        [
            "https://maps.apple.com/?ll=52.5200,13.4050",
            "https://maps.apple.com/?coordinate=48.8566,2.3522",
            "https://maps.apple.com/?q=40.7128,-74.0060",
        ],
    )
    def test_strength_is_strong(self, url: str) -> None:
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.strength == "strong"

    def test_q_coordinate_pair_does_not_populate_query(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?q=40.7128,-74.0060")

        assert isinstance(result, AppleParse)
        assert result.query is None

    def test_out_of_range_q_pair_is_still_a_pair_not_query(self) -> None:
        # q=95.0,10.0 has valid pair *format* but lat=95.0 is out of range, so
        # it is not a coordinate source either -- but it must still be
        # recognized as a pair (by format) and excluded from `query`.
        result = parse_apple_url("https://maps.apple.com/?q=95.0,10.0")

        assert isinstance(result, AppleParse)
        assert result.query is None
        assert choose_strategy(result) == "unsupported"

    def test_out_of_range_q_pair_with_sll_yields_link_weak_not_geocode(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?q=95.0,10.0&sll=55.7,37.6")

        assert isinstance(result, AppleParse)
        assert result.query is None
        assert choose_strategy(result) == "link_weak"


class TestWeakSllOnly:
    """Only sll present -> strength='weak', coords == bias (district hint)."""

    URL = "https://maps.apple.com/?sll=51.5074,-0.1278"

    def test_strength_is_weak(self) -> None:
        result = parse_apple_url(self.URL)

        assert isinstance(result, AppleParse)
        assert result.strength == "weak"

    def test_coords_equal_bias(self) -> None:
        result = parse_apple_url(self.URL)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((51.5074, -0.1278))
        assert result.bias == pytest.approx((51.5074, -0.1278))


class TestNoCoordinatesAtAll:
    """No coordinate-bearing params -> coords=None, strength=None."""

    def test_all_coordinate_fields_none(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?name=Somewhere")

        assert isinstance(result, AppleParse)
        assert result.coords is None
        assert result.strength is None
        assert result.bias is None


# ---------------------------------------------------------------------------
# Coordinate source priority: ll/coordinate > q=<pair> > sll
# ---------------------------------------------------------------------------


class TestCoordinateSourcePriority:
    def test_ll_wins_over_q_and_sll(self) -> None:
        url = "https://maps.apple.com/?ll=1.0,2.0&q=3.0,4.0&sll=5.0,6.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((1.0, 2.0))
        assert result.strength == "strong"

    def test_coordinate_wins_over_q_and_sll(self) -> None:
        url = "https://maps.apple.com/?coordinate=1.0,2.0&q=3.0,4.0&sll=5.0,6.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((1.0, 2.0))
        assert result.strength == "strong"

    def test_out_of_range_ll_falls_through_to_valid_q(self) -> None:
        # lat=999 is out of [-90, 90] -> ll is discarded, q=<pair> wins instead.
        url = "https://maps.apple.com/?ll=999.0,2.0&q=3.0,4.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((3.0, 4.0))
        assert result.strength == "strong"

    def test_everything_out_of_range_except_sll_yields_weak(self) -> None:
        url = "https://maps.apple.com/?ll=999.0,2.0&q=999.0,4.0&sll=5.0,6.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((5.0, 6.0))
        assert result.strength == "weak"

    def test_sll_present_alongside_strong_source_becomes_bias_not_coords_source(self) -> None:
        url = "https://maps.apple.com/?ll=1.0,2.0&sll=5.0,6.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((1.0, 2.0))
        assert result.strength == "strong"
        assert result.bias == pytest.approx((5.0, 6.0))

    def test_sll_out_of_range_with_no_other_source_yields_no_bias_no_coords(self) -> None:
        url = "https://maps.apple.com/?sll=999.0,6.0"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.coords is None
        assert result.strength is None
        assert result.bias is None


# ---------------------------------------------------------------------------
# Text fields: name -> title, free-text q -> query, address -> address
# ---------------------------------------------------------------------------


class TestTextFieldExtraction:
    def test_name_becomes_title(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?name=Central+Park")

        assert isinstance(result, AppleParse)
        assert result.title == "Central Park"

    def test_free_text_q_becomes_query(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?q=Eiffel+Tower")

        assert isinstance(result, AppleParse)
        assert result.query == "Eiffel Tower"
        assert result.coords is None

    def test_address_field_extracted(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?address=221B+Baker+St%2C+London")

        assert isinstance(result, AppleParse)
        assert result.address == "221B Baker St, London"

    def test_blank_text_values_become_none(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?name=&q=&address=")

        assert isinstance(result, AppleParse)
        assert result.title is None
        assert result.query is None
        assert result.address is None

    def test_all_three_text_fields_together(self) -> None:
        url = "https://maps.apple.com/?name=The+Shard&q=some+area&address=32+London+Bridge+St"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.title == "The Shard"
        assert result.query == "some area"
        assert result.address == "32 London Bridge St"


# ---------------------------------------------------------------------------
# place_ref assembly (s8 id-param set: auid, lsp, place-id, _provider)
# ---------------------------------------------------------------------------


class TestPlaceRefAssembly:
    def test_auid_and_lsp_populate_place_ref(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?auid=12345&lsp=9902")

        assert isinstance(result, AppleParse)
        assert result.place_ref == {"auid": "12345", "lsp": "9902"}

    def test_place_id_and_provider_populate_place_ref(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?place-id=abc-def&_provider=al")

        assert isinstance(result, AppleParse)
        assert result.place_ref == {"place-id": "abc-def", "_provider": "al"}

    def test_foreign_params_are_filtered_out_of_place_ref(self) -> None:
        url = "https://maps.apple.com/?auid=12345&t=m&z=16&span=0.01,0.01"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.place_ref == {"auid": "12345"}

    def test_only_lsp_without_identifier_yields_no_place_ref(self) -> None:
        # lsp is a provider code, not an identifier on its own -> no place_ref.
        result = parse_apple_url("https://maps.apple.com/?lsp=9902")

        assert isinstance(result, AppleParse)
        assert result.place_ref is None

    def test_only_provider_without_identifier_yields_no_place_ref(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?_provider=al")

        assert isinstance(result, AppleParse)
        assert result.place_ref is None

    def test_no_id_params_at_all_yields_none(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?name=Somewhere")

        assert isinstance(result, AppleParse)
        assert result.place_ref is None

    def test_blank_auid_does_not_count_as_an_identifier(self) -> None:
        # auid=%20 decodes to a single space, which parse_qsl keeps (it is not
        # an empty string) but which carries no real identifier once stripped.
        url = "https://maps.apple.com/?auid=%20&address=221B+Baker+St"
        result = parse_apple_url(url)

        assert isinstance(result, AppleParse)
        assert result.place_ref is None
        assert choose_strategy(result) == "geocode"


# ---------------------------------------------------------------------------
# Malformed / degenerate URLs -> ResolveError("unsupported_format"), never raises
# ---------------------------------------------------------------------------


class TestMalformedUrlsNeverRaise:
    @pytest.mark.parametrize(
        "bad_url",
        [
            "http://[::1",  # unclosed IPv6 bracket in netloc -> urlsplit raises ValueError
            "not a url at all",
            "",
            "://missing-scheme",
            "maps.apple.com/?ll=55.7,37.6",  # no scheme
            "https:///?ll=1.0,2.0",  # no netloc
        ],
    )
    def test_error_kind_is_unsupported_format(self, bad_url: str) -> None:
        result = parse_apple_url(bad_url)

        assert isinstance(result, ResolveError)
        assert result.kind == "unsupported_format"


class TestUrlWithNoUsableParamsIsNotAnError:
    """A well-formed URL with no recognized params is AppleParse(all None), not an error."""

    def test_returns_apple_parse_with_all_none(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?z=16&t=m")

        assert isinstance(result, AppleParse)
        assert result.coords is None
        assert result.strength is None
        assert result.place_ref is None
        assert result.query is None
        assert result.address is None
        assert result.title is None
        assert result.bias is None


class TestRepeatedParamDoesNotRaise:
    """Duplicate query param -> dict(parse_qsl(...)) semantics (last wins); must not crash."""

    def test_duplicate_ll_does_not_raise(self) -> None:
        result = parse_apple_url("https://maps.apple.com/?ll=1.0,2.0&ll=3.0,4.0")

        assert isinstance(result, AppleParse)
        assert result.coords == pytest.approx((3.0, 4.0))


# ---------------------------------------------------------------------------
# choose_strategy: all 5 outcomes, strictly in priority order
# ---------------------------------------------------------------------------


def _parse(**kwargs: object) -> AppleParse:
    defaults: dict[str, object] = {
        "coords": None,
        "strength": None,
        "place_ref": None,
        "query": None,
        "address": None,
        "title": None,
        "bias": None,
    }
    defaults.update(kwargs)
    return AppleParse(**defaults)  # type: ignore[arg-type]


class TestChooseStrategyAllBranches:
    def test_strong_coords_alone_yields_link(self) -> None:
        p = _parse(coords=(1.0, 2.0), strength="strong")

        assert choose_strategy(p) == "link"

    def test_place_ref_alone_yields_place_page(self) -> None:
        p = _parse(place_ref={"auid": "1"})

        assert choose_strategy(p) == "place_page"

    def test_text_alone_yields_geocode(self) -> None:
        p = _parse(address="221B Baker St")

        assert choose_strategy(p) == "geocode"

    def test_weak_coords_alone_yields_link_weak(self) -> None:
        p = _parse(coords=(1.0, 2.0), strength="weak")

        assert choose_strategy(p) == "link_weak"

    def test_name_only_without_address_or_query_yields_unsupported(self) -> None:
        # title alone does not feed geocode_text, so nothing matches -> unsupported.
        p = _parse(title="Some Name")

        assert choose_strategy(p) == "unsupported"

    def test_nothing_at_all_yields_unsupported(self) -> None:
        p = _parse()

        assert choose_strategy(p) == "unsupported"


class TestChooseStrategyPriorityOrder:
    def test_strong_beats_place_ref(self) -> None:
        p = _parse(coords=(1.0, 2.0), strength="strong", place_ref={"auid": "1"})

        assert choose_strategy(p) == "link"

    def test_place_ref_beats_geocodable_text(self) -> None:
        p = _parse(place_ref={"auid": "1"}, address="221B Baker St")

        assert choose_strategy(p) == "place_page"

    def test_geocodable_text_beats_weak_coords(self) -> None:
        p = _parse(coords=(1.0, 2.0), strength="weak", address="221B Baker St")

        assert choose_strategy(p) == "geocode"

    def test_weak_coords_beat_unsupported_when_no_text_or_place_ref(self) -> None:
        p = _parse(coords=(1.0, 2.0), strength="weak", title="Some Name")

        assert choose_strategy(p) == "link_weak"

    def test_strong_beats_everything(self) -> None:
        p = _parse(
            coords=(1.0, 2.0),
            strength="strong",
            place_ref={"auid": "1"},
            address="221B Baker St",
        )

        assert choose_strategy(p) == "link"


# ---------------------------------------------------------------------------
# geocode_text: every branch
# ---------------------------------------------------------------------------


class TestGeocodeText:
    def test_name_and_address_combined(self) -> None:
        p = _parse(title="The Shard", address="32 London Bridge St")

        assert geocode_text(p) == "The Shard, 32 London Bridge St"

    def test_address_only(self) -> None:
        p = _parse(address="32 London Bridge St")

        assert geocode_text(p) == "32 London Bridge St"

    def test_query_only(self) -> None:
        p = _parse(query="Eiffel Tower")

        assert geocode_text(p) == "Eiffel Tower"

    def test_name_and_query_falls_back_to_query_not_combined(self) -> None:
        p = _parse(title="Some Name", query="Eiffel Tower")

        assert geocode_text(p) == "Eiffel Tower"

    def test_name_only_yields_none(self) -> None:
        p = _parse(title="Some Name")

        assert geocode_text(p) is None

    def test_all_empty_yields_none(self) -> None:
        p = _parse()

        assert geocode_text(p) is None

    def test_address_takes_priority_over_query_when_no_name(self) -> None:
        p = _parse(address="32 London Bridge St", query="Eiffel Tower")

        assert geocode_text(p) == "32 London Bridge St"


# ---------------------------------------------------------------------------
# Network isolation: the module must stay httpx-free
# ---------------------------------------------------------------------------


class TestNoNetworkImports:
    def test_module_does_not_import_httpx(self) -> None:
        import bot.resolver.apple_parser as module

        source = inspect.getsource(module)
        tree = ast.parse(source)
        imported_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_names.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_names.add(node.module.split(".")[0])

        assert "httpx" not in imported_names
