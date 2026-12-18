"""Write successful LiteLLM responses to the gateway's stdout."""

import json
import logging

from litellm.integrations.custom_logger import CustomLogger


class ResponseLogger(CustomLogger):
    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        # A streaming callback may carry a chunk alongside the assembled response.
        response = kwargs.get("complete_streaming_response") or response_obj
        try:
            if hasattr(response, "model_dump"):
                response = response.model_dump(mode="json")
            print(json.dumps(response, indent=2, ensure_ascii=False, allow_nan=False), flush=True)
        except (TypeError, ValueError, OSError):
            logging.getLogger(__name__).warning("Could not write LiteLLM response JSON")


response_logger = ResponseLogger()
