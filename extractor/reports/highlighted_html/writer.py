from __future__ import annotations

from pathlib import Path
import re

from extractor.lib.reports.execution_report import ExecutionReport
from extractor.reports.highlighted_html.annotations import _highlighted_document
from extractor.reports.highlighted_html.dom import _render_highlighted_document
from extractor.runtime.paths import available_output_path


def write_highlighted_html_reports(
    execution_report: ExecutionReport,
    output_dir: Path,
    run_id: str,
) -> tuple[Path, ...]:
    documents: list[tuple[int, object, HighlightedHtmlDocument]] = []
    for index, single_report in enumerate(execution_report.single_extractions, start=1):
        document = _highlighted_document(single_report)
        if document is not None:
            documents.append((index, single_report, document))
    if not documents:
        return ()

    highlighted_dir = (
        output_dir / "highlighted_html" if len(documents) > 1 else output_dir
    )
    highlighted_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, single_report, document in documents:
        output_path = available_output_path(
            highlighted_dir / f"{index:03d}_{_safe_slug(single_report.title or single_report.input_link)}.html"
        )
        output_path.write_text(_render_highlighted_document(document), encoding="utf-8")
        paths.append(output_path)
    return tuple(paths)


def _safe_slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    slug = slug.strip("._-")
    return (slug[:80] or "extraction")

