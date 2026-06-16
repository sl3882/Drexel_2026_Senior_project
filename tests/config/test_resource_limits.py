from __future__ import annotations

import unittest

from extractor.lib.resource_limits import (
    ResourceLimitExceeded,
    ResourceLimits,
    ResourceUsage,
    extraction_resource_scope,
    llm_request_budget_exhausted,
    reserve_llm_request,
    resource_limit_context,
)


class ResourceLimitTests(unittest.TestCase):
    def test_request_counts_are_limited_per_extraction(self):
        usage = ResourceUsage()
        limits = ResourceLimits(max_llm_requests_per_extraction=1)

        with resource_limit_context(limits, usage), extraction_resource_scope():
            self.assertFalse(llm_request_budget_exhausted())
            reserve_llm_request(prompt_chars=10, request_bytes=20)
            self.assertTrue(llm_request_budget_exhausted())
            with self.assertRaises(ResourceLimitExceeded):
                reserve_llm_request(prompt_chars=10, request_bytes=20)

    def test_request_counts_persist_per_run_across_extractions(self):
        usage = ResourceUsage()
        limits = ResourceLimits(max_llm_requests_per_run=1)

        with resource_limit_context(limits, usage):
            with extraction_resource_scope():
                reserve_llm_request(prompt_chars=10, request_bytes=20)
            with extraction_resource_scope():
                with self.assertRaises(ResourceLimitExceeded):
                    reserve_llm_request(prompt_chars=10, request_bytes=20)

    def test_prompt_and_request_size_limits_are_checked_before_counting(self):
        usage = ResourceUsage()
        limits = ResourceLimits(max_llm_prompt_chars=5, max_llm_request_bytes=10)

        with resource_limit_context(limits, usage), extraction_resource_scope():
            with self.assertRaises(ResourceLimitExceeded):
                reserve_llm_request(prompt_chars=6, request_bytes=5)
            self.assertEqual(usage.llm_requests_for_extraction, 0)

            with self.assertRaises(ResourceLimitExceeded):
                reserve_llm_request(prompt_chars=5, request_bytes=11)
            self.assertEqual(usage.llm_requests_for_extraction, 0)


if __name__ == "__main__":
    unittest.main()
