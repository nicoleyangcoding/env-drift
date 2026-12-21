"""Read the variable names a .env.example file documents."""

from __future__ import annotations

import re
from collections.abc import Container
from pathlib import Path

CANDIDATES = (".env.example", ".env.sample", ".env.template", ".env.dist", "example.env", ".env.defaults")
_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_OPTIONAL = re.compile(r"#\s*env-drift:\s*optional\b", re.IGNORECASE)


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


def repeated(text: str) -> list[list[tuple[str, int]]]:
    """Entries that appear more than once, or whose names differ only by case, with their lines."""
    groups: dict[str, list[tuple[str, int]]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        match = _LINE.match(line)
        if match:
            groups.setdefault(match.group(1).upper(), []).append((match.group(1), number))
    return [group for group in groups.values() if len(group) > 1]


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
