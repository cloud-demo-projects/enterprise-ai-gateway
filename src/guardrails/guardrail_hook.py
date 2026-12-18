"""Enforce chat policies independently of response logging."""

from fastapi import HTTPException
from litellm.integrations.custom_logger import CustomLogger

from src.guardrails.policies import guard_request, guard_response
from src.context.request_context import context, emit


class GuardrailHook(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        try:
            guard_request(data)
        except HTTPException as exc:
            self._report(data, exc)
            raise
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        try:
            guard_response(data, response)
        except HTTPException as exc:
            self._report(data, exc)
            raise
        return None

    @staticmethod
    def _report(data, exc):
        emit("guardrail_rejection", **context(data.get("metadata") or {}),
             reason=exc.detail, status_code=exc.status_code)


guardrail_hook = GuardrailHook()
