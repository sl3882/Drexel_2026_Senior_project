from __future__ import annotations

from dataclasses import dataclass, field
from html import escape as escape_html
import re
from typing import Optional
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import Tag

from extractor.runtime.config import get_shared_setting
from extractor.lib.flags import Flag, FlagName, FlagStore, FlagType, make_flag
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.preprocess.canonicalize_html import (
    CanonicalHtmlDocument,
    CanonicalizeHtmlResult,
)

STRUCTURAL_CANDIDATE_TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "div",
    "li",
    "center",
    "table",
}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
PATH_NOISE_TAGS = {
    "[document]",
    "document",
    "type",
    "sequence",
    "filename",
    "description",
    "text",
}
DEFAULT_HTML_SNIPPET_MAX_CHARS = 2048
HTML_SNIPPET_TRUNCATION_MARKER = "... [truncated]"


@dataclass
class BlockRecord:
    block_id: str
    order: int
    block_type: str
    text: str
    normalized_text: str
    lower_text: str
    compact_text: str
    html_snippet: str
    source_path: str
    link_hrefs: list[str] = field(default_factory=list)
    style_hints: dict = field(default_factory=dict)
    table_id: Optional[str] = None


@dataclass
class TableCellRecord:
    row_index: int
    col_index: int
    text: str
    normalized_text: str
    lower_text: str
    compact_text: str
    html_snippet: str
    source_path: str
    rowspan: int
    colspan: int
    is_header: bool


@dataclass
class TableRowRecord:
    row_index: int
    cells: list[TableCellRecord]


@dataclass
class TableRecord:
    table_id: str
    order: int
    source_path: str
    html_snippet: str
    rows: list[TableRowRecord]
    n_rows: int
    n_cols_max: int


@dataclass
class StructuredDocument:
    source_url: str
    final_url: str
    title: str | None
    blocks: list[BlockRecord]
    tables: list[TableRecord]
    stats: dict
    flags: list[Flag] = field(default_factory=list)


@dataclass(frozen=True)
class ParseStructureStats:
    block_count: int
    table_count: int
    heading_count: int
    title_line_count: int
    paragraph_count: int
    list_item_count: int
    table_ref_count: int
    avg_block_text_length: float
    max_block_text_length: int

    @classmethod
    def from_stats_dict(cls, stats: dict) -> ParseStructureStats:
        return cls(
            block_count=int(stats.get("block_count", 0)),
            table_count=int(stats.get("table_count", 0)),
            heading_count=int(stats.get("heading_count", 0)),
            title_line_count=int(stats.get("title_line_count", 0)),
            paragraph_count=int(stats.get("paragraph_count", 0)),
            list_item_count=int(stats.get("list_item_count", 0)),
            table_ref_count=int(stats.get("table_ref_count", 0)),
            avg_block_text_length=float(stats.get("avg_block_text_length", 0.0)),
            max_block_text_length=int(stats.get("max_block_text_length", 0)),
        )


@dataclass(frozen=True)
class ParseStructureResult:
    blocks: tuple[BlockRecord, ...]
    tables: tuple[TableRecord, ...]
    stats: ParseStructureStats

    @classmethod
    def from_structured_document(
        cls, structured_document: StructuredDocument
    ) -> ParseStructureResult:
        return cls(
            blocks=tuple(structured_document.blocks),
            tables=tuple(structured_document.tables),
            stats=ParseStructureStats.from_stats_dict(structured_document.stats),
        )


@dataclass
class ParseState:
    blocks: list[BlockRecord]
    tables: list[TableRecord]
    block_counter: int
    table_counter: int
    order_counter: int
    html_snippet_max_chars: int


class ParseStructureSubLayer(SubLayer):
    name = "Parse Structure"

    def __init__(
        self,
        ingest_result: CanonicalizeHtmlResult | None = None,
    ) -> None:
        self.ingest_result = ingest_result

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        if self.ingest_result is None:
            raise ValueError("Parse Structure requires canonicalized HTML input.")
        structured_document = parse_structured_document(
            self.ingest_result.canonical_document
        )
        flag_store.extend_general(structured_document.flags)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=ParseStructureResult.from_structured_document(structured_document),
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def normalize_sec_url_scheme(url: str) -> str:
    parsed = urlparse(url)
    if parsed.netloc.lower().endswith("sec.gov") and parsed.scheme != "https":
        return urlunparse(parsed._replace(scheme="https"))
    return url


def has_structural_child(tag) -> bool:
    for descendant in tag.descendants:
        if not isinstance(descendant, Tag):
            continue
        if descendant is tag:
            continue
        if descendant.name in STRUCTURAL_CANDIDATE_TAGS:
            return True
    return False


def compute_dom_path(tag) -> str:
    parts: list[str] = []
    current = tag

    while isinstance(current, Tag):
        if current.name in PATH_NOISE_TAGS:
            current = current.parent
            continue
        same_name_siblings = (
            [
                sibling
                for sibling in current.parent.find_all(current.name, recursive=False)
                if sibling.name not in PATH_NOISE_TAGS
            ]
            if isinstance(current.parent, Tag)
            else [current]
        )
        index = same_name_siblings.index(current) + 1
        parts.append(f"{current.name}:nth-of-type({index})")
        current = current.parent

    cleaned_parts = list(reversed(parts))
    if cleaned_parts and cleaned_parts[0].startswith("html:nth-of-type"):
        return " > ".join(cleaned_parts)
    if cleaned_parts and cleaned_parts[0].startswith("body:nth-of-type"):
        return " > ".join(cleaned_parts)
    return " > ".join(cleaned_parts)


def configured_html_snippet_max_chars() -> int:
    value = get_shared_setting(
        "html_snippet_max_chars",
        DEFAULT_HTML_SNIPPET_MAX_CHARS,
    )
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return DEFAULT_HTML_SNIPPET_MAX_CHARS
    return max(0, limit)


def html_snippet_for(
    tag,
    *,
    max_chars: int,
    text: str | None = None,
) -> str:
    if max_chars <= 0:
        return ""
    tag_text = text if text is not None else extract_node_text(tag)
    if tag.name == "table" or len(tag_text) > max_chars:
        return summarized_html_snippet(tag, tag_text, max_chars)
    return limit_html_snippet(str(tag), max_chars)


def summarized_html_snippet(tag, text: str, max_chars: int) -> str:
    opening = opening_tag_snippet(tag)
    closing = f"</{tag.name}>"
    escaped_text = escape_html(re.sub(r"\s+", " ", str(text or "")).strip())
    available = max_chars - len(opening) - len(closing) - len(HTML_SNIPPET_TRUNCATION_MARKER)
    if available <= 0:
        return limit_html_snippet(f"{opening}{HTML_SNIPPET_TRUNCATION_MARKER}{closing}", max_chars)
    return f"{opening}{truncated_plain_text(escaped_text, available)}{HTML_SNIPPET_TRUNCATION_MARKER}{closing}"


def opening_tag_snippet(tag) -> str:
    attrs = []
    for name, value in sorted(getattr(tag, "attrs", {}).items()):
        if isinstance(value, (list, tuple)):
            attr_value = " ".join(str(item) for item in value)
        else:
            attr_value = str(value)
        attrs.append(f'{name}="{escape_html(attr_value, quote=True)}"')
    attr_text = f" {' '.join(attrs)}" if attrs else ""
    return f"<{tag.name}{attr_text}>"


def limit_html_snippet(snippet: str, max_chars: int) -> str:
    text = str(snippet or "")
    if len(text) <= max_chars:
        return text
    return truncated_plain_text(text, max_chars - len(HTML_SNIPPET_TRUNCATION_MARKER)) + HTML_SNIPPET_TRUNCATION_MARKER


def truncated_plain_text(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    value = str(text or "")
    if len(value) <= max_chars:
        return value
    return value[:max_chars].rstrip()


def extract_node_text(tag) -> str:
    text = tag.get_text(" ", strip=True).replace("\xa0", " ")
    replacements = get_shared_setting("text_normalization_replacements", {})
    for source, target in replacements.items():
        text = text.replace(source, target)
    return re.sub(r"\s+", " ", text).strip()


def normalized_text_forms(text: str) -> tuple[str, str, str]:
    normalized = re.sub(r"\s+", " ", str(text or "").replace("\xa0", " ")).strip()
    lower = normalized.casefold()
    compact = re.sub(r"[^a-z0-9]+", "", lower)
    return normalized, lower, compact


def extract_node_links(tag) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()

    for anchor in tag.find_all("a"):
        href = anchor.get("data-resolved-href") or anchor.get("href")
        if not href or href in seen:
            continue
        seen.add(href)
        links.append(href)

    return links


def compute_style_hints(tag) -> dict:
    text = extract_node_text(tag)
    style = str(tag.get("style", "")).lower().replace(" ", "")
    align = str(tag.get("align", "")).lower()
    alpha_chars = [char for char in text if char.isalpha()]
    uppercase_ratio = (
        sum(1 for char in alpha_chars if char.isupper()) / len(alpha_chars)
        if alpha_chars
        else 0.0
    )

    return {
        "tag_name": tag.name,
        "is_bold": tag.name in {"b", "strong"} or tag.find(["b", "strong"]) is not None,
        "is_centered": (
            tag.name == "center" or "text-align:center" in style or align == "center"
        ),
        "is_all_caps": len(alpha_chars) >= 4 and uppercase_ratio >= 0.8,
        "text_length": len(text),
    }


def classify_block(tag, text: str, style_hints: dict) -> str:
    if tag.name in HEADING_TAGS:
        return "heading"

    if tag.name == "li":
        return "list_item"

    if style_hints["is_centered"] and len(text) <= 120:
        return "title_line"

    if len(text) <= 120:
        if re.match(r"^(ARTICLE|SECTION|EXHIBIT)\b", text):
            return "heading"
        if re.match(r"^\d+[\.\)]\s+[A-Z]", text):
            return "heading"
        if re.match(
            r"^(UNITED STATES|SECURITIES AND EXCHANGE COMMISSION|WASHINGTON, D\.C\.)\b",
            text,
        ):
            return "title_line"
        if re.match(r"^FORM\s+\S+", text):
            return "title_line"
        if re.match(r"^(CURRENT REPORT|QUARTERLY REPORT|ANNUAL REPORT)\b", text):
            return "title_line"
        if re.match(r"^PURSUANT TO SECTION\b", text):
            return "title_line"
        if style_hints["is_all_caps"]:
            return "title_line"
        if text.startswith("Item"):
            return "heading"

    return "paragraph"


def parse_table(
    tag,
    table_id: str,
    order: int,
    *,
    html_snippet_max_chars: int,
) -> TableRecord:
    rows: list[TableRowRecord] = []

    for row_index, row_tag in enumerate(tag.find_all("tr")):
        cells: list[TableCellRecord] = []
        cell_tags = row_tag.find_all(["th", "td"], recursive=False)

        for col_index, cell_tag in enumerate(cell_tags):
            cell_text = extract_node_text(cell_tag)
            normalized_text, lower_text, compact_text = normalized_text_forms(cell_text)
            cells.append(
                TableCellRecord(
                    row_index=row_index,
                    col_index=col_index,
                    text=cell_text,
                    normalized_text=normalized_text,
                    lower_text=lower_text,
                    compact_text=compact_text,
                    html_snippet=html_snippet_for(
                        cell_tag,
                        max_chars=html_snippet_max_chars,
                        text=cell_text,
                    ),
                    source_path=compute_dom_path(cell_tag),
                    rowspan=int(cell_tag.get("rowspan", 1)),
                    colspan=int(cell_tag.get("colspan", 1)),
                    is_header=(cell_tag.name == "th"),
                )
            )

        rows.append(TableRowRecord(row_index=row_index, cells=cells))

    n_cols_max = max((len(row.cells) for row in rows), default=0)

    return TableRecord(
        table_id=table_id,
        order=order,
        source_path=compute_dom_path(tag),
        html_snippet=html_snippet_for(
            tag,
            max_chars=html_snippet_max_chars,
        ),
        rows=rows,
        n_rows=len(rows),
        n_cols_max=n_cols_max,
    )


def should_emit_text_block(tag, text: str) -> bool:
    if not text or len(text) < 2:
        return False

    if not re.search(r"[A-Za-z0-9]", text):
        return False

    if tag.name in {"div", "center"} and has_structural_child(tag):
        return False

    return True


def annotate_resolved_links(root: Tag, base_url: str) -> None:
    for anchor in root.find_all("a"):
        href = anchor.get("href")
        if not href:
            continue
        anchor["data-resolved-href"] = normalize_sec_url_scheme(urljoin(base_url, href))


def next_block_id(state: ParseState) -> str:
    state.block_counter += 1
    return f"blk_{state.block_counter:06d}"


def next_table_id(state: ParseState) -> str:
    state.table_counter += 1
    return f"tbl_{state.table_counter:04d}"


def walk(tag, state) -> None:
    if not isinstance(tag, Tag):
        return

    if tag.name == "table":
        table_id = next_table_id(state)
        state.order_counter += 1
        order = state.order_counter
        table_record = parse_table(
            tag,
            table_id=table_id,
            order=order,
            html_snippet_max_chars=state.html_snippet_max_chars,
        )
        state.tables.append(table_record)
        state.blocks.append(
            _block_record(
                block_id=next_block_id(state),
                order=order,
                block_type="table_ref",
                text="[TABLE]",
                html_snippet=table_record.html_snippet,
                source_path=compute_dom_path(tag),
                link_hrefs=extract_node_links(tag),
                style_hints={
                    "tag_name": "table",
                    "is_bold": False,
                    "is_centered": False,
                    "is_all_caps": False,
                    "text_length": 0,
                },
                table_id=table_id,
            )
        )
        return

    if tag.name in STRUCTURAL_CANDIDATE_TAGS:
        text = extract_node_text(tag)

        if tag.name in {"div", "center"} and has_structural_child(tag):
            for child in tag.children:
                walk(child, state)
            return

        style_hints = compute_style_hints(tag)
        if should_emit_text_block(tag, text):
            state.order_counter += 1
            state.blocks.append(
                _block_record(
                    block_id=next_block_id(state),
                    order=state.order_counter,
                    block_type=classify_block(tag, text, style_hints),
                    text=text,
                    html_snippet=html_snippet_for(
                        tag,
                        max_chars=state.html_snippet_max_chars,
                        text=text,
                    ),
                    source_path=compute_dom_path(tag),
                    link_hrefs=extract_node_links(tag),
                    style_hints=style_hints,
                    table_id=None,
                )
            )
        return

    for child in tag.children:
        walk(child, state)


def _block_record(
    block_id: str,
    order: int,
    block_type: str,
    text: str,
    html_snippet: str,
    source_path: str,
    link_hrefs: list[str],
    style_hints: dict,
    table_id: Optional[str],
) -> BlockRecord:
    normalized_text, lower_text, compact_text = normalized_text_forms(text)
    return BlockRecord(
        block_id=block_id,
        order=order,
        block_type=block_type,
        text=text,
        normalized_text=normalized_text,
        lower_text=lower_text,
        compact_text=compact_text,
        html_snippet=html_snippet,
        source_path=source_path,
        link_hrefs=link_hrefs,
        style_hints=style_hints,
        table_id=table_id,
    )


def parse_structured_document(doc: CanonicalHtmlDocument) -> StructuredDocument:
    root = doc.soup.body if doc.soup.body is not None else doc.soup
    annotate_resolved_links(root, doc.final_url)

    state = ParseState(
        blocks=[],
        tables=[],
        block_counter=0,
        table_counter=0,
        order_counter=0,
        html_snippet_max_chars=configured_html_snippet_max_chars(),
    )

    walk(root, state)

    block_text_lengths = [
        len(block.text) for block in state.blocks if block.block_type != "table_ref"
    ]

    stats = {
        "block_count": len(state.blocks),
        "table_count": len(state.tables),
        "heading_count": sum(
            1 for block in state.blocks if block.block_type == "heading"
        ),
        "title_line_count": sum(
            1 for block in state.blocks if block.block_type == "title_line"
        ),
        "paragraph_count": sum(
            1 for block in state.blocks if block.block_type == "paragraph"
        ),
        "list_item_count": sum(
            1 for block in state.blocks if block.block_type == "list_item"
        ),
        "table_ref_count": sum(
            1 for block in state.blocks if block.block_type == "table_ref"
        ),
        "avg_block_text_length": (
            sum(block_text_lengths) / len(block_text_lengths)
            if block_text_lengths
            else 0.0
        ),
        "max_block_text_length": max(block_text_lengths, default=0),
    }

    flags: list[Flag] = []
    if stats["block_count"] == 0:
        flags.append(
            make_flag(
                name=FlagName.NO_BLOCKS_FOUND,
                label="No blocks found",
                message="The structure parser did not find any text blocks.",
                flag_type=FlagType.WARNING,
                source_step="Parse Structure",
            )
        )
    return StructuredDocument(
        source_url=doc.source_url,
        final_url=doc.final_url,
        title=doc.title,
        blocks=state.blocks,
        tables=state.tables,
        stats=stats,
        flags=flags,
    )

