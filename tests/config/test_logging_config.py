from __future__ import annotations

from contextlib import redirect_stdout
import io
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from extractor.runtime.logging_config import configure_logging


class LoggingConfigTests(unittest.TestCase):
    def test_terminal_logging_uses_current_stdout(self) -> None:
        stdout = io.StringIO()

        with redirect_stdout(stdout):
            logger = configure_logging()
            logger.info("terminal message")

        self.assertIn("terminal message", stdout.getvalue())

    def test_file_logging_creates_parent_directory_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "nested" / "extractor.log"
            with redirect_stdout(io.StringIO()):
                logger = configure_logging(file_enabled=True, file_path=log_path)

                logger.info("file message")
            for handler in logger.handlers:
                handler.flush()

            self.assertTrue(log_path.exists())
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("extractor - INFO - file message", text)
            for handler in list(logger.handlers):
                if getattr(handler, "_extractor_file_path", "") == str(log_path.resolve()):
                    logger.removeHandler(handler)
                    handler.close()

    def test_file_logging_can_be_enabled_from_run_toml(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_config = root / "run.toml"
            local_config = root / "run.local.toml"
            log_path = root / "logs" / "configured.log"
            run_config.write_text(
                "\n".join(
                    [
                        "[logging]",
                        'level = "INFO"',
                        "terminal = false",
                        "file = true",
                        f'file_path = "{log_path.as_posix()}"',
                    ]
                ),
                encoding="utf-8",
            )

            with (
                patch("extractor.runtime.logging_config.RUN_CONFIG_PATH", str(run_config)),
                patch("extractor.runtime.logging_config.LOCAL_RUN_CONFIG_PATH", str(local_config)),
            ):
                logger = configure_logging()
                logger.info("configured file message")
                for handler in logger.handlers:
                    handler.flush()

            self.assertTrue(log_path.exists())
            self.assertIn(
                "extractor - INFO - configured file message",
                log_path.read_text(encoding="utf-8"),
            )
            for handler in list(logger.handlers):
                if getattr(handler, "_extractor_file_path", "") == str(log_path.resolve()):
                    logger.removeHandler(handler)
                    handler.close()


if __name__ == "__main__":
    unittest.main()
