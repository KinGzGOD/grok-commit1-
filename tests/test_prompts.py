"""Prompt construction. These tests do not call the API."""

from __future__ import annotations

import unittest

from grok_commit.constants import MAX_CONTEXT_CHARS
from grok_commit.prompts import (
    COMMIT_TYPES,
    build_ask_messages,
    build_commit_messages,
    build_explain_diff_messages,
    build_explain_file_messages,
)
from grok_commit.textutil import bound_text, is_secret_path, strip_fences


class PromptTest(unittest.TestCase):
    def test_commit_prompt_includes_diff_and_conventional_commits_rules(self) -> None:
        messages = build_commit_messages("diff --git a/app.py\n+print('hi')\n", "staged changes")
        self.assertEqual([item["role"] for item in messages], ["system", "user"])
        system = messages[0]["content"]
        user = messages[1]["content"]
        self.assertIn("Conventional Commits", system)
        self.assertIn(COMMIT_TYPES, system)
        self.assertIn("BREAKING CHANGE", system)
        self.assertIn("do not tell the user to run git commit", system)
        self.assertIn("staged changes", user)
        self.assertIn("print('hi')", user)

    def test_commit_prompt_truncates_long_diffs(self) -> None:
        diff = "MARKER" + ("y" * (MAX_CONTEXT_CHARS + 50))
        user = build_commit_messages(diff, "working tree changes")[1]["content"]
        self.assertIn("MARKER", user)
        self.assertIn("[truncated]", user)
        self.assertLess(len(user), MAX_CONTEXT_CHARS + 400)

    def test_explain_diff_and_file_are_plain_language(self) -> None:
        diff_messages = build_explain_diff_messages("UNIQUE_DIFF", "unstaged changes")
        self.assertIn("plain language", diff_messages[0]["content"])
        self.assertIn("UNIQUE_DIFF", diff_messages[1]["content"])
        self.assertIn("unstaged changes", diff_messages[1]["content"])

        file_messages = build_explain_file_messages("src/app.py", "def run():\n    return 1\n")
        self.assertIn("plain language", file_messages[0]["content"])
        self.assertIn("src/app.py", file_messages[1]["content"])
        self.assertIn("def run()", file_messages[1]["content"])
        self.assertIn("do not tell the user to run git commit", file_messages[0]["content"])

    def test_ask_prompt_keeps_the_question_and_optional_file(self) -> None:
        messages = build_ask_messages(
            "Why did the parser change?",
            context="diff --git a/cli.py\n+args\n",
            label="staged changes",
            file_path="cli.py",
            file_text="def parse():\n    pass\n",
        )
        user = messages[1]["content"]
        self.assertIn("Question: Why did the parser change?", user)
        self.assertIn("staged changes", user)
        self.assertIn("def parse()", user)
        self.assertIn("do not tell the user to run git commit", messages[0]["content"])

    def test_bound_text_and_fences(self) -> None:
        self.assertEqual(bound_text("abc", 3), "abc")
        self.assertEqual(bound_text("abcd", 3), "abc\n\n[truncated]\n")
        self.assertEqual(strip_fences("```\nfeat: add\n```"), "feat: add")
        self.assertEqual(strip_fences("feat: add"), "feat: add")

    def test_secret_paths(self) -> None:
        self.assertTrue(is_secret_path(".env"))
        self.assertTrue(is_secret_path("config/.env.local"))
        self.assertTrue(is_secret_path("keys/id_rsa"))
        self.assertTrue(is_secret_path("cert.pem"))
        self.assertFalse(is_secret_path(".env.example"))
        self.assertFalse(is_secret_path("src/app.py"))


if __name__ == "__main__":
    unittest.main()
