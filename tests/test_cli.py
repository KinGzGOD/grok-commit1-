"""CLI flow with git on disk and the Grok API mocked."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from grok_commit.cli import main
from grok_commit.constants import API_URL

SRC = Path(__file__).resolve().parents[1] / "src"


def _git(args: list[str], cwd: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init(path: str) -> None:
    _git(["init", "-q"], path)
    _git(["config", "user.email", "dev@example.com"], path)
    _git(["config", "user.name", "Dev"], path)


class _Response:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def _completed(text: str) -> dict:
    return {
        "status": "completed",
        "output": [
            {"type": "reasoning", "encrypted_content": "hidden"},
            {
                "type": "message",
                "content": [{"type": "output_text", "text": text}],
            },
        ],
    }


class CLITest(unittest.TestCase):
    def test_help_module_works_outside_a_repository(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
        result = subprocess.run(
            [sys.executable, "-m", "grok_commit", "--help"],
            cwd=tempfile.gettempdir(),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("does not run git commit", result.stdout)
        self.assertIn("grok-commit", result.stdout)

    def test_message_sends_the_prompt_and_never_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            (Path(tmp) / "app.py").write_text("print('hi')\n", encoding="utf-8")
            _git(["add", "app.py"], tmp)
            captured: dict = {}

            def opener(request, timeout=None):  # noqa: ANN001
                captured["url"] = request.full_url
                captured["auth"] = request.get_header("Authorization")
                captured["body"] = json.loads(request.data.decode())
                return _Response(_completed("```\nfeat: add greeting\n```"))

            calls: list[list[str]] = []
            real_run = subprocess.run

            def spy(*args, **kwargs):  # noqa: ANN002, ANN003
                command = list(args[0] if args else kwargs.get("args"))
                calls.append(command)
                return real_run(*args, **kwargs)

            stdout = io.StringIO()
            with mock.patch("grok_commit.repository.subprocess.run", spy), redirect_stdout(stdout):
                code = main(
                    ["--staged"],
                    environ={"XAI_API_KEY": "test-key"},
                    opener=opener,
                    cwd=tmp,
                )
            self.assertEqual(code, 0)
            self.assertEqual(stdout.getvalue(), "feat: add greeting\n")
            self.assertEqual(captured["url"], API_URL)
            self.assertEqual(captured["auth"], "Bearer test-key")
            body = captured["body"]
            self.assertEqual(body["model"], "grok-4.7")
            self.assertIs(body["store"], False)
            self.assertIn("Conventional Commits", body["input"][0]["content"])
            self.assertIn("print('hi')", body["input"][1]["content"])
            self.assertNotIn("hidden", stdout.getvalue())
            self.assertTrue(calls)
            for command in calls:
                self.assertNotIn("commit", command)
                self.assertNotIn("add", command)
                self.assertNotIn("push", command)

    def test_empty_tree_does_not_call_the_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)

            def opener(request, timeout=None):  # noqa: ANN001
                raise AssertionError("API should not be called")

            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main([], environ={"XAI_API_KEY": "test-key"}, opener=opener, cwd=tmp)
            self.assertEqual(code, 2)
            self.assertIn("No changes", stderr.getvalue())

    def test_missing_key_is_reported_for_a_real_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            (Path(tmp) / "app.py").write_text("print('hi')\n", encoding="utf-8")
            _git(["add", "app.py"], tmp)

            def opener(request, timeout=None):  # noqa: ANN001
                raise AssertionError("API should not be called")

            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(["--staged"], environ={}, opener=opener, cwd=tmp)
            self.assertEqual(code, 2)
            self.assertIn("XAI_API_KEY", stderr.getvalue())

    def test_explain_file_and_ask_use_distinct_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            (Path(tmp) / "app.py").write_text("def ready():\n    return True\n", encoding="utf-8")
            _git(["add", "app.py"], tmp)
            _git(["commit", "-q", "-m", "add app"], tmp)
            seen: list[str] = []

            def opener(request, timeout=None):  # noqa: ANN001
                body = json.loads(request.data.decode())
                seen.append(body["input"][1]["content"])
                return _Response(_completed("plain answer"))

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                explain_code = main(
                    ["explain", "--file", "app.py"],
                    environ={"XAI_API_KEY": "test-key"},
                    opener=opener,
                    cwd=tmp,
                )
                ask_code = main(
                    ["ask", "What does ready return?"],
                    environ={"XAI_API_KEY": "test-key"},
                    opener=opener,
                    cwd=tmp,
                )
            self.assertEqual(explain_code, 0)
            self.assertEqual(ask_code, 0)
            self.assertIn("def ready()", seen[0])
            self.assertIn("Explain this file: app.py", seen[0])
            self.assertIn("Question: What does ready return?", seen[1])
            self.assertIn("Working tree is clean", seen[1])
            self.assertEqual(stdout.getvalue(), "plain answer\nplain answer\n")

    def test_secret_only_change_is_not_sent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            (Path(tmp) / ".env").write_text("XAI_API_KEY=supersecretvalue\n", encoding="utf-8")
            _git(["add", ".env"], tmp)

            def opener(request, timeout=None):  # noqa: ANN001
                raise AssertionError(request.data.decode())

            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main(["--staged"], environ={"XAI_API_KEY": "test-key"}, opener=opener, cwd=tmp)
            self.assertEqual(code, 2)
            self.assertIn(".env", stderr.getvalue())
            self.assertNotIn("supersecretvalue", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
