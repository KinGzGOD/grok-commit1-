"""Read-only git access. This module never runs git commit."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from grok_commit.constants import MAX_CONTEXT_CHARS
from grok_commit.errors import GrokCommitError
from grok_commit.textutil import bound_text, is_secret_path

# git subcommands that would change the repository. Hard-rejected.
FORBIDDEN_GIT = frozenset(
    {
        "commit",
        "add",
        "push",
        "reset",
        "rebase",
        "merge",
        "checkout",
        "switch",
        "clean",
        "stash",
        "am",
        "apply",
        "cherry-pick",
        "restore",
        "rm",
        "mv",
    }
)

# Pathspecs that drop secret files from tracked diffs.
_EXCLUDES = [
    ":(exclude).env",
    ":(exclude,glob).env.local",
    ":(exclude,glob).env.production",
    ":(exclude,glob).env.development",
    ":(exclude,glob).env.test",
    ":(exclude,glob)*.pem",
    ":(exclude,glob)*.key",
    ":(exclude,glob)*.p12",
    ":(exclude,glob)*.pfx",
    ":(exclude,glob)id_rsa",
    ":(exclude,glob)id_ed25519",
    ":(exclude,glob)credentials.json",
]


@dataclass
class ChangeSet:
    """A diff that is safe to send, plus names that were left out."""

    label: str
    text: str
    skipped: tuple[str, ...] = ()
    also_has_worktree: bool = False

    def sendable(self) -> str:
        body = self.text.strip()
        if self.skipped:
            note = "# Left out (secret or binary, contents not sent): " + ", ".join(self.skipped)
            body = f"{body}\n\n{note}".strip() if body else note
        return body


class Repository:
    """A git work tree, addressed only with read commands."""

    def __init__(self, root: str, cwd: str):
        self.root = str(Path(root).resolve())
        self.cwd = str(Path(cwd).resolve())

    @classmethod
    def discover(cls, cwd: str | None = None) -> Repository:
        start = os.fspath(cwd or os.getcwd())
        try:
            root = _git(["rev-parse", "--show-toplevel"], start).strip()
        except GrokCommitError as exc:
            raise GrokCommitError(
                "Not a git repository. Run grok-commit inside a repository."
            ) from exc
        if not root:
            raise GrokCommitError("Not a git repository. Run grok-commit inside a repository.")
        return cls(root, start)

    def changes(self, *, staged: bool, unstaged: bool) -> ChangeSet:
        """Select the diff.

        Default: staged changes when the index is dirty, otherwise the
        unstaged tracked diff plus non-secret untracked files.
        """
        if staged and unstaged:
            raise GrokCommitError("Use either --staged or --unstaged, not both.")
        if staged:
            return ChangeSet("staged changes", self._diff_staged(), self._secret_names(cached=True))
        if unstaged:
            text, skipped = self._worktree()
            return ChangeSet("unstaged changes", text, _merge_names(skipped, self._secret_names(cached=False)))
        staged_text = self._diff_staged()
        worktree, skipped = self._worktree()
        if staged_text.strip():
            return ChangeSet(
                "staged changes",
                staged_text,
                self._secret_names(cached=True),
                also_has_worktree=bool(worktree.strip() or skipped),
            )
        return ChangeSet(
            "working tree changes",
            worktree,
            _merge_names(skipped, self._secret_names(cached=False)),
        )

    def read_file(self, raw_path: str) -> tuple[str, str]:
        """Return (repo-relative path, text) for a file inside this repository."""
        path = Path(raw_path)
        if not path.is_absolute():
            path = Path(self.cwd) / path
        path = path.resolve()
        root = Path(self.root)
        if path != root and root not in path.parents:
            raise GrokCommitError(f"{raw_path} is outside the repository.")
        if not path.is_file():
            raise GrokCommitError(f"Not a file: {raw_path}")
        relative = path.relative_to(root).as_posix()
        if is_secret_path(relative):
            raise GrokCommitError(f"Refusing to send {relative} because it looks like a secret.")
        data = _read_capped(path)
        if b"\0" in data[:8192]:
            raise GrokCommitError(f"{relative} looks like a binary file.")
        text = data.decode("utf-8", "replace")
        return relative, bound_text(text, MAX_CONTEXT_CHARS)

    def _diff_staged(self) -> str:
        return _git(["diff", "--cached", "--no-color", "--no-ext-diff", "--", ".", *_EXCLUDES], self.root)

    def _secret_names(self, *, cached: bool) -> tuple[str, ...]:
        args = ["diff", "--name-only", "-z"]
        if cached:
            args.insert(1, "--cached")
        blob = _git_bytes(args, self.root)
        names: list[str] = []
        for part in blob.split(b"\0"):
            if not part:
                continue
            path = part.decode("utf-8", "surrogateescape")
            if is_secret_path(path):
                names.append(path)
        return tuple(names)

    def _diff_unstaged(self) -> str:
        return _git(["diff", "--no-color", "--no-ext-diff", "--", ".", *_EXCLUDES], self.root)

    def _worktree(self) -> tuple[str, tuple[str, ...]]:
        parts: list[str] = []
        unstaged = self._diff_unstaged().strip()
        if unstaged:
            parts.append(unstaged)
        files, skipped = self._untracked()
        parts.extend(files)
        text = "\n\n".join(parts)
        if text:
            text += "\n"
        return text, tuple(skipped)

    def _untracked(self) -> tuple[list[str], list[str]]:
        blob = _git_bytes(["status", "--porcelain=v1", "-z", "-uall"], self.root)
        diffs: list[str] = []
        skipped: list[str] = []
        for path in untracked_paths(blob):
            if is_secret_path(path):
                skipped.append(path)
                continue
            full = Path(self.root) / path
            if not full.is_file():
                continue
            data = _read_capped(full)
            if b"\0" in data[:8192]:
                skipped.append(path)
                continue
            text = bound_text(data.decode("utf-8", "replace"), MAX_CONTEXT_CHARS)
            diffs.append(_untracked_diff(path, text))
        return diffs, skipped


def untracked_paths(blob: bytes) -> list[str]:
    """Parse `git status --porcelain=v1 -z` and return untracked paths.

    Rename and copy records carry a second NUL-terminated path. That path is
    the original name and is not an untracked file.
    """
    parts = blob.split(b"\0")
    paths: list[str] = []
    index = 0
    while index < len(parts):
        entry = parts[index]
        if not entry:
            break
        index += 1
        if len(entry) < 4 or entry[2:3] != b" ":
            continue
        status = entry[:2]
        path = entry[3:].decode("utf-8", "surrogateescape")
        if b"R" in status or b"C" in status:
            index += 1
        if status == b"??":
            paths.append(path)
    return paths


def _untracked_diff(path: str, text: str) -> str:
    lines = text.splitlines()
    body = "".join(f"+{line}\n" for line in lines)
    count = len(lines)
    return (
        f"diff --git a/{path} b/{path}\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        f"+++ b/{path}\n"
        f"@@ -0,0 +1,{count} @@\n"
        f"{body}"
    )


def _read_capped(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(MAX_CONTEXT_CHARS + 1)


def _merge_names(left: list[str] | tuple[str, ...], right: tuple[str, ...]) -> tuple[str, ...]:
    seen: list[str] = []
    for name in (*left, *right):
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def _git(args: list[str], cwd: str) -> str:
    return _git_bytes(args, cwd).decode("utf-8", "replace")


def _git_bytes(args: list[str], cwd: str) -> bytes:
    if not args or args[0] in FORBIDDEN_GIT:
        raise GrokCommitError("Refusing to run a git command that changes the repository.")
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=cwd,
            check=False,
            capture_output=True,
        )
    except FileNotFoundError as exc:
        raise GrokCommitError("git is not installed or not on PATH.") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise GrokCommitError(detail or f"git {args[0]} failed ({completed.returncode})")
    return completed.stdout
