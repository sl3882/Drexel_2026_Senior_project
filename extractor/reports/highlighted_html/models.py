from __future__ import annotations

from dataclasses import dataclass, field


FIELD_LABELS = {
    "business_day_text": "Payment Calendar Phrase(s)",
    "coupon_rate": "Coupon Rate(s)",
    "cusip": "CUSIP(s)",
    "governing_law": "Governing Law Phrase(s)",
    "isin": "ISIN",
    "issue_size": "Issue Size(s)",
    "issuer_name": "Issuer",
    "maturity_date": "Maturity Date(s)",
    "security_description": "Security Description(s)",
}

FIELD_COLORS = {
    "business_day_text": "#f59e0b",
    "coupon_rate": "#0ea5e9",
    "cusip": "#6366f1",
    "governing_law": "#a855f7",
    "isin": "#8b5cf6",
    "issue_size": "#10b981",
    "issuer_name": "#ef4444",
    "maturity_date": "#14b8a6",
    "security_description": "#2563eb",
}

MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

MONTH_ABBREVIATIONS = (
    ("Jan",),
    ("Feb",),
    ("Mar",),
    ("Apr",),
    ("May",),
    ("Jun",),
    ("Jul",),
    ("Aug",),
    ("Sep", "Sept"),
    ("Oct",),
    ("Nov",),
    ("Dec",),
)


@dataclass(frozen=True)
class HighlightedSource:
    source_path: str = ""
    source_kind: str = ""
    block_id: str = ""
    table_id: str = ""
    source_text: str = ""


@dataclass(frozen=True)
class HighlightedValue:
    value: str
    variants: tuple[str, ...]
    source: HighlightedSource | None = None


@dataclass(frozen=True)
class HighlightedField:
    field: str
    label: str
    color: str
    values: tuple[HighlightedValue, ...] = ()


@dataclass(frozen=True)
class HighlightedHtmlDocument:
    source_url: str
    title: str
    raw_html: str
    fields: tuple[HighlightedField, ...] = field(default_factory=tuple)
