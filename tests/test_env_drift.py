from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from env_drift import cli, example, report, scan


def names(text: str, file: str) -> list[str]:
    return [u.name for u in scan.scan_text(text, file)]


@pytest.mark.parametrize(
    ("file", "line", "expected"),
    [
        (
            "a.ts",
            "const url = process.env.API_URL ?? process.env['FALLBACK_URL']",
            ["API_URL", "FALLBACK_URL"],
        ),
        (
            "a.js",
            "const { STRIPE_KEY, TOKEN: token, DEBUG = '0' } = process.env",
            ["STRIPE_KEY", "TOKEN", "DEBUG"],
        ),
        ("a.tsx", "fetch(import.meta.env.VITE_API)", ["VITE_API"]),
        ("a.ts", "Deno.env.get('DENO_KEY'); Bun.env.BUN_KEY", ["DENO_KEY", "BUN_KEY"]),
        (
            "a.py",
            'os.environ["DB_URL"]; os.environ.get("DB_POOL"); os.getenv("DB_USER")',
            ["DB_URL", "DB_POOL", "DB_USER"],
        ),
        ("a.py", "from os import environ, getenv; environ['A']; getenv('B')", ["A", "B"]),
        (
            "a.py",
            'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "site.settings")',
            ["DJANGO_SETTINGS_MODULE"],
        ),
        ("a.rb", 'ENV["RAILS_KEY"]; ENV.fetch("REDIS_URL")', ["RAILS_KEY", "REDIS_URL"]),
        ("main.go", 'os.Getenv("PORT"); os.LookupEnv("GO_SECRET")', ["PORT", "GO_SECRET"]),
        ("main.rs", 'env::var("RUST_KEY"); env!("BUILD_ID")', ["RUST_KEY", "BUILD_ID"]),
        ("a.php", "env('APP_KEY'); getenv(\"MAIL_HOST\"); $_ENV['QUEUE']", ["APP_KEY", "MAIL_HOST", "QUEUE"]),
        ("A.java", 'System.getenv("JAVA_KEY")', ["JAVA_KEY"]),
        ("A.cs", 'Environment.GetEnvironmentVariable("CS_KEY")', ["CS_KEY"]),
        ("a.ts", "const { DENO_A, DENO_B: b } = Deno.env.toObject()", ["DENO_A", "DENO_B"]),
        (
            "config/runtime.exs",
            'System.get_env("PHX_HOST"); System.fetch_env!("SECRET_KEY_BASE"); System.fetch_env("POOL")',
            ["PHX_HOST", "SECRET_KEY_BASE", "POOL"],
        ),
        ("App.swift", 'ProcessInfo.processInfo.environment["SWIFT_KEY"]', ["SWIFT_KEY"]),
        (
            "main.dart",
            "Platform.environment['DART_KEY'] ?? Platform.environment[\"DART_URL\"]",
            ["DART_KEY", "DART_URL"],
        ),
        ("a.ts", "const env = process.env\nenv.API_URL ?? env['FALLBACK_URL']", ["API_URL", "FALLBACK_URL"]),
        ("a.ts", "const env: NodeJS.ProcessEnv = process.env;\nconst { A, B: b } = env", ["A", "B"]),
        ("a.tsx", "let vars = import.meta.env\nvars.VITE_X", ["VITE_X"]),
        ("a.ts", "const e = Bun.env, f = 1\ne.BUN_X", ["BUN_X"]),
        ("a.ts", "const env = process.env\nconfig.env.NOT_ALIAS; myenv.NOT_EITHER", []),
        ("a.ts", "const key = process.env[name]\nkey.NOT_A_READ", []),
        ("a.py", "env = os.environ\nenv.NOT_JS", []),
        ("a.ts", "const key = process.env[name]", []),
        ("a.ts", "const { X } = process.envelope", []),
        ("notes.md", "process.env.NOT_CODE", []),
    ],
)
def test_scan_text(file, line, expected):
    assert names(line, file) == expected


def test_alias_reads_keep_their_line_and_inline_ignore():
    text = "const env = process.env\n\nenv.A\nenv.B // env-drift: ignore\n"
    assert [(u.name, u.line) for u in scan.scan_text(text, "a.js")] == [("A", 3)]


def test_line_numbers():
    uses = scan.scan_text("a\nb\nprocess.env.X\n", "a.js")
    assert uses == [scan.Use("X", "a.js", 3)]


def test_parse_example():
    text = "# comment\nexport A=1\nB=\n  C = 3\n# D=4\nB=again\nnot a line\n"
    assert example.parse(text) == {"A": 2, "B": 3, "C": 4}


def test_optional_marker():
    text = "A=  # env-drift: optional\nB=1 #env-drift:Optional\nC=  # optional\n# D=  # env-drift: optional\n"
    assert example.optional(text) == {"A", "B"}


def test_repeated_entries():
    text = "A=1\nB=\n# A=old\nexport A=2\napi_key=\nAPI_KEY=\nC=\n"
    assert example.repeated(text) == [[("A", 1), ("A", 4)], [("api_key", 5), ("API_KEY", 6)]]
    assert example.repeated("A=\nB=\n") == []


def project(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, body in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    return tmp_path


def test_compare_and_builtins():
    uses = [
        scan.Use("API_URL", "a.ts", 1),
        scan.Use("SECRET", "a.ts", 2),
        scan.Use("SECRET", "b.py", 9),
        scan.Use("NODE_ENV", "a.ts", 3),
        scan.Use("GITHUB_SHA", "a.ts", 4),
        scan.Use("DEBUG_SQL", "a.ts", 5),
    ]
    result = report.compare(uses, {"API_URL": 1, "OLD": 2, "NODE_ENV": 3}, ".env.example", ["DEBUG_*"])
    assert list(result.missing) == ["SECRET"]
    assert [u.file for u in result.missing["SECRET"]] == ["a.ts", "b.py"]
    assert result.unused == {"OLD": 2}
    assert result.documented_and_used == 1


def test_cli_end_to_end(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "API_URL=\nOLD_TOKEN=\n",
            "src/app.ts": "fetch(process.env.API_URL)\nconst k = process.env.STRIPE_KEY\n",
            "node_modules/x/index.js": "process.env.IGNORED_DEP",
        },
    )
    assert cli.main([str(root)]) == 1
    out = capsys.readouterr().out
    assert "STRIPE_KEY" in out and "src/app.ts:2" in out
    assert "OLD_TOKEN" in out and "IGNORED_DEP" not in out
    assert "1 missing, 1 unused, 1 documented and used." in out


def test_cli_exit_codes_and_formats(tmp_path, capsys):
    root = project(tmp_path, {".env.sample": "A=\nB=\n", "x.py": "os.getenv('A')"})
    assert cli.main([str(root)]) == 0
    assert cli.main([str(root), "--strict"]) == 1
    capsys.readouterr()
    cli.main([str(root), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["example"] == ".env.sample" and data["unused"] == [{"name": "B", "line": 2}]
    cli.main([str(root), "--format", "github"])
    assert "::warning file=.env.sample,line=2,title=env-drift::B is documented but never read" in (
        capsys.readouterr().out
    )


def test_all_good(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "A=\n", "x.go": 'os.Getenv("A")'})
    assert cli.main([str(root)]) == 0
    assert "All good" in capsys.readouterr().out


def test_missing_example(tmp_path, capsys):
    assert cli.main([str(tmp_path)]) == 2
    assert "no example file found" in capsys.readouterr().err


def test_respects_gitignore(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".gitignore": "generated/\n",
            ".env.example": "A=\n",
            "a.js": "process.env.A",
            "generated/b.js": "process.env.B",
        },
    )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert cli.main([str(root)]) == 0


def test_optional_entries_are_not_unused(tmp_path, capsys):
    root = project(
        tmp_path,
        {".env.example": "A=\nSENTRY_DSN=  # env-drift: optional\nOLD=\n", "x.py": "os.getenv('A')"},
    )
    assert cli.main([str(root), "--strict"]) == 1
    out = capsys.readouterr().out
    assert "OLD" in out and "SENTRY_DSN" not in out
    assert "0 missing, 1 unused, 1 documented and used." in out


@pytest.mark.parametrize(
    ("file", "text"),
    [
        ("a.ts", "const k = process.env.LOCAL_ONLY // env-drift: ignore"),
        ("a.py", "os.getenv('LOCAL_ONLY')  # env-drift: ignore"),
        ("a.go", 'os.Getenv("LOCAL_ONLY") /* ENV-DRIFT:IGNORE */'),
    ],
)
def test_inline_ignore(file, text):
    assert names(text, file) == []


SETTINGS = """\
from typing import ClassVar

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    \"\"\"App settings.\"\"\"

    model_config = SettingsConfigDict(env_prefix="app_")

    database_url: str
    debug: bool = False
    api_key: str = Field(alias="STRIPE_KEY")
    local_path: str = ""  # env-drift: ignore
    _cache: dict = {}
    registry: ClassVar[dict] = {}

    def url(self) -> str:
        timeout: int = 3
        return self.database_url


class Plain:
    name: str


class Worker(pydantic_settings.BaseSettings):
    queue: str

    class Config:
        env_prefix = "WORKER_"
"""


def test_pydantic_settings_fields():
    assert [(u.name, u.line) for u in scan.scan_text(SETTINGS, "config.py")] == [
        ("APP_DATABASE_URL", 12),
        ("APP_DEBUG", 13),
        ("STRIPE_KEY", 14),
        ("WORKER_QUEUE", 29),
    ]


def test_pydantic_settings_mixed_with_reads():
    text = 'import os\nos.getenv("A")\nclass S(BaseSettings):\n    b: str\nos.environ["C"]\n'
    assert [(u.name, u.line) for u in scan.scan_text(text, "s.py")] == [("A", 2), ("B", 4), ("C", 5)]


def test_inline_ignore_only_skips_its_own_line():
    text = "process.env.A // env-drift: ignore\nprocess.env.B\n"
    assert scan.scan_text(text, "a.js") == [scan.Use("B", "a.js", 2)]


def test_repeated_entries_report(tmp_path, capsys):
    root = project(
        tmp_path,
        {".env.example": "A=\nTOKEN=\nA=\ntoken=\n", "x.py": "os.getenv('A'); os.getenv('TOKEN')"},
    )
    assert cli.main([str(root)]) == 0
    out = capsys.readouterr().out
    assert "Repeated in .env.example:" in out
    assert "A              lines 1, 3 (defined 2 times)" in out
    assert "TOKEN / token  lines 2, 4 (names differ only by case)" in out
    assert "0 missing, 1 unused, 2 repeated, 2 documented and used." in out
    assert cli.main([str(root), "--strict"]) == 1
    capsys.readouterr()
    cli.main([str(root), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["repeated"] == [
        {"names": ["A"], "lines": [1, 3]},
        {"names": ["TOKEN", "token"], "lines": [2, 4]},
    ]
    cli.main([str(root), "--format", "github"])
    out = capsys.readouterr().out
    assert "::warning file=.env.example,line=3,title=env-drift::A is already defined on line 1" in out
    assert "line=4,title=env-drift::token differs only by case from TOKEN on line 2" in out


def test_markdown_format(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "A=\nOLD=\nA=\n",
            "src/app.ts": "process.env.A\nprocess.env.STRIPE_KEY\nprocess.env.STRIPE_KEY\n",
        },
    )
    assert cli.main([str(root), "--format", "markdown"]) == 1
    out = capsys.readouterr().out
    assert "**Missing from `.env.example`** (your code reads these)" in out
    assert "| `STRIPE_KEY` | `src/app.ts:2`, `src/app.ts:3` |" in out
    assert "| `OLD` | 2 |" in out
    assert "| `A` | 1, 3 | defined 2 times |" in out
    assert out.rstrip().endswith("1 missing, 1 unused, 1 repeated, 1 documented and used.")


def test_markdown_escapes_pipes():
    use = scan.Use("A", "odd|name.py", 1)
    result = report.compare([use], {}, ".env.example", [])
    assert "| `A` | `odd\\|name.py:1` |" in report.markdown(result)


def test_markdown_all_good(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "A=\n", "x.py": "os.getenv('A')"})
    assert cli.main([str(root), "--format", "markdown"]) == 0
    assert capsys.readouterr().out.startswith("All good")


def test_by_file(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "A=\nOLD=\n",
            "src/app.ts": "process.env.A\n" + "\n" * 8 + "process.env.STRIPE_KEY; process.env.SENTRY_DSN\n",
            "worker/main.py": "os.getenv('SENTRY_DSN')\nos.getenv('SENTRY_DSN')\n",
        },
    )
    assert cli.main([str(root), "--by-file"]) == 1
    out = capsys.readouterr().out
    assert out.startswith(
        "Missing from .env.example, by the file that reads them:\n"
        "  src/app.ts\n"
        "    10  SENTRY_DSN\n"
        "    10  STRIPE_KEY\n"
        "  worker/main.py\n"
        "    1  SENTRY_DSN\n"
        "    2  SENTRY_DSN\n"
        "\n"
        "Unused in .env.example (nothing reads these):\n"
    )
    assert out.rstrip().endswith("2 missing, 1 unused, 1 documented and used.")
    cli.main([str(root), "--by-file", "--format", "github"])
    out = capsys.readouterr().out
    assert "::error file=worker/main.py,line=2,title=env-drift::" in out
    assert "  worker/main.py\n    1  SENTRY_DSN\n" in out


def test_by_file_all_good(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "A=\n", "x.py": "os.getenv('A')"})
    assert cli.main([str(root), "--by-file"]) == 0
    assert capsys.readouterr().out.startswith("All good")


def test_by_file_needs_text_output(tmp_path):
    root = project(tmp_path, {".env.example": "A=\n"})
    with pytest.raises(SystemExit):
        cli.main([str(root), "--by-file", "--format", "json"])


COMPOSE = """services:
  api:
    image: "app:${APP_TAG:-latest}"
    command: sh -c "echo $$NOT_READ && serve --port $PORT"
    environment:
      - DATABASE_URL=${DATABASE_URL:?set it}
      - STRIPE_KEY
      - "SENTRY_DSN"
      - FIXED=1
    ports:
      - "8080:80"
  worker:
    environment:
      REDIS_URL:
      LOG_LEVEL: info
      # COMMENTED:
      QUEUE: ${QUEUE_NAME}
      LOCAL_ONLY:  # env-drift: ignore
    volumes:
      - data:/data
"""


def test_compose_reads():
    assert [(u.name, u.line) for u in scan.scan_text(COMPOSE, "docker-compose.yml")] == [
        ("APP_TAG", 3),
        ("PORT", 4),
        ("DATABASE_URL", 6),
        ("STRIPE_KEY", 7),
        ("SENTRY_DSN", 8),
        ("REDIS_URL", 14),
        ("QUEUE_NAME", 17),
    ]


@pytest.mark.parametrize(
    ("file", "language"),
    [
        ("docker-compose.yml", "compose"),
        ("compose.yaml", "compose"),
        ("deploy/docker-compose.override.yml", "compose"),
        ("Compose.prod.YML", "compose"),
        ("my-compose.yml", None),
        ("config.yml", None),
    ],
)
def test_compose_file_names(file, language):
    assert scan.language_of(file) == language


def test_compose_escaped_dollars():
    assert names('x: "$$A $$$B ${C} $${D}"', "compose.yml") == ["B", "C"]


def test_compose_environment_list_at_key_indent():
    text = "services:\n  a:\n    environment:\n    - PASSED\n    command: run\n    - NOT_ENV\n"
    assert names(text, "compose.yml") == ["PASSED"]


def test_compose_counts_as_use(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "POSTGRES_PASSWORD=\nAPI_URL=\n",
            "compose.yaml": "services:\n  db:\n    environment:\n      - POSTGRES_PASSWORD\n"
            "      - MISSING=${MISSING}\n",
            "app.py": "os.getenv('API_URL')",
        },
    )
    assert cli.main([str(root)]) == 1
    out = capsys.readouterr().out
    assert "MISSING" in out and "compose.yaml:5" in out
    assert "1 missing, 0 unused, 2 documented and used." in out


def test_fix_adds_missing_names(tmp_path, capsys):
    before = "# Payments\nSTRIPE_KEY=sk_test_xxx  # ask in chat\nOLD=1"
    root = project(
        tmp_path,
        {
            ".env.example": before,
            "app.py": "os.getenv('STRIPE_KEY')\nos.getenv('DB_URL')\nos.getenv('DB_URL')\nos.getenv('SKIP_ME')",
            "web.ts": "process.env.DB_URL; process.env.API_URL",
        },
    )
    assert cli.main([str(root), "--fix", "--ignore", "SKIP_*"]) == 0
    captured = capsys.readouterr()
    assert "Added to .env.example: API_URL, DB_URL" in captured.err
    assert "0 missing, 1 unused, 3 documented and used." in captured.out
    fixed = (root / ".env.example").read_text()
    assert fixed == before + "\n\n# used in web.ts\nAPI_URL=\n# used in app.py, web.ts\nDB_URL=\n"

    assert cli.main([str(root), "--fix", "--ignore", "SKIP_*", "--strict"]) == 1
    assert "Added" not in capsys.readouterr().err
    assert (root / ".env.example").read_text() == fixed


def test_fix_keeps_json_output_valid(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "", "app.py": "os.getenv('A')"})
    assert cli.main([str(root), "--fix", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["missing"] == []


def test_add_keeps_line_endings_and_shortens_long_lists():
    assert example.add("A=1\r\n", {"B": ["b.py"]}) == "A=1\r\n\r\n# used in b.py\r\nB=\r\n"
    assert example.add("", {"B": ["1", "2", "3", "4", "5"]}) == "# used in 1, 2, 3 (+2 more)\nB=\n"


def test_fix_remove_unused_comments_entries_out(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "A=\nOLD=1\nexport OLD=2\nKEEP=  # env-drift: optional\nLOCAL=\n",
            "app.py": "os.getenv('A')\nos.getenv('NEW')",
        },
    )
    args = [str(root), "--fix", "--remove-unused", "--strict", "--ignore", "LOCAL"]
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert "Commented out in .env.example: OLD\n" in captured.err
    assert "Added to .env.example: NEW\n" in captured.err
    assert "All good" in captured.out
    fixed = (root / ".env.example").read_text()
    assert fixed == (
        "A=\n# OLD=1\n# export OLD=2\nKEEP=  # env-drift: optional\nLOCAL=\n\n# used in app.py\nNEW=\n"
    )

    assert cli.main(args) == 0
    assert capsys.readouterr().err == ""
    assert (root / ".env.example").read_text() == fixed


def test_fix_leaves_unused_entries_without_the_flag(tmp_path):
    root = project(tmp_path, {".env.example": "OLD=\n", "app.py": "os.getenv('A')"})
    assert cli.main([str(root), "--fix"]) == 0
    assert (root / ".env.example").read_text().startswith("OLD=\n")


def test_remove_unused_needs_fix(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "OLD=\n"})
    with pytest.raises(SystemExit) as error:
        cli.main([str(root), "--remove-unused"])
    assert error.value.code == 2
    assert "--fix" in capsys.readouterr().err
    assert (root / ".env.example").read_text() == "OLD=\n"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("OLD=1\r\nA=\r\n", "# OLD=1\r\nA=\r\n"),
        ("A=\nOLD=1", "A=\n# OLD=1"),
        ('OLD="one\ntwo\nthree"\nA=\n', '# OLD="one\n# two\n# three"\nA=\n'),
        ("OLD='one line'\nA=\n", "# OLD='one line'\nA=\n"),
        ('OLD="never closed\nA=\n', '# OLD="never closed\nA=\n'),
        ('A="one\nOLD=inside a value\n"\n', 'A="one\nOLD=inside a value\n"\n'),
        ("# OLD=1\nOLDER=\n", "# OLD=1\nOLDER=\n"),
    ],
)
def test_comment_out(before, after):
    assert example.comment_out(before, {"OLD"}) == after


# Split up so the fake keys don't look real to secret scanners.
STRIPE = "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc"
GITHUB = "gh" + "p_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
RANDOM = "Zq8" + "vP2xLm9TfR4kWb7NcY3hJ6sD1gQ5eUa0"


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        (f"STRIPE_KEY={STRIPE}", "a Stripe live key"),
        ("AWS_ACCESS_KEY_ID=" + "AKIA" + "Q3EGRIZ7XKD5WPLM", "an AWS access key"),
        (f'export GH_TOKEN="{GITHUB}"', "a GitHub token"),
        ('SSH_KEY="-----BEGIN OPENSSH ' + "PRIVATE KEY-----", "a private key"),
        (f"SESSION_SECRET={RANDOM}  # rotate monthly", "a long random string"),
        ("COOKIE_SECRET=" + "9f86d081884c7d659a2feaa0c55ad015", "a long random string"),
    ],
)
def test_secret_looking_values(line, reason):
    assert example.secrets(f"A=\n{line}\n") == [(line.split("=")[0].removeprefix("export "), 2, reason)]


@pytest.mark.parametrize(
    "line",
    [
        "STRIPE_KEY=sk_" + "test_" + STRIPE[8:],
        "STRIPE_KEY=sk_live_your_key_here",
        "STRIPE_PUBLISHABLE_KEY=pk_" + "live_" + STRIPE[8:],
        "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE",
        "SECRET_KEY=development_secret_key_123456789",
        "DATABASE_URL=postgres://postgres:postgres@localhost:5432/app",
        "REQUEST_ID=123e4567-e89b-12d3-a456-426614174000",
        "BUILD=12345678901234567890123456789012345",
        "TOKEN=<paste a token here>",
        f"# OLD_KEY={STRIPE}",
        "EMPTY=",
    ],
)
def test_placeholders_are_not_secrets(line):
    assert example.secrets(line + "\n") == []


def test_secrets_report_never_prints_values(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": f"API_URL=\nSTRIPE_KEY={STRIPE}\n",
            "x.py": "os.getenv('API_URL'); os.getenv('STRIPE_KEY')",
        },
    )
    assert cli.main([str(root)]) == 0
    out = capsys.readouterr().out
    assert "Possible real secrets in .env.example (replace them with placeholders):" in out
    assert "  STRIPE_KEY  line 2 (looks like a Stripe live key)" in out
    assert "0 missing, 0 unused, 1 possible secrets, 2 documented and used." in out
    assert cli.main([str(root), "--strict"]) == 1
    for form in ("json", "github", "markdown"):
        cli.main([str(root), "--format", form])
        out = capsys.readouterr().out
        assert STRIPE not in out and "STRIPE_KEY" in out
    cli.main([str(root), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["secrets"] == [
        {"name": "STRIPE_KEY", "line": 2, "looks_like": "a Stripe live key"}
    ]
    assert cli.main([str(root), "--strict", "--ignore", "STRIPE_KEY"]) == 0
    assert "possible secrets" not in capsys.readouterr().out


SHELL = """#!/usr/bin/env bash
set -euo pipefail
# DEPLOY_COMMENTED is only mentioned here
: "${DEPLOY_ENV:?set DEPLOY_ENV}"
REGION=${AWS_REGION:-us-east-1}
echo "Deploying $APP_NAME to $REGION"  # $IN_COMMENT
echo 'literal $SINGLE_QUOTED' "and \\$ESCAPED"
for FILE in *.txt; do echo "$FILE"; done
name=local; echo "$name ${#API_TOKEN} ${!INDIRECT} $IFS $BASH_SOURCE"
LOCAL_ONLY=1 # env-drift: ignore
cat <<EOF2
Host: $DB_HOST
EOF2
cat <<'EOF3'
Not read: $QUOTED_HEREDOC
EOF3
echo "a multi-line
string with $MULTI_LINE"
echo 'open
$STILL_LITERAL' $AFTER_QUOTE
PORT="${PORT:-8080}"; echo "$PORT"
psql <<< "$HERE_STRING"
"""


def test_shell_reads():
    assert [(u.name, u.line) for u in scan.scan_text(SHELL, "deploy.sh")] == [
        ("DEPLOY_ENV", 4),
        ("AWS_REGION", 5),
        ("APP_NAME", 6),
        ("API_TOKEN", 9),
        ("DB_HOST", 12),
        ("MULTI_LINE", 18),
        ("AFTER_QUOTE", 20),
        ("PORT", 21),
        ("HERE_STRING", 22),
    ]


@pytest.mark.parametrize("file", ["deploy.sh", "scripts/setup.bash", "bin/start.zsh"])
def test_shell_file_names(file):
    assert scan.language_of(file) == "sh"


def test_shell_assignment_before_read():
    text = "export TOKEN=abc\nreadonly LIMIT=3\ndeclare -x MODE=fast\nread -r ANSWER\necho $TOKEN $LIMIT $MODE $ANSWER $OUTSIDE\n"
    assert names(text, "a.sh") == ["OUTSIDE"]


def test_shell_only_with_flag(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "DOCUMENTED=\n",
            "app.py": "os.getenv('DOCUMENTED')\n",
            "deploy.sh": 'echo "$DEPLOY_KEY"\n',
        },
    )
    assert cli.main([str(root)]) == 0
    capsys.readouterr()
    assert cli.main([str(root), "--include-shell"]) == 1
    assert "DEPLOY_KEY" in capsys.readouterr().out


def test_sarif_format(tmp_path, capsys, monkeypatch):
    root = project(
        tmp_path,
        {
            "api/.env.example": "A=\nOLD=\nA=\nTOKEN=sk_live_" + "a1B2" * 6 + "\n",
            "api/src/app.ts": "process.env.A\nprocess.env.STRIPE_KEY\nprocess.env.TOKEN\n",
        },
    )
    monkeypatch.chdir(root)
    assert cli.main(["api", "--format", "sarif"]) == 1
    log = json.loads(capsys.readouterr().out)
    assert log["version"] == "2.1.0"
    run = log["runs"][0]
    rules = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert rules == ["missing", "unused", "repeated", "secret"]
    found = [
        (
            r["ruleId"],
            r["level"],
            r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            r["locations"][0]["physicalLocation"]["region"]["startLine"],
        )
        for r in run["results"]
    ]
    assert found == [
        ("missing", "error", "api/src/app.ts", 2),
        ("unused", "warning", "api/.env.example", 2),
        ("repeated", "warning", "api/.env.example", 3),
        ("secret", "warning", "api/.env.example", 4),
    ]
    assert "sk_live_" not in json.dumps(log)


def test_sarif_all_good_has_no_results(tmp_path, capsys, monkeypatch):
    root = project(tmp_path, {".env.example": "A=\n", "x.py": "os.getenv('A')"})
    monkeypatch.chdir(root)
    assert cli.main(["--format", "sarif"]) == 0
    assert json.loads(capsys.readouterr().out)["runs"][0]["results"] == []


def test_sarif_outside_working_folder_uses_paths_from_the_checked_folder(tmp_path, capsys, monkeypatch):
    root = project(tmp_path / "repo", {".env.example": "", "app.py": "os.getenv('A')"})
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert cli.main([str(root), "--format", "sarif"]) == 1
    result = json.loads(capsys.readouterr().out)["runs"][0]["results"][0]
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "app.py"


def test_local_lists_names_dotenv_does_not_set(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "API_URL=\nDB_URL=\nSENTRY_DSN=  # env-drift: optional\nOLD_KEY=\n",
            ".env": "API_URL=http://localhost:8000\n# DB_URL=postgres://me:hunter2@localhost/app\n",
            "app.py": "os.getenv('API_URL'); os.getenv('DB_URL'); os.getenv('SENTRY_DSN')",
        },
    )
    assert cli.main([str(root)]) == 0
    assert "Not set" not in capsys.readouterr().out
    assert cli.main([str(root), "--local"]) == 1
    out = capsys.readouterr().out
    assert (
        "Not set in .env (your code reads these and .env.example lists them):\n  DB_URL  .env.example:2"
        in out
    )
    assert "OLD_KEY  .env.example:4" not in out.split("Not set")[1]
    assert "SENTRY_DSN" not in out
    assert "0 missing, 1 unused, 1 not set in .env, 3 documented and used." in out
    for form in ("text", "json", "github", "markdown"):
        cli.main([str(root), "--local", "--format", form])
        out = capsys.readouterr().out
        assert "localhost" not in out and "hunter2" not in out
    cli.main([str(root), "--local", "--format", "json"])
    assert json.loads(capsys.readouterr().out)["local"] == {
        "file": ".env",
        "not_set": [{"name": "DB_URL", "line": 2}],
    }


def test_local_all_set(tmp_path, capsys):
    root = project(
        tmp_path,
        {".env.example": "API_URL=\n", "dev.env": "export API_URL=x\n", "app.py": "os.getenv('API_URL')"},
    )
    assert cli.main([str(root), "--local", str(root / "dev.env")]) == 0
    assert "dev.env sets all of them." in capsys.readouterr().out
    cli.main([str(root), "--format", "json"])
    assert "local" not in json.loads(capsys.readouterr().out)


def test_local_needs_the_file(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "API_URL=\n", "app.py": "os.getenv('API_URL')"})
    assert cli.main([str(root), "--local"]) == 2
    assert "no .env found. Copy .env.example to start one." in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main([str(root), "--local", "--format", "sarif"])


def test_descriptions():
    text = (
        "# Database\n\n"
        "# Postgres connection string,\n# with the password\nDATABASE_URL=\n"
        "PORT=3000  # the port to listen on\n"
        'TITLE="My # app"  # shown in the header\n'
        "OPEN='spans\nlines'  # not read\n"
        "URL=http://x/#anchor\n"
        "SENTRY_DSN=  # env-drift: optional\n"
        "# used in app.py\nNEW=\n"
        "# Old\n# LEGACY=1\nAFTER_OLD=\n"
    )
    assert example.descriptions(text) == {
        "DATABASE_URL": "Postgres connection string, with the password",
        "PORT": "the port to listen on",
        "TITLE": "shown in the header",
    }


def test_table(tmp_path, capsys):
    root = project(
        tmp_path,
        {
            ".env.example": "# Postgres connection string\nDB_URL=\nPORT=3000  # a | b\nOLD=\nLOCAL=\n",
            "app.py": "os.getenv('DB_URL'); os.getenv('PORT'); os.getenv('NEW'); os.getenv('HOME')",
            "web.ts": "process.env.DB_URL; process.env.SKIP_ME; process.env.LOCAL",
        },
    )
    assert cli.main([str(root), "--table", "--ignore", "SKIP_*", "--ignore", "LOCAL"]) == 0
    assert capsys.readouterr().out == (
        "| Variable | Used in | Description |\n"
        "| --- | --- | --- |\n"
        "| `DB_URL` | `app.py`, `web.ts` | Postgres connection string |\n"
        "| `PORT` | `app.py` | a \\| b |\n"
        "| `OLD` | nothing reads it |  |\n"
        "| `LOCAL` | `web.ts` |  |\n"
        "| `NEW` | `app.py` | *Not in `.env.example` yet* |\n"
    )


def test_table_works_alone(tmp_path, capsys):
    root = project(tmp_path, {".env.example": "A=\n"})
    for extra in (["--format", "json"], ["--by-file"], ["--local"]):
        with pytest.raises(SystemExit) as error:
            cli.main([str(root), "--table", *extra])
        assert error.value.code == 2
        assert "--table" in capsys.readouterr().err
