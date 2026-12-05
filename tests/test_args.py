"""Argument parsing, including --help."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from grok_commit.cli import parse_args


class ParseArgsTest(unittest.TestCase):
    def test_default_is_commit_message(self) -> None:
        args = parse_args([])
        self.assertEqual(args.command, "message")
        self.assertEqual(args.question_text, "")
        self.assertFalse(args.staged)
        self.assertFalse(args.unstaged)
        self.assertIsNone(args.file)
        self.assertEqual(args.model, "grok-4.7")

    def test_staged_message_and_model(self) -> None:
        args = parse_args(["--model", "grok-4.5", "--staged", "message"])
        self.assertEqual(args.command, "message")
        self.assertTrue(args.staged)
        self.assertEqual(args.model, "grok-4.5")

    def test_explain_file(self) -> None:
        args = parse_args(["explain", "--file", "src/app.py"])
        self.assertEqual(args.command, "explain")
        self.assertEqual(args.file, "src/app.py")

    def test_ask_joins_question_words(self) -> None:
        args = parse_args(["ask", "what", "changed?"])
        self.assertEqual(args.command, "ask")
        self.assertEqual(args.question_text, "what changed?")

    def test_ask_requires_a_question(self) -> None:
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            parse_args(["ask"])
        self.assertEqual(caught.exception.code, 2)

    def test_message_rejects_extra_words_and_file(self) -> None:
        with self.assertRaises(SystemExit) as extra, redirect_stderr(io.StringIO()):
            parse_args(["message", "why"])
        self.assertEqual(extra.exception.code, 2)
        with self.assertRaises(SystemExit) as file_flag, redirect_stderr(io.StringIO()):
            parse_args(["message", "--file", "a.py"])
        self.assertEqual(file_flag.exception.code, 2)

    def test_staged_and_unstaged_conflict(self) -> None:
        stderr = io.StringIO()
        with self.assertRaises(SystemExit) as caught, redirect_stderr(stderr):
            parse_args(["--staged", "--unstaged"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("not allowed", stderr.getvalue())

    def test_explain_file_rejects_diff_flags(self) -> None:
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            parse_args(["explain", "--file", "a.py", "--staged"])
        self.assertEqual(caught.exception.code, 2)

    def test_timeout_must_be_positive(self) -> None:
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            parse_args(["--timeout", "0"])
        self.assertEqual(caught.exception.code, 2)

    def test_help_exits_zero_and_states_it_does_not_commit(self) -> None:
        stdout = io.StringIO()
        with self.assertRaises(SystemExit) as caught, redirect_stdout(stdout):
            parse_args(["--help"])
        self.assertEqual(caught.exception.code, 0)
        text = stdout.getvalue()
        self.assertIn("does not run git commit", text)
        self.assertIn("XAI_API_KEY", text)
        self.assertIn("grok-4.7", text)
        self.assertIn("explain", text)
        self.assertIn("ask", text)


if __name__ == "__main__":
    unittest.main()
