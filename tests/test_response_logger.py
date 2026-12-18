import io
import json
import os
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import UUID

from src.context.request_context import request_context
from src.logger.response_logger import response_logger as hook


class LoggerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, LOG_LLM_REQUEST="false", LOG_LLM_RESPONSE="false"))

    def records(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    async def request(self, correlation_id):
        data = {
            "proxy_server_request": {"headers": {
                "X-Correlation-ID": correlation_id, "X-Application-Name": "meal-coach",
                "Authorization": "secret-key",
            }},
            "messages": [{"role": "user", "content": "private prompt"}],
        }
        await request_context.async_pre_call_hook(None, None, data, "completion")
        return await hook.async_pre_call_hook(None, None, data, "completion")

    async def test_success_and_failure(self):
        first = await self.request("req-1")
        other = await self.request("unsafe\nheader")
        headers = await request_context.async_post_call_response_headers_hook(other, None, None)
        UUID(headers["X-Correlation-ID"])
        start = datetime.now()
        response = {"choices": [{"message": {"content": "private reply"}}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}}
        await hook.async_post_call_success_hook(first, None, response)
        await hook.async_log_failure_event(
            {"litellm_params": other, "exception": ValueError("private error")}, None, 1, 2)
        await hook.async_log_success_event(
            {"litellm_params": first, "complete_streaming_response": response,
             "model": "gpt-4o", "response_cost": 0.001}, None, start, start + timedelta(seconds=1))
        failure, success = self.records()
        self.assertEqual(failure["correlation_id"], headers["X-Correlation-ID"])
        self.assertEqual(failure["error_type"], "ValueError")
        self.assertEqual(failure["status"], "failure")
        self.assertEqual(success["correlation_id"], "req-1")
        self.assertEqual(success["application"], "meal-coach")
        self.assertEqual(success["latency_ms"], 1000)
        self.assertEqual(success["cost_usd"], 0.001)
        self.assertEqual(success["usage"]["total_tokens"], 5)
        self.assertNotIn("private", self.output.getvalue())
        self.assertNotIn("secret-key", self.output.getvalue())

    async def test_independent_debug_switches(self):
        os.environ["LOG_LLM_REQUEST"] = "true"
        data = await self.request("req-2")
        await hook.async_post_call_success_hook(data, None, {"choices": []})
        os.environ.update(LOG_LLM_REQUEST="false", LOG_LLM_RESPONSE="true")
        data = await self.request("req-3")
        await hook.async_post_call_success_hook(data, None, {"choices": ["answer"]})
        request, response = self.records()
        self.assertEqual(request["messages"][0]["content"], "private prompt")
        self.assertEqual(response["choices"], ["answer"])
        self.assertNotIn("secret-key", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
