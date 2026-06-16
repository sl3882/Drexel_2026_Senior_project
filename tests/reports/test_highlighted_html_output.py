from __future__ import annotations

import json
from pathlib import Path
import re
from types import SimpleNamespace
import tempfile
import unittest

from extractor.lib.flow_manager import LayerName
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.layer_report import LayerInfo, LayerReport
from extractor.lib.reports.single_extraction_report import SingleExtractionReport
from extractor.lib.reports.sublayer_report import SubLayerReport
from extractor.layers.sub_layers.entry.fetch_html import FetchHtmlResult
from extractor.reports.highlighted_html import write_highlighted_html_reports


class HighlightedHtmlOutputTests(unittest.TestCase):
    def test_highlighted_html_embeds_final_values_and_date_variants(self) -> None:
        report = _report_with_rows(
            raw_html="<html><body><p>Issuer Inc. Notes due March 1, 2029.</p></body></html>",
            rows=[
                SimpleNamespace(field="issuer_name", values=["Issuer Inc."]),
                SimpleNamespace(field="maturity_date", values=["03/01/2029"]),
            ],
        )

        html = _render_report(report)

        self.assertIn("Extraction Highlights", html)
        self.assertIn('<meta charset="utf-8">', html)
        self.assertIn('id="extractor-highlighter-loading"', html)
        self.assertIn("Loading highlights", html)
        self.assertLess(html.index('id="extractor-highlighter-loading"'), html.index("Issuer Inc."))
        self.assertLess(html.index("<style>"), html.index("<body>"))
        self.assertIn("function closeLoaderAfterPanelReady()", html)
        self.assertIn('const panel = document.getElementById("extractor-highlighter");', html)
        self.assertIn('if (!panel) throw new Error("Highlight panel did not open.");', html)
        self.assertIn("function showHighlighterFailure(error)", html)
        self.assertIn("Highlight loading failed", html)
        self.assertIn("requestAnimationFrame(() => setTimeout(init, 0));", html)
        self.assertIn('"value": "Issuer Inc."', html)
        self.assertIn('"value": "03/01/2029"', html)
        self.assertIn("March 1, 2029", html)
        self.assertIn("March 1 2029", html)
        self.assertIn("Mar. 1, 2029", html)
        self.assertIn("1 March 2029", html)
        self.assertIn("patterns.push(escaped.join(String.raw`[\\s\\S]{0,28}`));", html)
        self.assertIn("const backslash = String.fromCharCode(92);", html)
        self.assertIn("function regexMatchForToken(token, text, start)", html)
        self.assertIn("function collectText(root)", html)
        self.assertIn("function applyMatches(entries, matches)", html)
        self.assertIn("function flexibleTextPattern(text)", html)
        self.assertIn("function copyText(value)", html)
        self.assertIn("cf-copy-button", html)
        self.assertIn("Copy value", html)
        self.assertIn("String.raw`[\\s\\u00a0]+`", html)
        self.assertIn(
            'const specials = new Set([backslash, ".", "*", "+", "?", "^", "$"',
            html,
        )
        self.assertNotIn('["\\", ".", "*"', html)
        self.assertNotIn("replace(/[.*+?^${}()|[", html)

    def test_highlighted_html_cleans_mojibake_display_text(self) -> None:
        report = _report_with_rows(
            raw_html="<html><body><p>\u201c Business Day \u201d means each day.</p></body></html>",
            rows=[
                SimpleNamespace(
                    field="business_day_text",
                    values=["\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c Business Day \u00c3\u00a2\u00e2\u201a\u00ac\u009d means each day."],
                ),
            ],
        )

        html = _render_report(report)

        self.assertIn('"value": "\\u201c Business Day \\u201d means each day."', html)
        self.assertNotIn("\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c", html)
        self.assertNotIn("\u00e2\u20ac\u0153 Business Day", html)

    def test_highlighted_html_cleans_single_layer_mojibake_display_text(self) -> None:
        report = _report_with_rows(
            raw_html="<html><body><p>\u201c Business Day \u201d means each day.</p></body></html>",
            rows=[
                SimpleNamespace(
                    field="business_day_text",
                    values=["\u00e2\u20ac\u0153 Business Day \u00e2\u20ac\u009d means each day."],
                ),
            ],
        )

        html = _render_report(report)

        self.assertIn('"value": "\\u201c Business Day \\u201d means each day."', html)
        self.assertNotIn("\u00e2\u20ac\u0153 Business Day", html)

    def test_highlighted_html_replaces_source_charset_with_utf8(self) -> None:
        report = _report_with_rows(
            raw_html=(
                "<html><head>"
                '<meta http-equiv="Content-Type" content="text/html; charset=windows-1252">'
                "</head><body><p>\u201c Business Day \u201d means each day.</p></body></html>"
            ),
            rows=[
                SimpleNamespace(
                    field="business_day_text",
                    values=["\u00e2\u20ac\u0153 Business Day \u00e2\u20ac\u009d means each day."],
                ),
            ],
        )

        html = _render_report(report)

        self.assertIn('<meta charset="utf-8">', html)
        self.assertNotIn("charset=windows-1252", html.lower())
        self.assertIn('"value": "\\u201c Business Day \\u201d means each day."', html)

    def test_highlighted_html_links_contained_values_to_larger_highlights(self) -> None:
        report = _report_with_rows(
            raw_html="<html><body><p>6.375% Senior Notes due 2034</p></body></html>",
            rows=[
                SimpleNamespace(
                    field="security_description",
                    values=["6.375% Senior Notes due 2034"],
                ),
                SimpleNamespace(field="coupon_rate", values=["6.375%"]),
            ],
        )

        html = _render_report(report)

        self.assertIn("function registerContainedHits(matchText, mark)", html)
        self.assertIn("if (lower.includes(token.lower)) hitIndex.set(key, mark);", html)

    def test_highlighted_html_uses_flexible_matching_for_date_variants(self) -> None:
        report = _report_with_rows(
            raw_html="<html><body><p>Notes due March&nbsp;1, 2029.</p></body></html>",
            rows=[
                SimpleNamespace(field="maturity_date", values=["03/01/2029"]),
            ],
        )

        html = _render_report(report)

        self.assertIn('"value": "03/01/2029"', html)
        self.assertIn('"March 1, 2029"', html)
        self.assertIn("function flexibleTextPattern(text)", html)
        self.assertIn("String.raw`[\\s\\u00a0]+`", html)

    def test_highlighted_html_matches_long_business_day_across_text_nodes(self) -> None:
        value = (
            "\"Business Day\" means any Monday, Tuesday, Wednesday, Thursday or Friday "
            "that is not a day on which banking institutions in New York, New York "
            "are authorized or obligated by law, regulation or executive order to close."
        )
        report = _report_with_rows(
            raw_html=(
                "<html><body><p><span>\"Business Day\" means any Monday, Tuesday, "
                "Wednesday, Thursday or Friday that is not a day on which banking "
                "institutions in </span><b>New York, New York</b><span> are authorized "
                "or obligated by law, regulation or executive order to close.</span>"
                "</p></body></html>"
            ),
            rows=[
                SimpleNamespace(field="business_day_text", values=[value]),
            ],
        )

        html = _render_report(report)

        self.assertIn('"value": "\\"Business Day\\" means any Monday', html)
        self.assertIn("function collectText(root)", html)
        self.assertIn("function replaceNodeSegments(node, segments)", html)

    def test_highlighted_html_embeds_source_target_for_scoped_matching(self) -> None:
        source_path = "html:nth-of-type(1) > body:nth-of-type(1) > p:nth-of-type(1)"
        report = _report_with_rows(
            raw_html=(
                "<html><body>"
                "<p>Interest is payable on March 1, 2029.</p>"
                "<p>Issuer Inc. Notes due March 1, 2029.</p>"
                "</body></html>"
            ),
            rows=[
                SimpleNamespace(field="maturity_date", values=["03/01/2029"]),
            ],
            parsed_blocks=[
                SimpleNamespace(
                    block_id="blk_000002",
                    source_path=source_path,
                    normalized_text="Issuer Inc. Notes due March 1, 2029.",
                    text="Issuer Inc. Notes due March 1, 2029.",
                )
            ],
            resolved_record=SimpleNamespace(
                maturity_date=SimpleNamespace(
                    values=["03/01/2029"],
                    source_path=source_path,
                    source_kind="block",
                    block_id="blk_000002",
                    table_id=None,
                )
            ),
        )

        html = _render_report(report)

        payload = _highlight_payload(html)

        self.assertEqual(
            payload["fields"][0]["values"][0]["source"]["source_path"],
            source_path,
        )
        self.assertEqual(
            payload["fields"][0]["values"][0]["source"]["source_text"],
            "Issuer Inc. Notes due March 1, 2029.",
        )
        self.assertIn("function sourceRootsForToken(token)", html)
        self.assertIn("function sourceTextScore(token, text)", html)
        self.assertIn("const collected = collectText(root);", html)
        self.assertNotIn("fallbackTokens", html)
        self.assertNotIn("function collectMatches", html)

    def test_highlighted_html_embeds_source_text_for_resolved_issuer(self) -> None:
        source_path = "html:nth-of-type(1) > body:nth-of-type(1) > p:nth-of-type(1)"
        report = _report_with_rows(
            raw_html="<html><body><p>Issuer Inc. issued notes.</p></body></html>",
            rows=[
                SimpleNamespace(field="issuer_name", values=["Issuer Inc."]),
            ],
            parsed_blocks=[
                SimpleNamespace(
                    block_id="blk_000001",
                    source_path=source_path,
                    normalized_text="Issuer Inc. issued notes.",
                    text="Issuer Inc. issued notes.",
                )
            ],
            resolved_record=SimpleNamespace(
                issuer_name=SimpleNamespace(
                    values=["Issuer Inc."],
                    source=source_path,
                    source_kind="block",
                    block_id="blk_000001",
                    table_id=None,
                )
            ),
        )

        payload = _highlight_payload(_render_report(report))
        source = payload["fields"][0]["values"][0]["source"]

        self.assertEqual(source_path, source["source_path"])
        self.assertEqual("block", source["source_kind"])
        self.assertEqual("blk_000001", source["block_id"])
        self.assertEqual("Issuer Inc. issued notes.", source["source_text"])

    def test_highlighted_html_uses_bundle_source_for_each_value(self) -> None:
        first_path = "html:nth-of-type(1) > body:nth-of-type(1) > p:nth-of-type(1)"
        second_path = "html:nth-of-type(1) > body:nth-of-type(1) > p:nth-of-type(2)"
        report = _report_with_rows(
            raw_html=(
                "<html><body>"
                "<p>1.125% Senior Notes due 2027</p>"
                "<p>1.625% Senior Notes due 2035</p>"
                "</body></html>"
            ),
            rows=[
                SimpleNamespace(field="coupon_rate", values=["1.125%", "1.625%"]),
                SimpleNamespace(field="maturity_date", values=["2027", "2035"]),
            ],
            parsed_blocks=[
                SimpleNamespace(
                    block_id="blk_000001",
                    source_path=first_path,
                    normalized_text="1.125% Senior Notes due 2027",
                    text="1.125% Senior Notes due 2027",
                ),
                SimpleNamespace(
                    block_id="blk_000002",
                    source_path=second_path,
                    normalized_text="1.625% Senior Notes due 2035",
                    text="1.625% Senior Notes due 2035",
                ),
            ],
            bundle_records=[
                SimpleNamespace(
                    bundles=[
                        SimpleNamespace(
                            security_description="1.125% Senior Notes due 2027",
                            security_source=_bundle_source(
                                first_path,
                                "blk_000001",
                                "1.125% Senior Notes due 2027",
                            ),
                            coupon_rate="1.125%",
                            coupon_source=_bundle_source(
                                first_path,
                                "blk_000001",
                                "1.125%",
                            ),
                            maturity="2027",
                            maturity_source=_bundle_source(
                                first_path,
                                "blk_000001",
                                "2027",
                            ),
                        ),
                        SimpleNamespace(
                            security_description="1.625% Senior Notes due 2035",
                            security_source=_bundle_source(
                                second_path,
                                "blk_000002",
                                "1.625% Senior Notes due 2035",
                            ),
                            coupon_rate="1.625%",
                            coupon_source=_bundle_source(
                                second_path,
                                "blk_000002",
                                "1.625%",
                            ),
                            maturity="2035",
                            maturity_source=_bundle_source(
                                second_path,
                                "blk_000002",
                                "2035",
                            ),
                        ),
                    ]
                )
            ],
        )

        payload = _highlight_payload(_render_report(report))
        by_field = {field["field"]: field for field in payload["fields"]}

        self.assertEqual(
            first_path,
            by_field["coupon_rate"]["values"][0]["source"]["source_path"],
        )
        self.assertEqual(
            second_path,
            by_field["coupon_rate"]["values"][1]["source"]["source_path"],
        )
        self.assertEqual(
            first_path,
            by_field["maturity_date"]["values"][0]["source"]["source_path"],
        )
        self.assertEqual(
            second_path,
            by_field["maturity_date"]["values"][1]["source"]["source_path"],
        )

    def test_highlighted_html_embeds_table_row_source_text(self) -> None:
        cell_path = "html:nth-of-type(1) > body:nth-of-type(1) > table:nth-of-type(1) > tr:nth-of-type(1) > td:nth-of-type(1)"
        report = _report_with_rows(
            raw_html=(
                "<html><body><table><tr>"
                "<td>1.125% Senior Notes due 2027</td>"
                "<td>BRK27</td>"
                "</tr></table></body></html>"
            ),
            rows=[SimpleNamespace(field="coupon_rate", values=["1.125%"])],
            parsed_tables=[
                SimpleNamespace(
                    source_path="html:nth-of-type(1) > body:nth-of-type(1) > table:nth-of-type(1)",
                    rows=[
                        SimpleNamespace(
                            cells=[
                                SimpleNamespace(
                                    source_path=cell_path,
                                    normalized_text="1.125% Senior Notes due 2027",
                                    text="1.125% Senior Notes due 2027",
                                ),
                                SimpleNamespace(
                                    source_path="html:nth-of-type(1) > body:nth-of-type(1) > table:nth-of-type(1) > tr:nth-of-type(1) > td:nth-of-type(2)",
                                    normalized_text="BRK27",
                                    text="BRK27",
                                ),
                            ]
                        )
                    ],
                )
            ],
            resolved_record=SimpleNamespace(
                coupon_rate=SimpleNamespace(
                    values=[1.125],
                    source_path=cell_path,
                    source_kind="table",
                    block_id=None,
                    table_id="tbl_000001",
                )
            ),
        )

        html = _render_report(report)
        payload = _highlight_payload(html)
        source = payload["fields"][0]["values"][0]["source"]

        self.assertEqual(cell_path, source["source_path"])
        self.assertEqual("1.125% Senior Notes due 2027 BRK27", source["source_text"])
        self.assertIn("function tokenTextScore(token, text)", html)
        self.assertIn('document.querySelectorAll("p, tr, td, th', html)

    def test_multiple_highlighted_html_reports_use_subfolder(self) -> None:
        report = ExecutionReport()
        for title in ("first", "second"):
            single_report = _single_report_with_rows(
                raw_html=f"<html><body><p>{title} issuer.</p></body></html>",
                rows=[
                    SimpleNamespace(field="issuer_name", values=[f"{title} issuer"])
                ],
            )
            single_report.set_title(title)
            report.add_single_extraction_report(single_report)

        with tempfile.TemporaryDirectory() as tmpdir:
            paths = write_highlighted_html_reports(report, Path(tmpdir), "test_run")

        self.assertEqual(2, len(paths))
        self.assertEqual(
            ["highlighted_html", "highlighted_html"],
            [path.parent.name for path in paths],
        )


def _report_with_rows(
    raw_html: str,
    rows: list[SimpleNamespace],
    resolved_record: SimpleNamespace | None = None,
    parsed_blocks: list[SimpleNamespace] | None = None,
    parsed_tables: list[SimpleNamespace] | None = None,
    bundle_records: list[SimpleNamespace] | None = None,
) -> ExecutionReport:
    report = ExecutionReport()
    report.add_single_extraction_report(
        _single_report_with_rows(
            raw_html=raw_html,
            rows=rows,
            resolved_record=resolved_record,
            parsed_blocks=parsed_blocks,
            parsed_tables=parsed_tables,
            bundle_records=bundle_records,
        )
    )
    return report


def _single_report_with_rows(
    raw_html: str,
    rows: list[SimpleNamespace],
    resolved_record: SimpleNamespace | None = None,
    parsed_blocks: list[SimpleNamespace] | None = None,
    parsed_tables: list[SimpleNamespace] | None = None,
    bundle_records: list[SimpleNamespace] | None = None,
) -> SingleExtractionReport:
    single_report = SingleExtractionReport(input_link="fixture.htm")
    single_report.set_title("fixture")

    entry = LayerReport(
        layer_name=LayerName.ENTRY,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("", ""),
    )
    entry.add_sublayer_report(
        SubLayerReport(
            name="Fetch HTML",
            total_duration_ms=1.0,
            results=FetchHtmlResult(
                source_url="fixture.htm",
                final_url="fixture.htm",
                source_kind="local_html",
                http_status=None,
                html_character_encoding="utf-8",
                raw_html=raw_html,
                raw_html_length=len(raw_html),
            ),
        )
    )
    single_report.add_layer_report(entry)

    if parsed_blocks is not None or parsed_tables is not None:
        preprocess = LayerReport(
            layer_name=LayerName.PREPROCESS_FILE,
            total_duration_ms=1.0,
            total_sublayer_count=1,
            description=LayerInfo("", ""),
        )
        preprocess.add_sublayer_report(
            SubLayerReport(
                name="Parse Structure",
                total_duration_ms=1.0,
                results=SimpleNamespace(
                    blocks=tuple(parsed_blocks or ()),
                    tables=tuple(parsed_tables or ()),
                ),
            )
        )
        single_report.add_layer_report(preprocess)

    if bundle_records is not None:
        core = LayerReport(
            layer_name=LayerName.CORE_EXTRACTION,
            total_duration_ms=1.0,
            total_sublayer_count=1,
            description=LayerInfo("", ""),
        )
        core.add_sublayer_report(
            SubLayerReport(
                name="Resolve Security Bundles",
                total_duration_ms=1.0,
                results=SimpleNamespace(records=bundle_records),
            )
        )
        single_report.add_layer_report(core)

    result_layer = LayerReport(
        layer_name=LayerName.EXTRACTION_RESULT,
        total_duration_ms=1.0,
        total_sublayer_count=1,
        description=LayerInfo("", ""),
    )
    result_layer.add_sublayer_report(
        SubLayerReport(
            name="Results",
            total_duration_ms=1.0,
            results=SimpleNamespace(
                result_rows=rows,
                core_extraction=(
                    SimpleNamespace(
                        resolved_bundle=SimpleNamespace(records=[resolved_record])
                    )
                    if resolved_record is not None
                    else None
                ),
            ),
        )
    )
    single_report.add_layer_report(result_layer)
    return single_report


def _render_report(report: ExecutionReport) -> str:
    with tempfile.TemporaryDirectory() as tmpdir:
        paths = write_highlighted_html_reports(report, Path(tmpdir), "test_run")
        assert len(paths) == 1
        assert paths[0].parent == Path(tmpdir)
        assert not paths[0].name.startswith("highlighted_test_run")
        return paths[0].read_text(encoding="utf-8")


def _highlight_payload(html: str) -> dict:
    match = re.search(
        r'<script id="extractor-highlighted-data" type="application/json">(.*?)</script>',
        html,
        flags=re.DOTALL,
    )
    assert match is not None
    return json.loads(match.group(1))


def _bundle_source(source_path: str, block_id: str, value: str) -> SimpleNamespace:
    return SimpleNamespace(
        field_name="",
        candidate_id="candidate",
        value=value,
        score=1.0,
        source_kind="block",
        block_id=block_id,
        table_id=None,
        order=1,
        source_path=source_path,
        signals=(),
    )


if __name__ == "__main__":
    unittest.main()
