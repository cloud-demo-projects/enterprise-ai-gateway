"""Request correlation and shared structured event helpers."""

import json
import logging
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


class RequestContext(CustomLogger):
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
        return data

    async def async_post_call_response_headers_hook(
        self, data, user_api_key_dict, response, request_headers=None, litellm_call_info=None
    ):
        correlation_id = label((data.get("metadata") or {}).get("gateway_id"))
        return {"X-Correlation-ID": correlation_id} if correlation_id else {}


request_context = RequestContext()
