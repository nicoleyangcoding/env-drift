"""Read the variable names a .env.example file documents, and check its values look like placeholders."""

from __future__ import annotations

import math
import re
from collections.abc import Container
from pathlib import Path

CANDIDATES = (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env", ".env.defaults")
_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_OPTIONAL = re.compile(r"#\s*env-drift:\s*optional\b", re.IGNORECASE)
_DIRECTIVE = re.compile(r"env-drift:\s*\w+", re.IGNORECASE)
_KEYS = (
    (re.compile(r"\b[sr]k_live_[0-9A-Za-z]{10,}"), "a Stripe live key"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "an AWS access key"),
    (re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{22,})"), "a GitHub token"),
    (re.compile(r"\bglpat-[0-9A-Za-z_-]{20,}"), "a GitLab token"),
    (re.compile(r"\bxox[abprs]-[0-9A-Za-z-]{10,}"), "a Slack token"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), "a Google API key"),
    (re.compile(r"\bsk-[0-9A-Za-z_-]{32,}"), "an sk- API key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
)
# Test keys and publishable keys are meant to be shared.
_SHAREABLE = re.compile(r"\b(?:[sr]k_test_|pk_(?:test|live)_)")
_TOKEN = re.compile(r"[A-Za-z0-9+/=_.-]{32,}")
_PLACEHOLDER = re.compile(
    r"example|your|change|placeholder|dummy|fake|sample|replace|xxxx|\.\.\.|[<>{}]", re.IGNORECASE
)


def find(root: Path) -> Path | None:
    for name in CANDIDATES:
        if (root / name).is_file():
            return root / name
    return None


def parse(text: str) -> dict[str, int]:
    """Each documented name and the line it's on. Commented-out lines don't count."""
    names: dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        match = _LINE.match(line)
        if match:
            names.setdefault(match.group(1), number)
    return names


def optional(text: str) -> set[str]:
    """Names marked `# env-drift: optional`, which are fine to leave unused."""
    return {
        match.group(1)
        for line in text.splitlines()
        if (match := _LINE.match(line)) and _OPTIONAL.search(line, match.end())
    }


def descriptions(text: str) -> dict[str, str]:
    """What the file says about each name: the comment lines right above it, or a comment after the value."""
    lines = text.splitlines()
    found: dict[str, str] = {}
    for index, line in enumerate(lines):
        match = _LINE.match(line)
        if not match or match.group(1) in found:
            continue
        above = []
        for previous in reversed(lines[:index]):
            comment = previous.strip()
            if not comment.startswith("#") or _LINE.match(comment.lstrip("# ")):
                break
            above.append(comment.lstrip("#").strip())
        # The "used in" lines --fix writes say what the table already shows.
        parts = [part for part in reversed(above) if part and not part.startswith("used in ")]
        if not parts:
            parts = [_comment(line[match.end() :])]
        description = " ".join(_DIRECTIVE.sub("", part).strip() for part in parts).strip()
        if description:
            found[match.group(1)] = description
    return found


def _comment(rest: str) -> str:
    rest = rest.strip()
    quote = rest[:1]
    if quote in ("'", '"', "`"):
        end = rest.find(quote, 1)
        if end < 0:
            return ""
        rest = rest[end + 1 :].strip()
        return rest[1:] if rest.startswith("#") else ""
    parts = re.split(r"(?:^|\s+)#", rest, maxsplit=1)
    return parts[1] if len(parts) > 1 else ""


def repeated(text: str) -> list[list[tuple[str, int]]]:
    """Entries that appear more than once, or whose names differ only by case, with their lines."""
    groups: dict[str, list[tuple[str, int]]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        match = _LINE.match(line)
        if match:
            groups.setdefault(match.group(1).upper(), []).append((match.group(1), number))
    return [group for group in groups.values() if len(group) > 1]


def secrets(text: str) -> list[tuple[str, int, str]]:
    """Entries whose value looks like a real key or token rather than a placeholder, and why."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = _LINE.match(line)
        if not match:
            continue
        value = _value(line[match.end() :])
        if not value or _PLACEHOLDER.search(value) or _SHAREABLE.search(value):
            continue
        reason = next((label for pattern, label in _KEYS if pattern.search(value)), None)
        if reason is None and _random(value):
            reason = "a long random string"
        if reason:
            found.append((match.group(1), number, reason))
    return found


def _value(rest: str) -> str:
    rest = rest.strip()
    quote = rest[:1]
    if quote in ("'", '"', "`"):
        end = rest.find(quote, 1)
        return rest[1:end] if end > 0 else rest[1:]
    return re.split(r"\s+#", rest, maxsplit=1)[0].strip()


def _random(value: str) -> bool:
    if not _TOKEN.fullmatch(value) or not re.search(r"\d", value) or not re.search(r"[A-Za-z]", value):
        return False
    hex_only = re.fullmatch(r"[0-9a-fA-F]+", value)
    # Readable placeholders like dev_secret_key_123 rarely mix upper and lower case.
    if not hex_only and not (re.search(r"[a-z]", value) and re.search(r"[A-Z]", value)):
        return False
    counts = [value.count(char) / len(value) for char in set(value)]
    entropy = -sum(p * math.log2(p) for p in counts)
    # Hex has only 16 symbols, so it can't score as high as mixed-case text.
    return entropy >= (3.0 if hex_only else 4.0)


def comment_out(text: str, names: Container[str]) -> str:
    """Turn every entry for the given names into a comment, including values that span lines."""
    lines = text.splitlines(keepends=True)
    index = 0
    while index < len(lines):
        match = _LINE.match(lines[index])
        if not match:
            index += 1
            continue
        end = _entry_end(lines, index, match.end())
        if match.group(1) in names:
            lines[index:end] = [f"# {line}" for line in lines[index:end]]
        index = end
    return "".join(lines)


def _entry_end(lines: list[str], start: int, value_at: int) -> int:
    """The index just past an entry, which is more than one line on when a quoted value stays open."""
    value = lines[start][value_at:].strip()
    quote = value[:1]
    if quote in ("'", '"', "`") and quote not in value[1:]:
        for index in range(start + 1, len(lines)):
            if quote in lines[index]:
                return index + 1
    return start + 1


def add(text: str, missing: dict[str, list[str]]) -> str:
    """Append empty entries for missing names, each under a comment saying which files read it."""
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = [""] if text.strip() else []
    for name, files in missing.items():
        shown = ", ".join(files[:3]) + (f" (+{len(files) - 3} more)" if len(files) > 3 else "")
        # On its own line: some tools read "X=  # comment" as a value.
        lines += [f"# used in {shown}", f"{name}="]
    if text and not text.endswith("\n"):
        text += eol
    return text + "".join(line + eol for line in lines)
