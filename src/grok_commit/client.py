"""Call the official Grok Responses API.

POST https://api.x.ai/v1/responses
Authorization: Bearer $XAI_API_KEY

See https://docs.x.ai/developers/quickstart and
https://docs.x.ai/developers/model-capabilities/text/generate-text
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any, Callable

from grok_commit.constants import API_URL, ENV_API_KEY, STORE_RESPONSES
from grok_commit.errors import GrokCommitError

UrlOpen = Callable[..., Any]

_MISSING_KEY = (
    "XAI_API_KEY is not set. Create a key in the xAI console "
    "(https://console.x.ai, API Keys page) and export XAI_API_KEY."
)


def load_api_key(environ: Mapping[str, str] | None = None) -> str:
    """Read the key from XAI_API_KEY. Never from a file and never from argv."""
    source = os.environ if environ is None else environ
    raw = source.get(ENV_API_KEY, "")
    key = raw.strip() if isinstance(raw, str) else ""
    if not key:
        raise GrokCommitError(_MISSING_KEY)
    return key


def create_response(
    messages: list[dict[str, str]],
    *,
    model: str,
    api_key: str,
    timeout: float,
    urlopen: UrlOpen | None = None,
) -> str:
    """Send one Responses API request and return the assistant text."""
    if not model.strip():
        raise GrokCommitError("Model name is empty.")
    body = {
        "model": model,
        "input": messages,
        "store": STORE_RESPONSES,
    }
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "grok-commit",
        },
    )
    opener = urlopen or urllib.request.urlopen
    try:
        with opener(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise GrokCommitError(_http_error(exc, api_key)) from None
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise GrokCommitError(f"Could not reach the Grok API: {reason}") from None
    return extract_output_text(_decode_payload(raw))


def extract_output_text(payload: dict[str, Any]) -> str:
    """Pull `output_text` blocks out of a Responses API payload.

    Reasoning items are ignored. The documented message shape is:

        {"type": "message", "content": [{"type": "output_text", "text": "..."}]}
    """
    error = payload.get("error")
    if error:
        raise GrokCommitError(f"Grok API error: {_error_message(error)}")
    status = payload.get("status")
    if status not in (None, "completed"):
        raise GrokCommitError(f"Grok API response status: {status}")
    parts: list[str] = []
    for item in payload.get("output") or []:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") != "output_text":
                continue
            text = block.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
    text = "\n".join(parts).strip()
    if not text:
        raise GrokCommitError("Grok API returned no output text.")
    return text


def _decode_payload(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise GrokCommitError("Grok API returned a body that is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise GrokCommitError("Grok API returned a body that is not a JSON object.")
    return payload


def _http_error(exc: urllib.error.HTTPError, api_key: str) -> str:
    detail = ""
    try:
        raw = exc.read()
    except Exception:
        raw = b""
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("error"):
            detail = _error_message(parsed["error"])
        else:
            detail = raw.decode("utf-8", "replace").strip()
    if not detail:
        detail = str(exc.reason or "").strip()
    message = f"Grok API HTTP {exc.code}: {detail}".strip()
    if api_key and api_key in message:
        message = message.replace(api_key, "[redacted]")
    return message


def _error_message(error: Any) -> str:
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
        return json.dumps(error, ensure_ascii=False)
    return str(error).strip() or "unknown error"
