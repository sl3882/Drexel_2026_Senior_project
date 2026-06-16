from __future__ import annotations

from dataclasses import dataclass, field
import re

from extractor.runtime.config import get_field_scoring_policy
from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.text.value_identity import value_identity_key
from extractor.layers.sub_layers.core_extraction.extract_candidates import (
    BaseCandidate,
    ExhibitExtractionCandidates,
    ExtractionBundle,
)
from extractor.layers.sub_layers.core_extraction.resolve_candidates import (
    ResolvedExtractionResult,
)

_MATURITY_EXCLUSION_RE = re.compile(
    r"\b(?:"
    r"original\s+issue\s+date|issue\s+date|dated\s+as\s+of|"
    r"redemption\s+date|optional\s+redemption|tax\s+redemption|"
    r"record\s+date|regular\s+record\s+date|"
    r"interest\s+payment\s+date|"
    r"closing\s+date|settlement\s+date|conversion\s+date"
    r")\b",
    re.IGNORECASE,
)
_NOTES_RE = re.compile(r"\bnotes\b")
_BONDS_RE = re.compile(r"\bbonds\b")
_DEBENTURES_RE = re.compile(r"\bdebentures\b")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_COUPON_RATE_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_SECURITY_TITLE_YEAR_RE = re.compile(
    r"\b(?:notes?|bonds?|debentures?|capital\s+notes?)\s+due\s+(20\d{2}|21\d{2})\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(20\d{2}|21\d{2})\b")
_FULL_DATE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
    r"|\b\d{4}-\d{1,2}-\d{1,2}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BundleSource:
    field_name: str
    candidate_id: str
    value: str
    score: float
    source_kind: str
    block_id: str | None
    table_id: str | None
    order: int | None
    source_path: str | None
    signals: tuple[str, ...] = ()


@dataclass
class SecurityBundle:
    bundle_id: str
    security_description: str
    anchor_order: int | None
    security_source: BundleSource | None = None
    coupon_rate: str | None = None
    coupon_source: BundleSource | None = None
    maturity: str | None = None
    maturity_source: BundleSource | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class SecurityBundleRecord:
    exhibit_no: str
    source_url: str
    bundles: list[SecurityBundle] = field(default_factory=list)


@dataclass
class SecurityBundleResolutionResult:
    records: list[SecurityBundleRecord] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


class ResolveSecurityBundlesSubLayer(SubLayer):
    name = "Resolve Security Bundles"

    def __init__(
        self,
        extraction_bundle: ExtractionBundle,
        resolved_bundle: ResolvedExtractionResult,
    ) -> None:
        self.extraction_bundle = extraction_bundle
        self.resolved_bundle = resolved_bundle

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        result = resolve_security_bundles(
            self.extraction_bundle,
            self.resolved_bundle,
        )
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def resolve_security_bundles(
    extraction_bundle: ExtractionBundle,
    resolved_bundle: ResolvedExtractionResult,
) -> SecurityBundleResolutionResult:
    records: list[SecurityBundleRecord] = []
    resolved_by_exhibit = {
        record.exhibit_no: record
        for record in list(getattr(resolved_bundle, "records", []) or [])
    }
    for exhibit in list(getattr(extraction_bundle, "exhibits", []) or []):
        resolved_record = resolved_by_exhibit.get(exhibit.exhibit_no)
        records.append(
            SecurityBundleRecord(
                exhibit_no=exhibit.exhibit_no,
                source_url=exhibit.source_url,
                bundles=_bundles_for_exhibit(exhibit, resolved_record),
            )
        )
    return SecurityBundleResolutionResult(
        records=records,
        stats={
            "record_count": len(records),
            "bundle_count": sum(len(record.bundles) for record in records),
            "records_with_bundles": sum(1 for record in records if record.bundles),
        },
    )


def _bundles_for_exhibit(
    exhibit: ExhibitExtractionCandidates,
    resolved_record: object | None,
) -> list[SecurityBundle]:
    bundles = [
        _bundle_from_security_candidate(candidate)
        for candidate in _security_anchor_candidates(exhibit, resolved_record)
    ]
    for bundle in bundles:
        _attach_same_block_or_nearby_coupon(bundle, exhibit.coupon_candidates)
        _attach_same_year_maturity(bundle, exhibit.maturity_candidates)
    return bundles


def _security_anchor_candidates(
    exhibit: ExhibitExtractionCandidates,
    resolved_record: object | None,
) -> list[BaseCandidate]:
    resolved_values = {
        value_identity_key("security_description", value)
        for value in list(
            getattr(
                getattr(resolved_record, "security_description", None),
                "values",
                [],
            )
            or []
        )
    }
    minimum_score = _minimum_score("security_description")
    candidates = [
        candidate
        for candidate in list(getattr(exhibit, "security_candidates", []) or [])
        if _security_title_year(candidate.candidate_value)
        and (
            float(getattr(candidate, "score", 0.0) or 0.0) >= minimum_score
            or value_identity_key("security_description", candidate.candidate_value)
            in resolved_values
        )
    ]
    return _current_offering_security_scope(
        _distinct_candidates_by_value(candidates, "security_description")
    )


def _current_offering_security_scope(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    front_cluster = _front_matter_security_cluster(candidates)
    if len(front_cluster) >= 2:
        return front_cluster
    return candidates


def _front_matter_security_cluster(
    candidates: list[BaseCandidate],
) -> list[BaseCandidate]:
    ordered = sorted(
        [
            candidate
            for candidate in candidates
            if _candidate_order(candidate) is not None
            and _candidate_order(candidate) <= 35
            and float(getattr(candidate, "score", 0.0) or 0.0) >= 0.9
        ],
        key=lambda candidate: int(getattr(candidate, "order", 0) or 0),
    )
    if not ordered:
        return []
    cluster = [ordered[0]]
    last_order = int(getattr(ordered[0], "order", 0) or 0)
    for candidate in ordered[1:]:
        order = int(getattr(candidate, "order", 0) or 0)
        if order - last_order > 4:
            break
        cluster.append(candidate)
        last_order = order
    return cluster


def _candidate_order(candidate: BaseCandidate) -> int | None:
    try:
        return int(getattr(candidate, "order", None))
    except (TypeError, ValueError):
        return None


def _bundle_from_security_candidate(candidate: BaseCandidate) -> SecurityBundle:
    security_value = normalize_spaces(candidate.candidate_value)
    coupon = _coupon_from_text(security_value)
    maturity = _security_title_year(security_value)
    source = _source_from_candidate("security_description", candidate, security_value)
    notes: list[str] = []
    if coupon:
        notes.append("coupon_from_security_title")
    if maturity:
        notes.append("maturity_year_from_security_title")
    return SecurityBundle(
        bundle_id=f"bundle_{candidate.candidate_id}",
        security_description=security_value,
        anchor_order=getattr(candidate, "order", None),
        security_source=source,
        coupon_rate=coupon,
        coupon_source=source if coupon else None,
        maturity=maturity,
        maturity_source=source if maturity else None,
        notes=notes,
    )


def _attach_same_block_or_nearby_coupon(
    bundle: SecurityBundle,
    candidates: list[BaseCandidate],
) -> None:
    if bundle.coupon_rate:
        return
    best = _best_nearby_candidate(
        bundle,
        candidates,
        field_name="coupon_rate",
        value_filter=lambda value: bool(_coupon_from_text(value)),
    )
    if best is None:
        return
    value = _coupon_from_text(best.candidate_value)
    if not value:
        return
    bundle.coupon_rate = value
    bundle.coupon_source = _source_from_candidate("coupon_rate", best, value)
    bundle.notes.append("coupon_from_nearby_candidate")


def _attach_same_year_maturity(
    bundle: SecurityBundle,
    candidates: list[BaseCandidate],
) -> None:
    target_year = _year_from_text(bundle.maturity or bundle.security_description)
    if not target_year:
        return
    same_year_candidates = [
        candidate
        for candidate in candidates
        if _year_from_text(candidate.candidate_value) == target_year
    ]
    if not same_year_candidates:
        return
    full_date_candidates = [
        candidate
        for candidate in same_year_candidates
        if _is_full_date(candidate.candidate_value)
        and _is_strong_full_maturity_candidate(candidate)
    ]
    usable_candidates = full_date_candidates or (
        same_year_candidates if not bundle.maturity else []
    )
    if not usable_candidates:
        return
    best = sorted(
        usable_candidates,
        key=lambda candidate: (
            _is_full_date(candidate.candidate_value),
            float(getattr(candidate, "score", 0.0) or 0.0),
            -_order_distance(bundle, candidate),
        ),
        reverse=True,
    )[0]
    value = normalize_spaces(best.candidate_value)
    if _is_full_date(value) or not bundle.maturity:
        bundle.maturity = value
        bundle.maturity_source = _source_from_candidate("maturity_date", best, value)
        bundle.notes.append(
            "full_maturity_date_from_same_year_candidate"
            if _is_full_date(value)
            else "maturity_year_from_same_year_candidate"
        )


def _is_strong_full_maturity_candidate(candidate: BaseCandidate) -> bool:
    score = float(getattr(candidate, "score", 0.0) or 0.0)
    reasons = set(getattr(candidate, "score_reasons", []) or [])
    if _has_maturity_refinement_exclusion(candidate):
        return False

    very_strong_reasons = {
        "direct_stated_maturity_date_label",
        "mature_on_context",
        "mature_on_date_candidate_kind",
        "full_date_matches_security_title_year_candidate",
        "mature_on_date_matches_security_description_year",
    }
    if reasons & very_strong_reasons:
        return score >= 0.25

    supporting_reasons = {
        "stated_maturity_label",
        "maturity_date_label",
        "labeled_maturity_candidate_kind",
        "principal_payment_context",
        "principal_payment_candidate_kind",
    }
    return score >= 0.3 and bool(reasons & supporting_reasons)


def _has_maturity_refinement_exclusion(candidate: BaseCandidate) -> bool:
    local_text = _maturity_candidate_local_context(candidate).casefold()
    if not local_text:
        return False
    return bool(_MATURITY_EXCLUSION_RE.search(local_text))


def _maturity_candidate_local_context(candidate: BaseCandidate) -> str:
    value = normalize_spaces(getattr(candidate, "candidate_value", None))
    region = normalize_spaces(getattr(candidate, "region_text", None))
    if not region:
        return value
    if not value:
        return region[:120]

    start = region.casefold().find(value.casefold())
    if start < 0:
        return value

    end = start + len(value)
    before_start = max(0, start - 70)
    after_end = min(len(region), end + 40)
    return normalize_spaces(region[before_start:after_end])


def _best_nearby_candidate(
    bundle: SecurityBundle,
    candidates: list[BaseCandidate],
    *,
    field_name: str,
    value_filter=None,
) -> BaseCandidate | None:
    usable = [
        candidate
        for candidate in candidates
        if float(getattr(candidate, "score", 0.0) or 0.0) >= _minimum_score(field_name)
        and _order_distance(bundle, candidate) <= 3
        and (value_filter is None or value_filter(candidate.candidate_value))
    ]
    if not usable:
        return None
    return sorted(
        usable,
        key=lambda candidate: (
            -_order_distance(bundle, candidate),
            float(getattr(candidate, "score", 0.0) or 0.0),
        ),
        reverse=True,
    )[0]


def _distinct_candidates_by_value(
    candidates: list[BaseCandidate],
    field_name: str,
) -> list[BaseCandidate]:
    selected: list[BaseCandidate] = []
    seen: set[str] = set()
    for candidate in sorted(
        candidates,
        key=lambda item: (
            float(getattr(item, "score", 0.0) or 0.0),
            -int(getattr(item, "order", 0) or 0),
        ),
        reverse=True,
    ):
        key = value_identity_key(field_name, candidate.candidate_value)
        if not key or key in seen:
            continue
        if field_name == "security_description" and _is_weaker_security_variant(
            candidate.candidate_value,
            [item.candidate_value for item in selected],
        ):
            continue
        seen.add(key)
        selected.append(candidate)
    return sorted(selected, key=lambda item: int(getattr(item, "order", 0) or 0))


def _is_weaker_security_variant(value: str, selected_values: list[str]) -> bool:
    value_tokens = _security_title_tokens(value)
    if not value_tokens:
        return False
    value_year = _security_title_year(value)
    value_coupon = _coupon_from_text(value)
    for selected_value in selected_values:
        if value_year != _security_title_year(selected_value):
            continue
        selected_coupon = _coupon_from_text(selected_value)
        if value_coupon and selected_coupon and value_coupon != selected_coupon:
            continue
        selected_tokens = _security_title_tokens(selected_value)
        if value_tokens < selected_tokens:
            return True
    return False


def _security_title_tokens(value: str | None) -> set[str]:
    text = normalize_spaces(value).casefold()
    text = _NOTES_RE.sub("note", text)
    text = _BONDS_RE.sub("bond", text)
    text = _DEBENTURES_RE.sub("debenture", text)
    return set(_TOKEN_RE.findall(text))


def _source_from_candidate(
    field_name: str,
    candidate: BaseCandidate,
    value: str,
) -> BundleSource:
    return BundleSource(
        field_name=field_name,
        candidate_id=str(getattr(candidate, "candidate_id", "")),
        value=value,
        score=float(getattr(candidate, "score", 0.0) or 0.0),
        source_kind=str(getattr(candidate, "source_kind", "") or ""),
        block_id=getattr(candidate, "block_id", None),
        table_id=getattr(candidate, "table_id", None),
        order=getattr(candidate, "order", None),
        source_path=getattr(candidate, "source_path", None),
        signals=tuple(getattr(candidate, "score_reasons", []) or ()),
    )


def _minimum_score(field_name: str) -> float:
    return float(
        get_field_scoring_policy(field_name).get("minimum_resolve_score", 0.0)
        or 0.0
    )


def _coupon_from_text(text: str | None) -> str | None:
    match = _COUPON_RATE_RE.search(normalize_spaces(text))
    if not match:
        return None
    return f"{match.group(1)}%"


def _security_title_year(text: str | None) -> str | None:
    value = normalize_spaces(text)
    match = _SECURITY_TITLE_YEAR_RE.search(value)
    return match.group(1) if match else None


def _year_from_text(text: str | None) -> str | None:
    match = _YEAR_RE.search(normalize_spaces(text))
    return match.group(1) if match else None


def _is_full_date(text: str | None) -> bool:
    value = normalize_spaces(text)
    return bool(_FULL_DATE_RE.search(value))


def _order_distance(bundle: SecurityBundle, candidate: BaseCandidate) -> int:
    anchor_order = bundle.anchor_order
    candidate_order = getattr(candidate, "order", None)
    if anchor_order is None or candidate_order is None:
        return 9999
    return abs(int(anchor_order) - int(candidate_order))
