from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from extractor.lib.flags import Flag

FIELD_OUTPUT = {
    "business_day_text": ("bd", "business_day_candidates"),
    "security_description": ("sec", "security_candidates"),
    "cusip": ("cusip", "cusip_candidates"),
    "isin": ("isin", "isin_candidates"),
    "issuer_name": ("iss", "issuer_candidates"),
    "coupon_rate": ("cpn", "coupon_candidates"),
    "maturity_date": ("mat", "maturity_candidates"),
    "issue_size": ("amt", "issue_size_candidates"),
    "governing_law": ("law", "governing_law_candidates"),
}

FIELD_CANDIDATE_ATTR = {
    field_name: attr_name for field_name, (_, attr_name) in FIELD_OUTPUT.items()
}


@dataclass
class StrategyMatch:
    field_name: str
    strategy_id: str
    search_mode: str
    search_scope: str
    source_kind: str
    matched_text: str
    region_text: str
    evidence_text: str
    document_text: str
    layout_neighborhood_text: str
    block_id: Optional[str]
    table_id: Optional[str]
    order: int
    source_path: Optional[str]
    block_type: str = ""
    style_hints: dict = field(default_factory=dict)
    matched_regex: str = ""
    label_text: str = ""
    phrase_text: str = ""
    candidate_kind: str = ""
    match_start: int = -1
    match_end: int = -1


@dataclass
class BaseCandidate:
    candidate_id: str
    exhibit_no: str
    field_name: str
    candidate_value: str
    region_text: str
    source_kind: str
    block_id: Optional[str]
    table_id: Optional[str]
    order: int
    score: float
    score_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_path: Optional[str] = None
    strategy_id: str = ""
    search_scope: str = ""
    search_mode: str = ""
    candidate_kind: str = ""
    matched_regex: str = ""
    expanded_evidence_text: str = ""
    match_start: int = -1
    match_end: int = -1

    @property
    def is_flagged(self) -> bool:
        return bool(self.flags)


@dataclass
class BusinessDayCandidate(BaseCandidate):
    text: str = ""
    contains_multiple_locations: bool = False


@dataclass
class SecurityCandidate(BaseCandidate):
    security_description: str = ""


@dataclass
class IdentifierCandidate(BaseCandidate):
    id_type: str = ""
    value: str = ""
    normalized_value: str = ""


@dataclass
class IssuerCandidate(BaseCandidate):
    name: str = ""


@dataclass
class CouponCandidate(BaseCandidate):
    raw_value: str = ""


@dataclass
class MaturityCandidate(BaseCandidate):
    raw_value: str = ""


@dataclass
class IssueSizeCandidate(BaseCandidate):
    raw_value: str = ""


@dataclass
class GoverningLawCandidate(BaseCandidate):
    text: str = ""


@dataclass
class ExhibitExtractionCandidates:
    exhibit_no: str
    description: str
    source_url: str
    structured_doc: object | None
    business_day_candidates: list[BusinessDayCandidate]
    security_candidates: list[SecurityCandidate]
    cusip_candidates: list[IdentifierCandidate]
    isin_candidates: list[IdentifierCandidate]
    issuer_candidates: list[IssuerCandidate]
    coupon_candidates: list[CouponCandidate]
    maturity_candidates: list[MaturityCandidate]
    issue_size_candidates: list[IssueSizeCandidate]
    governing_law_candidates: list[GoverningLawCandidate]
    stats: dict
    flags: list[Flag] = field(default_factory=list)


@dataclass
class ExtractionBundle:
    exhibits: list[ExhibitExtractionCandidates]
    stats: dict
    flags: list[Flag] = field(default_factory=list)


@dataclass
class SearchSurface:
    text: str
    lower_text: str
    compact_text: str
    document_text: str
    layout_neighborhood_text: str
    source_kind: str
    order: int
    block_id: Optional[str]
    table_id: Optional[str]
    source_path: Optional[str]
    block_type: str = ""
    style_hints: dict = field(default_factory=dict)
