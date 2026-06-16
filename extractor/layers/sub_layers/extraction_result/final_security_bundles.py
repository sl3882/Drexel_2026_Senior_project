from __future__ import annotations

from dataclasses import dataclass, field
import re

from extractor.text.field_value_cleanup import dedupe_security_values
from extractor.state.extraction import latest_core_extraction_view
from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.text.normalization import normalize_spaces
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer


@dataclass(frozen=True)
class FinalSecurityBundle:
    security_description: str
    coupon_rate: str = ""
    maturity_date: str = ""

    @property
    def complete(self) -> bool:
        return bool(
            normalize_spaces(self.security_description)
            and normalize_spaces(self.coupon_rate)
            and normalize_spaces(self.maturity_date)
        )


@dataclass
class FinalSecurityBundleRecord:
    exhibit_no: str
    source_url: str
    bundles: list[FinalSecurityBundle] = field(default_factory=list)


@dataclass
class FinalSecurityBundlesResult:
    records: list[FinalSecurityBundleRecord] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


class FinalSecurityBundlesSubLayer(SubLayer):
    name = "Final Security Bundles"

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        try:
            core_extraction = latest_core_extraction_view(single_extraction_report)
            result = build_final_security_bundles(core_extraction)
            status = ExtractionStatus.SUCCESS
        except ValueError:
            result = FinalSecurityBundlesResult()
            status = ExtractionStatus.UNRECOVERABLE_FAILURE
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=status,
        )


def build_final_security_bundles(core_extraction) -> FinalSecurityBundlesResult:
    records = list(getattr(getattr(core_extraction, "resolved_bundle", None), "records", []) or [])
    bundle_records = [_bundle_record(record) for record in records]
    bundle_count = sum(len(record.bundles) for record in bundle_records)
    return FinalSecurityBundlesResult(
        records=bundle_records,
        stats={
            "record_count": len(bundle_records),
            "bundle_count": bundle_count,
            "complete_bundle_count": sum(
                1 for record in bundle_records for bundle in record.bundles if bundle.complete
            ),
        },
    )


def _bundle_record(record) -> FinalSecurityBundleRecord:
    securities = dedupe_security_values(
        _values(getattr(record, "security_description", None))
    )
    coupons = _coupon_values(getattr(record, "coupon_rate", None))
    maturities = _values(getattr(record, "maturity_date", None))
    return FinalSecurityBundleRecord(
        exhibit_no=str(getattr(record, "exhibit_no", "")),
        source_url=str(getattr(record, "source_url", "")),
        bundles=[
            FinalSecurityBundle(
                security_description=security,
                coupon_rate=_coupon_for_security(security, coupons, index),
                maturity_date=_maturity_for_security(security, maturities, index),
            )
            for index, security in enumerate(securities)
        ],
    )


def _values(field_object) -> list[str]:
    return [
        normalize_spaces(str(value))
        for value in list(getattr(field_object, "values", []) or [])
        if normalize_spaces(str(value))
    ]


def _coupon_values(field_object) -> list[str]:
    values = []
    for value in list(getattr(field_object, "values", []) or []):
        text = normalize_spaces(str(value))
        if not text:
            continue
        values.append(text if text.endswith("%") else f"{text}%")
    return values


def _coupon_for_security(security: str, coupons: list[str], index: int) -> str:
    security_coupon = _coupon_key(security)
    if security_coupon:
        for coupon in coupons:
            if _coupon_key(coupon) == security_coupon:
                return _coupon_text(security) or coupon
        return _coupon_text(security)
    return coupons[index] if index < len(coupons) else ""


def _maturity_for_security(security: str, maturities: list[str], index: int) -> str:
    security_year = _year(security)
    if security_year:
        for maturity in maturities:
            if _year(maturity) == security_year:
                return maturity
        return security_year
    return maturities[index] if index < len(maturities) else ""


def _coupon_key(value: str) -> str:
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*%", normalize_spaces(value))
    if not match:
        return ""
    return f"{float(match.group(1)):.6f}"


def _coupon_text(value: str) -> str:
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*%", normalize_spaces(value))
    return f"{match.group(1)}%" if match else ""


def _year(value: str) -> str:
    match = re.search(r"\b(20\d{2}|21\d{2})\b", normalize_spaces(value))
    return match.group(1) if match else ""
