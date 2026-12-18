"""Structured LiteLLM events. Keep request state on the call, never the singleton."""

import json
import logging
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

from litellm.integrations.custom_logger import CustomLogger


def label(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
        return value
    return None


def context(metadata, fallback_id=None):
    return {
        "correlation_id": label(metadata.get("gateway_id")) or label(fallback_id) or str(uuid4()),
        "application": label(metadata.get("gateway_app")) or "unknown",
    }


def emit(event, **fields):
    try:
        record = {"timestamp": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
        print(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n", end="", flush=True)
    except (TypeError, ValueError, OSError):
        logging.getLogger(__name__).warning("Could not write gateway event")


class ResponseLogger(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        headers = (data.get("proxy_server_request") or {}).get("headers") or {}
        headers = {key.lower(): value for key, value in headers.items()}
        metadata = data.get("metadata") or {}
        data["metadata"] = metadata
        metadata["gateway_id"] = label(headers.get("x-correlation-id")) or str(uuid4())
        metadata["gateway_app"] = (
            label(headers.get("x-application-name"))
            or label(getattr(user_api_key_dict, "key_alias", None))
            or "unknown"
        )
        if os.getenv("LOG_LLM_REQUEST", "").lower() == "true" and "messages" in data:
            emit("llm_request", **context(metadata), messages=data["messages"])
        return data

    async def async_post_call_response_headers_hook(
        self, data, user_api_key_dict, response, request_headers=None, litellm_call_info=None
    ):
        correlation_id = label((data.get("metadata") or {}).get("gateway_id"))
        return {"X-Correlation-ID": correlation_id} if correlation_id else {}

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        if os.getenv("LOG_LLM_RESPONSE", "").lower() == "true":
            if hasattr(response, "model_dump"):
                response = response.model_dump(mode="json")
            if isinstance(response, dict) and "choices" in response:
                emit("llm_response", **context(data.get("metadata") or {}), choices=response["choices"])
        return None

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._log("success", kwargs, response_obj, start_time, end_time)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._log("failure", kwargs, response_obj, start_time, end_time)

    @staticmethod
    def _log(status, kwargs, response, start, end):
        params = kwargs.get("litellm_params") or {}
        metadata = params.get("metadata") or kwargs.get("metadata") or {}
        standard = kwargs.get("standard_logging_object") or {}
        response = kwargs.get("complete_streaming_response") or response
        usage = getattr(response, "usage", None)
        if isinstance(response, dict):
            usage = response.get("usage")
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump()
        usage = usage or {}
        tokens = {key: usage.get(key, standard.get(key))
                  for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
        latency = None
        if start is not None and end is not None:
            duration = end - start
            seconds = duration.total_seconds() if hasattr(duration, "total_seconds") else duration
            latency = round(seconds * 1000, 2)
        error = kwargs.get("exception")
        cost = kwargs.get("response_cost")
        emit(
            "llm_completion",
            **context(metadata, kwargs.get("litellm_call_id")),
            status=status,
            model=kwargs.get("model") or standard.get("model"),
            model_alias=metadata.get("model_group") or standard.get("model_group"),
            provider=params.get("custom_llm_provider") or standard.get("custom_llm_provider"),
            latency_ms=latency,
            usage=tokens,
            cost_usd=cost if cost is not None else standard.get("response_cost"),
            error_type=type(error).__name__ if status == "failure" and error is not None else None,
            status_code=getattr(error, "status_code", None),
        )


response_logger = ResponseLogger()
