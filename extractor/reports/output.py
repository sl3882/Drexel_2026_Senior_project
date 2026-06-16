import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.single_extraction_report import ExtractionResult
from extractor.runtime.config.schema import RuntimeConfig
from extractor.text.normalization import normalize_spaces
from extractor.reports.highlighted_html import write_highlighted_html_reports
from extractor.reports.review import render_review_report_markdown
from extractor.reports.visual.visual_report import VisualReport
from extractor.runtime.paths import (
    available_output_path,
    available_run_output_dir,
    default_output_dir,
    run_output_dir,
)

FIELD_NAMES = [
    "File Link",
    "CUSIP(s)",
    "ISIN",
    "Issuer",
    "Security Description(s)",
    "Coupon Rate(s)",
    "Maturity Date(s)",
    "Issue Size(s)",
    "Payment Calendar Phrase(s)",
    "Governing Law Phrase(s)",
    "Manual Review?",
]

FIELD_MAPPING = {
    "cusip": "CUSIP(s)",
    "isin": "ISIN",
    "issuer_name": "Issuer",
    "security_description": "Security Description(s)",
    "coupon_rate": "Coupon Rate(s)",
    "maturity_date": "Maturity Date(s)",
    "issue_size": "Issue Size(s)",
    "business_day_text": "Payment Calendar Phrase(s)",
    "governing_law": "Governing Law Phrase(s)",
}

@dataclass(frozen=True)
class OutputConfig:
    output_dir: Path
    run_id: str
    visual_enabled: bool
    visual_report_record_limit: int
    output_types: tuple[str, ...] = ("csv",)
    active_profiles: tuple[str, ...] = ()
    visual_report_path: Path | None = None


@dataclass(frozen=True)
class OutputArtifacts:
    csv_output_path: Path | None = None
    xlsx_output_path: Path | None = None
    txt_output_path: Path | None = None
    review_report_path: Path | None = None
    highlighted_html_paths: tuple[Path, ...] = ()
    visual_report_paths: tuple[Path, ...] = ()


def create_output_config(
    runtime_config: RuntimeConfig,
    *,
    run_id: str,
    visual_enabled: bool,
    output_dir: Path | str | None = None,
) -> OutputConfig:
    output_path = Path(output_dir) if output_dir is not None else default_output_dir()
    run_output_dir = available_run_output_dir(output_path, run_id)
    run_id = run_output_dir.name
    visual_report_path = (
        available_output_path(run_output_dir / "visual_report.html")
        if visual_enabled
        else None
    )
    typed_config = runtime_config.typed_input_output_config
    output_types = tuple(
        output_type
        for output_type in typed_config.output_types
        if output_type in {"csv", "xlsx", "txt", "review_report", "highlighted_html"}
    )
    return OutputConfig(
        output_dir=output_path,
        run_id=run_id,
        visual_enabled=visual_enabled,
        visual_report_record_limit=(
            typed_config.visual_report_record_limit
        ),
        output_types=output_types,
        active_profiles=(
            runtime_config.typed_extraction_profiles_config.active_profiles
        ),
        visual_report_path=visual_report_path,
    )


def create_outputs(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
    *,
    create_data_outputs: bool = False,
) -> OutputArtifacts:
    csv_output_path = None
    xlsx_output_path = None
    txt_output_path = None
    review_report_path = None
    highlighted_html_paths: tuple[Path, ...] = ()
    if create_data_outputs and "csv" in output_config.output_types:
        csv_output_path = _write_csv(execution_report, output_config)
        execution_report.set_workbook_path(csv_output_path)
    if create_data_outputs and "xlsx" in output_config.output_types:
        xlsx_output_path = _write_xlsx(execution_report, output_config)
        execution_report.set_workbook_path(xlsx_output_path)
    if create_data_outputs and "txt" in output_config.output_types:
        txt_output_path = _write_txt(execution_report, output_config)
    if create_data_outputs and "review_report" in output_config.output_types:
        review_report_path = _write_review_report(execution_report, output_config)
    if create_data_outputs and "highlighted_html" in output_config.output_types:
        highlighted_html_paths = _write_highlighted_html_reports(
            execution_report,
            output_config,
        )

    visual_report_paths = _write_visual_reports(execution_report, output_config)
    return OutputArtifacts(
        csv_output_path=csv_output_path,
        xlsx_output_path=xlsx_output_path,
        txt_output_path=txt_output_path,
        review_report_path=review_report_path,
        highlighted_html_paths=highlighted_html_paths,
        visual_report_paths=visual_report_paths,
    )


def _write_csv(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> Path:
    output_dir = _run_output_dir_for_config(output_config)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = available_output_path(output_dir / "results.csv")
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_NAMES)
        writer.writeheader()
        writer.writerows(_output_rows(execution_report))
    return output_path


def _write_xlsx(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> Path:
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise RuntimeError("Writing .xlsx output files requires openpyxl.") from exc

    output_dir = _run_output_dir_for_config(output_config)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = available_output_path(output_dir / "results.xlsx")
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Results"
    worksheet.append(FIELD_NAMES)
    for row in _output_rows(execution_report):
        worksheet.append([row.get(field_name, "") for field_name in FIELD_NAMES])

    _style_results_sheet(worksheet, FIELD_NAMES)
    workbook.save(output_path)
    return output_path


def _write_txt(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> Path:
    output_dir = _run_output_dir_for_config(output_config)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = available_output_path(output_dir / "results.txt")
    output_path.write_text(
        _text_output(_output_rows(execution_report), output_config.run_id),
        encoding="utf-8",
    )
    return output_path


def _write_review_report(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> Path:
    output_dir = _run_output_dir_for_config(output_config)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = available_output_path(output_dir / "review_report.md")
    output_path.write_text(
        render_review_report_markdown(
            execution_report,
            run_id=output_config.run_id,
            active_profiles=output_config.active_profiles,
        ),
        encoding="utf-8-sig",
    )
    return output_path


def _write_highlighted_html_reports(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> tuple[Path, ...]:
    return write_highlighted_html_reports(
        execution_report,
        _run_output_dir_for_config(output_config),
        output_config.run_id,
    )


def _output_rows(execution_report: ExecutionReport) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for single_report in execution_report.single_extractions:
        result_layer = single_report.get_layer_report(LayerName.EXTRACTION_RESULT)
        result_sublayer = (
            result_layer.get_sublayer_report("Results") if result_layer else None
        )
        result_rows = list(
            getattr(getattr(result_sublayer, "results", None), "result_rows", [])
            or []
        )

        output_row = {field: "" for field in FIELD_NAMES}
        output_row["File Link"] = single_report.input_link
        output_row["Manual Review?"] = (
            "Yes"
            if single_report.extraction_result == ExtractionResult.MANUAL_REVIEW
            else "No"
        )
        for row in result_rows:
            field_name = FIELD_MAPPING.get(row.field)
            if field_name:
                output_row[field_name] = "; ".join(
                    normalize_spaces(str(value)) for value in row.values
                )
        rows.append(output_row)
    return rows


def _text_output(rows: list[dict[str, str]], run_id: str) -> str:
    lines = [
        "Extraction Results",
        f"Run: {run_id}",
        "",
    ]
    if not rows:
        lines.append("No result rows.")
        return "\n".join(lines) + "\n"
    for index, row in enumerate(rows, start=1):
        if index > 1:
            lines.append("")
        lines.extend(_text_output_row(index, row))
    return "\n".join(lines) + "\n"


def _text_output_row(index: int, row: dict[str, str]) -> list[str]:
    file_link = row.get("File Link", "").strip()
    title = file_link or "Input"
    lines = [f"{index}. {title}"]
    for field_name in FIELD_NAMES:
        if field_name == "File Link":
            continue
        value = row.get(field_name, "").strip()
        if not value:
            continue
        lines.append(f"{_text_field_label(field_name)}: {value}")
    return lines


def _text_field_label(field_name: str) -> str:
    return "Manual Review" if field_name == "Manual Review?" else field_name


def _style_results_sheet(
    worksheet: Any,
    field_names: list[str],
) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    header_fill = "E5E7EB"
    header_font = "111827"
    for cell in worksheet[1]:
        cell.fill = PatternFill("solid", fgColor=header_fill)
        cell.font = Font(bold=True, color=header_font)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    worksheet.freeze_panes = "A2"
    for index, field_name in enumerate(field_names, start=1):
        column_letter = get_column_letter(index)
        width = max(12, min(42, len(field_name) + 4))
        if field_name == "File Link":
            width = 60
        elif field_name.endswith("(s)") or field_name.endswith("Phrase(s)"):
            width = 34
        elif field_name == "Manual Review?":
            width = 18
        worksheet.column_dimensions[column_letter].width = width
    for row in worksheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _write_visual_reports(
    execution_report: ExecutionReport,
    output_config: OutputConfig,
) -> tuple[Path, ...]:
    if not output_config.visual_enabled:
        return ()
    return VisualReport(
        _run_output_dir_for_config(output_config),
        record_limit=output_config.visual_report_record_limit,
        run_id=output_config.run_id,
        report_path=output_config.visual_report_path,
    ).write_all(execution_report)


def _run_output_dir_for_config(output_config: OutputConfig) -> Path:
    return run_output_dir(output_config.output_dir, output_config.run_id)
