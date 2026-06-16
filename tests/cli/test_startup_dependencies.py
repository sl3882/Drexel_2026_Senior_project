from __future__ import annotations

from contextlib import redirect_stderr
import io
import unittest
from unittest.mock import patch

from extractor import __main__ as startup


class StartupDependencyTests(unittest.TestCase):
    def test_missing_required_packages_are_reported_with_install_command(self) -> None:
        def fake_find_spec(module_name: str):
            return None if module_name == "bs4" else object()

        stderr = io.StringIO()
        with (
            patch("extractor.__main__.find_spec", fake_find_spec),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as context,
        ):
            startup.main()

        self.assertEqual(1, context.exception.code)
        output = stderr.getvalue()
        self.assertIn("Extractor cannot start", output)
        self.assertIn("beautifulsoup4", output)
        self.assertIn("python -m pip install -r requirements.txt", output)
        self.assertIn("python -m extractor --app", output)

    def test_missing_required_packages_uses_package_names_not_module_names(self) -> None:
        def fake_find_spec(module_name: str):
            return None if module_name in {"bs4", "openpyxl"} else object()

        with patch("extractor.__main__.find_spec", fake_find_spec):
            missing = startup._missing_required_packages()

        self.assertEqual(
            [("beautifulsoup4", "bs4"), ("openpyxl", "openpyxl")],
            missing,
        )


if __name__ == "__main__":
    unittest.main()
