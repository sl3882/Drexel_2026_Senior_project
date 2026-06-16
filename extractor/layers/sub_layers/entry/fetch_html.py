from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

import requests

from extractor.lib.flags import FlagStore
from extractor.lib.flow_manager import SubLayer
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.lib.timer import elapsed_ms, start_timer

DEFAULT_HTTP_HEADERS = {
    "User-Agent": "ExtractorEDGARResearch/1.0 mtg14@drexel.edu",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.sec.gov/",
}
_DEFAULT_HTTP_SESSION: requests.Session | None = None


@dataclass(frozen=True)
class FetchHtmlResult:
    source_url: str
    final_url: str
    source_kind: str
    http_status: int | None
    html_character_encoding: Optional[str]
    raw_html: str
    raw_html_length: int


class FetchHtmlSubLayer(SubLayer):
    name = "Fetch HTML"

    def __init__(self, session: requests.Session | None = None) -> None:
        self.session = session

    def run(
        self,
        single_extraction_report: SingleExtractionReport,
        flag_store: FlagStore,
    ) -> SubLayerReport:
        started_at = start_timer()
        fetched = fetch_html(single_extraction_report.input_link, session=self.session)
        return SubLayerReport(
            name=self.name,
            total_duration_ms=elapsed_ms(started_at),
            results=fetched,
            _extraction_status=ExtractionStatus.SUCCESS,
        )


def fetch_html(
    input_link: str,
    *,
    session: requests.Session | None = None,
) -> FetchHtmlResult:
    lower_input = input_link.lower()
    if "://" in input_link and not lower_input.startswith(("http://", "https://")):
        raise ValueError(
            f"Unsupported URL scheme in input link: {input_link}. Did you mean to use https://?"
        )
    if lower_input.startswith(("http://", "https://")):
        raw_html, final_url, http_status, html_character_encoding = download_html(
            input_link,
            session=session,
        )
        return FetchHtmlResult(
            source_url=input_link,
            final_url=final_url,
            source_kind="url",
            http_status=http_status,
            html_character_encoding=html_character_encoding,
            raw_html=raw_html,
            raw_html_length=len(raw_html),
        )

    html_path = _local_html_path(input_link)
    raw_html = html_path.read_text(encoding="utf-8")
    source_url = str(html_path.resolve())
    return FetchHtmlResult(
        source_url=source_url,
        final_url=source_url,
        source_kind="local_html",
        http_status=None,
        html_character_encoding="utf-8",
        raw_html=raw_html,
        raw_html_length=len(raw_html),
    )


def _local_html_path(input_link: str) -> Path:
    path_text = input_link
    if input_link.lower().startswith("file://"):
        parsed = urlparse(input_link)
        path_text = unquote(parsed.path)
        if path_text.startswith("/") and len(path_text) > 2 and path_text[2] == ":":
            path_text = path_text[1:]
    path = Path(path_text).expanduser()
    if path.suffix.lower() not in {".htm", ".html"}:
        raise ValueError(f"Local input must be an HTML file (.htm or .html): {input_link}")
    if not path.exists():
        raise FileNotFoundError(f"Local HTML input does not exist: {path}")
    return path.resolve()


def download_html(
    url: str,
    timeout: int = 30,
    *,
    session: requests.Session | None = None,
) -> tuple[str, str, int, str | None]:
    http_session = session or default_http_session()
    response = http_session.get(url, headers=DEFAULT_HTTP_HEADERS, timeout=timeout)
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        if response.status_code == 403:
            raise requests.HTTPError(
                f"SEC rejected the request with 403 Forbidden for {url}. "
                "The request now includes an identifying User-Agent, but the SEC may still "
                "block requests due to rate limits or additional access rules.",
                response=response,
            ) from exc
        raise

    html, encoding = _decoded_response_text(response)
    if not html or not html.strip():
        raise ValueError(f"Empty HTML response body for URL: {url}")

    return html, response.url, response.status_code, encoding


def default_http_session() -> requests.Session:
    global _DEFAULT_HTTP_SESSION
    if _DEFAULT_HTTP_SESSION is None:
        _DEFAULT_HTTP_SESSION = requests.Session()
    return _DEFAULT_HTTP_SESSION


def close_default_http_session() -> None:
    global _DEFAULT_HTTP_SESSION
    if _DEFAULT_HTTP_SESSION is None:
        return
    _DEFAULT_HTTP_SESSION.close()
    _DEFAULT_HTTP_SESSION = None


def _decoded_response_text(response) -> tuple[str, str | None]:
    html = response.text
    encoding = response.encoding
    if not _looks_mojibake(html):
        return html, encoding
    try:
        utf8_html = response.content.decode("utf-8")
    except UnicodeDecodeError:
        return html, encoding
    if _looks_mojibake(utf8_html):
        return html, encoding
    return utf8_html, "utf-8"


def _looks_mojibake(text: str) -> bool:
    return any(marker in text for marker in ("Ã¢â‚¬Å“", "Ã¢â‚¬", "Ã¢â‚¬â„¢", "Ã‚", "Ãƒ"))
