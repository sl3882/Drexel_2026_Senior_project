from __future__ import annotations

import json
import unittest
from unittest.mock import Mock, patch

from extractor.lib.flags import FlagName
from extractor.lib.resource_limits import (
    ResourceLimitExceeded,
    ResourceLimits,
    resource_limit_context,
)
from extractor.llm.client import LlmError, LlmResourceLimitError, call_model
from extractor.llm.parallel import run_llm_tasks_ordered
from extractor.llm.retry import (
    ModelTechnicalFailure,
    run_model_task_with_technical_retries,
)
from extractor.lib.reports.single_extraction_report import (
    ExtractionStatus,
    SingleExtractionReport,
)
from extractor.layers.sub_layers.accuracy_check.model_response import (
    AccuracyCheckDecision,
    AccuracyCheckModelResponseSubLayer,
    run_accuracy_check_model_response,
)
from extractor.layers.sub_layers.accuracy_check.prompt_generation import (
    AccuracyCheckPrompt,
)
from extractor.layers.sub_layers.partial_search.model_response import (
    PartialSearchDecision,
    run_partial_search_model_response,
)
from extractor.layers.sub_layers.partial_search.prompt_generation import (
    PromptGenerationResult,
)


class ModelRetryTests(unittest.TestCase):
    def test_parallel_llm_tasks_preserve_input_order(self) -> None:
        results = run_llm_tasks_ordered(
            [1, 2, 3, 4],
            lambda item: f"result-{item}",
            {"max_parallel_requests": 3},
        )

        self.assertEqual(
            ["result-1", "result-2", "result-3", "result-4"],
            results,
        )

    def test_parallel_llm_tasks_keep_resource_limit_context(self) -> None:
        with resource_limit_context(ResourceLimits(max_llm_requests_per_run=1)):
            with self.assertRaises(ResourceLimitExceeded):
                run_llm_tasks_ordered(
                    [1, 2],
                    lambda item: _reserve_fixture_request(),
                    {"max_parallel_requests": 2},
                )

    def test_llm_client_retries_empty_thinking_response_without_thinking(self) -> None:
        responses = [
            _FakeHttpResponse(
                {
                    "message": {"content": ""},
                    "done_reason": "stop",
                }
            ),
            _FakeHttpResponse(
                {
                    "message": {
                        "content": '{"field":"issuer_name","decision":"valid","reason":"ok"}'
                    },
                    "done_reason": "stop",
                }
            ),
        ]
        urlopen = Mock(side_effect=responses)

        with patch("extractor.llm.http.request.urlopen", urlopen):
            result = call_model(
                [{"role": "user", "content": "prompt"}],
                {
                    "endpoint": "http://model.test",
                    "model": "fixture",
                    "think_level": "low",
                },
            )

        self.assertEqual("issuer_name", result["field"])
        self.assertEqual(2, urlopen.call_count)
        first_payload = _request_payload(urlopen.call_args_list[0].args[0])
        second_payload = _request_payload(urlopen.call_args_list[1].args[0])
        self.assertEqual("low", first_payload["think"])
        self.assertIs(False, second_payload["think"])

    def test_llm_client_no_think_prompt_overrides_think_level(self) -> None:
        urlopen = Mock(
            return_value=_FakeHttpResponse(
                {
                    "message": {
                        "content": '{"field":"issuer_name","decision":"valid","reason":"ok"}'
                    },
                    "done_reason": "stop",
                }
            )
        )

        with patch("extractor.llm.http.request.urlopen", urlopen):
            result = call_model(
                [{"role": "system", "content": "/no_think\nReturn JSON only."}],
                {
                    "endpoint": "http://model.test",
                    "model": "fixture",
                    "think_level": "low",
                },
            )

        self.assertEqual("issuer_name", result["field"])
        self.assertEqual(1, urlopen.call_count)
        payload = _request_payload(urlopen.call_args_list[0].args[0])
        self.assertIs(False, payload["think"])

    def test_llm_client_retries_empty_json_mode_response_without_json_mode(self) -> None:
        responses = [
            _FakeHttpResponse(
                {
                    "message": {"content": ""},
                    "done_reason": "stop",
                }
            ),
            _FakeHttpResponse(
                {
                    "message": {
                        "content": '{"field":"issuer_name","decision":"absent","values":[],"reason":"not present"}'
                    },
                    "done_reason": "stop",
                }
            ),
        ]
        urlopen = Mock(side_effect=responses)

        with patch("extractor.llm.http.request.urlopen", urlopen):
            result = call_model(
                [{"role": "system", "content": "/no_think\nReturn JSON only."}],
                {"endpoint": "http://model.test", "model": "fixture"},
            )

        self.assertEqual("issuer_name", result["field"])
        self.assertEqual(2, urlopen.call_count)
        first_payload = _request_payload(urlopen.call_args_list[0].args[0])
        second_payload = _request_payload(urlopen.call_args_list[1].args[0])
        self.assertEqual("json", first_payload["format"])
        self.assertNotIn("format", second_payload)
        self.assertIs(False, second_payload["think"])

    def test_llm_client_parses_json_wrapped_in_code_fence(self) -> None:
        urlopen = Mock(
            return_value=_FakeHttpResponse(
                {
                    "message": {
                        "content": '```json\n{"field":"issuer_name","decision":"valid","reason":"ok"}\n```'
                    },
                    "done_reason": "stop",
                }
            )
        )

        with patch("extractor.llm.http.request.urlopen", urlopen):
            result = call_model(
                [{"role": "user", "content": "prompt"}],
                {"endpoint": "http://model.test", "model": "fixture"},
            )

        self.assertEqual("issuer_name", result["field"])

    def test_llm_client_supports_openai_compatible_adapter(self) -> None:
        urlopen = Mock(
            return_value=_FakeHttpResponse(
                {
                    "choices": [
                        {
                            "message": {
                                "content": '{"field":"issuer_name","decision":"valid","reason":"ok"}'
                            },
                            "finish_reason": "stop",
                        }
                    ]
                }
            )
        )

        with patch("extractor.llm.http.request.urlopen", urlopen):
            result = call_model(
                [{"role": "user", "content": "prompt"}],
                {
                    "provider": "external_llm",
                    "type": "openai_compatible",
                    "endpoint": "https://gateway.test/v1",
                    "model": "fixture",
                },
            )

        self.assertEqual("issuer_name", result["field"])
        http_request = urlopen.call_args_list[0].args[0]
        self.assertEqual("https://gateway.test/v1/chat/completions", http_request.full_url)
        payload = _request_payload(http_request)
        self.assertEqual({"type": "json_object"}, payload["response_format"])
        self.assertEqual("fixture", payload["model"])

    def test_retry_helper_retries_technical_exception_then_succeeds(self) -> None:
        task = Mock(side_effect=[ValueError("bad json"), {"ok": True}])

        result = run_model_task_with_technical_retries(
            task,
            {"technical_failure_retries": 1},
        )

        self.assertEqual({"ok": True}, result.value)
        self.assertEqual(2, result.attempts)
        self.assertEqual(2, task.call_count)

    def test_retry_helper_does_not_retry_resource_limit_errors(self) -> None:
        task = Mock(
            side_effect=LlmResourceLimitError(
                "LLM requests per extraction limit exceeded: 11 > 10."
            )
        )

        with self.assertRaises(ModelTechnicalFailure) as context:
            run_model_task_with_technical_retries(
                task,
                {"technical_failure_retries": 3},
            )

        self.assertEqual(1, context.exception.attempts)
        self.assertEqual(1, task.call_count)

    def test_partial_search_absent_response_does_not_retry(self) -> None:
        prompt = PromptGenerationResult(
            field_name="issuer_name",
            config={},
            payload={"excerpt": "No issuer appears here."},
            messages=[{"role": "user", "content": "prompt"}],
            llm_config={"model": "fixture", "technical_failure_retries": 1},
            prompt_chars=6,
        )
        response = {
            "field": "issuer_name",
            "decision": "absent",
            "values": [],
            "reason": "No issuer legal name is present.",
        }

        with patch(
            "extractor.layers.sub_layers.partial_search.model_response.call_local_llm",
            Mock(return_value=response),
        ) as model_call:
            result = run_partial_search_model_response(prompt)

        self.assertEqual(PartialSearchDecision.ABSENT, result.decision)
        self.assertEqual(1, model_call.call_count)

    def test_accuracy_check_retries_then_records_final_technical_failure(self) -> None:
        prompt = AccuracyCheckPrompt(
            field_name="maturity_date",
            config={},
            payload={},
            messages=[{"role": "user", "content": "prompt"}],
            llm_config={"model": "fixture", "technical_failure_retries": 1},
            prompt_chars=6,
            selected_values=("05/15/2028",),
            selected_value_map={"v1": "05/15/2028"},
        )

        with patch(
            "extractor.layers.sub_layers.accuracy_check.model_response.call_local_llm",
            Mock(side_effect=LlmError("Model did not return valid JSON content.")),
        ) as model_call:
            result = run_accuracy_check_model_response(prompt)

        self.assertEqual(AccuracyCheckDecision.TECHNICAL_FAILURE, result.decision)
        self.assertIn("Attempts: 2", result.reason)
        self.assertEqual(2, model_call.call_count)
        self.assertEqual(2, result.flags[0].details["attempts"])

    def test_accuracy_check_model_transport_failure_is_not_unrecoverable(self) -> None:
        prompt = AccuracyCheckPrompt(
            field_name="issuer_name",
            config={},
            payload={},
            messages=[{"role": "user", "content": "prompt"}],
            llm_config={"model": "fixture", "technical_failure_retries": 0},
            prompt_chars=6,
            selected_values=("Example Corp.",),
            selected_value_map={"v1": "Example Corp."},
        )
        report = SingleExtractionReport(input_link="fixture.htm")

        with patch(
            "extractor.layers.sub_layers.accuracy_check.model_response.call_local_llm",
            Mock(side_effect=LlmError("Model returned empty content. done=stop")),
        ):
            sublayer_report = AccuracyCheckModelResponseSubLayer([prompt]).run(
                report,
                report.flag_store,
            )

        self.assertEqual(ExtractionStatus.SUCCESS, sublayer_report.extraction_status)
        self.assertFalse(
            any(
                flag.name == FlagName.TECHNICAL_FAILURE.value
                for flag in report.flag_store.general_flags()
            )
        )
        self.assertTrue(
            any(
                flag.name == FlagName.ACCURACY_CHECK_MODEL_FAILED.value
                for flag in report.flag_store.flags("issuer_name")
            )
        )


class _FakeHttpResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def _request_payload(http_request) -> dict:
    return json.loads(http_request.data.decode("utf-8"))


def _reserve_fixture_request() -> str:
    from extractor.lib.resource_limits import reserve_llm_request

    reserve_llm_request(prompt_chars=1, request_bytes=1)
    return "ok"


if __name__ == "__main__":
    unittest.main()
