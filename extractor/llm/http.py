from __future__ import annotations

import json
import os
import re
from urllib import request

from extractor.lib.layer_timeout import (
    LayerTimeout,
    check_layer_timeout,
    layer_timeout_expired,
    remaining_layer_timeout_seconds,
)
from extractor.lib.resource_limits import (
    ResourceLimitExceeded,
    reserve_llm_request,
)
from extractor.llm.errors import LlmError, LlmResourceLimitError
from extractor.llm.parsing import parse_response_envelope


def post_json(
    *,
    url: str,
    payload: dict,
    config: dict,
    prompt_chars: int,
) -> dict:
    body = json.dumps(payload).encode("utf-8")
    try:
        reserve_llm_request(prompt_chars=prompt_chars, request_bytes=len(body))
    except ResourceLimitExceeded as exc:
        raise LlmResourceLimitError(str(exc)) from exc

    headers = {"Content-Type": "application/json"}
    api_key = _api_key_from_config(config)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    http_request = request.Request(
        url,
        data=body,
        headers=headers,
        method="POST",
    )
    timeout = remaining_layer_timeout_seconds(
        int(config.get("timeout_seconds", 60) or 60)
    )
    check_layer_timeout()
    try:
        with request.urlopen(http_request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except KeyboardInterrupt:
        raise
    except LayerTimeout:
        raise
    except Exception as exc:
        if layer_timeout_expired():
            check_layer_timeout()
        raise LlmError(f"Model request failed: {exc}") from exc

    return parse_response_envelope(raw)


def _api_key_from_config(config: dict) -> str:
    api_key = str(config.get("api_key") or "").strip()
    api_key_env = str(config.get("api_key_env") or "").strip()
    if not api_key and api_key_env:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env):
            raise LlmError(
                '"api_key_env" must be an environment variable name, not the API key value.'
            )
        api_key = os.environ.get(api_key_env, "")
        if not api_key:
            raise LlmError(f'Missing API key environment variable "{api_key_env}".')
    return api_key
