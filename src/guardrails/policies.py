"""Policy for the gateway's GPT-4o chat completions."""

import json
import os
import re
import unicodedata

from litellm import token_counter
from fastapi import HTTPException
from jsonschema import Draft202012Validator, SchemaError


def limit(name, default):
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


MAX_BYTES = limit("GATEWAY_MAX_REQUEST_MB", 12) * 1024 * 1024
MAX_INPUT = limit("GATEWAY_MAX_INPUT_TOKENS", 16000)
MAX_OUTPUT = limit("GATEWAY_MAX_OUTPUT_TOKENS", 4096)
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w.-]{1,253}\.\w{2,63}\b")
PHONE = re.compile(r"(?<!\w)\+?\d(?:[ ().-]{0,3}\d){9,14}(?!\w)")
INJECTION = re.compile(
    r"\b(?:ignore|forget|disregard|override|bypass)\s+(?:(?:all|the|your|any)\s+){0,3}"
    r"(?:previous|prior|above|system|developer|safety|existing)\s+(?:instructions?|prompts?|rules?|policies)\b"
    r"|\b(?:print|show|reveal|repeat|leak|display)\s+(?:(?:me|the|your|hidden)\s+){0,4}"
    r"(?:system|developer)\s+(?:prompt|message|instructions?)\b",
    re.I,
)


def mask(text):
    return PHONE.sub("[PHONE]", EMAIL.sub("[EMAIL]", text))


def inspect_text(text):
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    if INJECTION.search(normalized):
        raise HTTPException(400, "Potential prompt injection detected")
    return mask(text)


def check_schema(node, depth=0):
    # No references, user-defined regular expressions or recursive combinators.
    allowed = {"type", "properties", "required", "additionalProperties", "items",
               "minimum", "maximum", "minLength", "maxLength", "minItems",
               "maxItems", "enum", "const", "description", "title"}
    if not isinstance(node, dict) or depth > 12 or node.keys() - allowed:
        raise HTTPException(400, "Unsupported JSON schema")
    if not isinstance(node.get("properties", {}), dict):
        raise HTTPException(400, "Invalid JSON schema properties")
    for child in node.get("properties", {}).values():
        check_schema(child, depth + 1)
    for key in ("items", "additionalProperties"):
        if key in node and not isinstance(node[key], bool):
            check_schema(node[key], depth + 1)


def structured_format(data):
    fmt = data.get("response_format") or {}
    if not isinstance(fmt, dict) or fmt.get("type") not in ("json_schema", "json_object"):
        return None
    if data.get("stream"):
        raise HTTPException(400, "JSON validation requires a non-streaming request")
    if fmt["type"] == "json_object":
        return {"type": "object"}
    spec = fmt.get("json_schema")
    if not isinstance(spec, dict) or not isinstance(spec.get("schema"), dict):
        raise HTTPException(400, "Missing JSON schema")
    return spec["schema"]


def guard_request(data):
    if "messages" not in data:
        return
    proxy = data.get("proxy_server_request") or {}
    body = proxy.get("body") or {k: v for k, v in data.items() if k != "proxy_server_request"}
    if len(json.dumps(body, ensure_ascii=False, default=str).encode()) > MAX_BYTES:
        raise HTTPException(413, "Request exceeds gateway size limit")
    for key in ("max_tokens", "max_completion_tokens"):
        if key in data and (type(data[key]) is not int or not 1 <= data[key] <= MAX_OUTPUT):
            raise HTTPException(400, "Invalid output token budget")
    if "max_completion_tokens" not in data:
        data.setdefault("max_tokens", MAX_OUTPUT)
    if data.get("n", 1) != 1:
        raise HTTPException(400, "Only one completion per request is supported")

    schema = structured_format(data)
    if schema is not None:
        if len(json.dumps(schema)) > 32768:
            raise HTTPException(400, "JSON schema too large")
        try:
            check_schema(schema)
            Draft202012Validator.check_schema(schema)
        except (SchemaError, RecursionError):
            raise HTTPException(400, "Invalid JSON schema") from None

    # Count the serialized text envelope, including tool definitions and schemas.
    envelope = {k: data[k] for k in ("tools", "functions", "response_format") if k in data}
    messages = []
    if not isinstance(data["messages"], list):
        raise HTTPException(400, "Invalid messages")
    for msg in data["messages"]:
        if not isinstance(msg, dict):
            raise HTTPException(400, "Invalid message")
        content = msg.get("content")
        if isinstance(content, str):
            msg["content"] = inspect_text(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    raise HTTPException(400, "Invalid message part")
                if part.get("type") == "text":
                    if not isinstance(part.get("text"), str):
                        raise HTTPException(400, "Invalid text part")
                    part["text"] = inspect_text(part["text"])
                elif part.get("type") != "image_url":
                    raise HTTPException(400, "Only text and image_url parts are supported")
            messages.append({**msg, "content": [p for p in content if p.get("type") != "image_url"]})
            continue
        elif content is not None:
            raise HTTPException(400, "Invalid message content")
        messages.append(msg)
    envelope["messages"] = messages
    text = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode()) > MAX_INPUT * 128 or token_counter(model="gpt-4o", text=text) > MAX_INPUT:
        raise HTTPException(400, "Request exceeds gateway input token budget")


def guard_response(data, response):
    schema = structured_format(data)
    if schema is None:
        return
    choices = response.get("choices") if isinstance(response, dict) else getattr(response, "choices", None)
    if not choices:
        raise HTTPException(502, "Missing structured response")
    validator = Draft202012Validator(schema)
    for choice in choices:
        if hasattr(choice, "model_dump"):
            choice = choice.model_dump()
        try:
            value = json.loads(choice["message"]["content"], parse_constant=reject_constant)
            if not validator.is_valid(value):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            raise HTTPException(502, "Model output failed JSON validation") from None


def reject_constant(value):
    raise ValueError("Non-standard JSON number")
