"""Find the environment variables that code reads."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

NAME = r"([A-Za-z_][A-Za-z0-9_]*)"
Q = r"['\"`]"


def _compile(*patterns: str) -> list[re.Pattern[str]]:
    return [re.compile(p) for p in patterns]


# Literal reads only. Something like process.env[key] can't be resolved without running the code.
JS = _compile(
    rf"process\.env\.{NAME}",
    rf"process\.env\[\s*{Q}{NAME}{Q}\s*\]",
    rf"import\.meta\.env\.{NAME}",
    rf"Deno\.env\.get\(\s*{Q}{NAME}{Q}",
    rf"Bun\.env\.{NAME}",
)
LANGUAGES = {
    "js": JS,
    "py": _compile(rf"\b(?:environ(?:\.get|\.setdefault)?|getenv)\s*[\[(]\s*{Q}{NAME}{Q}"),
    "rb": _compile(rf"\bENV(?:\.fetch\(\s*|\[\s*){Q}{NAME}{Q}"),
    "go": _compile(rf"\bos\.(?:Getenv|LookupEnv)\(\s*\"{NAME}\""),
    "rs": _compile(rf"\b(?:env::var(?:_os)?\(|env!\(|option_env!\()\s*\"{NAME}\""),
    "php": _compile(rf"\b(?:getenv|env)\(\s*{Q}{NAME}{Q}", rf"\$_ENV\[\s*{Q}{NAME}{Q}"),
    "jvm": _compile(rf"\bSystem\.getenv\(\s*\"{NAME}\""),
    "cs": _compile(rf"\bEnvironment\.GetEnvironmentVariable\(\s*\"{NAME}\""),
    "ex": _compile(rf"\bSystem\.(?:get_env|fetch_env!?)\(\s*\"{NAME}\""),
    "swift": _compile(rf"\bProcessInfo\.processInfo\.environment\[\s*\"{NAME}\"\s*\]"),
    "dart": _compile(rf"\bPlatform\.environment\[\s*['\"]{NAME}['\"]\s*\]"),
}
SUFFIXES = {
    **dict.fromkeys(
        (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".svelte", ".astro"), "js"
    ),
    ".py": "py",
    **dict.fromkeys((".rb", ".rake", ".erb"), "rb"),
    ".go": "go",
    ".rs": "rs",
    ".php": "php",
    **dict.fromkeys((".java", ".kt", ".kts", ".scala"), "jvm"),
    ".cs": "cs",
    **dict.fromkeys((".ex", ".exs"), "ex"),
    ".swift": "swift",
    ".dart": "dart",
    **dict.fromkeys((".sh", ".bash", ".zsh"), "sh"),
}

_ENV_OBJECT = r"(?:process\.env|import\.meta\.env|Bun\.env|Deno\.env\.toObject\(\s*\))(?![\w.\[])"
# const { API_URL, TOKEN: token, DEBUG = "0" } = process.env
_DESTRUCTURE = re.compile(rf"\{{([^{{}}]*)\}}\s*=\s*{_ENV_OBJECT}")
# const env = process.env, or const env: NodeJS.ProcessEnv = process.env
_ALIAS = re.compile(rf"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;]+)?=\s*{_ENV_OBJECT}")
# pydantic-settings fills each field of a BaseSettings class from the variable of the same name.
_SETTINGS_CLASS = re.compile(r"^(\s*)class\s+\w+\s*\(([^)]*)\)\s*:")
_SETTINGS_FIELD = re.compile(rf"^{NAME}\s*:(?!=)\s*(.*)$")
_SETTINGS_ALIAS = re.compile(rf"\b(?:validation_)?alias\s*=\s*['\"]{NAME}['\"]")
_SETTINGS_PREFIX = re.compile(r"\benv_prefix\s*=\s*['\"]([A-Za-z0-9_]*)['\"]")
_IGNORE = re.compile(r"env-drift:\s*ignore\b", re.IGNORECASE)

# docker-compose.yml, compose.yaml, docker-compose.override.yml and so on.
_COMPOSE_FILE = re.compile(r"(?:docker-)?compose(?:\.[\w-]+)?\.ya?ml", re.IGNORECASE)
# ${X}, ${X:-default}, ${X?error} and $X. Compose treats $$ as a literal dollar sign.
_COMPOSE_READ = re.compile(rf"(?<!\$)(?:\$\$)*\$(?:\{{{NAME}(?=[}}:?+-])|{NAME})")
_COMPOSE_ENV_BLOCK = re.compile(r"^(\s*)environment:\s*(?:#.*)?$")
# A name with no value under environment: passes the host's variable through to the container.
_COMPOSE_PASS_THROUGH = re.compile(rf"^\s*(?:-\s*['\"]?{NAME}['\"]?|{NAME}:)\s*(?:#.*)?$")

# $X, ${X}, ${X:-default}, ${#X}. Not ${!X}, which reads the variable that X names, or \$X.
_SHELL_READ = re.compile(rf"(?<!\\)\$(?:\{{#?{NAME}(?=[}}:=?+#%/^,\[@*-])|{NAME})")
_SHELL_ASSIGN = re.compile(
    rf"(?:^|(?<=[\s;&|(]))(?:export\s+|local\s+|readonly\s+|(?:declare|typeset)\s+(?:-\w+\s+)*)?{NAME}\+?="
)
# Loop and read variables are set before anything else on their line runs.
_SHELL_LOOP = _compile(rf"\bfor\s+{NAME}\s+in\b", rf"\bread\s+(?:-\w+\s+)*{NAME}")
_HEREDOC = re.compile(r"<<-?\s*(\\?)(['\"]?)([A-Za-z_][\w-]*)\2")
# Lower-case names are almost always the script's own variables.
_SHELL_NAME = re.compile(r"[A-Z_][A-Z0-9_]*")
# Set by bash or zsh themselves.
SHELL_BUILT_IN = {
    "IFS",
    "OLDPWD",
    "RANDOM",
    "LINENO",
    "SECONDS",
    "UID",
    "EUID",
    "PPID",
    "SHLVL",
    "OSTYPE",
    "HOSTTYPE",
    "MACHTYPE",
    "REPLY",
    "OPTARG",
    "OPTIND",
    "OPTERR",
    "PIPESTATUS",
    "FUNCNAME",
    "GROUPS",
    "COLUMNS",
    "LINES",
    "LOGNAME",
    "PS1",
    "PS2",
    "PS3",
    "PS4",
    "BASH",
    "BASHPID",
}
SHELL_BUILT_IN_PREFIXES = ("BASH_", "ZSH_", "LC_")

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "vendor",
    "target",
    "coverage",
    ".turbo",
    ".cache",
}
MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class Use:
    name: str
    file: str
    line: int


def _destructured(line: str, pattern: re.Pattern[str] = _DESTRUCTURE) -> list[str]:
    names = []
    for match in pattern.finditer(line):
        for part in match.group(1).split(","):
            key = part.split(":")[0].split("=")[0].strip()
            if re.fullmatch(NAME, key):
                names.append(key)
    return names


def _alias_patterns(text: str) -> tuple[list[re.Pattern[str]], re.Pattern[str] | None]:
    """Reads through a variable that holds the whole environment, like env.X after const env = process.env."""
    aliases = sorted({re.escape(m.group(1)) for m in _ALIAS.finditer(text)})
    if not aliases:
        return [], None
    alias = rf"(?<![\w.$])(?:{'|'.join(aliases)})(?![\w$])"
    reads = _compile(rf"{alias}\.{NAME}", rf"{alias}\[\s*{Q}{NAME}{Q}\s*\]")
    return reads, re.compile(rf"\{{([^{{}}]*)\}}\s*=\s*{alias}")


def language_of(file: str) -> str | None:
    path = Path(file)
    if _COMPOSE_FILE.fullmatch(path.name):
        return "compose"
    return SUFFIXES.get(path.suffix.lower())


def _compose_uses(text: str, file: str) -> list[Use]:
    found = []
    block_indent = None
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        # List items may sit at the same indent as their environment: key.
        if block_indent is not None and indent <= block_indent:
            if indent < block_indent or not stripped.startswith("-"):
                block_indent = None
        names = [m.group(1) or m.group(2) for m in _COMPOSE_READ.finditer(line)]
        entry = _COMPOSE_PASS_THROUGH.match(line) if block_indent is not None else None
        if entry:
            names.append(entry.group(1) or entry.group(2))
        start = _COMPOSE_ENV_BLOCK.match(line)
        if start:
            block_indent = len(start.group(1))
        if not _IGNORE.search(line):
            found += [Use(name, file, number) for name in dict.fromkeys(names)]
    return found


def _shell_lines(text: str):
    """Each line with comments, single-quoted text and quoted heredocs taken out, as the shell expands it."""
    quote = None
    pending: list[tuple[str, bool]] = []
    heredoc = None
    for number, line in enumerate(text.splitlines(), start=1):
        if heredoc:
            delimiter, expands = heredoc
            if line.strip() == delimiter:
                heredoc = pending.pop(0) if pending else None
            elif expands:
                yield number, line, line
            continue
        kept = []
        i = 0
        while i < len(line):
            c = line[i]
            if quote == "'":
                quote = None if c == "'" else quote
                i += 1
                continue
            if c == "\\":
                kept.append(line[i : i + 2])
                i += 2
                continue
            if quote == '"':
                quote = None if c == '"' else quote
            elif c == "'":
                quote = "'"
                i += 1
                continue
            elif c == '"':
                quote = '"'
            elif c == "#" and (i == 0 or line[i - 1].isspace() or line[i - 1] in ";&|("):
                break
            elif line.startswith("<<<", i):
                kept.append("<<<")
                i += 3
                continue
            elif line.startswith("<<", i):
                match = _HEREDOC.match(line, i)
                if match:
                    pending.append((match.group(3), not (match.group(1) or match.group(2))))
                    i = match.end()
                    continue
            kept.append(c)
            i += 1
        if quote is None and pending:
            heredoc = pending.pop(0)
        yield number, line, "".join(kept)


def _shell_uses(text: str, file: str) -> list[Use]:
    found = []
    assigned: set[str] = set()
    for number, line, code in _shell_lines(text):
        assigned.update(m.group(1) for p in _SHELL_LOOP for m in p.finditer(code))
        if not _IGNORE.search(line):
            names = [m.group(1) or m.group(2) for m in _SHELL_READ.finditer(code)]
            found += [
                Use(name, file, number)
                for name in dict.fromkeys(names)
                if name not in assigned
                and _SHELL_NAME.fullmatch(name)
                and name not in SHELL_BUILT_IN
                and not name.startswith(SHELL_BUILT_IN_PREFIXES)
            ]
        # A script's own variable, once set, isn't read from the environment. Reads on the same line,
        # like X=${X:-default}, still count.
        assigned.update(m.group(1) for m in _SHELL_ASSIGN.finditer(code))
    return found


def _settings_uses(text: str, file: str) -> list[Use]:
    found = []
    lines = text.splitlines()
    number = 0
    while number < len(lines):
        header = _SETTINGS_CLASS.match(lines[number])
        number += 1
        if not header or not re.search(r"\bBaseSettings\b", header.group(2)):
            continue
        class_indent = len(header.group(1))
        body_indent = None
        prefix = ""
        fields = []
        while number < len(lines):
            line = lines[number]
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                number += 1
                continue
            indent = len(line) - len(line.lstrip())
            if indent <= class_indent:
                break
            number += 1
            prefix_match = _SETTINGS_PREFIX.search(line)
            if prefix_match:
                prefix = prefix_match.group(1)
            body_indent = body_indent or indent
            field = _SETTINGS_FIELD.match(stripped) if indent == body_indent else None
            if not field or field.group(1).startswith("_") or field.group(1) == "model_config":
                continue
            if field.group(2).startswith("ClassVar") or _IGNORE.search(line):
                continue
            alias = _SETTINGS_ALIAS.search(field.group(2))
            fields.append((alias.group(1) if alias else None, field.group(1), number))
        for alias, name, line_number in fields:
            found.append(Use(alias or (prefix + name).upper(), file, line_number))
    return found


def scan_text(text: str, file: str) -> list[Use]:
    language = language_of(file)
    if not language:
        return []
    if language == "compose":
        return _compose_uses(text, file)
    if language == "sh":
        return _shell_uses(text, file)
    patterns = LANGUAGES[language]
    alias_reads, alias_destructure = _alias_patterns(text) if language == "js" else ([], None)
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        if _IGNORE.search(line):
            continue
        names = [m.group(1) for p in patterns for m in p.finditer(line)]
        if language == "js":
            names += _destructured(line)
            names += [m.group(1) for p in alias_reads for m in p.finditer(line)]
            if alias_destructure:
                names += _destructured(line, alias_destructure)
        found += [Use(name, file, number) for name in dict.fromkeys(names)]
    if language == "py":
        found = sorted(found + _settings_uses(text, file), key=lambda use: use.line)
    return found


def source_files(root: Path, include_shell: bool = False) -> list[Path]:
    """Files git knows about (tracked or new, minus ignored), or a plain walk outside a repo."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=True,
        ).stdout
        paths = [root / p for p in out.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        paths = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            paths += [Path(folder) / f for f in files]
    skipped_languages = {None} if include_shell else {None, "sh"}
    return sorted(
        p
        for p in paths
        if language_of(p.name) not in skipped_languages
        and not SKIP_DIRS.intersection(p.relative_to(root).parts)
        and p.is_file()
        and p.stat().st_size <= MAX_BYTES
    )


def scan(root: Path, include_shell: bool = False) -> list[Use]:
    uses = []
    for path in source_files(root, include_shell):
        text = path.read_text(encoding="utf-8", errors="replace")
        uses += scan_text(text, path.relative_to(root).as_posix())
    return uses
