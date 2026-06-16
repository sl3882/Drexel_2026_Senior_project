from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import tomllib

from extractor.runtime.logging_config import configure_logging
from extractor.lib.input_records import InputRecord, input_records_from_sources
from extractor.runtime.config.runtime_constants import CONFIG_DIR, RUN_CONFIG_PATH

logger = logging.getLogger(__name__)


class CleanArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        configure_logging()
        logger.error(_cli_usage(f"Invalid arguments: {message}"))
        raise SystemExit(2)


def parse_args(argv: list[str] | None = None):
    parser = CleanArgumentParser(
        description="Run extraction for SEC URLs, local HTML files, or CSV/XLSX input lists.",
        add_help=False,
        allow_abbrev=False,
    )
    parser.add_argument(
        "--link",
        type=str,
        nargs="+",
        action="append",
        required=False,
        help="Process one or more SEC URLs or local HTML file paths.",
    )
    parser.add_argument(
        "--visual",
        action="store_true",
        help="Generate a visual report for this single run.",
    )
    parser.add_argument(
        "--app",
        action="store_true",
        help="Launch the extraction app.",
    )
    parser.add_argument(
        "--input-file",
        type=str,
        nargs="+",
        action="append",
        required=False,
        help="Read SEC URLs or local HTML file paths from a CSV/XLSX input list.",
    )
    parser.add_argument(
        "--profile",
        nargs="+",
        action="append",
        default=[],
        help=(
            "Override active extraction profiles for this run, for example: "
            "--profile payment_calendar governing_law."
        ),
    )
    parser.add_argument(
        "--start-index",
        type=int,
        required=False,
        help="1-based inclusive start index for selecting records from multi-input runs.",
    )
    parser.add_argument(
        "--end-index",
        type=int,
        required=False,
        help="1-based inclusive end index for selecting records from multi-input runs.",
    )
    parser.add_argument(
        "-h",
        "--help",
        action="store_true",
        help="Show concise CLI help.",
    )
    args = parser.parse_args(argv)
    if args.help:
        configure_logging()
        logger.info(_cli_usage())
        raise SystemExit(0)
    if args.app and any(
        (
            args.link,
            args.input_file,
            args.profile,
            args.start_index is not None,
            args.end_index is not None,
            args.visual,
        )
    ):
        parser.error("--app cannot be combined with extraction input options.")
    return args


def input_records_from_args(args) -> list[InputRecord]:
    input_links = [
        link.strip()
        for group in (args.link or [])
        for link in group
        if link and link.strip()
    ]
    input_files = [
        input_file.strip()
        for group in (args.input_file or [])
        for input_file in group
        if input_file and input_file.strip()
    ]
    if input_links or input_files:
        return input_records_from_sources(
            direct_values=input_links,
            input_files=input_files,
        )

    raise ValueError("Provide at least one input with --link or --input-file.")


def _selected_input_records(
    input_records: list[InputRecord],
    *,
    start_index: int | None,
    end_index: int | None,
) -> list[InputRecord]:
    if start_index is None and end_index is None:
        return input_records
    if start_index is None or end_index is None:
        raise ValueError("--start-index and --end-index must be provided together.")
    if not input_records:
        return []
    start = start_index
    end = end_index
    if start < 1 or end < 1:
        raise ValueError(
            "--start-index and --end-index must be positive 1-based indexes."
        )
    if start > end:
        raise ValueError("--start-index cannot be greater than --end-index.")
    if end > len(input_records):
        raise ValueError(
            f"--end-index {end} is beyond available input count {len(input_records)}."
        )
    return input_records[start - 1 : end]


def _validate_input_record_count(
    input_records: list[InputRecord],
    *,
    max_input_records: int,
) -> None:
    if not input_records:
        raise ValueError("No input records were found.")
    if len(input_records) > max_input_records:
        raise ValueError(
            f"Input record count {len(input_records)} exceeds configured limit "
            f"{max_input_records}."
        )


def _cli_usage(message: str | None = None) -> str:
    profile_help = _profile_help_text()
    lines = []
    if message:
        lines.extend([message, ""])
    lines.extend(
        [
            "Usage:",
            "  python -m extractor --app",
            "  python -m extractor --link <url-or-html> [--visual]",
            "  python -m extractor --input-file <csv-or-xlsx> [--start-index N --end-index N] [--visual]",
            "",
            "Examples:",
            "  python -m extractor --app",
            "  python -m extractor --link https://www.sec.gov/.../ex4-1.htm --visual",
            "  python -m extractor --input-file inputs.xlsx --visual",
            "  python -m extractor --link local.html --profile governing_law --visual",
            "",
            "Profiles:",
            *profile_help,
            "",
            "LLM:",
            "  LLM setup is controlled by run.toml.",
            "  Without LLM, required model-backed checks go to manual review.",
            "",
            "Options:",
            "  --link          One or more SEC URLs or local .html/.htm files.",
            "  --input-file    CSV/XLSX input list. The input column is detected automatically.",
            "  --profile       Extraction profile override. Provide one or more names.",
            "  --start-index   1-based first input for CSV/XLSX runs.",
            "  --end-index     1-based last input for CSV/XLSX runs.",
            "  --visual        Write visual report HTML.",
            "  --app           Launch the extraction app.",
            "  -h, --help      Show this help.",
        ]
    )
    return "\n".join(lines)


def _profile_help_text() -> list[str]:
    profiles_path = Path(CONFIG_DIR) / "extraction_profiles.json"
    run_path = Path(RUN_CONFIG_PATH)
    try:
        profile_config = json.loads(profiles_path.read_text(encoding="utf-8"))
        run_config = tomllib.loads(run_path.read_text(encoding="utf-8"))
        active_profiles = run_config.get("active_profiles", []) or []
        profiles = profile_config.get("profiles", {}) or {}
        available_profiles = sorted(str(profile) for profile in profiles)
    except Exception:
        active_profiles = []
        available_profiles = []

    default_text = ", ".join(active_profiles) if active_profiles else "unknown"
    available_text = ", ".join(available_profiles) if available_profiles else "unknown"
    return [
        f"  Default active profile: {default_text}",
        f"  Available --profile values: {available_text}",
        "  Multiple profiles can be combined in one run.",
    ]


def _flatten_cli_profile_args(profile_groups: list[list[str]] | None) -> list[str]:
    return [
        profile.strip()
        for group in (profile_groups or [])
        for profile in group
        if profile and profile.strip()
    ]
