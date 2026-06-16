from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CliIntegrationSmokeTests(unittest.TestCase):
    def test_python_module_link_local_html_with_llm_disabled(self) -> None:
        fixture_path = (
            Path(__file__).resolve().parent.parent / "fixtures" / "local_smoke.html"
        )

        completed, csv_texts, output_dir = self._run_cli_fixture(
            fixture_path,
            timeout=60,
        )

        self._assert_successful_llm_disabled_smoke(
            completed,
            csv_texts,
            output_dir,
        )

    def test_python_module_link_real_sec_fixture_with_llm_disabled(self) -> None:
        fixture_path = (
            Path(__file__).resolve().parent.parent
            / "fixtures"
            / "sec"
            / "tm2518323d10_ex99-2.htm"
        )

        completed, csv_texts, output_dir = self._run_cli_fixture(
            fixture_path,
            timeout=120,
        )

        self._assert_successful_llm_disabled_smoke(
            completed,
            csv_texts,
            output_dir,
        )
        self.assertTrue(
            any(_csv_has_value(text, "Maturity Date(s)", "10/15/2055") for text in csv_texts),
            msg="SEC smoke output did not include the full TELUS maturity date.",
        )

    def _run_cli_fixture(
        self,
        fixture_path: Path,
        *,
        timeout: int,
    ) -> tuple[subprocess.CompletedProcess[str], list[str], str]:
        repo_root = Path(__file__).resolve().parents[2]
        self.assertTrue(fixture_path.exists(), msg=f"Missing fixture: {fixture_path}")

        with tempfile.TemporaryDirectory() as output_dir:
            output_path = Path(output_dir)
            env = {
                **os.environ,
                "EXTRACTOR_LLM_ENABLED": "0",
                "EXTRACTOR_OUTPUT_DIR": output_dir,
            }
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "extractor",
                    "--link",
                    str(fixture_path),
                ],
                cwd=repo_root,
                env=env,
                input="y\n",
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            csv_texts = [
                path.read_text(encoding="utf-8-sig")
                for path in output_path.rglob("*.csv")
            ]
            return completed, csv_texts, str(output_path)

    def _assert_successful_llm_disabled_smoke(
        self,
        completed: subprocess.CompletedProcess[str],
        csv_texts: list[str],
        output_dir: str,
    ) -> None:
        combined_output = completed.stdout + completed.stderr
        self.assertEqual(
            0,
            completed.returncode,
            msg=combined_output,
        )
        self.assertIn("LLM        : disabled", completed.stdout)
        self.assertIn("Completed execution:", completed.stdout)
        self.assertIn("Output folder:", completed.stdout)
        self.assertNotIn("Completed input", completed.stdout)
        self.assertNotIn("csv_output_path:", completed.stdout)
        self.assertTrue(
            csv_texts,
            msg=f"No CSV output was written under {output_dir}\n{combined_output}",
        )
        self.assertNotIn("api_key", combined_output.casefold())


def _csv_has_value(csv_text: str, column: str, expected: str) -> bool:
    rows = csv.DictReader(io.StringIO(csv_text))
    return any(row.get(column) == expected for row in rows)


if __name__ == "__main__":
    unittest.main()
