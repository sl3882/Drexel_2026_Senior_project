from __future__ import annotations

import os
from pathlib import Path


def default_output_dir() -> Path:
    return Path(os.environ.get("EXTRACTOR_OUTPUT_DIR", Path.cwd() / "output"))


def run_output_dir(output_dir: Path | str, run_id: str) -> Path:
    return Path(output_dir) / run_id


def available_run_output_dir(output_dir: Path | str, run_id: str) -> Path:
    return run_output_dir(output_dir, available_run_id(output_dir, run_id))


def available_run_id(
    output_dir: Path | str,
    base_run_id: str,
    reserved_run_ids: set[str] | None = None,
) -> str:
    reserved = reserved_run_ids or set()
    output_path = Path(output_dir)
    for index in range(1, 1000):
        run_id = base_run_id if index == 1 else f"{base_run_id}_{index}"
        if run_id not in reserved and not (output_path / run_id).exists():
            return run_id
    raise RuntimeError(
        f"Could not create a unique output folder for {output_path / base_run_id}."
    )


def available_output_path(path: Path | str) -> Path:
    output_path = Path(path)
    if not output_path.exists():
        return output_path
    stem = output_path.stem
    suffix = output_path.suffix
    for index in range(2, 1000):
        candidate = output_path.with_name(f"{stem}_{index}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not create a unique output path for {output_path}.")
