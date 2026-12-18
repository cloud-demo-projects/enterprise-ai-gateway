#!/usr/bin/env python3
"""Check LiteLLM readiness, unauthenticated rejection, and an optional client key."""

import argparse
import os
import sys
import urllib.error
import urllib.request


def request(base_url: str, path: str, token: str | None = None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base_url + path, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4000")
    args = parser.parse_args()
    base_url = args.url.rstrip("/")

    checks = [
        ("readiness", "/health/readiness", None, 200),
        ("missing-key rejection", "/v1/models", None, 401),
        ("invalid-key rejection", "/v1/models", "sk-invalid-smoke-test-key", 401),
    ]
    virtual_key = os.environ.get("LITELLM_VIRTUAL_KEY")
    if virtual_key:
        checks.append(("virtual-key authentication", "/v1/models", virtual_key, 200))

    failed = False
    for label, path, token, expected in checks:
        try:
            status, body = request(base_url, path, token)
        except Exception as error:  # noqa: BLE001 - report the failing endpoint.
            print(f"FAIL {label}: {error}")
            failed = True
            continue
        if status != expected:
            detail = body.decode("utf-8", errors="replace")[:300]
            print(f"FAIL {label}: expected HTTP {expected}, got {status}: {detail}")
            failed = True
        else:
            print(f"PASS {label}: HTTP {status}")

    if failed:
        return 1
    print("Smoke checks passed.")
    if not virtual_key:
        print("Set LITELLM_VIRTUAL_KEY to additionally verify a generated client key.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
