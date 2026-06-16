from __future__ import annotations

import unittest

from extractor.text.normalization import normalize_spaces, repair_mojibake


class TextCleanupTests(unittest.TestCase):
    def test_repair_mojibake_fixes_single_layer_windows_1252_quotes(self) -> None:
        self.assertEqual(
            "\u201c Business Day \u201d means each day.",
            repair_mojibake(
                "\u00c3\u00a2\u00e2\u201a\u00ac\u00c5\u201c Business Day "
                "\u00c3\u00a2\u00e2\u201a\u00ac\u00c2\u009d means each day."
            ),
        )

    def test_normalize_spaces_repairs_visible_utf8_as_windows_1252_quotes(self) -> None:
        self.assertEqual(
            "\u201c Business Day \u201d means each day.",
            normalize_spaces(
                "\u00e2\u20ac\u0153 Business   Day \u00e2\u20ac\u009d means each day."
            ),
        )

    def test_normalize_spaces_repairs_currency_and_section_symbols(self) -> None:
        self.assertEqual(
            "\u00a3100 \u00a7 4",
            normalize_spaces("\u00c3\u201a\u00c2\u00a3100 \u00c3\u201a\u00c2\u00a7 4"),
        )


if __name__ == "__main__":
    unittest.main()
