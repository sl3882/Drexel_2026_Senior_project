from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from extractor.cli.arguments import parse_args
from extractor.cli.execution import (
    _load_runtime_config_with_llm_prompt,
    _missing_llm_credentials_reason,
    _run_input_records,
)
from extractor.cli.printing import print_execution_outputs
from extractor.lib.input_records import InputRecord
from extractor.lib.reports.execution_report import ExecutionReport
from extractor.lib.reports.single_extraction_report import (
    ExtractionResult,
    SingleExtractionReport,
)


class CliExecutionTests(unittest.TestCase):
    def test_app_flag_parses_without_input_records(self) -> None:
        args = parse_args(["--app"])

        self.assertTrue(args.app)

    def test_app_flag_rejects_extraction_inputs(self) -> None:
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as context:
            parse_args(["--app", "--link", "fixture.htm"])

        self.assertEqual(2, context.exception.code)

    def test_run_cli_launches_app(self) -> None:
        from extractor.cli.execution import run_cli

        runtime_config = SimpleNamespace(llm_config={})
        with (
            patch("extractor.cli.execution.load_runtime_config", return_value=runtime_config),
            patch("extractor.app.launch_app") as launch,
        ):
            run_cli(parse_args(["--app"]))

        self.assertEqual(1, launch.call_count)
        self.assertIs(runtime_config, launch.call_args.kwargs["runtime_config"])

    def test_missing_llm_api_key_prompts_and_disables_llm(self) -> None:
        enabled = SimpleNamespace(llm_config={"api_key": "", "provider": "ollama_cloud"})
        disabled = SimpleNamespace(llm_config={})
        stdout = io.StringIO()

        with (
            patch(
                "extractor.cli.execution.load_runtime_config",
                side_effect=[enabled, disabled],
            ),
            patch("builtins.input", return_value="y"),
            patch.dict("os.environ", {}, clear=True),
            redirect_stdout(stdout),
        ):
            result = _load_runtime_config_with_llm_prompt()

        self.assertIs(result, disabled)
        self.assertIn("WARNING: LLM configuration is incomplete.", stdout.getvalue())
        self.assertIn("Missing API key", stdout.getvalue())

    def test_missing_llm_api_key_cancel_exits(self) -> None:
        enabled = SimpleNamespace(llm_config={"api_key": "", "provider": "ollama_cloud"})

        with (
            patch("extractor.cli.execution.load_runtime_config", return_value=enabled),
            patch("builtins.input", return_value="n"),
            redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as context,
        ):
            _load_runtime_config_with_llm_prompt()

        self.assertEqual(2, context.exception.code)

    def test_invalid_llm_config_prompts_and_disables_llm(self) -> None:
        disabled = SimpleNamespace(llm_config={})
        stdout = io.StringIO()

        with (
            patch(
                "extractor.cli.execution.load_runtime_config",
                side_effect=[
                    ValueError("LLM config is missing required keys: model"),
                    disabled,
                ],
            ),
            patch("builtins.input", return_value="yes"),
            patch.dict("os.environ", {}, clear=True),
            redirect_stdout(stdout),
        ):
            result = _load_runtime_config_with_llm_prompt()

        self.assertIs(result, disabled)
        self.assertIn("LLM config is missing required keys: model", stdout.getvalue())

    def test_llm_api_key_env_is_accepted_when_populated(self) -> None:
        runtime_config = SimpleNamespace(
            llm_config={"api_key_env": "EXTRACTOR_TEST_KEY", "provider": "test"}
        )

        with patch.dict("os.environ", {"EXTRACTOR_TEST_KEY": "secret"}, clear=True):
            self.assertEqual("", _missing_llm_credentials_reason(runtime_config))

    def test_run_input_records_writes_outputs_once_after_all_inputs(self) -> None:
        input_records = [
            InputRecord(
                source_value="first.htm",
                source_kind="local_html",
                display_title="first.htm",
            ),
            InputRecord(
                source_value="second.htm",
                source_kind="local_html",
                display_title="second.htm",
            ),
        ]

        def fake_run_single_extraction(report, runtime_config):
            report.set_extraction_result(ExtractionResult.SUCCESSFUL_EXTRACTION)
            return report

        output_artifacts = SimpleNamespace(
            csv_output_path=None,
            xlsx_output_path=None,
            review_report_path=None,
            highlighted_html_paths=(),
            visual_report_paths=(),
        )
        with (
            patch("extractor.runner.run_single_extraction", fake_run_single_extraction),
            patch(
                "extractor.cli.execution.create_outputs",
                return_value=output_artifacts,
            ) as create_outputs,
            redirect_stdout(io.StringIO()),
        ):
            result = _run_input_records(
                input_records=input_records,
                runtime_config=object(),
                execution_report=ExecutionReport(),
                output_config=object(),
            )

        self.assertIs(result, output_artifacts)
        self.assertEqual(1, create_outputs.call_count)
        self.assertTrue(create_outputs.call_args.kwargs["create_data_outputs"])

    def test_print_execution_outputs_is_concise(self) -> None:
        execution_report = ExecutionReport()
        successful = SingleExtractionReport(input_link="success.htm")
        successful.set_extraction_result(ExtractionResult.SUCCESSFUL_EXTRACTION)
        manual = SingleExtractionReport(input_link="manual.htm")
        manual.set_extraction_result(ExtractionResult.MANUAL_REVIEW)
        execution_report.add_single_extraction_report(successful)
        execution_report.add_single_extraction_report(manual)
        output_artifacts = SimpleNamespace(
            csv_output_path=Path("output/run_1/results.csv"),
            xlsx_output_path=None,
            review_report_path=None,
            highlighted_html_paths=(),
            visual_report_paths=(),
        )
        stdout = io.StringIO()

        with redirect_stdout(stdout):
            print_execution_outputs(execution_report, output_artifacts)

        output = stdout.getvalue()
        self.assertIn(
            "Completed execution: 1 successful extraction, 1 manual review.",
            output,
        )
        self.assertIn(f"Output folder: {Path('output/run_1')}", output)
        self.assertNotIn("Completed input", output)
        self.assertNotIn("csv_output_path:", output)


if __name__ == "__main__":
    unittest.main()
