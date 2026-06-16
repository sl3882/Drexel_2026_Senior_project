from __future__ import annotations

import unittest

from extractor.layers.sub_layers.core_extraction.bundle_gap_search import (
    apply_security_bundle_values,
)
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    ExhibitExtractionCandidates,
    ExtractionBundle,
    IssueSizeCandidate,
    MaturityCandidate,
    SecurityCandidate,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedBusinessDay,
    ResolvedCoupon,
    ResolvedCusip,
    ResolvedExtractionRecord,
    ResolvedExtractionResult,
    ResolvedGoverningLaw,
    ResolvedIsin,
    ResolvedIssueSize,
    ResolvedIssuer,
    ResolvedMaturity,
    ResolvedSecurity,
    resolve_issue_size,
    resolve_extraction_candidates,
)
from extractor.layers.sub_layers.core_extraction.resolve_security_bundles import (
    resolve_security_bundles,
)
from extractor.layers.sub_layers.extraction_result.final_security_bundles import (
    build_final_security_bundles,
)
from extractor.layers.sub_layers.extraction_result.results import (
    _build_result_rows,
)


def security_candidate(value: str, *, order: int, score: float = 1.0) -> SecurityCandidate:
    return SecurityCandidate(
        candidate_id=f"sec_{order}",
        exhibit_no="1",
        field_name="security_description",
        candidate_value=value,
        region_text=value,
        source_kind="block",
        block_id=f"blk_{order:06d}",
        table_id=None,
        order=order,
        score=score,
        score_reasons=["coupon_notes_due_year_title"],
        source_path=f"/html/body/p[{order}]",
        security_description=value,
    )


def issue_size_candidate(
    value: str,
    *,
    order: int,
    score: float = 1.0,
) -> IssueSizeCandidate:
    return IssueSizeCandidate(
        candidate_id=f"amt_{order}",
        exhibit_no="1",
        field_name="issue_size",
        candidate_value=value,
        region_text=f"Aggregate principal amount {value}",
        source_kind="block",
        block_id=f"blk_{order:06d}",
        table_id=None,
        order=order,
        score=score,
        score_reasons=[
            "large_currency_amount",
            "aggregate_principal_amount_context",
            "principal_amount_label",
        ],
        source_path=f"/html/body/p[{order}]",
        raw_value=value,
    )


def maturity_candidate(
    value: str,
    *,
    order: int,
    score: float = 0.42,
    reasons: list[str] | None = None,
) -> MaturityCandidate:
    return MaturityCandidate(
        candidate_id=f"mat_{order}",
        exhibit_no="1",
        field_name="maturity_date",
        candidate_value=value,
        region_text=value,
        source_kind="block",
        block_id=f"blk_{order:06d}",
        table_id=None,
        order=order,
        score=score,
        score_reasons=reasons or ["year_value"],
        source_path=f"/html/body/p[{order}]",
        raw_value=value,
    )


class SecurityBundleTests(unittest.TestCase):
    def test_issue_size_resolver_filters_denomination_like_amounts(self) -> None:
        resolved = resolve_issue_size(
            [
                issue_size_candidate("$1,000.0", order=1, score=0.99),
                issue_size_candidate("$1,000,000,000", order=2, score=0.95),
            ]
        )

        self.assertEqual(["$1,000,000,000"], resolved.values)
        self.assertEqual(1_000_000_000, resolved.unscaled)

    def test_issue_size_resolver_keeps_multiple_real_issue_sizes(self) -> None:
        resolved = resolve_issue_size(
            [
                issue_size_candidate("$600,000,000", order=1, score=1.0),
                issue_size_candidate("$500,000,000", order=2, score=1.0),
                issue_size_candidate("$1,000", order=3, score=1.0),
            ]
        )

        self.assertEqual(["$600,000,000", "$500,000,000"], resolved.values)

    def test_issue_size_resolver_keeps_multiple_near_strong_real_issue_sizes(self) -> None:
        resolved = resolve_issue_size(
            [
                issue_size_candidate("€1,000,000,000", order=1, score=0.89),
                issue_size_candidate("€1,250,000,000", order=2, score=0.89),
                issue_size_candidate("$1,000,000,000", order=3, score=0.89),
            ]
        )

        self.assertEqual(
            ["€1,000,000,000", "€1,250,000,000", "$1,000,000,000"],
            resolved.values,
        )

    def test_issue_size_resolver_keeps_equal_near_strong_series_amounts(self) -> None:
        resolved = resolve_issue_size(
            [
                issue_size_candidate("$1,100,000,000", order=98, score=0.81),
                issue_size_candidate("$650,000,000", order=99, score=0.81),
                issue_size_candidate("$500,000,000", order=100, score=0.81),
                issue_size_candidate("$1,000", order=101, score=0.81),
            ]
        )

        self.assertEqual(
            ["$1,100,000,000", "$650,000,000", "$500,000,000"],
            resolved.values,
        )

    def test_bundle_gap_search_adds_maturity_years_from_multi_security_titles(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("4.950% Notes due 2025", order=10),
                security_candidate("5.150% Notes due 2028", order=11),
                security_candidate("5.350% Notes due 2029", order=12),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2029", order=12, score=0.9),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)

        self.assertEqual(["2029"], resolved.records[0].maturity_date.values)

        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["2025", "2028", "2029"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )
        self.assertIn(
            "maturity_date",
            gap_result.records[0].updated_fields,
        )

    def test_bundle_resolution_upgrades_year_maturity_from_strong_full_date_candidate(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("7.0% Senior Notes due 2026", order=18),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2026", order=18, score=0.82),
                maturity_candidate(
                    "September 15, 2026",
                    order=20,
                    score=0.94,
                    reasons=[
                        "full_month_date_value",
                        "year_value",
                        "mature_on_context",
                        "mature_on_date_candidate_kind",
                    ],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["09/15/2026"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )
        self.assertIn(
            "full_maturity_date_from_same_year_candidate",
            bundle_resolution.records[0].bundles[0].notes,
        )

    def test_bundle_resolution_does_not_upgrade_year_from_weak_full_date_candidate(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("7.0% Senior Notes due 2026", order=18),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2026", order=18, score=0.82),
                maturity_candidate(
                    "May 15, 2026",
                    order=20,
                    score=0.12,
                    reasons=["full_month_date_value", "year_value", "security_context"],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["2026"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_upgrades_year_from_labeled_same_year_full_date_candidate(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("3.125% Exchangeable Senior Notes due 2030", order=8),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2030", order=8, score=0.86),
                maturity_candidate(
                    "September 15, 2030",
                    order=121,
                    score=0.3,
                    reasons=[
                        "full_month_date_value",
                        "year_value",
                        "maturity_date_label",
                    ],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["09/15/2030"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_upgrades_year_from_principal_payment_same_year_full_date_candidate(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("6.077% Notes due 2055", order=11),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2055", order=11, score=0.82),
                maturity_candidate(
                    "September 15, 2055",
                    order=159,
                    score=0.47,
                    reasons=[
                        "full_month_date_value",
                        "year_value",
                        "principal_payment_context",
                        "principal_payment_candidate_kind",
                    ],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["09/15/2055"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_allows_principal_date_when_paragraph_has_other_excluded_date(
        self,
    ) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate(
                    "3.9962% Fixed-To-Fixed Reset Rate Junior Subordinated Note Due 2056",
                    order=8,
                ),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2056", order=8, score=0.82),
                maturity_candidate(
                    "June 15, 2056",
                    order=9,
                    score=1.0,
                    reasons=[
                        "full_month_date_value",
                        "year_value",
                        "principal_payment_context",
                        "principal_payment_candidate_kind",
                        "nearby_high_confidence_security_title_candidate",
                    ],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        exhibit.maturity_candidates[1].region_text = (
            "The Company promises to pay the principal sum on June 15, 2056 "
            "and to pay interest from the original issuance date of November 10, 2025."
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["06/15/2056"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_does_not_upgrade_year_from_excluded_same_year_full_date_candidate(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("5.50% Convertible Senior Notes due 2030", order=9),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate("2030", order=9, score=0.82),
                MaturityCandidate(
                    candidate_id="mat_excluded",
                    exhibit_no="1",
                    field_name="maturity_date",
                    candidate_value="May 15, 2030",
                    region_text="Interest Payment Date: May 15, 2030",
                    source_kind="block",
                    block_id="blk_000094",
                    table_id=None,
                    order=94,
                    score=0.3,
                    score_reasons=[
                        "full_month_date_value",
                        "year_value",
                        "maturity_date_label",
                    ],
                    source_path="/html/body/p[94]",
                    raw_value="May 15, 2030",
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["2030"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_drops_weaker_same_security_title_variants(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate(
                    "6.250% Fixed-to-Fixed Reset Rate Junior Subordinated Notes due 2056",
                    order=10,
                ),
                security_candidate("NOTE DUE 2056", order=11, score=0.9),
                security_candidate(
                    "6.250% Fixed-to-Fixed Reset Rate Notes due 2056",
                    order=12,
                    score=0.9,
                ),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[maturity_candidate("April 1, 2056", order=20, score=1.0)],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            ["6.250% Fixed-to-Fixed Reset Rate Junior Subordinated Notes due 2056"],
            [
                bundle.security_description
                for bundle in bundle_resolution.records[0].bundles
            ],
        )
        self.assertEqual(
            ["6.250% Fixed-to-Fixed Reset Rate Junior Subordinated Notes due 2056"],
            gap_result.resolved_bundle.records[0].security_description.values,
        )

    def test_bundle_resolution_prefers_front_matter_security_cluster(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("10.125% Senior Notes due 2029", order=7),
                security_candidate("9.500% Senior Notes due 2031", order=8),
                security_candidate("10.300% Senior Notes due 2034", order=9),
                security_candidate("5.000% Senior Notes due 2033", order=120),
                security_candidate("2.875% Senior Notes due 2030", order=130),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[
                maturity_candidate(
                    "January 22, 2029",
                    order=12,
                    score=1.0,
                    reasons=["mature_on_context", "mature_on_date_candidate_kind"],
                ),
                maturity_candidate(
                    "January 27, 2031",
                    order=12,
                    score=1.0,
                    reasons=["mature_on_context", "mature_on_date_candidate_kind"],
                ),
                maturity_candidate(
                    "January 30, 2034",
                    order=12,
                    score=1.0,
                    reasons=["mature_on_context", "mature_on_date_candidate_kind"],
                ),
            ],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)
        gap_result = apply_security_bundle_values(bundle_resolution, resolved)

        self.assertEqual(
            [
                "10.125% Senior Notes due 2029",
                "9.500% Senior Notes due 2031",
                "10.300% Senior Notes due 2034",
            ],
            [
                bundle.security_description
                for bundle in bundle_resolution.records[0].bundles
            ],
        )
        self.assertEqual(
            ["01/22/2029", "01/27/2031", "01/30/2034"],
            gap_result.resolved_bundle.records[0].maturity_date.values,
        )

    def test_bundle_resolution_keeps_later_titles_when_no_front_cluster(self) -> None:
        exhibit = ExhibitExtractionCandidates(
            exhibit_no="1",
            description="",
            source_url="https://example.test/exhibit.htm",
            structured_doc=None,
            business_day_candidates=[],
            security_candidates=[
                security_candidate("5.000% Notes due 2034", order=6),
                security_candidate("9.750% Notes due 2024", order=63),
                security_candidate("2.875% Notes due 2024", order=66),
            ],
            cusip_candidates=[],
            isin_candidates=[],
            issuer_candidates=[],
            coupon_candidates=[],
            maturity_candidates=[],
            issue_size_candidates=[],
            governing_law_candidates=[],
            stats={},
        )
        extraction_bundle = ExtractionBundle(exhibits=[exhibit], stats={})
        resolved = resolve_extraction_candidates(extraction_bundle)
        bundle_resolution = resolve_security_bundles(extraction_bundle, resolved)

        self.assertEqual(
            [
                "5.000% Notes due 2034",
                "9.750% Notes due 2024",
                "2.875% Notes due 2024",
            ],
            [
                bundle.security_description
                for bundle in bundle_resolution.records[0].bundles
            ],
        )

    def test_final_security_bundles_use_latest_resolved_values(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                [
                    "4.950% Notes due 2025",
                    "5.350% Notes due 2029",
                ],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([5.35, 4.95], 1.0, None),
            maturity_date=ResolvedMaturity(
                ["March 15, 2029", "March 15, 2025"],
                1.0,
                None,
                "full_date",
            ),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()

        result = build_final_security_bundles(core_extraction)
        bundles = result.records[0].bundles

        self.assertEqual("4.950%", bundles[0].coupon_rate)
        self.assertEqual("March 15, 2025", bundles[0].maturity_date)
        self.assertEqual("5.350%", bundles[1].coupon_rate)
        self.assertEqual("March 15, 2029", bundles[1].maturity_date)

    def test_final_security_bundles_fall_back_to_title_year_for_explicit_gaps(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                [
                    "5.750% Notes due 2025",
                    "3.875% Notes due 2028",
                ],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([5.75, 3.875], 1.0, None),
            maturity_date=ResolvedMaturity(["2028"], 1.0, None, "year"),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()

        result = build_final_security_bundles(core_extraction)
        bundles = result.records[0].bundles

        self.assertEqual("5.750%", bundles[0].coupon_rate)
        self.assertEqual("2025", bundles[0].maturity_date)
        self.assertTrue(bundles[0].complete)
        self.assertEqual("3.875%", bundles[1].coupon_rate)
        self.assertEqual("2028", bundles[1].maturity_date)
        self.assertTrue(bundles[1].complete)

    def test_final_security_bundles_derive_missing_coupon_from_security_title(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                ["6.750% Limited Recourse Capital Notes due 2085"],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([], 0.62, None),
            maturity_date=ResolvedMaturity(["August 24, 2085"], 1.0, None, "full_date"),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()

        result = build_final_security_bundles(core_extraction)
        bundle = result.records[0].bundles[0]

        self.assertEqual("6.750%", bundle.coupon_rate)
        self.assertEqual("August 24, 2085", bundle.maturity_date)
        self.assertTrue(bundle.complete)

    def test_extraction_result_rows_use_final_bundle_coupon_and_maturity(
        self,
    ) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                ["6.500% Limited Recourse Capital Notes due 2085"],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([], 0.62, None),
            maturity_date=ResolvedMaturity(
                ["November 24, 2085", "September 23, 2025"],
                1.0,
                None,
                "full_date",
            ),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()
        final_bundles = build_final_security_bundles(core_extraction)

        rows = _build_result_rows(core_extraction, {}, final_bundles)
        values_by_field = {row.field: row.values for row in rows}

        self.assertEqual(
            ["6.500% Limited Recourse Capital Notes due 2085"],
            values_by_field["security_description"],
        )
        self.assertEqual(["6.500%"], values_by_field["coupon_rate"])
        self.assertEqual(["November 24, 2085"], values_by_field["maturity_date"])

    def test_final_security_bundles_drop_generic_same_year_security_titles(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                ["5.700% SENIOR NOTES DUE 2055", "Notes due 2055"],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon(["5.700"], 0.93, None),
            maturity_date=ResolvedMaturity(["11/15/2055"], 0.846, None, "full_date"),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()

        result = build_final_security_bundles(core_extraction)

        self.assertEqual(1, len(result.records[0].bundles))
        self.assertEqual(
            "5.700% SENIOR NOTES DUE 2055",
            result.records[0].bundles[0].security_description,
        )

    def test_extraction_result_rows_use_final_bundle_security_dedupe(self) -> None:
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity(
                ["5.700% SENIOR NOTES DUE 2055", "Notes due 2055"],
                None,
                None,
                None,
                None,
                1.0,
                None,
            ),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([5.7], 0.93, None),
            maturity_date=ResolvedMaturity(["11/15/2055"], 0.846, None, "full_date"),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([], None, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()
        final_bundles = build_final_security_bundles(core_extraction)

        rows = _build_result_rows(core_extraction, {}, final_bundles)
        values_by_field = {row.field: row.values for row in rows}

        self.assertEqual(
            ["5.700% SENIOR NOTES DUE 2055"],
            values_by_field["security_description"],
        )

    def test_extraction_result_rows_dedupe_equivalent_governing_law_values(self) -> None:
        first = (
            "THE FIFTY-SECOND SUPPLEMENTAL INDENTURE, THE NOTES AND ANY GUARANTEE "
            "WILL BE GOVERNED BY AND CONSTRUED IN ACCORDANCE WITH THE LAWS OF "
            "THE STATE OF NEW YORK."
        )
        second = (
            "THIS FIFTY-SECOND SUPPLEMENTAL INDENTURE, THE NOTES AND ANY GUARANTEE "
            "WILL BE GOVERNED BY AND CONSTRUED IN ACCORDANCE WITH THE LAWS OF "
            "THE STATE OF NEW YORK."
        )
        record = ResolvedExtractionRecord(
            exhibit_no="1",
            exhibit_description="fixture",
            source_url="fixture.htm",
            business_day_text=ResolvedBusinessDay([], None, None, None, None, None, None),
            security_description=ResolvedSecurity([], None, None, None, None, None, None),
            cusip=ResolvedCusip([], None),
            isin=ResolvedIsin([], None),
            issuer_name=ResolvedIssuer([], None, None),
            coupon_rate=ResolvedCoupon([], None, None),
            maturity_date=ResolvedMaturity([], None, None, None),
            issue_size=ResolvedIssueSize([], None, None, None, None),
            governing_law=ResolvedGoverningLaw([first, second], 1.0, None),
            overall_confidence=1.0,
        )
        core_extraction = type(
            "CoreExtraction",
            (),
            {
                "resolved_bundle": ResolvedExtractionResult(
                    records=[record],
                    stats={},
                )
            },
        )()

        rows = _build_result_rows(core_extraction, {}, None)
        values_by_field = {row.field: row.values for row in rows}

        self.assertEqual([first], values_by_field["governing_law"])


if __name__ == "__main__":
    unittest.main()
