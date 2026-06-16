from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from extractor.app import (
    AppJob,
    AppLimits,
    InputListPreview,
    OutputSettings,
    QueuedFile,
    _active_input_count,
    _active_input_identity_keys,
    _available_run_id,
    _app_limits_from_runtime_config,
    _input_list_preview_from_path,
    _input_records_for_files,
    _job_outcome_label,
    _job_pill_style,
    _limited_completed_jobs,
    _llm_warning_text,
    _next_waiting_job,
    _output_settings_from_runtime_config,
    _output_settings_summary,
    _queued_inputs_from_records,
    _queued_inputs_from_paths,
    _queued_inputs_from_urls,
    _replace_job_by_id,
    _reserved_run_ids,
    _take_next_run_files,
    _without_job_by_id,
)
from extractor.app.actions import AppActionsMixin
from extractor.app.constants import MAX_COMPLETED_JOBS
from extractor.app.session import (
    app_session_path,
    clear_app_session,
    completed_jobs_from_session,
    load_app_session,
    queued_files_from_session,
    save_app_session,
    settings_from_session,
)
from extractor.app.workers import _run_job_worker
from extractor.app.views import (
    _active_backlog_status_text,
    _auto_run_state_label,
    _clamped_page_index,
    _completed_filter_key,
    _completed_tree_values,
    _filtered_completed_jobs,
    _page_bounds,
    _page_count,
)
from extractor.lib.input_records import InputRecord


class AppTests(unittest.TestCase):
    def test_input_records_for_queued_html_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "fixture.html"
            path.write_text("<html><body>fixture</body></html>", encoding="utf-8")

            records = _input_records_for_files([QueuedFile(path=path)])

        self.assertEqual(1, len(records))
        self.assertEqual("local_html", records[0].source_kind)
        self.assertEqual("fixture.html", records[0].display_title)

    def test_xlsx_inputs_expand_to_individual_queued_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = root / "first.html"
            second = root / "second.html"
            first.write_text("<html><body>first</body></html>", encoding="utf-8")
            second.write_text("<html><body>second</body></html>", encoding="utf-8")
            workbook_path = root / "inputs.xlsx"
            _write_input_workbook(workbook_path, ["first.html", "second.html"])

            result = _queued_inputs_from_paths(
                (str(workbook_path),),
                remaining_capacity=10,
            )

        self.assertEqual([], result.errors)
        self.assertEqual(["first.html", "second.html"], [item.display_name for item in result.queued_files])
        self.assertEqual("HTML", result.queued_files[0].kind)
        self.assertEqual("From inputs.xlsx row 2", result.queued_files[0].source_label)

    def test_xlsx_inputs_stop_at_remaining_capacity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            names = [f"file_{index}.html" for index in range(25)]
            for name in names:
                (root / name).write_text("<html><body>fixture</body></html>", encoding="utf-8")
            workbook_path = root / "inputs.xlsx"
            _write_input_workbook(workbook_path, names)

            result = _queued_inputs_from_paths(
                (str(workbook_path),),
                remaining_capacity=20,
            )

        self.assertEqual(20, len(result.queued_files))
        self.assertEqual(names[:20], [item.display_name for item in result.queued_files])
        self.assertEqual(
            ["Active input limit reached: 20 not-yet-completed items."],
            result.errors,
        )

    def test_active_input_count_includes_pending_and_running_job_files(self) -> None:
        pending = [
            QueuedFile(input_record=SimpleNamespace(source_value="https://example.com/1.htm")),
            QueuedFile(input_record=SimpleNamespace(source_value="https://example.com/2.htm")),
        ]
        running_jobs = [
            AppJob(
                job_id="run-1",
                files=[
                    QueuedFile(
                        input_record=SimpleNamespace(
                            source_value="https://example.com/3.htm"
                        )
                    )
                ],
                output_settings=OutputSettings(data_output_types=("csv",), visual_report=False),
            )
        ]

        self.assertEqual(3, _active_input_count(pending, running_jobs))

    def test_active_input_identity_keys_include_running_job_files(self) -> None:
        pending = [
            QueuedFile(input_record=SimpleNamespace(source_value="https://example.com/1.htm"))
        ]
        running_jobs = [
            AppJob(
                job_id="run-1",
                files=[
                    QueuedFile(
                        input_record=SimpleNamespace(
                            source_value="https://example.com/2.htm"
                        )
                    )
                ],
                output_settings=OutputSettings(data_output_types=("csv",), visual_report=False),
            )
        ]

        self.assertEqual(
            {
                "https://example.com/1.htm",
                "https://example.com/2.htm",
            },
            _active_input_identity_keys(pending, running_jobs),
        )

    def test_active_backlog_status_text_summarizes_browse_and_running_counts(self) -> None:
        self.assertEqual(
            "Active inputs: 120 / 500    Browse: 80 | Running: 40    Auto-run: Paused",
            _active_backlog_status_text(
                active_count=120,
                max_file_limit=500,
                browse_count=80,
                running_count=40,
                auto_run_state="Paused",
            ),
        )

    def test_llm_warning_text_is_shown_when_llm_disabled(self) -> None:
        runtime_config = SimpleNamespace(llm_config={}, typed_llm_config=None)

        self.assertIn("LLM is disabled", _llm_warning_text(runtime_config))

    def test_llm_warning_text_is_hidden_when_llm_configured(self) -> None:
        runtime_config = SimpleNamespace(
            llm_config={"provider": "ollama_cloud"},
            typed_llm_config=object(),
        )

        self.assertEqual("", _llm_warning_text(runtime_config))

    def test_auto_run_state_label_distinguishes_off_on_and_paused(self) -> None:
        self.assertEqual("Off", _auto_run_state_label(False, False))
        self.assertEqual("On", _auto_run_state_label(True, False))
        self.assertEqual("Paused", _auto_run_state_label(True, True))

    def test_auto_run_pause_button_is_hidden_when_auto_run_is_off(self) -> None:
        button = _FakeButton(mapped=True)
        app = SimpleNamespace(
            auto_run_queued_items=False,
            auto_run_paused=False,
            auto_run_pause_button=button,
        )

        from extractor.app.views import AppViewMixin

        AppViewMixin._sync_auto_run_pause_button(app)

        self.assertEqual(1, button.pack_forget_count)
        self.assertFalse(button.mapped)

    def test_auto_run_pause_button_is_shown_when_auto_run_is_on(self) -> None:
        button = _FakeButton(mapped=False)
        app = SimpleNamespace(
            auto_run_queued_items=True,
            auto_run_paused=True,
            auto_run_pause_button=button,
        )

        from extractor.app.views import AppViewMixin

        AppViewMixin._sync_auto_run_pause_button(app)

        self.assertTrue(button.mapped)
        self.assertEqual("Resume auto-run", button.options["text"])

    def test_input_list_preview_counts_usable_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = root / "first.html"
            second = root / "second.html"
            first.write_text("<html><body>first</body></html>", encoding="utf-8")
            second.write_text("<html><body>second</body></html>", encoding="utf-8")
            workbook_path = root / "inputs.xlsx"
            _write_input_workbook(workbook_path, ["first.html", "second.html"])

            preview = _input_list_preview_from_path(str(workbook_path))

        self.assertIsInstance(preview, InputListPreview)
        self.assertEqual([], preview.errors)
        self.assertEqual(2, preview.total_count)

    def test_input_list_preview_counts_unique_importable_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = root / "first.html"
            second = root / "second.html"
            first.write_text("<html><body>first</body></html>", encoding="utf-8")
            second.write_text("<html><body>second</body></html>", encoding="utf-8")
            workbook_path = root / "inputs.xlsx"
            _write_input_workbook(
                workbook_path,
                ["first.html", "first.html", "second.html"],
            )

            preview = _input_list_preview_from_path(str(workbook_path))

        self.assertEqual([], preview.errors)
        self.assertEqual(2, preview.total_count)
        self.assertEqual(["first.html", "second.html"], [record.display_title for record in preview.records])

    def test_queued_inputs_from_records_uses_one_based_inclusive_range(self) -> None:
        records = [
            SimpleNamespace(
                source_value=f"https://www.sec.gov/file_{index}.htm",
                source_kind="url",
                display_title=f"file_{index}.htm",
                row_number=index + 1,
                source_file="inputs.xlsx",
            )
            for index in range(5)
        ]

        result = _queued_inputs_from_records(
            records,
            source_list_path=Path("inputs.xlsx"),
            remaining_capacity=10,
            start_index=2,
            end_index=4,
        )

        self.assertEqual([], result.errors)
        self.assertEqual(
            ["file_1.htm", "file_2.htm", "file_3.htm"],
            [item.display_name for item in result.queued_files],
        )

    def test_input_records_for_expanded_items_uses_parsed_records(self) -> None:
        record = SimpleNamespace(
            source_value="https://www.sec.gov/example.htm",
            source_kind="url",
            display_title="example.htm",
            row_number=2,
            source_file="inputs.xlsx",
        )
        queued = QueuedFile(input_record=record)

        records = _input_records_for_files([queued])

        self.assertEqual([record], records)

    def test_queued_inputs_from_urls_adds_url_item(self) -> None:
        result = _queued_inputs_from_urls(("https://www.sec.gov/example.htm",))

        self.assertEqual([], result.errors)
        self.assertEqual(1, len(result.queued_files))
        self.assertEqual("URL", result.queued_files[0].kind)
        self.assertEqual("example.htm", result.queued_files[0].display_name)

    def test_output_settings_summary_includes_visual_report(self) -> None:
        settings = OutputSettings(
            data_output_types=("csv", "review_report"),
            visual_report=True,
        )

        self.assertEqual(
            "CSV results, Review report + 1 more",
            _output_settings_summary(settings),
        )

    def test_output_settings_defaults_come_from_runtime_config(self) -> None:
        runtime_config = SimpleNamespace(
            typed_input_output_config=SimpleNamespace(
                output_types=(
                    "csv",
                    "xlsx",
                    "txt",
                    "review_report",
                    "highlighted_html",
                    "visual_report",
                )
            )
        )

        settings = _output_settings_from_runtime_config(runtime_config)

        self.assertEqual(
            ("csv", "xlsx", "txt", "review_report", "highlighted_html"),
            settings.data_output_types,
        )
        self.assertTrue(settings.visual_report)

    def test_app_limits_come_from_runtime_config(self) -> None:
        runtime_config = SimpleNamespace(
            run_config={
                "app": {
                    "max_file_limit": 500,
                    "files_per_run": 5,
                    "max_files_per_run": 50,
                    "auto_run_queued_items": True,
                }
            }
        )

        limits = _app_limits_from_runtime_config(runtime_config)

        self.assertEqual(
            AppLimits(
                max_file_limit=500,
                files_per_run=5,
                max_files_per_run=50,
                auto_run_queued_items=True,
            ),
            limits,
        )

    def test_app_limits_default_queue_limit_is_five_hundred(self) -> None:
        runtime_config = SimpleNamespace(run_config={})

        limits = _app_limits_from_runtime_config(runtime_config)

        self.assertEqual(500, limits.max_file_limit)
        self.assertEqual(5, limits.files_per_run)
        self.assertEqual(50, limits.max_files_per_run)
        self.assertFalse(limits.auto_run_queued_items)

    def test_browse_pagination_uses_twenty_item_pages(self) -> None:
        self.assertEqual(4, _page_count(80))
        self.assertEqual((0, 20), _page_bounds(0, 80))
        self.assertEqual((60, 80), _page_bounds(3, 80))
        self.assertEqual(3, _clamped_page_index(9, 80))

    def test_completed_tree_output_action_is_visible(self) -> None:
        job = _app_job("run-a", "Completed")
        job.output_dir = Path("output/run-a")
        job.successful_count = 2
        job.manual_review_count = 1
        job.created_at = datetime(2026, 6, 8, 12, 0, 0)
        job.finished_at = job.created_at + timedelta(seconds=75)

        values = _completed_tree_values(3, job)

        self.assertEqual(
            ("3", "run-a", "2 success, 1 review", "1m 15s", "[Open]"),
            values,
        )

    def test_app_limits_clamp_files_per_run_to_run_limit(self) -> None:
        runtime_config = SimpleNamespace(
            run_config={
                "app": {
                    "max_file_limit": 500,
                    "max_files_per_run": 8,
                    "files_per_run": 20,
                }
            }
        )

        limits = _app_limits_from_runtime_config(runtime_config)

        self.assertEqual(500, limits.max_file_limit)
        self.assertEqual(8, limits.max_files_per_run)
        self.assertEqual(8, limits.files_per_run)

    def test_app_limits_clamp_run_limit_to_file_limit(self) -> None:
        runtime_config = SimpleNamespace(
            run_config={
                "app": {
                    "max_file_limit": 12,
                    "max_files_per_run": 50,
                    "files_per_run": 20,
                }
            }
        )

        limits = _app_limits_from_runtime_config(runtime_config)

        self.assertEqual(12, limits.max_file_limit)
        self.assertEqual(12, limits.max_files_per_run)
        self.assertEqual(12, limits.files_per_run)

    def test_take_next_run_files_keeps_fifo_remaining_queue(self) -> None:
        files = [
            QueuedFile(Path(f"file_{index}.html"))
            for index in range(5)
        ]

        run_files, remaining_files = _take_next_run_files(files, 2)

        self.assertEqual(
            ["file_0.html", "file_1.html"],
            [item.display_name for item in run_files],
        )
        self.assertEqual(
            ["file_2.html", "file_3.html", "file_4.html"],
            [item.display_name for item in remaining_files],
        )

    def test_run_preview_uses_current_run_size_and_outputs(self) -> None:
        app = SimpleNamespace(
            files_per_run=2,
            pending_files=[
                QueuedFile(Path("first.html")),
                QueuedFile(Path("second.html")),
                QueuedFile(Path("third.html")),
            ],
            output_settings=OutputSettings(
                data_output_types=("csv", "xlsx"),
                visual_report=True,
            ),
            auto_run_queued_items=True,
            auto_run_paused=True,
        )

        preview = AppActionsMixin._run_preview(app)

        self.assertEqual(["first.html", "second.html"], [item.display_name for item in preview.files])
        self.assertEqual(2, preview.files_per_run)
        self.assertEqual(1, preview.browse_remaining_count)
        self.assertEqual(("csv", "xlsx"), preview.output_settings.data_output_types)
        self.assertTrue(preview.output_settings.visual_report)
        self.assertTrue(preview.auto_run_queued_items)
        self.assertTrue(preview.auto_run_paused)

    def test_app_session_saves_pending_running_completed_and_settings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            pending_record = InputRecord(
                "https://example.com/pending.htm",
                "url",
                "pending.htm",
            )
            running_record = InputRecord(
                "https://example.com/running.htm",
                "url",
                "running.htm",
                row_number=2,
                source_file="inputs.xlsx",
                source_column="URL",
            )
            completed = AppJob(
                job_id="run-done",
                files=[QueuedFile(input_record=pending_record)],
                output_settings=OutputSettings(
                    data_output_types=("csv",),
                    visual_report=False,
                ),
                created_at=datetime(2026, 6, 8, 12, 0, 0),
                status="Completed",
                output_dir=output_dir / "run-done",
                finished_at=datetime(2026, 6, 8, 12, 1, 5),
            )

            with patch("extractor.app.session.default_output_dir", return_value=output_dir):
                path = save_app_session(
                    pending_files=[QueuedFile(input_record=pending_record)],
                    running_jobs=[
                        AppJob(
                            job_id="run-active",
                            files=[QueuedFile(input_record=running_record)],
                            output_settings=OutputSettings(
                                data_output_types=("xlsx",),
                                visual_report=True,
                            ),
                        )
                    ],
                    completed_jobs=[completed],
                    output_settings=OutputSettings(
                        data_output_types=("csv", "xlsx"),
                        visual_report=True,
                    ),
                    files_per_run=10,
                    auto_run_queued_items=True,
                    auto_run_paused=True,
                )
                payload = load_app_session()
                self.assertEqual(
                    app_session_path(),
                    output_dir / "_app_state" / "session.json",
                )

        self.assertEqual(path, output_dir / "_app_state" / "session.json")
        restored_files = queued_files_from_session(payload)
        self.assertEqual(
            ["running.htm", "pending.htm"],
            [item.display_name for item in restored_files],
        )
        restored_completed = completed_jobs_from_session(payload)
        self.assertEqual(["run-done"], [job.job_id for job in restored_completed])
        self.assertEqual(
            datetime(2026, 6, 8, 12, 1, 5),
            restored_completed[0].finished_at,
        )
        settings = settings_from_session(payload)
        self.assertEqual(10, settings["files_per_run"])
        self.assertTrue(settings["auto_run_queued_items"])
        self.assertTrue(settings["auto_run_paused"])

    def test_app_session_limits_restored_completed_jobs(self) -> None:
        completed_jobs = [
            _app_job(f"run-{index}", "Completed")
            for index in range(MAX_COMPLETED_JOBS + 5)
        ]

        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            with patch("extractor.app.session.default_output_dir", return_value=output_dir):
                save_app_session(
                    pending_files=[],
                    running_jobs=[],
                    completed_jobs=completed_jobs,
                    output_settings=OutputSettings(
                        data_output_types=("csv",),
                        visual_report=False,
                    ),
                    files_per_run=5,
                    auto_run_queued_items=False,
                    auto_run_paused=False,
                )
                payload = load_app_session()

        restored_jobs = completed_jobs_from_session(payload)

        self.assertEqual(MAX_COMPLETED_JOBS, len(restored_jobs))
        self.assertEqual("run-0", restored_jobs[0].job_id)
        self.assertEqual(f"run-{MAX_COMPLETED_JOBS - 1}", restored_jobs[-1].job_id)

    def test_clear_app_session_removes_saved_session_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            with patch("extractor.app.session.default_output_dir", return_value=output_dir):
                path = save_app_session(
                    pending_files=[],
                    running_jobs=[],
                    completed_jobs=[],
                    output_settings=OutputSettings(
                        data_output_types=("csv",),
                        visual_report=False,
                    ),
                    files_per_run=5,
                    auto_run_queued_items=False,
                    auto_run_paused=False,
                )
                self.assertTrue(path.exists())

                cleared_path = clear_app_session()

        self.assertEqual(path, cleared_path)
        self.assertFalse(path.exists())

    def test_replace_job_by_id_preserves_queue_position(self) -> None:
        first = _app_job("run-a", "Loading files")
        second = _app_job("run-b", "Waiting")
        updated = _app_job("run-b", "Preparing")

        jobs = _replace_job_by_id([first, second], updated)

        self.assertIs(first, jobs[0])
        self.assertIs(updated, jobs[1])
        self.assertEqual(["run-a", "run-b"], [job.job_id for job in jobs])

    def test_without_job_by_id_removes_completed_job(self) -> None:
        first = _app_job("run-a", "Completed")
        second = _app_job("run-b", "Waiting")

        jobs = _without_job_by_id([first, second], "run-a")

        self.assertEqual([second], jobs)

    def test_next_waiting_job_uses_fifo_order(self) -> None:
        first = _app_job("run-a", "Loading files")
        second = _app_job("run-b", "Waiting")
        third = _app_job("run-c", "Waiting")

        job = _next_waiting_job([first, second, third])

        self.assertIs(second, job)

    def test_available_run_id_skips_reserved_queue_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            run_id = _available_run_id(
                temp_dir,
                "2026_06_05_12_30_45",
                {"2026_06_05_12_30_45"},
            )

        self.assertEqual("2026_06_05_12_30_45_2", run_id)

    def test_available_run_id_skips_existing_output_folders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            (output_dir / "2026_06_05_12_30_45").mkdir()

            run_id = _available_run_id(output_dir, "2026_06_05_12_30_45")

        self.assertEqual("2026_06_05_12_30_45_2", run_id)

    def test_reserved_run_ids_include_running_and_completed_jobs(self) -> None:
        running = [_app_job("run-a", "Waiting")]
        completed = [_app_job("run-b", "Completed")]

        run_ids = _reserved_run_ids(running, completed)

        self.assertEqual({"run-a", "run-b"}, run_ids)

    def test_limited_completed_jobs_keeps_newest_jobs(self) -> None:
        jobs = [
            _app_job(f"run-{index}", "Completed")
            for index in range(5)
        ]

        limited = _limited_completed_jobs(jobs, limit=3)

        self.assertEqual(
            ["run-0", "run-1", "run-2"],
            [job.job_id for job in limited],
        )

    def test_limited_completed_jobs_defaults_to_twenty_runs(self) -> None:
        jobs = [
            _app_job(f"run-{index}", "Completed")
            for index in range(25)
        ]

        limited = _limited_completed_jobs(jobs)

        self.assertEqual(20, len(limited))
        self.assertEqual("run-0", limited[0].job_id)
        self.assertEqual("run-19", limited[-1].job_id)

    def test_completed_job_outcome_label_uses_successful_extraction(self) -> None:
        job = _app_job("run-a", "Completed")
        job.successful_count = 2

        self.assertEqual("Successful extraction", _job_outcome_label(job))
        self.assertEqual("SuccessPill.TLabel", _job_pill_style(job))

    def test_completed_job_outcome_label_uses_manual_review_red_tag(self) -> None:
        job = _app_job("run-a", "Completed")
        job.manual_review_count = 1

        self.assertEqual("Manual review", _job_outcome_label(job))
        self.assertEqual("ErrorPill.TLabel", _job_pill_style(job))

    def test_completed_filter_key_groups_completed_outcomes(self) -> None:
        successful = _app_job("success", "Completed")
        review = _app_job("review", "Completed")
        review.manual_review_count = 1
        failed = _app_job("failed", "Failed")

        self.assertEqual("success", _completed_filter_key(successful))
        self.assertEqual("review", _completed_filter_key(review))
        self.assertEqual("failed", _completed_filter_key(failed))

    def test_filtered_completed_jobs_returns_requested_group(self) -> None:
        successful = _app_job("success", "Completed")
        review = _app_job("review", "Completed")
        review.manual_review_count = 1
        failed = _app_job("failed", "Failed")
        jobs = [successful, review, failed]

        self.assertEqual(jobs, _filtered_completed_jobs(jobs, "all"))
        self.assertEqual([successful], _filtered_completed_jobs(jobs, "success"))
        self.assertEqual([review], _filtered_completed_jobs(jobs, "review"))
        self.assertEqual([failed], _filtered_completed_jobs(jobs, "failed"))

    def test_cancel_all_running_jobs_removes_waiting_and_cancels_active(self) -> None:
        waiting = _app_job("waiting", "Waiting")
        active = _app_job("active", "Extracting file")
        cancel_event = Event()
        app = SimpleNamespace(
            running_jobs=[waiting, active],
            worker_cancel_events={"active": cancel_event},
            root=SimpleNamespace(after=Mock()),
            status_text=Mock(),
            running_progress_render_signatures={},
            running_progress_render_times={},
            pending_progress_render_job_ids=set(),
            _save_session=Mock(),
            _mark_tab_dirty=Mock(),
        )

        with patch("extractor.app.actions.messagebox.askyesno", return_value=True):
            AppActionsMixin._cancel_all_running_jobs(app)

        self.assertEqual([active], app.running_jobs)
        self.assertEqual("Cancelling", active.status)
        self.assertTrue(cancel_event.is_set())
        app._save_session.assert_called_once_with("cancel all runs")
        app._mark_tab_dirty.assert_called_once_with("browse", "running", flush=True)

    def test_clear_completed_jobs_clears_history_without_outputs(self) -> None:
        app = SimpleNamespace(
            completed_jobs=[_app_job("run-a", "Completed")],
            completed_filter="failed",
            completed_row_order=("run-a",),
            root=SimpleNamespace(),
            status_text=Mock(),
            _save_session=Mock(),
            _mark_tab_dirty=Mock(),
        )

        with patch("extractor.app.actions.messagebox.askyesno", return_value=True):
            AppActionsMixin._clear_completed_jobs(app)

        self.assertEqual([], app.completed_jobs)
        self.assertEqual("all", app.completed_filter)
        self.assertEqual((), app.completed_row_order)
        app._save_session.assert_called_once_with("completed clear")
        app._mark_tab_dirty.assert_called_once_with("completed", flush=True)

    def test_worker_cancel_before_start_skips_outputs(self) -> None:
        event_queue: Queue[tuple[str, object]] = Queue()
        cancel_event = Event()
        cancel_event.set()
        job = _app_job("run-a", "Waiting")

        with patch("extractor.app.workers.create_outputs") as create_outputs:
            _run_job_worker(job, event_queue, cancel_event)

        event_name, payload = event_queue.get_nowait()
        self.assertEqual("cancelled", event_name)
        self.assertEqual("Cancelled", payload.status)
        create_outputs.assert_not_called()

    def test_worker_cancel_after_record_skips_outputs(self) -> None:
        event_queue: Queue[tuple[str, object]] = Queue()
        cancel_event = Event()
        job = _app_job("run-a", "Waiting")
        runtime_config = SimpleNamespace(
            typed_input_output_config=SimpleNamespace(max_input_records=10)
        )
        input_record = SimpleNamespace(display_title="record-a")
        output_config = _FakeOutputConfig()

        def cancel_after_record(*_args) -> None:
            cancel_event.set()

        with (
            patch("extractor.app.workers.load_runtime_config", return_value=runtime_config),
            patch("extractor.app.workers._input_records_for_files", return_value=[input_record]),
            patch("extractor.app.workers.create_output_config", return_value=output_config),
            patch("extractor.app.workers._run_one_record", Mock(side_effect=cancel_after_record)),
            patch("extractor.app.workers.create_outputs") as create_outputs,
        ):
            _run_job_worker(job, event_queue, cancel_event)

        terminal_event = None
        while not event_queue.empty():
            terminal_event = event_queue.get_nowait()
        self.assertIsNotNone(terminal_event)
        event_name, payload = terminal_event
        self.assertEqual("cancelled", event_name)
        self.assertEqual("Cancelled", payload.status)
        create_outputs.assert_not_called()


def _app_job(job_id: str, status: str) -> AppJob:
    return AppJob(
        job_id=job_id,
        files=[QueuedFile(Path(f"{job_id}.html"))],
        output_settings=OutputSettings(data_output_types=("csv",), visual_report=False),
        status=status,
    )


def _write_input_workbook(path: Path, values: list[str]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["file link"])
    for value in values:
        worksheet.append([value])
    workbook.save(path)


@dataclass(frozen=True)
class _FakeOutputConfig:
    output_types: tuple[str, ...] = ()


class _FakeButton:
    def __init__(self, *, mapped: bool) -> None:
        self.mapped = mapped
        self.pack_forget_count = 0
        self.options = {}

    def winfo_ismapped(self) -> bool:
        return self.mapped

    def pack(self, **_kwargs) -> None:
        self.mapped = True

    def pack_forget(self) -> None:
        self.mapped = False
        self.pack_forget_count += 1

    def configure(self, **kwargs) -> None:
        self.options.update(kwargs)


if __name__ == "__main__":
    unittest.main()
