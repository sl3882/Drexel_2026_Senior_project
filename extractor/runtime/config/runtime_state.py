from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from collections.abc import Iterator

from extractor.runtime.config.runtime_loading import load_runtime_config
from extractor.runtime.config.runtime_validation import validate_runtime_config
from extractor.runtime.config.schema import RuntimeConfig
from extractor.runtime.config.types import ExtractionProfilesConfig

_RUNTIME_CONFIG: RuntimeConfig | None = None
_ACTIVE_RUNTIME_CONFIG: ContextVar[RuntimeConfig | None] = ContextVar(
    "extractor_active_runtime_config",
    default=None,
)


def _clear_runtime_accessor_caches() -> None:
    from extractor.runtime.config.runtime_accessors import _clear_compatibility_caches

    _clear_compatibility_caches()


def set_runtime_config(runtime_config: RuntimeConfig) -> None:
    global _RUNTIME_CONFIG
    _RUNTIME_CONFIG = runtime_config
    _clear_runtime_accessor_caches()


@contextmanager
def use_runtime_config(runtime_config: RuntimeConfig) -> Iterator[RuntimeConfig]:
    token = _ACTIVE_RUNTIME_CONFIG.set(runtime_config)
    _clear_runtime_accessor_caches()
    try:
        yield runtime_config
    finally:
        _ACTIVE_RUNTIME_CONFIG.reset(token)
        _clear_runtime_accessor_caches()



def with_active_extraction_profiles(
    runtime_config: RuntimeConfig,
    active_profiles: tuple[str, ...] | list[str],
) -> RuntimeConfig:
    profiles = tuple(str(profile).strip() for profile in active_profiles if str(profile).strip())
    if not profiles:
        raise ValueError("At least one extraction profile must be selected.")
    extraction_profiles_config = dict(runtime_config.extraction_profiles_config)
    extraction_profiles_config["active_profiles"] = list(profiles)
    run_config = dict(runtime_config.run_config)
    run_config["active_profiles"] = list(profiles)
    updated_runtime_config = replace(
        runtime_config,
        run_config=run_config,
        extraction_profiles_config=extraction_profiles_config,
        typed_extraction_profiles_config=ExtractionProfilesConfig.from_dict(
            extraction_profiles_config
        ),
    )
    validate_runtime_config(updated_runtime_config)
    return updated_runtime_config


def get_runtime_config() -> RuntimeConfig:
    global _RUNTIME_CONFIG
    active_runtime_config = _ACTIVE_RUNTIME_CONFIG.get()
    if active_runtime_config is not None:
        return active_runtime_config
    if _RUNTIME_CONFIG is None:
        _RUNTIME_CONFIG = load_runtime_config()
    return _RUNTIME_CONFIG
