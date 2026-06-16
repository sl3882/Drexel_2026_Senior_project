from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Pattern


@dataclass(frozen=True)
class CompiledNormalizationRule:
    regex: Pattern[str]
    replacement: str


@dataclass(frozen=True)
class CompiledRegexCache:
    strategy_regexes: dict[str, dict[str, dict[str, tuple[Pattern[str], ...]]]] = (
        field(default_factory=dict)
    )
    signal_regexes: dict[str, dict[str, Pattern[str]]] = field(default_factory=dict)
    flag_regexes: dict[str, dict[str, Pattern[str]]] = field(default_factory=dict)
    expansion_trigger_regexes: dict[str, dict[str, Pattern[str]]] = field(
        default_factory=dict
    )
    expansion_definition_regexes: dict[str, dict[str, tuple[Pattern[str], ...]]] = (
        field(default_factory=dict)
    )
    value_regexes: dict[str, tuple[Pattern[str], ...]] = field(default_factory=dict)
    normalization_rules: dict[str, tuple[CompiledNormalizationRule, ...]] = field(
        default_factory=dict
    )

    def strategy_patterns(
        self, field_name: str, strategy_id: str, key: str
    ) -> tuple[Pattern[str], ...]:
        return (
            self.strategy_regexes.get(field_name, {})
            .get(strategy_id, {})
            .get(key, ())
        )


def build_compiled_regex_cache(runtime_config: Any) -> CompiledRegexCache:
    return CompiledRegexCache(
        strategy_regexes=_compile_strategy_regexes(runtime_config),
        signal_regexes=_compile_signal_regexes(runtime_config),
        flag_regexes=_compile_flag_regexes(runtime_config),
        expansion_trigger_regexes=_compile_expansion_trigger_regexes(runtime_config),
        expansion_definition_regexes=_compile_expansion_definition_regexes(
            runtime_config
        ),
        value_regexes=_compile_value_regexes(runtime_config),
        normalization_rules=_compile_normalization_rules(runtime_config),
    )


def _compile_strategy_regexes(runtime_config: Any) -> dict:
    compiled: dict[str, dict[str, dict[str, tuple[Pattern[str], ...]]]] = {}
    for field_name, config in runtime_config.strategy_configs.items():
        field_patterns: dict[str, dict[str, tuple[Pattern[str], ...]]] = {}
        for strategy in config.get("strategies", []) or []:
            strategy_id = str(strategy.get("strategy_id") or "")
            if not strategy_id:
                continue
            strategy_patterns: dict[str, tuple[Pattern[str], ...]] = {}
            for key in ("match_regexes", "label_patterns", "phrase_patterns"):
                strategy_patterns[key] = _compile_many(
                    strategy.get(key, []),
                    f"strategy {field_name}.{strategy_id}.{key}",
                )
            field_patterns[strategy_id] = strategy_patterns
        compiled[field_name] = field_patterns
    return compiled


def _compile_signal_regexes(runtime_config: Any) -> dict[str, dict[str, Pattern[str]]]:
    compiled: dict[str, dict[str, Pattern[str]]] = {}
    for field_name, policy in runtime_config.field_definition_map.items():
        field_patterns: dict[str, Pattern[str]] = {}
        for signal in (policy.get("scoring", {}) or {}).get("signals", []) or []:
            signal_id = str(signal.get("signal_id") or "")
            regex = str(signal.get("regex") or "")
            if signal_id and regex:
                field_patterns[signal_id] = _compile_one(
                    regex, f"signal {field_name}.{signal_id}"
                )
        compiled[field_name] = field_patterns
    return compiled


def _compile_flag_regexes(runtime_config: Any) -> dict[str, dict[str, Pattern[str]]]:
    compiled: dict[str, dict[str, Pattern[str]]] = {}
    for field_name, policy in runtime_config.field_definition_map.items():
        field_patterns: dict[str, Pattern[str]] = {}
        for flag in (policy.get("scoring", {}) or {}).get("flags", []) or []:
            flag_id = str(flag.get("flag_id") or "")
            regex = str(flag.get("regex") or "")
            if flag_id and regex:
                field_patterns[flag_id] = _compile_one(
                    regex, f"flag {field_name}.{flag_id}"
                )
        compiled[field_name] = field_patterns
    return compiled


def _compile_expansion_trigger_regexes(runtime_config: Any) -> dict:
    compiled: dict[str, dict[str, Pattern[str]]] = {}
    for field_name, policy in runtime_config.field_definition_map.items():
        field_patterns: dict[str, Pattern[str]] = {}
        for expansion in (
            policy.get("definition_expansion", {}).get("expansions", []) or []
        ):
            expansion_id = str(expansion.get("expansion_id") or expansion.get("reason") or "")
            trigger_regex = str(expansion.get("trigger_regex") or "")
            if expansion_id and trigger_regex:
                field_patterns[expansion_id] = _compile_one(
                    trigger_regex, f"definition expansion {field_name}.{expansion_id}.trigger"
                )
        compiled[field_name] = field_patterns
    return compiled


def _compile_expansion_definition_regexes(runtime_config: Any) -> dict:
    compiled: dict[str, dict[str, tuple[Pattern[str], ...]]] = {}
    for field_name, policy in runtime_config.field_definition_map.items():
        field_patterns: dict[str, tuple[Pattern[str], ...]] = {}
        for expansion in (
            policy.get("definition_expansion", {}).get("expansions", []) or []
        ):
            expansion_id = str(expansion.get("expansion_id") or expansion.get("reason") or "")
            if expansion_id:
                field_patterns[expansion_id] = _compile_many(
                    expansion.get("definition_regexes", []),
                    f"definition expansion {field_name}.{expansion_id}.definition",
                )
        compiled[field_name] = field_patterns
    return compiled


def _compile_value_regexes(runtime_config: Any) -> dict[str, tuple[Pattern[str], ...]]:
    return {
        field_name: _compile_many(
            config.get("value_regexes", []),
            f"value extraction {field_name}",
        )
        for field_name, config in runtime_config.value_extraction_configs.items()
    }


def _compile_normalization_rules(
    runtime_config: Any,
) -> dict[str, tuple[CompiledNormalizationRule, ...]]:
    compiled: dict[str, tuple[CompiledNormalizationRule, ...]] = {}
    for field_name, config in runtime_config.normalization_configs.items():
        rules = []
        for rule in config.get("rules", []) or []:
            regex = str(rule.get("regex") or "")
            if regex:
                rules.append(
                    CompiledNormalizationRule(
                        regex=_compile_one(
                            regex, f"normalization {field_name}"
                        ),
                        replacement=str(rule.get("replacement", "")),
                    )
                )
        compiled[field_name] = tuple(rules)
    return compiled


def _compile_many(patterns: Any, context: str) -> tuple[Pattern[str], ...]:
    if not isinstance(patterns, list):
        return ()
    return tuple(
        _compile_one(str(pattern), context)
        for pattern in patterns
        if str(pattern or "")
    )


def _compile_one(pattern: str, context: str) -> Pattern[str]:
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"Invalid regex in {context}: {pattern}") from exc
