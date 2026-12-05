"""Small string helpers shared by prompts and the repository reader."""

from __future__ import annotations

from pathlib import PurePosixPath

SECRET_NAMES = frozenset({"id_rsa", "id_ed25519", "credentials.json"})
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx")


def bound_text(text: str, limit: int) -> str:
    """Keep at most `limit` characters and mark the cut."""
    if limit < 0:
        raise ValueError("limit must be >= 0")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n\n[truncated]\n"


def strip_fences(text: str) -> str:
    """Drop one wrapping markdown fence so a commit message stays plain text."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


def is_secret_path(path: str) -> bool:
    """True for env files and key material that must not be sent to the API.

    `.env.example` is allowed. It holds placeholders, not a live key.
    """
    name = PurePosixPath(path.replace("\\", "/")).name
    if name == ".env":
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if name in SECRET_NAMES:
        return True
    return name.endswith(SECRET_SUFFIXES)
