"""Responses API client with the network mocked."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from email.message import EmailMessage

from grok_commit.client import create_response, extract_output_text, load_api_key
from grok_commit.constants import API_URL
from grok_commit.errors import GrokCommitError


class _Response:
    def __init__(self, raw: bytes):
        self._raw = raw

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def _payload(**overrides: object) -> dict:
    body = {
        "id": "resp_test",
        "object": "response",
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": [], "encrypted_content": "do-not-print"},
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "feat: add greeting"}],
            },
        ],
    }
    body.update(overrides)
    return body


class ClientTest(unittest.TestCase):
    def test_request_uses_the_official_responses_endpoint(self) -> None:
        captured: dict = {}

        def opener(request, timeout=None):  # noqa: ANN001
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["auth"] = request.get_header("Authorization")
            captured["content_type"] = request.get_header("Content-type")
            captured["body"] = json.loads(request.data.decode())
            captured["timeout"] = timeout
            return _Response(json.dumps(_payload()).encode())

        messages = [
            {"role": "system", "content": "rules"},
            {"role": "user", "content": "diff"},
        ]
        text = create_response(
            messages,
            model="grok-4.7",
            api_key="test-key",
            timeout=12,
            urlopen=opener,
        )
        self.assertEqual(text, "feat: add greeting")
        self.assertEqual(captured["url"], API_URL)
        self.assertEqual(captured["url"], "https://api.x.ai/v1/responses")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["auth"], "Bearer test-key")
        self.assertEqual(captured["content_type"], "application/json")
        self.assertEqual(captured["timeout"], 12)
        self.assertEqual(captured["body"]["model"], "grok-4.7")
        self.assertIs(captured["body"]["store"], False)
        self.assertEqual(captured["body"]["input"], messages)
        self.assertNotIn("do-not-print", text)

    def test_missing_key_does_not_call_the_network(self) -> None:
        def opener(request, timeout=None):  # noqa: ANN001
            raise AssertionError("network was called")

        with self.assertRaises(GrokCommitError) as caught:
            load_api_key({})
        self.assertIn("XAI_API_KEY", str(caught.exception))
        with self.assertRaises(GrokCommitError):
            create_response(
                [{"role": "user", "content": "hi"}],
                model="grok-4.7",
                api_key=load_api_key({"XAI_API_KEY": "  "}),
                timeout=1,
                urlopen=opener,
            )

    def test_http_error_hides_the_api_key(self) -> None:
        secret = "super-secret-key"

        def opener(request, timeout=None):  # noqa: ANN001
            body = json.dumps({"error": {"message": f"bad key {secret}"}}).encode()
            raise urllib.error.HTTPError(
                request.full_url,
                401,
                "Unauthorized",
                EmailMessage(),
                io.BytesIO(body),
            )

        with self.assertRaises(GrokCommitError) as caught:
            create_response(
                [{"role": "user", "content": "hi"}],
                model="grok-4.7",
                api_key=secret,
                timeout=1,
                urlopen=opener,
            )
        message = str(caught.exception)
        self.assertIn("HTTP 401", message)
        self.assertNotIn(secret, message)
        self.assertIn("[redacted]", message)

    def test_failed_status_and_empty_output(self) -> None:
        with self.assertRaises(GrokCommitError) as failed:
            extract_output_text({"status": "failed", "error": {"message": "overloaded"}})
        self.assertIn("overloaded", str(failed.exception))
        with self.assertRaises(GrokCommitError):
            extract_output_text({"status": "completed", "output": [{"type": "reasoning"}]})

    def test_invalid_json(self) -> None:
        def opener(request, timeout=None):  # noqa: ANN001
            return _Response(b"not-json")

        with self.assertRaises(GrokCommitError) as caught:
            create_response(
                [{"role": "user", "content": "hi"}],
                model="grok-4.7",
                api_key="test-key",
                timeout=1,
                urlopen=opener,
            )
        self.assertIn("not valid JSON", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
