from __future__ import annotations

from html import escape

from extractor.runtime.config import get_merged_extraction_profile, get_runtime_config
from extractor.runtime.config.types import MergedExtractionProfile
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    SingleExtractionReport,
)


def render_execution_summary_page(report: ExecutionReport | None) -> str:
    if report is None:
        return _render_empty_execution_summary()

    stats = report.execution_stats
    workbook_path = str(report.workbook_path) if report.workbook_path else "not produced"
    total_duration_ms = sum(
        single_extraction.total_duration_ms
        for single_extraction in report.single_extractions
    )
    rows_html = "\n".join(
        _render_extraction_row(single_extraction, index)
        for index, single_extraction in enumerate(report.single_extractions)
    )
    if not rows_html:
        rows_html = '<tr><td colspan="5"><div class="ui-empty-state">No extractions</div></td></tr>'

    return f"""<section class="execution-page">
  <header class="execution-header">
    <div>
      <div class="execution-eyebrow">Run Overview</div>
      <h1 class="execution-title">Execution Summary</h1>
    </div>
    <div class="execution-time-pill">{escape(_format_duration(total_duration_ms))}</div>
  </header>

  {_render_profile_context()}

  <div class="execution-stat-grid">
    {_render_stat_card("Total Extractions", str(stats.total_extracted_report_count))}
    {_render_stat_card("Successful Extraction", str(stats.successful_extraction_count))}
    {_render_stat_card("Manual Review", str(stats.manual_review_count))}
    {_render_stat_card("Workbook Path", workbook_path, is_path=True, is_muted=not report.workbook_path)}
  </div>

  <div class="execution-table-wrap">
    <table class="execution-table">
      <colgroup>
        <col class="execution-col-exhibit">
        <col class="execution-col-title">
        <col class="execution-col-source">
        <col class="execution-col-status">
        <col class="execution-col-time">
      </colgroup>
      <thead>
        <tr>
          <th>Exhibit</th>
          <th>Title</th>
          <th>Source</th>
          <th>Status</th>
          <th>Time Used</th>
        </tr>
      </thead>
      <tbody>
        {rows_html}
      </tbody>
    </table>
  </div>
</section>"""


def _render_empty_execution_summary() -> str:
    return f"""<section class="execution-page">
  <header class="execution-header">
    <div>
      <div class="execution-eyebrow">Run Overview</div>
      <h1 class="execution-title">Execution Summary</h1>
    </div>
    <div class="execution-time-pill">&lt;1ms</div>
  </header>

  {_render_profile_context()}

  <div class="execution-stat-grid">
    {_render_stat_card("Total Extractions", "0")}
    {_render_stat_card("Successful Extraction", "0")}
    {_render_stat_card("Manual Review", "0")}
    {_render_stat_card("Workbook Path", "not produced", is_path=True, is_muted=True)}
  </div>

  <div class="execution-table-wrap">
    <table class="execution-table">
      <thead>
        <tr>
          <th>Exhibit</th>
          <th>Title</th>
          <th>Source</th>
          <th>Status</th>
          <th>Time Used</th>
        </tr>
      </thead>
      <tbody>
        <tr><td colspan="5"><div class="ui-empty-state">No extractions</div></td></tr>
      </tbody>
    </table>
  </div>
</section>"""


def _render_stat_card(
    label: str,
    value: str,
    *,
    is_path: bool = False,
    is_muted: bool = False,
) -> str:
    path_class = " is-path" if is_path else ""
    muted_class = " is-muted" if is_muted else ""
    return f"""<div class="execution-stat-card">
  <div class="execution-stat-label">{escape(label)}</div>
  <div class="execution-stat-value{path_class}{muted_class}" title="{escape(value)}">{escape(value)}</div>
</div>"""


def _render_profile_context() -> str:
    profile = get_merged_extraction_profile()
    return f"""<details class="execution-profile-card">
  <summary class="execution-profile-heading">
    <div>
      <div class="execution-profile-label">Active Profile</div>
      <div class="execution-profile-title">{escape(_profile_title(profile))}</div>
    </div>
    <span class="execution-profile-chevron" aria-hidden="true"></span>
  </summary>
  <div class="execution-profile-body">
    {_render_profile_config_table(profile)}
    <div class="execution-profile-summary-grid">
      {_render_profile_item("Reference Mappings", _mapping_labels(profile.required_reference_mappings))}
    </div>
  </div>
</details>"""


def _render_profile_config_table(profile: MergedExtractionProfile) -> str:
    runtime_config = get_runtime_config()
    rows = "\n".join(
        _render_profile_config_row(field_name, profile, runtime_config)
        for field_name in profile.output_fields
    )
    if not rows:
        rows = '<tr><td colspan="5"><div class="ui-empty-state">No profile output fields configured.</div></td></tr>'
    return f"""<div class="execution-profile-table-wrap">
  <table class="execution-profile-table">
    <thead>
      <tr>
        <th>Field</th>
        <th>Requirement</th>
        <th>Accuracy Check</th>
        <th>Partial Search</th>
        <th>Multi Value</th>
      </tr>
    </thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _render_profile_config_row(
    field_name: str,
    profile: MergedExtractionProfile,
    runtime_config,
) -> str:
    field_definition = runtime_config.field_definition_map.get(field_name, {})
    field_rules = runtime_config.field_rules_config.get("fields", {}).get(field_name, {})
    resolution = field_definition.get("resolution", {}) or {}
    multi_value = (resolution.get("multi_value", {}) or {})
    return f"""<tr>
  <td>{escape(_humanize(field_name))}</td>
  <td>{_requirement_tag(field_name, profile)}</td>
  <td>{_accuracy_check_tag(field_rules)}</td>
  <td>{_partial_search_tag(field_name, field_rules, runtime_config)}</td>
  <td>{_multi_value_tag(multi_value)}</td>
</tr>"""


def _render_profile_item(label: str, values: tuple[str, ...]) -> str:
    return f"""<div class="execution-profile-item">
  <div class="execution-profile-item-label">{escape(label)}</div>
  <div class="execution-profile-item-tags">{_tag_list(values, "profile-tag-neutral")}</div>
</div>"""


def _requirement_tag(field_name: str, profile: MergedExtractionProfile) -> str:
    if field_name in set(profile.required_fields):
        return _tag("Required", "profile-tag-danger")
    return _tag("Optional", "profile-tag-neutral")


def _accuracy_check_tag(field_rules: dict) -> str:
    if not field_rules.get("accuracy_check_required"):
        return _tag("Not Required", "profile-tag-neutral")
    minimum = field_rules.get("minimum_score_without_check")
    suffix = f" if < {_score_value(minimum)}" if minimum is not None else ""
    return _tag(f"Required{suffix}", "profile-tag-warning")


def _partial_search_tag(field_name: str, field_rules: dict, runtime_config) -> str:
    partial_search = field_rules.get("partial_search", {}) or {}
    enabled = (
        isinstance(partial_search, dict)
        and bool(partial_search.get("enabled", False))
        and field_name in runtime_config.partial_search_configs
    )
    if not enabled:
        return _tag("Inactive", "profile-tag-neutral")
    threshold = partial_search.get("below_score")
    suffix = f" < {_score_value(threshold)}" if threshold is not None else ""
    return _tag(f"Enabled{suffix}", "profile-tag-info")


def _multi_value_tag(multi_value: dict) -> str:
    if not multi_value.get("allowed"):
        return _tag("Single", "profile-tag-neutral")
    max_values = multi_value.get("max_values")
    label = f"Allowed, max {max_values}" if max_values is not None else "Allowed"
    return _tag(label, "profile-tag-info")


def _score_value(value) -> str:
    if value is None:
        return "none"
    if isinstance(value, (int, float)):
        return f"{float(value):.3f}".rstrip("0").rstrip(".")
    return str(value)


def _tag(label: str, tag_class: str) -> str:
    return f'<span class="profile-tag {escape(tag_class)}">{escape(label)}</span>'


def _profile_title(profile: MergedExtractionProfile) -> str:
    if not profile.active_profiles:
        return "No profile selected"
    if len(profile.active_profiles) == 1:
        return _humanize(profile.active_profiles[0])
    return "Merged Profile"


def _field_labels(fields: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(_humanize(field) for field in fields)


def _mapping_labels(mappings: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(_humanize(mapping) for mapping in mappings)


def _tag_list(values: tuple[str, ...], tag_class: str) -> str:
    if not values:
        return '<span class="profile-tag profile-tag-muted">none</span>'
    return "".join(
        f'<span class="profile-tag {escape(tag_class)}">{escape(value)}</span>'
        for value in values
    )


def _humanize(value: str) -> str:
    return " ".join(word.capitalize() for word in str(value).replace("_", " ").split())


def _render_extraction_row(
    single_extraction: SingleExtractionReport,
    index: int,
) -> str:
    title = _extraction_title(single_extraction)
    status = single_extraction.extraction_result
    return f"""<tr class="execution-row" data-target-page="single-extraction-{index}">
  <td><span class="execution-index-pill">{index + 1}</span></td>
  <td><div class="execution-title-cell" title="{escape(title)}">{escape(title)}</div></td>
  <td>{_source_tag(single_extraction)}</td>
  <td><span class="status-tag {_status_class(status)}">{escape(_status_label(status))}</span></td>
  <td><span class="execution-time-pill">{escape(_format_duration(single_extraction.total_duration_ms))}</span></td>
</tr>"""


def _extraction_title(single_extraction: SingleExtractionReport) -> str:
    if single_extraction.title:
        return single_extraction.title
    input_link = single_extraction.input_link
    if not input_link:
        return "Untitled extraction"
    return input_link.rstrip("/").split("/")[-1] or input_link


def _status_label(extraction_result: ExtractionResult | None) -> str:
    if extraction_result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "Successful Extraction"
    if extraction_result == ExtractionResult.MANUAL_REVIEW:
        return "Manual Review"
    return "Unknown"


def _status_class(extraction_result: ExtractionResult | None) -> str:
    if extraction_result == ExtractionResult.SUCCESSFUL_EXTRACTION:
        return "status-tag-success"
    if extraction_result == ExtractionResult.MANUAL_REVIEW:
        return "status-tag-manual-review"
    return "status-tag-neutral"


def _source_tag(single_extraction: SingleExtractionReport) -> str:
    source_kind = single_extraction.source_kind or _source_kind_from_input(
        single_extraction.input_link
    )
    label = "Local HTML" if source_kind == "local_html" else "URL"
    title_parts = [label]
    if single_extraction.source_file:
        title_parts.append(single_extraction.source_file)
    if single_extraction.source_row_number is not None:
        title_parts.append(f"row {single_extraction.source_row_number}")
    return (
        f'<span class="source-tag source-tag-{escape(source_kind)}" '
        f'title="{escape(" | ".join(title_parts))}">{escape(label)}</span>'
    )


def _source_kind_from_input(input_link: str) -> str:
    if input_link.lower().startswith(("http://", "https://")):
        return "url"
    return "local_html"


def _format_duration(duration_ms: float) -> str:
    if duration_ms <= 0:
        return "<1ms"
    if duration_ms < 1:
        return "<1ms"
    if duration_ms < 1000:
        return f"{round(duration_ms)}ms"
    duration_seconds = duration_ms / 1000
    return f"{duration_seconds:.2f}".rstrip("0").rstrip(".") + "s"
