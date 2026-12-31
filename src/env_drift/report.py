"""Compare what code reads with what the example file documents."""

from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass, field
from pathlib import PurePath

from . import __version__
from .scan import Use

# Set by the OS, the shell, CI or the hosting platform, so nobody puts them in .env.example.
BUILT_IN = {
    "NODE_ENV",
    "PATH",
    "HOME",
    "USER",
    "USERNAME",
    "PWD",
    "SHELL",
    "TERM",
    "LANG",
    "TZ",
    "CI",
    "HOSTNAME",
    "TMPDIR",
    "TEMP",
    "TMP",
    "APPDATA",
    "LOCALAPPDATA",
    "USERPROFILE",
    "NEXT_RUNTIME",
    # Vite fills these in on import.meta.env
    "BASE_URL",
    "MODE",
    "DEV",
    "PROD",
    "SSR",
}
BUILT_IN_PREFIXES = ("GITHUB_", "RUNNER_", "VERCEL_", "NETLIFY_", "RENDER_", "RAILWAY_", "npm_")


@dataclass
class Result:
    example: str
    missing: dict[str, list[Use]]
    unused: dict[str, int]
    documented_and_used: int
    repeated: list[list[tuple[str, int]]] = field(default_factory=list)
    secrets: list[tuple[str, int, str]] = field(default_factory=list)
    local: str = ""
    not_local: dict[str, int] = field(default_factory=dict)


def _skipped(name: str, ignore: list[str]) -> bool:
    return (
        name in BUILT_IN
        or name.startswith(BUILT_IN_PREFIXES)
        or any(fnmatch.fnmatchcase(name, pattern) for pattern in ignore)
    )


def compare(
    uses: list[Use],
    documented: dict[str, int],
    example: str,
    ignore: list[str],
    optional: set[str] | frozenset[str] = frozenset(),
    repeated: list[list[tuple[str, int]]] | None = None,
    secrets: list[tuple[str, int, str]] | None = None,
    local: tuple[str, set[str]] | None = None,
) -> Result:
    read: dict[str, list[Use]] = {}
    for use in uses:
        if not _skipped(use.name, ignore):
            read.setdefault(use.name, []).append(use)
    every_name = {use.name for use in uses}
    missing = {name: found for name, found in sorted(read.items()) if name not in documented}
    unused = {
        name: line
        for name, line in sorted(documented.items())
        if name not in every_name and name not in optional and not _skipped(name, ignore)
    }
    used = sum(1 for name in read if name in documented)
    flagged = [entry for entry in secrets or [] if not _skipped(entry[0], ignore)]
    result = Result(example, missing, unused, used, list(repeated or []), flagged)
    if local is not None:
        result.local, have = local
        # Only names the code reads: an entry nothing reads is already reported as unused.
        result.not_local = {
            name: line
            for name, line in sorted(documented.items())
            if name in read and name not in have and name not in optional
        }
    return result


def _repeat_label(group: list[tuple[str, int]]) -> tuple[str, str]:
    spellings = list(dict.fromkeys(name for name, _ in group))
    reason = f"defined {len(group)} times" if len(spellings) == 1 else "names differ only by case"
    return " / ".join(spellings), reason


def _where(uses: list[Use], limit: int = 3) -> str:
    places = list(dict.fromkeys(f"{u.file}:{u.line}" for u in uses))
    shown = ", ".join(places[:limit])
    return shown + (f" (+{len(places) - limit} more)" if len(places) > limit else "")


def _missing_by_file(result: Result) -> list[str]:
    files: dict[str, list[Use]] = {}
    for uses in result.missing.values():
        for use in uses:
            files.setdefault(use.file, []).append(use)
    out = [f"Missing from {result.example}, by the file that reads them:"]
    for file in sorted(files):
        uses = sorted(dict.fromkeys(files[file]), key=lambda use: (use.line, use.name))
        width = max(len(str(use.line)) for use in uses)
        out.append(f"  {file}")
        out += [f"    {use.line:>{width}}  {use.name}" for use in uses]
    return out + [""]


def text(result: Result, by_file: bool = False) -> str:
    out = []
    if result.missing and by_file:
        out += _missing_by_file(result)
    elif result.missing:
        width = max(map(len, result.missing))
        out.append(f"Missing from {result.example} (your code reads these):")
        out += [f"  {name:<{width}}  {_where(uses)}" for name, uses in result.missing.items()]
        out.append("")
    if result.unused:
        width = max(map(len, result.unused))
        out.append(f"Unused in {result.example} (nothing reads these):")
        out += [f"  {name:<{width}}  {result.example}:{line}" for name, line in result.unused.items()]
        out.append("")
    if result.repeated:
        labels = [_repeat_label(group) for group in result.repeated]
        width = max(len(label) for label, _ in labels)
        out.append(f"Repeated in {result.example}:")
        for group, (label, reason) in zip(result.repeated, labels):
            lines = ", ".join(str(line) for _, line in group)
            out.append(f"  {label:<{width}}  lines {lines} ({reason})")
        out.append("")
    if result.secrets:
        width = max(len(name) for name, _, _ in result.secrets)
        out.append(f"Possible real secrets in {result.example} (replace them with placeholders):")
        out += [
            f"  {name:<{width}}  line {line} (looks like {reason})" for name, line, reason in result.secrets
        ]
        out.append("")
    if result.not_local:
        width = max(map(len, result.not_local))
        out.append(f"Not set in {result.local} (your code reads these and {result.example} lists them):")
        out += [f"  {name:<{width}}  {result.example}:{line}" for name, line in result.not_local.items()]
        out.append("")
    out.append(_summary(result))
    return "\n".join(out)


def _summary(result: Result) -> str:
    problems = result.missing or result.unused or result.repeated or result.secrets
    if not problems and not result.not_local:
        good = f"All good: every variable your code reads is in {result.example}, and every entry is used."
        return good + (f" {result.local} sets all of them." if result.local else "")
    repeated = f"{len(result.repeated)} repeated, " if result.repeated else ""
    secrets = f"{len(result.secrets)} possible secrets, " if result.secrets else ""
    local = f"{len(result.not_local)} not set in {result.local}, " if result.not_local else ""
    return (
        f"{len(result.missing)} missing, {len(result.unused)} unused, {repeated}{secrets}{local}"
        f"{result.documented_and_used} documented and used."
    )


def _cell(value: str) -> str:
    return "`" + value.replace("|", "\\|") + "`"


def markdown(result: Result) -> str:
    """Tables for pasting into a pull request, issue or wiki page."""
    example = _cell(result.example)
    out = []
    if result.missing:
        out += [
            f"**Missing from {example}** (your code reads these)",
            "",
            "| Variable | Read at |",
            "| --- | --- |",
        ]
        for name, uses in result.missing.items():
            places = list(dict.fromkeys(f"{u.file}:{u.line}" for u in uses))
            out.append(f"| {_cell(name)} | {', '.join(map(_cell, places))} |")
        out.append("")
    if result.unused:
        out += [f"**Unused in {example}** (nothing reads these)", "", "| Variable | Line |", "| --- | --- |"]
        out += [f"| {_cell(name)} | {line} |" for name, line in result.unused.items()]
        out.append("")
    if result.repeated:
        out += [f"**Repeated in {example}**", "", "| Variable | Lines | Problem |", "| --- | --- | --- |"]
        for group in result.repeated:
            spellings = list(dict.fromkeys(name for name, _ in group))
            _, reason = _repeat_label(group)
            lines = ", ".join(str(line) for _, line in group)
            out.append(f"| {' / '.join(map(_cell, spellings))} | {lines} | {reason} |")
        out.append("")
    if result.secrets:
        out += [
            f"**Possible real secrets in {example}** (replace them with placeholders)",
            "",
            "| Variable | Line | Looks like |",
            "| --- | --- | --- |",
        ]
        out += [f"| {_cell(name)} | {line} | {reason} |" for name, line, reason in result.secrets]
        out.append("")
    if result.not_local:
        out += [
            f"**Not set in {_cell(result.local)}** (your code reads these)",
            "",
            f"| Variable | Line in {example} |",
            "| --- | --- |",
        ]
        out += [f"| {_cell(name)} | {line} |" for name, line in result.not_local.items()]
        out.append("")
    out.append(_summary(result))
    return "\n".join(out)


def table(
    uses: list[Use], documented: dict[str, int], described: dict[str, str], example: str, ignore: list[str]
) -> str:
    """A Markdown table of every variable, in the example file's order, for a README."""
    files: dict[str, list[str]] = {}
    for use in uses:
        files.setdefault(use.name, [])
        if use.file not in files[use.name]:
            files[use.name].append(use.file)
    undocumented = sorted(name for name in files if name not in documented and not _skipped(name, ignore))
    out = ["| Variable | Used in | Description |", "| --- | --- | --- |"]
    for name in [*sorted(documented, key=documented.__getitem__), *undocumented]:
        found = files.get(name, [])
        where = ", ".join(map(_cell, found[:3])) + (f" (+{len(found) - 3} more)" if len(found) > 3 else "")
        if name in documented:
            note = described.get(name, "").replace("|", "\\|")
        else:
            note = f"*Not in {_cell(example)} yet*"
        out.append(f"| {_cell(name)} | {where or 'nothing reads it'} | {note} |")
    return "\n".join(out)


def github(result: Result, by_file: bool = False) -> str:
    """Workflow commands, so each problem shows up on the right line of the pull request."""
    out = []
    for name, uses in result.missing.items():
        for use in uses:
            out.append(
                f"::error file={use.file},line={use.line},title=env-drift::"
                f"{name} is read here but missing from {result.example}"
            )
    for name, line in result.unused.items():
        out.append(
            f"::warning file={result.example},line={line},title=env-drift::"
            f"{name} is documented but never read"
        )
    for group in result.repeated:
        first, first_line = group[0]
        for name, line in group[1:]:
            problem = "is already defined" if name == first else f"differs only by case from {first}"
            out.append(
                f"::warning file={result.example},line={line},title=env-drift::"
                f"{name} {problem} on line {first_line}"
            )
    for name, line, reason in result.secrets:
        out.append(
            f"::warning file={result.example},line={line},title=env-drift::"
            f"The value of {name} looks like {reason}. Use a placeholder instead"
        )
    return "\n".join(out + [text(result, by_file)])


def as_json(result: Result) -> str:
    data = {
        "example": result.example,
        "missing": [
            {"name": name, "used_at": [f"{u.file}:{u.line}" for u in uses]}
            for name, uses in result.missing.items()
        ],
        "unused": [{"name": name, "line": line} for name, line in result.unused.items()],
        "repeated": [
            {
                "names": list(dict.fromkeys(name for name, _ in group)),
                "lines": [line for _, line in group],
            }
            for group in result.repeated
        ],
        "secrets": [
            {"name": name, "line": line, "looks_like": reason} for name, line, reason in result.secrets
        ],
        "documented_and_used": result.documented_and_used,
    }
    if result.local:
        data["local"] = {
            "file": result.local,
            "not_set": [{"name": name, "line": line} for name, line in result.not_local.items()],
        }
    return json.dumps(data, indent=2)


_RULES = (
    ("missing", "error", "Read in code but missing from the example file"),
    ("unused", "warning", "Documented in the example file but never read"),
    ("repeated", "warning", "Defined more than once in the example file"),
    ("secret", "warning", "Example value looks like a real secret"),
)


def sarif(result: Result, base: str = "") -> str:
    """SARIF 2.1.0 for GitHub code scanning. `base` is the checked folder relative to the repository root."""

    def finding(rule: str, message: str, file: str, line: int) -> dict:
        uri = PurePath(file).as_uri() if PurePath(file).is_absolute() else base + file
        return {
            "ruleId": rule,
            "level": next(level for rule_id, level, _ in _RULES if rule_id == rule),
            "message": {"text": message},
            "locations": [
                {"physicalLocation": {"artifactLocation": {"uri": uri}, "region": {"startLine": line}}}
            ],
        }

    results = []
    for name, uses in result.missing.items():
        for use in uses:
            message = f"{name} is read here but missing from {result.example}"
            results.append(finding("missing", message, use.file, use.line))
    for name, line in result.unused.items():
        results.append(finding("unused", f"{name} is documented but never read", result.example, line))
    for group in result.repeated:
        first, first_line = group[0]
        for name, line in group[1:]:
            problem = "is already defined" if name == first else f"differs only by case from {first}"
            message = f"{name} {problem} on line {first_line}"
            results.append(finding("repeated", message, result.example, line))
    for name, line, reason in result.secrets:
        message = f"The value of {name} looks like {reason}. Use a placeholder instead"
        results.append(finding("secret", message, result.example, line))
    rules = [
        {
            "id": rule_id,
            "shortDescription": {"text": description},
            "defaultConfiguration": {"level": level},
            "helpUri": "https://github.com/nicoleyangcoding/env-drift#readme",
        }
        for rule_id, level, description in _RULES
    ]
    driver = {
        "name": "env-drift",
        "version": __version__,
        "informationUri": "https://github.com/nicoleyangcoding/env-drift",
        "rules": rules,
    }
    log = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": driver}, "results": results}],
    }
    return json.dumps(log, indent=2)
