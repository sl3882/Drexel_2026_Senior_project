from __future__ import annotations

import unittest

from extractor.layers.sub_layers.core_extraction import extract_candidates
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    BaseCandidate,
    SearchSurface,
)


def candidate(
    value: str,
    *,
    start: int,
    end: int,
    field_name: str = "security_description",
    score: float = 0.5,
    strategy_id: str = "strategy",
    block_id: str = "blk_1",
    order: int = 1,
) -> BaseCandidate:
    return BaseCandidate(
        candidate_id=f"{value}-{start}-{end}",
        exhibit_no="1",
        field_name=field_name,
        candidate_value=value,
        region_text=value,
        source_kind="block",
        block_id=block_id,
        table_id=None,
        order=order,
        score=score,
        source_path="/html/body/p[1]",
        strategy_id=strategy_id,
        match_start=start,
        match_end=end,
    )


class CandidateOverlapTests(unittest.TestCase):
    def test_strategy_prefilter_uses_cheap_anchor_terms_before_regex(self) -> None:
        surface = SearchSurface(
            text="This Supplemental Indenture is governed by New York law.",
            lower_text="this supplemental indenture is governed by new york law.",
            compact_text="thissupplementalindentureisgovernedbynewyorklaw",
            document_text="This Supplemental Indenture is governed by New York law.",
            layout_neighborhood_text="",
            source_kind="block",
            order=1,
            block_id="blk_1",
            table_id=None,
            source_path="/html/body/p[1]",
        )

        self.assertTrue(
            extract_candidates._surface_matches_strategy_prefilter(
                surface,
                {"prefilter_terms": ["governed by"]},
            )
        )
        self.assertFalse(
            extract_candidates._surface_matches_strategy_prefilter(
                surface,
                {"prefilter_terms": ["business day"]},
            )
        )
        self.assertTrue(
            extract_candidates._surface_matches_strategy_prefilter(
                surface,
                {
                    "prefilter_terms": ["supplemental indenture", "governed by"],
                    "prefilter_mode": "all",
                },
            )
        )
        self.assertFalse(
            extract_candidates._surface_matches_strategy_prefilter(
                surface,
                {
                    "prefilter_terms": ["supplemental indenture", "business day"],
                    "prefilter_mode": "all",
                },
            )
        )

    def test_same_source_span_requires_same_area_and_exact_span(self) -> None:
        left = candidate("5.150% Notes due 2035", start=10, end=30)
        same = candidate("5.150% Notes due 2035", start=10, end=30)
        shifted = candidate("5.150% Notes due 2035", start=11, end=31)

        self.assertTrue(extract_candidates._same_source_span(left, same))
        self.assertFalse(extract_candidates._same_source_span(left, shifted))

    def test_candidates_overlap_only_inside_same_source_area(self) -> None:
        left = candidate("5.150% Notes due 2035", start=10, end=30)
        overlapping = candidate("Notes due 2035", start=18, end=31)
        other_block = candidate("Notes due 2035", start=18, end=31, block_id="blk_2")

        self.assertTrue(extract_candidates._candidates_overlap(left, overlapping))
        self.assertFalse(extract_candidates._candidates_overlap(left, other_block))

    def test_dedupe_keeps_best_same_value_across_distinct_source_spans(self) -> None:
        first = candidate("5.150% Notes due 2035", start=10, end=30, score=0.5)
        duplicate = candidate("5.150% Notes due 2035", start=10, end=30, score=0.8)
        second_occurrence = candidate("5.150% Notes due 2035", start=60, end=80, score=0.4)

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit(
                [first, duplicate, second_occurrence]
            )
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual([duplicate], deduped)

    def test_dedupe_removes_overlapping_source_spans(self) -> None:
        full_clause = candidate(
            "Section 6. Governing Law. This Supplemental Indenture shall be governed by New York law.",
            start=10,
            end=95,
            score=1.0,
        )
        inner_clause = candidate(
            "This Supplemental Indenture shall be governed by New York law.",
            start=35,
            end=95,
            score=1.0,
        )

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit([inner_clause, full_clause])
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual([full_clause], deduped)

    def test_governing_law_dedupe_prefers_narrow_clause_over_context_chunk(
        self,
    ) -> None:
        context_chunk = candidate(
            "If a payment date is a Legal Holiday, payment shall be made on the next succeeding day. "
            "Section 6. Governing Law. This Supplemental Indenture and the Notes shall be governed "
            "by and construed in accordance with the law of the State of New York. Section 7. "
            "Jurisdiction. The parties submit to New York courts.",
            field_name="governing_law",
            start=-1,
            end=-1,
            score=1.0,
        )
        narrow_clause = candidate(
            "This Supplemental Indenture and the Notes shall be governed by and construed "
            "in accordance with the law of the State of New York.",
            field_name="governing_law",
            start=-1,
            end=-1,
            score=1.0,
        )

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit(
                [context_chunk, narrow_clause]
            )
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual([narrow_clause], deduped)

    def test_governing_law_dedupe_removes_same_value_same_source_without_span(
        self,
    ) -> None:
        value = (
            "This Supplemental Indenture shall be governed by and construed in "
            "accordance with the law of the State of New York."
        )
        span_candidate = candidate(
            value,
            field_name="governing_law",
            start=40,
            end=160,
            score=0.9,
        )
        spanless_candidate = candidate(
            value,
            field_name="governing_law",
            start=-1,
            end=-1,
            score=1.0,
        )

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit(
                [span_candidate, spanless_candidate]
            )
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual(1, len(deduped))
        self.assertEqual(value, deduped[0].candidate_value)

    def test_business_day_dedupe_prefers_definition_over_wrapper_context(self) -> None:
        wrapper = candidate(
            'As used in this Security, the term "Business Day" means any day, '
            "other than a Saturday or Sunday, on which banking institutions in "
            "New York are not authorized or required by law to close.",
            field_name="business_day_text",
            start=-1,
            end=-1,
            score=1.0,
        )
        definition = candidate(
            '"Business Day" means any day, other than a Saturday or Sunday, on '
            "which banking institutions in New York are not authorized or "
            "required by law to close.",
            field_name="business_day_text",
            start=-1,
            end=-1,
            score=1.0,
        )

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit([wrapper, definition])
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual([definition], deduped)

    def test_business_day_dedupe_keeps_legal_holiday_expanded_evidence(self) -> None:
        expanded = candidate(
            '"Business Day" means each day which is not a Legal Holiday. '
            '"Legal Holiday" means a Saturday, Sunday or other day on which '
            "banks in New York are authorized by law to close.",
            field_name="business_day_text",
            start=-1,
            end=-1,
            score=1.0,
        )
        definition_only = candidate(
            '"Business Day" means each day which is not a Legal Holiday.',
            field_name="business_day_text",
            start=-1,
            end=-1,
            score=1.0,
        )

        original_limit = extract_candidates._max_candidates_per_field
        try:
            extract_candidates._max_candidates_per_field = lambda: 10
            deduped = extract_candidates._dedupe_and_limit([expanded, definition_only])
        finally:
            extract_candidates._max_candidates_per_field = original_limit

        self.assertEqual([expanded, definition_only], deduped)


if __name__ == "__main__":
    unittest.main()
