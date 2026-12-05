"""Build the Responses API `input` messages. No network and no git."""

from __future__ import annotations

from grok_commit.constants import MAX_CONTEXT_CHARS
from grok_commit.textutil import bound_text

COMMIT_TYPES = (
    "feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert"
)

_NO_GIT_COMMIT = "Do not run git, and do not tell the user to run git commit."


def build_commit_messages(diff: str, label: str) -> list[dict[str, str]]:
    """Messages that ask for one Conventional Commits message."""
    system = (
        "You write one git commit message in Conventional Commits form and nothing else.\n"
        "The subject line is: type(optional-scope): summary\n"
        f"Choose type from: {COMMIT_TYPES}.\n"
        "The summary is an imperative phrase of at most 72 characters.\n"
        "Put a blank line between the subject and the body. Omit the body when the subject is enough.\n"
        "Add a BREAKING CHANGE footer only when the diff breaks existing behavior.\n"
        "Base every statement on the diff. Do not mention files that are not in it.\n"
        "Do not wrap the message in markdown fences or quotes.\n"
        f"{_NO_GIT_COMMIT}"
    )
    user = f"Write the commit message for these {label}.\n\n{bound_text(diff, MAX_CONTEXT_CHARS)}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_explain_diff_messages(diff: str, label: str) -> list[dict[str, str]]:
    """Messages that ask for a plain-language explanation of a diff."""
    system = (
        "You explain source changes in plain language for the developer who wrote them.\n"
        "Say what changed, what behavior is different, and any risk visible in the text.\n"
        "Be concise and specific. Use only the text given to you.\n"
        f"{_NO_GIT_COMMIT}"
    )
    user = f"Explain these {label}.\n\n{bound_text(diff, MAX_CONTEXT_CHARS)}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_explain_file_messages(path: str, text: str) -> list[dict[str, str]]:
    """Messages that ask for a plain-language explanation of one file."""
    system = (
        "You explain a source file in plain language for the developer reading it.\n"
        "Say what the file is for, how the important pieces fit, and any risk visible in the text.\n"
        "Be concise and specific. Use only the file text given to you.\n"
        f"{_NO_GIT_COMMIT}"
    )
    user = f"Explain this file: {path}\n\n{bound_text(text, MAX_CONTEXT_CHARS)}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_ask_messages(
    question: str,
    *,
    context: str,
    label: str,
    file_path: str | None = None,
    file_text: str | None = None,
) -> list[dict[str, str]]:
    """Messages that ask one question about the working tree."""
    system = (
        "You answer one question about a git working tree.\n"
        "Use only the diff, file text, and status in the user message.\n"
        "If that context does not contain the answer, say what is missing.\n"
        "Be concise.\n"
        f"{_NO_GIT_COMMIT}"
    )
    parts = [
        f"Question: {question}",
        f"Context ({label}):",
        bound_text(context, MAX_CONTEXT_CHARS),
    ]
    if file_path is not None and file_text is not None:
        parts.append(f"File: {file_path}")
        parts.append(bound_text(file_text, MAX_CONTEXT_CHARS))
    user = "\n\n".join(parts)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
