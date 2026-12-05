"""Read-only git selection."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from grok_commit.errors import GrokCommitError
from grok_commit.repository import FORBIDDEN_GIT, Repository, untracked_paths


def _git(args: list[str], cwd: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init(path: str) -> None:
    _git(["init", "-q"], path)
    _git(["config", "user.email", "dev@example.com"], path)
    _git(["config", "user.name", "Dev"], path)


class RepositoryTest(unittest.TestCase):
    def test_status_parser_skips_rename_originals(self) -> None:
        blob = b"R  new.txt\0old.txt\0?? extra.py\0?? sub dir/new file.py\0"
        self.assertEqual(untracked_paths(blob), ["extra.py", "sub dir/new file.py"])

    def test_staged_diff_is_preferred_and_secrets_are_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            root = Path(tmp)
            (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (root / ".env").write_text("XAI_API_KEY=supersecretvalue\n", encoding="utf-8")
            _git(["add", "app.py", ".env"], tmp)
            (root / "app.py").write_text("print('hi')\nprint('later')\n", encoding="utf-8")
            repo = Repository.discover(tmp)
            staged = repo.changes(staged=False, unstaged=False)
            self.assertEqual(staged.label, "staged changes")
            self.assertTrue(staged.also_has_worktree)
            self.assertIn("print('hi')", staged.text)
            self.assertNotIn("print('later')", staged.text)
            self.assertNotIn("supersecretvalue", staged.sendable())
            self.assertIn(".env", staged.skipped)

            forced = repo.changes(staged=False, unstaged=True)
            self.assertIn("print('later')", forced.text)
            self.assertNotIn("supersecretvalue", forced.sendable())

    def test_untracked_file_is_included_and_env_is_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            root = Path(tmp)
            (root / "tracked.py").write_text("x = 1\n", encoding="utf-8")
            _git(["add", "tracked.py"], tmp)
            _git(["commit", "-q", "-m", "init"], tmp)
            (root / "new_file.py").write_text("VALUE = 2\n", encoding="utf-8")
            (root / ".env").write_text("XAI_API_KEY=supersecretvalue\n", encoding="utf-8")
            repo = Repository.discover(tmp)
            changes = repo.changes(staged=False, unstaged=False)
            self.assertEqual(changes.label, "working tree changes")
            self.assertIn("VALUE = 2", changes.text)
            self.assertIn("new_file.py", changes.text)
            self.assertNotIn("supersecretvalue", changes.sendable())
            self.assertIn(".env", changes.skipped)

    def test_refuses_secret_file_and_paths_outside_the_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            env_file = Path(tmp) / ".env"
            env_file.write_text("XAI_API_KEY=supersecretvalue\n", encoding="utf-8")
            repo = Repository.discover(tmp)
            with self.assertRaises(GrokCommitError):
                repo.read_file(".env")
            outside = Path(tmp).parent / "outside-grok-commit.txt"
            outside.write_text("nope\n", encoding="utf-8")
            try:
                with self.assertRaises(GrokCommitError):
                    repo.read_file(str(outside))
            finally:
                outside.unlink(missing_ok=True)

    def test_forbidden_git_commands_include_commit(self) -> None:
        self.assertIn("commit", FORBIDDEN_GIT)
        with tempfile.TemporaryDirectory() as tmp:
            _init(tmp)
            with self.assertRaises(GrokCommitError) as caught:
                Repository.discover(tmp)
                from grok_commit.repository import _git

                _git(["commit", "-m", "nope"], tmp)
            self.assertIn("Refusing", str(caught.exception))

    def test_not_a_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GrokCommitError) as caught:
                Repository.discover(tmp)
            self.assertIn("Not a git repository", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
