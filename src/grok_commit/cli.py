"""Command line for grok-commit. Prints text. Does not run git commit."""

from __future__ import annotations

import argparse
import sys
from typing import Mapping, Sequence

from grok_commit import __version__
from grok_commit.client import UrlOpen, create_response, load_api_key
from grok_commit.constants import DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from grok_commit.errors import GrokCommitError
from grok_commit.prompts import (
    build_ask_messages,
    build_commit_messages,
    build_explain_diff_messages,
    build_explain_file_messages,
)
from grok_commit.repository import Repository
from grok_commit.textutil import strip_fences

_DESCRIPTION = (
    "Draft a Conventional Commits message, explain a diff or a file, "
    "or ask a short question about the working tree using the Grok API. "
    "grok-commit prints text only. It does not run git commit."
)

_EPILOG = """
examples:
  grok-commit
  grok-commit --staged
  grok-commit explain
  grok-commit explain --file src/app.py
  grok-commit ask "What does this change risk?"

The default model is grok-4.7. The API key is read from XAI_API_KEY.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-commit",
        description=_DESCRIPTION,
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"grok-commit {__version__}")
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Grok model id (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        metavar="SECONDS",
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS})",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--staged",
        action="store_true",
        help="Use staged changes only (git diff --cached)",
    )
    source.add_argument(
        "--unstaged",
        action="store_true",
        help="Use unstaged changes and untracked files",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="message",
        choices=("message", "explain", "ask"),
        help="message (default), explain, or ask",
    )
    parser.add_argument(
        "question",
        nargs="*",
        help="Question words for ask",
    )
    parser.add_argument(
        "--file",
        metavar="PATH",
        help="Explain this file, or attach it to ask",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    question = " ".join(args.question).strip()
    args.question_text = question
    if args.timeout <= 0:
        parser.error("--timeout must be greater than 0")
    if args.command == "ask" and not question:
        parser.error("ask requires a question")
    if args.command != "ask" and question:
        parser.error("extra words are only valid with ask")
    if args.file and args.command == "message":
        parser.error("--file is only valid with explain or ask")
    if args.command == "explain" and args.file and (args.staged or args.unstaged):
        parser.error("--file cannot be combined with --staged or --unstaged")
    return args


def execute(
    args: argparse.Namespace,
    repo: Repository,
    *,
    environ: Mapping[str, str] | None = None,
    opener: UrlOpen | None = None,
) -> int:
    """Build a prompt from git or a file, call Grok, and print the text."""
    messages = _messages_for(args, repo)
    text = create_response(
        messages,
        model=args.model,
        api_key=load_api_key(environ),
        timeout=args.timeout,
        urlopen=opener,
    )
    if args.command == "message":
        text = strip_fences(text)
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    opener: UrlOpen | None = None,
    cwd: str | None = None,
) -> int:
    try:
        args = parse_args(argv)
        repo = Repository.discover(cwd)
        return execute(args, repo, environ=environ, opener=opener)
    except GrokCommitError as exc:
        print(f"grok-commit: {exc}", file=sys.stderr)
        return 2


def _messages_for(args: argparse.Namespace, repo: Repository) -> list[dict[str, str]]:
    file_path = None
    file_text = None
    if args.command == "ask" and args.file:
        file_path, file_text = repo.read_file(args.file)
    if args.command == "explain" and args.file:
        path, text = repo.read_file(args.file)
        return build_explain_file_messages(path, text)

    changes = repo.changes(staged=args.staged, unstaged=args.unstaged)
    if changes.also_has_worktree:
        print(
            "Using staged changes only. The working tree has more changes; "
            "pass --unstaged to use those instead.",
            file=sys.stderr,
        )
    if args.command == "message":
        if not changes.text.strip():
            if changes.skipped:
                names = ", ".join(changes.skipped)
                raise GrokCommitError(
                    f"No changes to send. Left out secret or binary files: {names}"
                )
            raise GrokCommitError(
                "No changes to summarize. Stage a file, or edit a tracked file."
            )
        return build_commit_messages(changes.sendable(), changes.label)
    if args.command == "explain":
        if not changes.text.strip():
            if changes.skipped:
                names = ", ".join(changes.skipped)
                raise GrokCommitError(
                    f"No changes to explain. Left out secret or binary files: {names}"
                )
            raise GrokCommitError("No diff to explain. Stage a file, or edit a tracked file.")
        return build_explain_diff_messages(changes.sendable(), changes.label)

    context = changes.sendable().strip() or "Working tree is clean. No diff is available."
    return build_ask_messages(
        args.question_text,
        context=context,
        label=changes.label,
        file_path=file_path,
        file_text=file_text,
    )
