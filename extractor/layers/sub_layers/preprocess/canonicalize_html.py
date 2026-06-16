from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse, urlunparse
import warnings as py_warnings

from bs4 import BeautifulSoup, Comment, XMLParsedAsHTMLWarning
import requests

from extractor.lib.flow_manager import LayerName, SubLayer
from extractor.lib.flags import Flag, FlagName, FlagStore, FlagType, make_flag
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer
from extractor.layers.sub_layers.entry.fetch_html import (
    FetchHtmlResult,
    download_html,
)


@dataclass
class LinkRecord:
    order: int
    text: str
    href_raw: str
    href_resolved: str


@dataclass
class CleanupReport:
    removed_tag_counts: dict
    hidden_nodes_removed: int
    comments_removed: int
    links_found: int
    tables_found: int
    flags: list[Flag] = field(default_factory=list)


@dataclass
class CanonicalHtmlDocument:
    source_url: str
    final_url: str
    http_status: int
    raw_html: str
    raw_html_sha256: str
    html_character_encoding: Optional[str]
    doctype_detected: bool
    title: Optional[str]
    cleaned_html: str
    soup: Any
    links: list[LinkRecord]
    cleanup_report: CleanupReport


@dataclass(frozen=True)
class CanonicalizeHtmlResult:
    canonical_document: CanonicalHtmlDocument
    source_url: str
    final_url: str
    http_status: int
    raw_html_length: int
    cleaned_html_length: int
    raw_html_sha256: str
    html_character_encoding: Optional[str]
    doctype_detected: bool
    title: Optional[str]
    parser: str
    links_found: int
    tables_found: int
    comments_removed: int
    hidden_nodes_removed: int
    removed_tag_counts: dict

    @classmethod
    def from_canonical_document(
        cls,
        canonical_document: CanonicalHtmlDocument,
        parser: str,
    ) -> CanonicalizeHtmlResult:
        cleanup_report = canonical_document.cleanup_report
        return cls(
            canonical_document=canonical_document,
            source_url=canonical_document.source_url,
            final_url=canonical_document.final_url,
            http_status=canonical_document.http_status,
            raw_html_length=len(canonical_document.raw_html),
            cleaned_html_length=len(canonical_document.cleaned_html),
            raw_html_sha256=canonical_document.raw_html_sha256,
            html_character_encoding=canonical_document.html_character_encoding,
            doctype_detected=canonical_document.doctype_detected,
            title=canonical_document.title,
            parser=parser,
            links_found=cleanup_report.links_found,
            tables_found=cleanup_report.tables_found,
            comments_removed=cleanup_report.comments_removed,
            hidden_nodes_removed=cleanup_report.hidden_nodes_removed,
            removed_tag_counts=cleanup_report.removed_tag_counts,
        )


class CanonicalizeHtmlSubLayer(SubLayer):
    name = "Canonicalize HTML"

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        fetch_result = _get_fetch_html_result(single_extraction_report)
        canonical_document = canonicalize_html_text(
            source_url=fetch_result.source_url,
            final_url=fetch_result.final_url,
            raw_html=fetch_result.raw_html,
            http_status=fetch_result.http_status or 200,
            html_character_encoding=fetch_result.html_character_encoding,
        )
        result = CanonicalizeHtmlResult.from_canonical_document(
            canonical_document,
            parser=choose_parser(fetch_result.raw_html),
        )
        flag_store.extend_general(canonical_document.cleanup_report.flags)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=result,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def _get_fetch_html_result(
    single_extraction_report: SingleExtractionReport,
) -> FetchHtmlResult:
    entry_report = single_extraction_report.get_layer_report(LayerName.ENTRY)
    if entry_report is None:
        raise ValueError("Canonicalize HTML requires an Entry layer report.")

    fetch_report = entry_report.get_sublayer_report("Fetch HTML")
    if fetch_report is None:
        raise ValueError("Canonicalize HTML requires a Fetch HTML sublayer report.")

    if not isinstance(fetch_report.results, FetchHtmlResult):
        raise TypeError(
            "Canonicalize HTML requires FetchHtmlResult from Fetch HTML, "
            f"received {type(fetch_report.results).__name__}."
        )
    return fetch_report.results


def normalize_sec_url_scheme(url: str) -> str:
    parsed = urlparse(url)
    if parsed.netloc.lower().endswith("sec.gov") and parsed.scheme != "https":
        return urlunparse(parsed._replace(scheme="https"))
    return url


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def choose_parser(raw_html: str) -> str:
    html_start = raw_html.lstrip()[:500].lower()
    if (
        html_start.startswith("<?xml")
        or 'xmlns="http://www.w3.org/1999/xhtml"' in html_start
        or "<xbrl" in html_start
    ):
        return "xml"
    return "lxml"


def detect_html_character_encoding(
    raw_html: str, fallback: str | None = None
) -> str | None:
    xml_match = re.search(
        r'encoding=["\']([^"\']+)["\']', raw_html[:200], re.IGNORECASE
    )
    if xml_match:
        return xml_match.group(1)

    meta_match = re.search(
        r'charset\s*=\s*["\']?([A-Za-z0-9._-]+)',
        raw_html[:2000],
        re.IGNORECASE,
    )
    if meta_match:
        return meta_match.group(1)

    return fallback


def detect_doctype(raw_html: str) -> bool:
    return raw_html.lstrip().lower().startswith("<!doctype")


def remove_html_comments(soup: BeautifulSoup) -> int:
    comments = soup.find_all(string=lambda text: isinstance(text, Comment))
    for comment in comments:
        comment.extract()
    return len(comments)


def remove_noise_tags(soup: BeautifulSoup) -> dict[str, int]:
    tag_names = [
        "script",
        "style",
        "noscript",
        "iframe",
        "object",
        "embed",
        "svg",
        "canvas",
        "form",
        "input",
        "button",
        "select",
        "textarea",
        "meta",
    ]
    removed_counts: dict[str, int] = {}

    for tag_name in tag_names:
        matches = soup.find_all(tag_name)
        removed_counts[tag_name] = len(matches)
        for match in matches:
            match.decompose()

    return removed_counts


def remove_hidden_nodes(soup: BeautifulSoup) -> int:
    removed = 0

    for tag in list(soup.find_all(True)):
        attrs = tag.attrs or {}
        style = str(attrs.get("style", ""))
        normalized_style = style.lower().replace(" ", "")
        is_hidden = (
            "hidden" in attrs
            or "display:none" in normalized_style
            or "visibility:hidden" in normalized_style
        )
        if is_hidden:
            tag.decompose()
            removed += 1

    return removed


def extract_links(soup: BeautifulSoup, base_url: str) -> list[LinkRecord]:
    links: list[LinkRecord] = []

    for order, anchor in enumerate(soup.find_all("a"), start=1):
        href_raw = anchor.get("href")
        if not href_raw:
            continue

        href_resolved = normalize_sec_url_scheme(urljoin(base_url, href_raw))

        links.append(
            LinkRecord(
                order=order,
                text=anchor.get_text(" ", strip=True),
                href_raw=href_raw,
                href_resolved=href_resolved,
            )
        )

    return links


def normalize_text_nodes(soup: BeautifulSoup) -> None:
    for text_node in list(soup.find_all(string=True)):
        if isinstance(text_node, Comment):
            continue

        normalized = str(text_node).replace("\xa0", " ")
        normalized = re.sub(r"[ \t\r\f\v]+", " ", normalized)
        normalized = re.sub(r"\n\s*\n+", "\n", normalized)
        normalized = normalized.strip()

        if normalized:
            text_node.replace_with(normalized)
        else:
            text_node.extract()


def normalize_br_tags(soup: BeautifulSoup) -> None:
    for br_tag in list(soup.find_all("br")):
        br_tag.replace_with("\n")


def remove_empty_tags(soup: BeautifulSoup) -> None:
    protected_tags = {"html", "body", "table", "tr", "td", "th", "a"}
    meaningful_attrs = {"href"}

    changed = True
    while changed:
        changed = False
        for tag in list(soup.find_all(True)):
            if tag.name in protected_tags:
                continue

            if any(attr in tag.attrs for attr in meaningful_attrs):
                continue

            has_child_tags = tag.find(True) is not None
            has_text = bool(tag.get_text(" ", strip=True))

            if not has_text and not has_child_tags:
                tag.decompose()
                changed = True


def extract_title(soup: BeautifulSoup) -> str | None:
    if soup.title and soup.title.get_text(strip=True):
        return soup.title.get_text(strip=True)
    return None


def build_cleanup_report(
    removed_tag_counts: dict[str, int],
    hidden_nodes_removed: int,
    comments_removed: int,
    links_found: int,
    tables_found: int,
    title: str | None,
    soup: BeautifulSoup | None,
) -> CleanupReport:
    flags: list[Flag] = []

    if soup is not None and soup.body is None:
        flags.append(
            make_flag(
                name=FlagName.NO_BODY_TAG,
                label="No body tag",
                message="The HTML document did not include a body tag.",
                flag_type=FlagType.WARNING,
                source_step="Fetch HTML",
            )
        )

    if soup is not None:
        visible_text = soup.get_text(" ", strip=True)
        if len(visible_text) < 500:
            flags.append(
                make_flag(
                    name=FlagName.VERY_SMALL_DOCUMENT,
                    label="Very small document",
                    message="The cleaned HTML has very little visible text.",
                    flag_type=FlagType.WARNING,
                    source_step="Fetch HTML",
                )
            )

    return CleanupReport(
        removed_tag_counts=removed_tag_counts,
        hidden_nodes_removed=hidden_nodes_removed,
        comments_removed=comments_removed,
        links_found=links_found,
        tables_found=tables_found,
        flags=flags,
    )


def canonicalize_html_text(
    source_url: str,
    raw_html: str,
    final_url: str | None = None,
    http_status: int = 200,
    html_character_encoding: str | None = None,
) -> CanonicalHtmlDocument:
    final_url = final_url or source_url
    raw_html_sha256 = sha256_text(raw_html)
    detected_encoding = detect_html_character_encoding(
        raw_html, fallback=html_character_encoding
    )
    doctype_detected = detect_doctype(raw_html)
    parser = choose_parser(raw_html)
    if parser == "lxml":
        with py_warnings.catch_warnings():
            py_warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(raw_html, parser)
    else:
        soup = BeautifulSoup(raw_html, parser)

    comments_removed = remove_html_comments(soup)
    removed_tag_counts = remove_noise_tags(soup)
    hidden_nodes_removed = remove_hidden_nodes(soup)

    normalize_br_tags(soup)
    normalize_text_nodes(soup)
    remove_empty_tags(soup)

    links = extract_links(soup, base_url=final_url)
    title = extract_title(soup)
    tables_found = len(soup.find_all("table"))

    cleaned_html = str(soup)

    cleanup_report = build_cleanup_report(
        removed_tag_counts=removed_tag_counts,
        hidden_nodes_removed=hidden_nodes_removed,
        comments_removed=comments_removed,
        links_found=len(links),
        tables_found=tables_found,
        title=title,
        soup=soup,
    )

    return CanonicalHtmlDocument(
        source_url=source_url,
        final_url=final_url,
        http_status=http_status,
        raw_html=raw_html,
        raw_html_sha256=raw_html_sha256,
        html_character_encoding=detected_encoding,
        doctype_detected=doctype_detected,
        title=title,
        cleaned_html=cleaned_html,
        soup=soup,
        links=links,
        cleanup_report=cleanup_report,
    )


def canonicalize_sec_html(
    url: str,
    timeout: int = 30,
    *,
    session: requests.Session | None = None,
) -> CanonicalHtmlDocument:
    raw_html, final_url, http_status, html_character_encoding = download_html(
        url,
        timeout=timeout,
        session=session,
    )
    return canonicalize_html_text(
        source_url=url,
        final_url=final_url,
        raw_html=raw_html,
        http_status=http_status,
        html_character_encoding=html_character_encoding,
    )


def canonicalize_local_html_file(path: str | Path) -> CanonicalHtmlDocument:
    html_path = Path(path)
    raw_html = html_path.read_text(encoding="utf-8")
    source_url = str(html_path.resolve())
    return canonicalize_html_text(
        source_url=source_url,
        final_url=source_url,
        raw_html=raw_html,
        http_status=200,
        html_character_encoding="utf-8",
    )
