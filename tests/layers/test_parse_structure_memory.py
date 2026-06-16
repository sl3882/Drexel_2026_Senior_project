from __future__ import annotations

import hashlib
import unittest

from bs4 import BeautifulSoup

from extractor.layers.sub_layers.preprocess.canonicalize_html import (
    CanonicalHtmlDocument,
    CleanupReport,
)
from extractor.layers.sub_layers.preprocess.parse_structure import (
    DEFAULT_HTML_SNIPPET_MAX_CHARS,
    HTML_SNIPPET_TRUNCATION_MARKER,
    html_snippet_for,
    parse_structured_document,
)


class ParseStructureMemoryTests(unittest.TestCase):
    def test_small_html_snippet_preserves_full_tag(self) -> None:
        soup = BeautifulSoup("<p><b>Hello</b> world</p>", "html.parser")
        tag = soup.find("p")

        self.assertEqual(
            "<p><b>Hello</b> world</p>",
            html_snippet_for(tag, max_chars=DEFAULT_HTML_SNIPPET_MAX_CHARS),
        )

    def test_large_table_html_snippet_is_limited(self) -> None:
        rows = "".join(
            f"<tr><td>Cell {index}</td><td>{'x' * 200}</td></tr>"
            for index in range(80)
        )
        html = f"<html><body><table>{rows}</table></body></html>"
        structured = parse_structured_document(_canonical_document(html))

        self.assertEqual(1, len(structured.tables))
        table = structured.tables[0]
        table_ref = structured.blocks[0]
        self.assertLessEqual(len(table.html_snippet), DEFAULT_HTML_SNIPPET_MAX_CHARS)
        self.assertIn(HTML_SNIPPET_TRUNCATION_MARKER, table.html_snippet)
        self.assertEqual(table.html_snippet, table_ref.html_snippet)


def _canonical_document(html: str) -> CanonicalHtmlDocument:
    return CanonicalHtmlDocument(
        source_url="local.html",
        final_url="local.html",
        http_status=200,
        raw_html=html,
        raw_html_sha256=hashlib.sha256(html.encode("utf-8")).hexdigest(),
        html_character_encoding="utf-8",
        doctype_detected=False,
        title=None,
        cleaned_html=html,
        soup=BeautifulSoup(html, "html.parser"),
        links=[],
        cleanup_report=CleanupReport(
            removed_tag_counts={},
            hidden_nodes_removed=0,
            comments_removed=0,
            links_found=0,
            tables_found=1,
        ),
    )


if __name__ == "__main__":
    unittest.main()
