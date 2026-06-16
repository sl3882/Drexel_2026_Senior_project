from __future__ import annotations

from dataclasses import dataclass, field
import unittest

from extractor.lib.flags import FlagType, make_flag
from extractor.layers.sub_layers.core_extraction import extract_candidates
from extractor.layers.sub_layers.core_extraction import resolve_candidates
from extractor.layers.sub_layers.preprocess.parse_structure import (
    BlockRecord,
    StructuredDocument,
)
from extractor.text.normalization import normalize_spaces


@dataclass
class SimpleCandidate:
    candidate_value: str
    score: float
    order: int = 1
    source_kind: str = "block"
    source_path: str = "/html/body/p[1]"
    block_id: str = "blk_000001"
    table_id: str | None = None
    score_reasons: list[str] = field(default_factory=list)
    flags: list = field(default_factory=list)
    field_name: str = "security_description"
    region_text: str = ""
    strategy_id: str = "strategy"


class PatchModule:
    def __init__(self, module, **patches) -> None:
        self.module = module
        self.patches = patches
        self.originals = {}

    def __enter__(self):
        for name, value in self.patches.items():
            self.originals[name] = getattr(self.module, name)
            setattr(self.module, name, value)

    def __exit__(self, exc_type, exc, traceback):
        for name, value in self.originals.items():
            setattr(self.module, name, value)


def block_record(order: int, text: str, block_type: str = "paragraph") -> BlockRecord:
    normalized = normalize_spaces(text)
    return BlockRecord(
        block_id=f"blk_{order:06d}",
        order=order,
        block_type=block_type,
        text=text,
        normalized_text=normalized,
        lower_text=normalized.casefold(),
        compact_text="".join(ch for ch in normalized.casefold() if ch.isalnum()),
        html_snippet="",
        source_path=f"/html/body/p[{order}]",
        style_hints={"is_centered": block_type == "title_line"},
    )


def candidates_from_blocks(blocks: list[BlockRecord]):
    structured_doc = StructuredDocument(
        source_url="",
        final_url="",
        title=None,
        blocks=blocks,
        tables=[],
        stats={},
    )
    parsed_exhibit = type(
        "ParsedExhibit",
        (),
        {
            "structured_doc": structured_doc,
            "exhibit_no": "1",
            "description": "",
            "resolved_url": "",
        },
    )()
    return extract_candidates.extract_candidates_from_structured_exhibit(parsed_exhibit)


class ScoringAndResolveTests(unittest.TestCase):
    def test_support_score_factor_uses_curved_threshold(self) -> None:
        low = SimpleCandidate("support", 0.6)
        mid = SimpleCandidate("support", 0.75)
        high = SimpleCandidate("support", 0.9)
        curve = {"start_score": 0.6, "full_score": 0.9, "exponent": 2}

        self.assertEqual(0.0, extract_candidates._support_score_factor(low, curve))
        self.assertAlmostEqual(0.75, extract_candidates._support_score_factor(mid, curve))
        self.assertEqual(1.0, extract_candidates._support_score_factor(high, curve))

    def test_best_candidate_prefers_strong_unflagged_over_higher_flagged(self) -> None:
        flagged = SimpleCandidate("Flagged", 0.99, order=1)
        flagged.flags.append(
            make_flag(
                name="tied_top_security_description_candidates",
                label="Needs review",
                message="Manual review candidate.",
                flag_type=FlagType.MANUAL_REVIEW,
            )
        )
        unflagged = SimpleCandidate("Unflagged", 0.91, order=2)

        with PatchModule(
            resolve_candidates,
            _minimum_score_for=lambda field_name: 0.7,
            _strong_score_for=lambda field_name: 0.9,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            selected = resolve_candidates._best_candidate(
                "security_description", [flagged, unflagged]
            )

        self.assertIs(unflagged, selected)

    def test_best_candidate_returns_none_when_all_scores_below_minimum(self) -> None:
        with PatchModule(
            resolve_candidates,
            _minimum_score_for=lambda field_name: 0.7,
            _strong_score_for=lambda field_name: 0.9,
        ):
            selected = resolve_candidates._best_candidate(
                "security_description",
                [SimpleCandidate("Too low", 0.69)],
            )

        self.assertIsNone(selected)

    def test_security_multi_value_identity_merges_singular_plural_note_titles(self) -> None:
        note = SimpleCandidate("5.150% Note due 2063", 0.95)
        notes = SimpleCandidate("5.150% Notes due 2063", 0.94, order=2)

        with PatchModule(
            resolve_candidates,
            _usable_candidates=lambda field_name, candidates: list(candidates),
            _strong_candidates=lambda field_name, candidates: list(candidates),
            _normalize_value=lambda field_name, value: value,
            _extract_value=lambda field_name, candidate: candidate.candidate_value,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            selected = resolve_candidates._distinct_candidates(
                "security_description",
                [note, notes],
                strong_only=True,
            )

        self.assertEqual([note], selected)

    def test_identifier_resolution_keeps_distinct_multi_values(self) -> None:
        first = SimpleCandidate("961214FH1", 0.96, field_name="cusip")
        second = SimpleCandidate("961214FK4", 0.95, order=2, field_name="cusip")

        with PatchModule(
            resolve_candidates,
            _allows_multi_value=lambda field_name: True,
            _max_multi_values=lambda field_name: 10,
            _usable_candidates=lambda field_name, candidates: list(candidates),
            _normalize_value=lambda field_name, value: value,
            _extract_value=lambda field_name, candidate: candidate.candidate_value,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            values, score, source, reasons, flags, source_meta = resolve_candidates._resolve_identifier(
                "cusip",
                [first, second],
            )

        self.assertEqual(["961214 FH1", "961214 FK4"], values)
        self.assertEqual(0.96, score)
        self.assertEqual("/html/body/p[1]", source)
        self.assertEqual([], flags)
        self.assertEqual("blk_000001", source_meta["block_id"])

    def test_identifier_resolution_dedupes_whitespace_and_case_variants(self) -> None:
        compact = SimpleCandidate("US961214FH19", 0.96, field_name="isin")
        spaced = SimpleCandidate("us 961214 fh19", 0.95, order=2, field_name="isin")

        with PatchModule(
            resolve_candidates,
            _allows_multi_value=lambda field_name: True,
            _max_multi_values=lambda field_name: 10,
            _usable_candidates=lambda field_name, candidates: list(candidates),
            _normalize_value=lambda field_name, value: value,
            _extract_value=lambda field_name, candidate: candidate.candidate_value,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            values, *_ = resolve_candidates._resolve_identifier(
                "isin",
                [compact, spaced],
            )

        self.assertEqual(["US961214FH19"], values)

    def test_cusip_resolution_rejects_shifted_isin_substring(self) -> None:
        real = SimpleCandidate("67103B AA8", 0.96, field_name="cusip")
        shifted = SimpleCandidate("7103BA A89", 0.95, order=2, field_name="cusip")

        with PatchModule(
            resolve_candidates,
            _allows_multi_value=lambda field_name: True,
            _max_multi_values=lambda field_name: 10,
            _usable_candidates=lambda field_name, candidates: list(candidates),
            _normalize_value=lambda field_name, value: value,
            _extract_value=lambda field_name, candidate: candidate.candidate_value,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            values, *_ = resolve_candidates._resolve_identifier(
                "cusip",
                [real, shifted],
                related_isin_values=["US67103BAA89"],
            )

        self.assertEqual(["67103B AA8"], values)

    def test_cusip_resolution_keeps_distinct_values_not_inside_isin(self) -> None:
        first = SimpleCandidate("67103B AA8", 0.96, field_name="cusip")
        second = SimpleCandidate("123456 AB7", 0.95, order=2, field_name="cusip")

        with PatchModule(
            resolve_candidates,
            _allows_multi_value=lambda field_name: True,
            _max_multi_values=lambda field_name: 10,
            _usable_candidates=lambda field_name, candidates: list(candidates),
            _normalize_value=lambda field_name, value: value,
            _extract_value=lambda field_name, candidate: candidate.candidate_value,
            _sort_key=lambda field_name, candidate: (candidate.score, -candidate.order),
        ):
            values, *_ = resolve_candidates._resolve_identifier(
                "cusip",
                [first, second],
                related_isin_values=["US67103BAA89"],
            )

        self.assertEqual(["67103B AA8", "123456 AB7"], values)

    def test_business_day_extraction_keeps_st_abbreviation_inside_clause(self) -> None:
        candidate = SimpleCandidate(
            (
                '"Business Day" means a day other than a Saturday or a Sunday, '
                "or a day on which banking institutions in Toronto, Ontario or "
                "St. John's, Newfoundland and Labrador are authorized or required "
                "by law to close. The next sentence is not part of the definition."
            ),
            1.0,
            field_name="business_day_text",
        )

        value = resolve_candidates._extract_value("business_day_text", candidate)

        self.assertIn("St. John's", value)
        self.assertTrue(value.endswith("law to close."))
        self.assertNotIn("The next sentence", value)

    def test_business_day_delegates_to_legal_holiday_definition(self) -> None:
        candidate = SimpleCandidate(
            (
                '"Business Day" means each day which is not a Legal Holiday. '
                '"Legal Holiday" means a Saturday, a Sunday or a day on which '
                "banking institutions in New York are authorized by law to close."
            ),
            1.0,
            field_name="business_day_text",
        )

        value = resolve_candidates._extract_value("business_day_text", candidate)

        self.assertIn('"Business Day" means each day', value)
        self.assertIn('"Legal Holiday" means a Saturday', value)
        self.assertIn("New York", value)

    def test_resolved_issuer_preserves_source_metadata(self) -> None:
        candidate = SimpleCandidate(
            "Issuer Inc.",
            1.0,
            source_kind="block",
            source_path="/html/body/p[7]",
            block_id="blk_000007",
            table_id="tbl_1",
            order=7,
            field_name="issuer_name",
        )

        resolved = resolve_candidates.resolve_issuer([candidate])

        self.assertEqual(["Issuer Inc."], resolved.values)
        self.assertEqual("/html/body/p[7]", resolved.source_path)
        self.assertEqual("block", resolved.source_kind)
        self.assertEqual("blk_000007", resolved.block_id)
        self.assertEqual("tbl_1", resolved.table_id)
        self.assertEqual(7, resolved.order)

    def test_resolved_coupon_preserves_source_metadata(self) -> None:
        candidate = SimpleCandidate(
            "5.250%",
            1.0,
            source_kind="table",
            source_path="/html/body/table[1]/tr[2]/td[1]",
            block_id=None,
            table_id="tbl_1",
            order=12,
            field_name="coupon_rate",
        )

        resolved = resolve_candidates.resolve_coupon([candidate])

        self.assertEqual([5.25], resolved.values)
        self.assertEqual("/html/body/table[1]/tr[2]/td[1]", resolved.source_path)
        self.assertEqual("table", resolved.source_kind)
        self.assertIsNone(resolved.block_id)
        self.assertEqual("tbl_1", resolved.table_id)
        self.assertEqual(12, resolved.order)

    def test_security_value_extraction_keeps_fixed_to_fixed_series_full_date_title(self) -> None:
        title = (
            "7.000% Fixed-to-Fixed Rate Junior Subordinated Notes, "
            "Series B due October 15, 2055"
        )
        candidate = SimpleCandidate(title, 1.0, field_name="security_description")

        value = resolve_candidates._extract_value("security_description", candidate)

        self.assertEqual(title, value)

    def test_maturity_resolves_full_date_from_fixed_to_fixed_series_title(self) -> None:
        title = (
            "7.000% Fixed-to-Fixed Rate Junior Subordinated Notes, "
            "Series B due October 15, 2055"
        )
        extraction = candidates_from_blocks([block_record(1, title, "title_line")])

        maturity = resolve_candidates.resolve_maturity(extraction.maturity_candidates)

        self.assertEqual(["10/15/2055"], maturity.values)
        self.assertEqual("full_date", maturity.precision)
        self.assertGreaterEqual(maturity.score, 0.6)

    def test_maturity_resolves_full_date_from_generic_debt_title(self) -> None:
        title = "6.375% Senior Notes due March 1, 2034"
        extraction = candidates_from_blocks([block_record(1, title, "title_line")])

        maturity = resolve_candidates.resolve_maturity(extraction.maturity_candidates)

        self.assertEqual(["03/01/2034"], maturity.values)
        self.assertEqual("full_date", maturity.precision)
        self.assertGreaterEqual(maturity.score, 0.6)

    def test_maturity_does_not_resolve_payment_date_as_title_maturity(self) -> None:
        text = (
            "Interest on the Notes shall be payable on October 15, 2025 "
            "and April 15, 2026."
        )
        extraction = candidates_from_blocks([block_record(1, text)])

        maturity = resolve_candidates.resolve_maturity(extraction.maturity_candidates)

        self.assertEqual([], maturity.values)
        self.assertIsNone(maturity.precision)

    def test_security_value_extraction_keeps_exchangeable_senior_note_title(self) -> None:
        title = "3.125% Exchangeable Senior Notes due 2030"
        candidate = SimpleCandidate(title, 1.0, field_name="security_description")

        value = resolve_candidates._extract_value("security_description", candidate)

        self.assertEqual(title, value)

    def test_security_value_extraction_keeps_convertible_senior_note_title(self) -> None:
        title = "5.50% Convertible Senior Notes due 2030"
        candidate = SimpleCandidate(title, 1.0, field_name="security_description")

        value = resolve_candidates._extract_value("security_description", candidate)

        self.assertEqual(title, value)

    def test_security_value_extraction_keeps_plain_senior_note_title(self) -> None:
        title = "6.375% Senior Notes due 2034"
        candidate = SimpleCandidate(title, 1.0, field_name="security_description")

        value = resolve_candidates._extract_value("security_description", candidate)

        self.assertEqual(title, value)

    def test_issue_size_scoring_prefers_series_level_limit_over_holder_threshold(self) -> None:
        series_match = extract_candidates.StrategyMatch(
            field_name="issue_size",
            strategy_id="issue_size_from_aggregate_principal_clause",
            search_mode="block_regex",
            search_scope="all_blocks",
            source_kind="block",
            matched_text="$850,000,000",
            region_text=(
                "The aggregate principal amount of Notes that may be authenticated "
                "and delivered under this Indenture is initially limited to $850,000,000."
            ),
            evidence_text=(
                "The aggregate principal amount of Notes that may be authenticated "
                "and delivered under this Indenture is initially limited to $850,000,000."
            ),
            document_text="",
            layout_neighborhood_text="",
            block_id="blk_1",
            table_id=None,
            order=1,
            source_path="/html/body/p[1]",
            candidate_kind="aggregate_principal_clause_amount",
        )
        threshold_match = extract_candidates.StrategyMatch(
            field_name="issue_size",
            strategy_id="issue_size_from_aggregate_principal_clause",
            search_mode="block_regex",
            search_scope="all_blocks",
            source_kind="block",
            matched_text="$5,000,000",
            region_text=(
                "Interest on Physical Notes will be payable to Holders holding "
                "Physical Notes having an aggregate principal amount of $5,000,000 "
                "or less of Notes, by check mailed to such Holders."
            ),
            evidence_text=(
                "Interest on Physical Notes will be payable to Holders holding "
                "Physical Notes having an aggregate principal amount of $5,000,000 "
                "or less of Notes, by check mailed to such Holders."
            ),
            document_text="",
            layout_neighborhood_text="",
            block_id="blk_2",
            table_id=None,
            order=2,
            source_path="/html/body/p[2]",
            candidate_kind="aggregate_principal_clause_amount",
        )

        series_score, series_reasons, _ = extract_candidates._score_match(
            "issue_size", series_match
        )
        threshold_score, threshold_reasons, _ = extract_candidates._score_match(
            "issue_size", threshold_match
        )

        self.assertGreaterEqual(series_score, 0.9)
        self.assertLess(threshold_score, 0.7)
        self.assertIn("authenticated_delivered_series_limit_context", series_reasons)
        self.assertIn("holder_or_payment_threshold_context", threshold_reasons)

    def test_issue_size_finder_catches_currency_prefixed_debt_title(self) -> None:
        extraction = candidates_from_blocks(
            [
                block_record(
                    1,
                    "\u20ac750,000,000 2.950% Senior Notes due 2030",
                    "title_line",
                )
            ]
        )

        values = {
            candidate.candidate_value for candidate in extraction.issue_size_candidates
        }

        self.assertIn("\u20ac750,000,000", values)

    def test_issuer_finder_scores_international_top_title_name(self) -> None:
        extraction = candidates_from_blocks(
            [
                block_record(1, "Pricing Supplement", "title_line"),
                block_record(2, "América Móvil, S.A.B. de C.V.", "title_line"),
                block_record(3, "10.125% Senior Notes due 2029", "title_line"),
            ]
        )

        candidates = {
            candidate.candidate_value: candidate
            for candidate in extraction.issuer_candidates
        }

        self.assertIn("América Móvil, S.A.B. de C.V.", candidates)
        candidate = candidates["América Móvil, S.A.B. de C.V."]
        self.assertGreaterEqual(candidate.score, 0.6)
        self.assertIn("international_legal_entity_suffix", candidate.score_reasons)
        self.assertIn(
            "top_international_issuer_title_strategy",
            candidate.score_reasons,
        )

    def test_issue_size_finder_catches_aggregate_principal_respectively_list(self) -> None:
        extraction = candidates_from_blocks(
            [
                block_record(
                    1,
                    (
                        "The 2030 Notes and the 2045 Notes issued on the date "
                        "hereof shall be in an aggregate principal amount of "
                        "\u20ac750,000,000 and \u20ac500,000,000, respectively."
                    ),
                )
            ]
        )

        values = {
            candidate.candidate_value for candidate in extraction.issue_size_candidates
        }

        self.assertIn("\u20ac750,000,000", values)
        self.assertIn("\u20ac500,000,000", values)

    def test_loose_cusip_rejects_lowercase_prose_even_if_checksum_matches(self) -> None:
        match = extract_candidates.StrategyMatch(
            field_name="cusip",
            strategy_id="cusip_loose_identifier_shape",
            search_mode="block_regex",
            search_scope="first_120_blocks",
            source_kind="block",
            matched_text="amount of 2",
            region_text="The principal amount of 2.500% notes is shown below.",
            evidence_text="The principal amount of 2.500% notes is shown below.",
            document_text="",
            layout_neighborhood_text="",
            block_id="blk_000033",
            table_id=None,
            order=33,
            source_path="/html/body/p[33]",
        )

        self.assertFalse(
            extract_candidates._is_reasonable_identifier_match(
                "cusip", match, "amount of 2"
            )
        )


if __name__ == "__main__":
    unittest.main()
