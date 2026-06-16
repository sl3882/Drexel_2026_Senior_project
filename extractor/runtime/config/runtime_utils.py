from __future__ import annotations

def _coerce_string_list(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str) and item]
    return []


def _merge_run_config(local_config: dict, run_config: dict) -> dict:
    return _merge_config_dicts(local_config, run_config)


def _merge_config_dicts(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in dict(override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_config_dicts(merged[key], value)
            continue
        if key == "api_key" and not str(value or "").strip() and merged.get(key):
            continue
        merged[key] = value
    return merged
