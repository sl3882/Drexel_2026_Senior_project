from __future__ import annotations

import logging
from pathlib import Path
import sys
import tomllib

from extractor.runtime.config.runtime_constants import (
    LOCAL_RUN_CONFIG_PATH,
    RUN_CONFIG_PATH,
)
from extractor.runtime.config.runtime_utils import _merge_run_config


LOGGER_NAME = "extractor"
TERMINAL_FORMAT = "%(message)s"
FILE_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def configure_logging(
    *,
    level: int | str | None = None,
    terminal_enabled: bool | None = None,
    file_enabled: bool | None = None,
    file_path: str | Path | None = None,
    log_dir: str | Path | None = None,
) -> logging.Logger:
    config = _logging_config_from_run_toml()
    if level is None:
        level = config.get("level")
    if terminal_enabled is None:
        terminal_enabled = bool(config.get("terminal", True))
    if file_enabled is None:
        file_enabled = bool(config.get("file", False))
    if file_path is None:
        file_path = config.get("file_path")
    if log_dir is None:
        log_dir = config.get("log_dir")

    logger = logging.getLogger(LOGGER_NAME)
    log_level = _log_level(level)
    logger.setLevel(log_level)
    logger.propagate = False

    if terminal_enabled:
        _upsert_handler(
            logger,
            handler_kind="terminal",
            handler_factory=lambda: logging.StreamHandler(sys.stdout),
            level=log_level,
            formatter=logging.Formatter(TERMINAL_FORMAT),
            stream=sys.stdout,
        )
    else:
        _remove_managed_handlers(logger, "terminal")

    if file_enabled or file_path:
        resolved_path = _resolve_log_file(file_path=file_path, log_dir=log_dir)
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        _upsert_handler(
            logger,
            handler_kind="file",
            handler_factory=lambda: logging.FileHandler(resolved_path, encoding="utf-8"),
            level=log_level,
            formatter=logging.Formatter(FILE_FORMAT),
            file_path=resolved_path,
        )
    else:
        _remove_managed_handlers(logger, "file")

    return logger


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)


def _upsert_handler(
    logger: logging.Logger,
    *,
    handler_kind: str,
    handler_factory,
    level: int,
    formatter: logging.Formatter,
    stream=None,
    file_path: Path | None = None,
) -> None:
    handler = _matching_handler(logger, handler_kind, file_path)
    if handler is None:
        handler = handler_factory()
        setattr(handler, "_extractor_handler_kind", handler_kind)
        if file_path is not None:
            setattr(handler, "_extractor_file_path", str(file_path.resolve()))
        logger.addHandler(handler)
    elif stream is not None and isinstance(handler, logging.StreamHandler):
        handler.setStream(stream)
    handler.setLevel(level)
    handler.setFormatter(formatter)


def _matching_handler(
    logger: logging.Logger,
    handler_kind: str,
    file_path: Path | None,
) -> logging.Handler | None:
    for handler in logger.handlers:
        if getattr(handler, "_extractor_handler_kind", None) != handler_kind:
            continue
        if file_path is None:
            return handler
        if getattr(handler, "_extractor_file_path", "") == str(file_path.resolve()):
            return handler
    return None


def _remove_managed_handlers(logger: logging.Logger, handler_kind: str) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, "_extractor_handler_kind", None) != handler_kind:
            continue
        logger.removeHandler(handler)
        handler.close()


def _resolve_log_file(
    *,
    file_path: str | Path | None,
    log_dir: str | Path | None,
) -> Path:
    if file_path is not None:
        return Path(file_path)
    if log_dir is not None:
        return Path(log_dir) / "extractor.log"
    from extractor.runtime.paths import default_output_dir

    return default_output_dir() / "logs" / "extractor.log"


def _log_level(level: int | str | None) -> int:
    if isinstance(level, int):
        return level
    raw_value = str(level or "INFO").strip()
    if raw_value.isdigit():
        return int(raw_value)
    return int(getattr(logging, raw_value.upper(), logging.INFO))


def _logging_config_from_run_toml() -> dict:
    run_config = _merge_run_config(
        _load_optional_toml(LOCAL_RUN_CONFIG_PATH),
        _load_optional_toml(RUN_CONFIG_PATH),
    )
    logging_config = run_config.get("logging", {})
    return dict(logging_config or {}) if isinstance(logging_config, dict) else {}


def _load_optional_toml(path: str) -> dict:
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
