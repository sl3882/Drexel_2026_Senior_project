from __future__ import annotations

from extractor.runtime.config import (
    get_compiled_expansion_definition_regexes,
    get_compiled_expansion_trigger_regex,
    get_compiled_flag_regex,
    get_compiled_signal_regex,
    get_field_definition,
    get_field_scoring_policy,
)
from extractor.lib.flags import FlagType, make_flag
from extractor.text.normalization import normalize_spaces
from extractor.lib.layer_timeout import check_layer_timeout
from extractor.layers.sub_layers.core_extraction.candidate_models import StrategyMatch
from extractor.layers.sub_layers.core_extraction.candidate_identifiers import (
    _extract_configured_value,
    _extract_configured_value_or_none,
    _identifier_checksum_bonus,
    _requires_configured_value,
)
from extractor.layers.sub_layers.core_extraction.candidate_surfaces import (
    _looks_sentence_like,
)

def _make_flag(
    name: str,
    label: str,
    message: str,
    source_step: str,
    flag_type: FlagType = FlagType.WARNING,
    details: dict | None = None,
) -> Flag:
    return make_flag(
        name=name,
        label=label,
        message=message,
        flag_type=flag_type,
        source_step=source_step,
        details=details or {},
    )


def _score_match(
    field_name: str, match: StrategyMatch
) -> tuple[float, list[str], list[Flag]]:
    policy = get_field_scoring_policy(field_name)
    value_text = _score_value_text(field_name, match)
    evidence = match.evidence_text or match.region_text or value_text
    expanded_evidence, expansion_reason = _expanded_evidence_for_match(
        field_name, match, evidence
    )
    score = 0.0
    reasons: list[str] = []
    flags: list[Flag] = []

    for signal in policy.get("signals", []):
        check_layer_timeout()
        signal_id = signal.get("signal_id", "")
        regex = get_compiled_signal_regex(field_name, signal_id)
        search_text = _signal_search_text(
            signal, match, value_text, evidence, expanded_evidence
        )
        if regex and regex.search(search_text):
            score += float(signal.get("score", 0.0) or 0.0)
            reasons.append(signal.get("signal_id", "signal"))

    checksum_bonus = _identifier_checksum_bonus(field_name, value_text)
    if checksum_bonus:
        bonus_score, bonus_reason = checksum_bonus
        score += bonus_score
        reasons.append(bonus_reason)

    if expansion_reason and expansion_reason not in reasons:
        reasons.append(expansion_reason)

    for flag in policy.get("flags", []):
        flag_id = str(flag.get("flag_id", "flag"))
        regex = get_compiled_flag_regex(field_name, flag_id)
        if regex and regex.search(evidence):
            configured_type = str(flag.get("type") or "manual_review").lower()
            flag_type = (
                FlagType.WARNING
                if configured_type == FlagType.WARNING.value
                else (
                    FlagType.INFO
                    if configured_type == FlagType.INFO.value
                    else FlagType.MANUAL_REVIEW
                )
            )
            flags.append(
                _make_flag(
                    name=flag_id,
                    label=str(flag.get("label") or flag_id.replace("_", " ").title()),
                    message=str(
                        flag.get("message")
                        or flag.get("description")
                        or "Candidate was flagged by field policy."
                    ),
                    source_step="Extract Candidates",
                    flag_type=flag_type,
                    details={"field_name": field_name, "candidate_flag": True},
                )
            )

    score = max(0.0, min(1.0, round(score, 4)))
    return score, reasons, flags


def _score_value_text(field_name: str, match: StrategyMatch) -> str:
    if field_name in {"security_description", "governing_law"}:
        return _extract_configured_value(field_name, match.matched_text or "")
    if _requires_configured_value(field_name):
        return (
            _extract_configured_value_or_none(field_name, match.matched_text or "")
            or ""
        )
    return match.matched_text or ""


def _expanded_evidence_for_match(
    field_name: str, match: StrategyMatch, evidence: str
) -> tuple[str, str]:
    expansion_config = get_field_definition(field_name).get("definition_expansion", {})
    if not expansion_config.get("enabled"):
        return "", ""

    source_text = match.document_text or match.region_text or evidence
    for expansion in expansion_config.get("expansions", []):
        expansion_id = str(
            expansion.get("expansion_id")
            or expansion.get("reason")
            or ""
        )
        trigger_regex = get_compiled_expansion_trigger_regex(field_name, expansion_id)
        if not trigger_regex or not trigger_regex.search(evidence):
            continue
        for definition_regex in get_compiled_expansion_definition_regexes(
            field_name, expansion_id
        ):
            definition_match = definition_regex.search(source_text)
            if not definition_match:
                continue
            definition_text = (
                definition_match.group(definition_match.lastindex)
                if definition_match.lastindex
                else definition_match.group(0)
            )
            definition_text = normalize_spaces(definition_text)
            if definition_text:
                return (
                    normalize_spaces(f"{evidence} {definition_text}"),
                    str(
                        expansion.get("reason")
                        or expansion.get("expansion_id")
                        or "expanded_definition"
                    ),
                )
    return "", ""


def _signal_search_text(
    signal: dict,
    match: StrategyMatch,
    value_text: str,
    evidence_text: str,
    expanded_evidence_text: str = "",
) -> str:
    if signal.get("applies_to_expanded_evidence") and expanded_evidence_text:
        return expanded_evidence_text

    scope = signal.get("scope")
    if scope == "value":
        return value_text
    if scope == "local_evidence":
        return evidence_text
    if scope == "layout_neighborhood":
        return match.layout_neighborhood_text or evidence_text
    if scope == "region":
        return match.region_text or evidence_text
    if scope == "document":
        return (
            match.document_text
            or match.region_text
            or match.layout_neighborhood_text
            or evidence_text
        )
    if scope == "source_metadata":
        style = match.style_hints or {}
        top_bucket = "top_10" if match.order <= 10 else "after_top_10"
        exact_order = f"order_{match.order}" if match.order <= 10 else "order_after_10"
        standalone = (
            "true"
            if len(match.region_text) <= 120
            and not _looks_sentence_like(match.region_text)
            else "false"
        )
        return " ".join(
            [
                f"source_kind:{match.source_kind}",
                f"block_type:{match.block_type}",
                f"candidate_kind:{match.candidate_kind}",
                f"order_bucket:{top_bucket}",
                f"order_exact:{exact_order}",
                f"is_centered:{str(bool(style.get('is_centered'))).lower()}",
                f"is_all_caps:{str(bool(style.get('is_all_caps'))).lower()}",
                f"is_standalone:{standalone}",
            ]
        )

    signal_id = signal.get("signal_id", "")
    return value_text if _signal_scores_candidate_value(signal_id) else evidence_text


def _signal_scores_candidate_value(signal_id: str) -> bool:
    return (
        signal_id.endswith("_value")
        or signal_id.endswith("_value_shape")
        or signal_id
        in {
            "percentage_value",
            "large_currency_amount",
            "cusip_value_shape",
            "isin_value_shape",
        }
    )
