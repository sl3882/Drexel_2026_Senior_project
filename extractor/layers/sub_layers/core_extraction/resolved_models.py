from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from extractor.lib.flags import Flag

_YEAR_ONLY_RE = re.compile(r"(20\d{2}|21\d{2})")


@dataclass
class ResolvedBusinessDay:
    values: list[str]
    source_kind: Optional[str]
    block_id: Optional[str]
    table_id: Optional[str]
    order: Optional[int]
    score: float
    source_path: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)

    @property
    def text(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedSecurity:
    values: list[str]
    source_kind: Optional[str]
    block_id: Optional[str]
    table_id: Optional[str]
    order: Optional[int]
    score: float
    source_path: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)

    @property
    def security_description(self) -> Optional[str]:
        return self.values[0] if self.values else None

    @property
    def security_descriptions(self) -> list[str]:
        return self.values


@dataclass
class ResolvedCusip:
    values: list[str]
    score: float = 0.0
    source_path: Optional[str] = None
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def cusip(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedIsin:
    values: list[str]
    score: float = 0.0
    source_path: Optional[str] = None
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def isin(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedIdentifiers:
    cusip_field: ResolvedCusip
    isin_field: ResolvedIsin

    @property
    def cusip(self) -> Optional[str]:
        return self.cusip_field.cusip

    @property
    def isin(self) -> Optional[str]:
        return self.isin_field.isin

    @property
    def cusip_score(self) -> float:
        return self.cusip_field.score

    @property
    def isin_score(self) -> float:
        return self.isin_field.score

    @property
    def cusip_source_path(self) -> Optional[str]:
        return self.cusip_field.source_path

    @property
    def isin_source_path(self) -> Optional[str]:
        return self.isin_field.source_path

    @property
    def resolution_reasons(self) -> list[str]:
        return self.cusip_field.resolution_reasons + self.isin_field.resolution_reasons


@dataclass
class ResolvedIssuer:
    values: list[str]
    score: float
    source: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def source_path(self) -> Optional[str]:
        return self.source

    @property
    def name(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedCoupon:
    values: list[float]
    score: float
    source_path: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def value(self) -> Optional[float]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedMaturity:
    values: list[str]
    score: float
    source_path: Optional[str]
    precision: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def value(self) -> Optional[str]:
        return self.values[0] if self.values else None

    @property
    def year(self) -> Optional[str]:
        value = self.value
        if value and _YEAR_ONLY_RE.fullmatch(value):
            return value
        return None

    @property
    def raw(self) -> Optional[str]:
        return None if self.year else self.value

    @property
    def normalized(self) -> Optional[str]:
        return None if self.year else self.value


@dataclass
class ResolvedIssueSize:
    values: list[str]
    score: float
    source_path: Optional[str]
    unscaled: Optional[int]
    currency: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def raw(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedGoverningLaw:
    values: list[str]
    score: float
    source_path: Optional[str]
    resolution_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    source_kind: Optional[str] = None
    block_id: Optional[str] = None
    table_id: Optional[str] = None
    order: Optional[int] = None

    @property
    def text(self) -> Optional[str]:
        return self.values[0] if self.values else None


@dataclass
class ResolvedExtractionRecord:
    exhibit_no: str
    exhibit_description: str
    source_url: str
    business_day_text: ResolvedBusinessDay
    security_description: ResolvedSecurity
    cusip: ResolvedCusip
    isin: ResolvedIsin
    issuer_name: ResolvedIssuer
    coupon_rate: ResolvedCoupon
    maturity_date: ResolvedMaturity
    issue_size: ResolvedIssueSize
    governing_law: ResolvedGoverningLaw
    overall_confidence: float
    confidence_reasons: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)

    @property
    def business_day(self) -> ResolvedBusinessDay:
        return self.business_day_text

    @property
    def security(self) -> ResolvedSecurity:
        return self.security_description

    @property
    def identifiers(self) -> ResolvedIdentifiers:
        return ResolvedIdentifiers(self.cusip, self.isin)

    @property
    def issuer(self) -> ResolvedIssuer:
        return self.issuer_name

    @property
    def coupon_rates(self) -> list[float]:
        return self.coupon_rate.values

    @property
    def coupon_source(self) -> Optional[str]:
        return self.coupon_rate.source_path

    @property
    def coupon_score(self) -> float:
        return self.coupon_rate.score

    @property
    def coupon_resolution_reasons(self) -> list[str]:
        return self.coupon_rate.resolution_reasons

    @property
    def maturity_year(self) -> Optional[str]:
        return self.maturity_date.year

    @property
    def maturity_date_raw(self) -> Optional[str]:
        return self.maturity_date.raw

    @property
    def maturity_date_normalized(self) -> Optional[str]:
        return self.maturity_date.normalized

    @property
    def maturity_precision(self) -> Optional[str]:
        return self.maturity_date.precision

    @property
    def maturity_values(self) -> list[str]:
        return self.maturity_date.values

    @property
    def maturity_score(self) -> float:
        return self.maturity_date.score

    @property
    def maturity_source(self) -> Optional[str]:
        return self.maturity_date.source_path

    @property
    def maturity_resolution_reasons(self) -> list[str]:
        return self.maturity_date.resolution_reasons

    @property
    def issue_size_raw(self) -> Optional[str]:
        return self.issue_size.raw

    @property
    def issue_size_unscaled(self) -> Optional[int]:
        return self.issue_size.unscaled

    @property
    def currency(self) -> Optional[str]:
        return self.issue_size.currency

    @property
    def issue_size_score(self) -> float:
        return self.issue_size.score

    @property
    def issue_size_source(self) -> Optional[str]:
        return self.issue_size.source_path

    @property
    def issue_size_resolution_reasons(self) -> list[str]:
        return self.issue_size.resolution_reasons

    @property
    def issue_size_missing_nonblocking(self) -> bool:
        return self.issue_size_unscaled is None

    @property
    def governing_law_text(self) -> Optional[str]:
        return self.governing_law.text

    @property
    def governing_law_values(self) -> list[str]:
        return self.governing_law.values

    @property
    def governing_law_score(self) -> float:
        return self.governing_law.score

    @property
    def governing_law_source(self) -> Optional[str]:
        return self.governing_law.source_path

    @property
    def governing_law_resolution_reasons(self) -> list[str]:
        return self.governing_law.resolution_reasons


@dataclass
class ResolvedExtractionResult:
    records: list[ResolvedExtractionRecord]
    stats: dict
    flags: list[Flag] = field(default_factory=list)

