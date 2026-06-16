from __future__ import annotations


class LlmError(RuntimeError):
    pass


class LlmResourceLimitError(LlmError):
    pass
