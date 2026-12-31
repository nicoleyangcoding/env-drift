"""env-drift command line."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, example, report, scan

FORMATS = {
    "text": report.text,
    "json": report.as_json,
    "github": report.github,
    "markdown": report.markdown,
    "sarif": report.sarif,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="env-drift",
        description="Find environment variables your code reads that .env.example doesn't list, "
        "and listed ones nothing reads.",
        epilog="Examples:\n  env-drift\n  env-drift services/api --example services/api/.env.sample\n"
        "  env-drift --ignore 'DEBUG_*' --strict\n  env-drift --by-file\n  env-drift --include-shell\n"
        "  env-drift --local\n  env-drift --table\n  env-drift --format sarif > env-drift.sarif",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("path", nargs="?", default=".", help="project folder (default: current folder)")
    parser.add_argument("--example", metavar="FILE", help="example file (default: .env.example or similar)")
    parser.add_argument(
        "--ignore", action="append", default=[], metavar="NAME", help="skip a name or glob (repeatable)"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="also fail on unused or repeated entries, or values that look like real secrets",
    )
    parser.add_argument("--fix", action="store_true", help="add missing names to the example file")
    parser.add_argument(
        "--remove-unused", action="store_true", help="with --fix, also comment out entries nothing reads"
    )
    parser.add_argument("--format", choices=FORMATS, default="text")
    parser.add_argument(
        "--by-file", action="store_true", help="list missing names under each file that reads them"
    )
    parser.add_argument(
        "--include-shell",
        action="store_true",
        help="also count $NAME and ${NAME} in .sh, .bash and .zsh files",
    )
    parser.add_argument(
        "--local",
        nargs="?",
        const="",
        metavar="FILE",
        help="also list names your .env doesn't set (default: .env in the folder; names only, never values)",
    )
    parser.add_argument(
        "--table",
        action="store_true",
        help="print a Markdown table of every variable, where it's used and its comment, for a README",
    )
    parser.add_argument("--version", action="version", version=f"env-drift {__version__}")
    return parser


def _base(root: Path) -> str:
    # Code scanning wants paths from the repository root, which is where CI runs the check from.
    try:
        relative = root.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return ""
    return "" if relative == "." else relative + "/"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.remove_unused and not args.fix:
        parser.error("--remove-unused only works together with --fix")
    if args.by_file and args.format not in ("text", "github"):
        parser.error("--by-file only works with --format text or github")
    if args.table and (args.format != "text" or args.by_file or args.local is not None):
        parser.error("--table prints its own Markdown and doesn't work with --format, --by-file or --local")
    if args.local is not None and args.format == "sarif":
        parser.error("--local is for your own machine and doesn't work with --format sarif")
    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"env-drift: {args.path} is not a folder", file=sys.stderr)
        return 2

    path = Path(args.example) if args.example else example.find(root)
    if path is None or not path.is_file():
        names = ", ".join(example.CANDIDATES[:3])
        print(
            f"env-drift: no example file found in {args.path} (looked for {names}, ...). "
            "Pass --example FILE.",
            file=sys.stderr,
        )
        return 2

    try:
        shown = path.resolve().relative_to(root).as_posix()
    except ValueError:
        shown = str(path)
    local = None
    if args.local is not None:
        local_path = Path(args.local) if args.local else root / ".env"
        if not local_path.is_file():
            print(f"env-drift: no {args.local or '.env'} found. Copy {shown} to start one.", file=sys.stderr)
            return 2
        try:
            local_shown = local_path.resolve().relative_to(root).as_posix()
        except ValueError:
            local_shown = str(local_path)
        # parse() keeps names and line numbers only, so no value from .env is ever held or printed.
        local = (local_shown, set(example.parse(local_path.read_text(encoding="utf-8", errors="replace"))))
    uses = scan.scan(root, args.include_shell)

    def check() -> report.Result:
        text = path.read_text(encoding="utf-8")
        return report.compare(
            uses,
            example.parse(text),
            shown,
            args.ignore,
            example.optional(text),
            example.repeated(text),
            example.secrets(text),
            local,
        )

    result = check()
    unused = result.unused if args.remove_unused else {}
    if args.fix and (result.missing or unused):
        missing = {name: list(dict.fromkeys(u.file for u in found)) for name, found in result.missing.items()}
        # Bytes keep the file's own line endings.
        text = example.comment_out(path.read_bytes().decode("utf-8"), unused)
        if missing:
            text = example.add(text, missing)
        path.write_bytes(text.encode("utf-8"))
        if unused:
            print(f"Commented out in {shown}: {', '.join(unused)}", file=sys.stderr)
        if missing:
            print(f"Added to {shown}: {', '.join(missing)}", file=sys.stderr)
        result = check()
    if args.table:
        text = path.read_text(encoding="utf-8")
        print(report.table(uses, example.parse(text), example.descriptions(text), shown, args.ignore))
        return 0
    if args.by_file:
        print(FORMATS[args.format](result, by_file=True))
    elif args.format == "sarif":
        print(report.sarif(result, _base(root)))
    else:
        print(FORMATS[args.format](result))
    problems = result.unused or result.repeated or result.secrets
    return 1 if result.missing or result.not_local or (args.strict and problems) else 0


if __name__ == "__main__":
    sys.exit(main())
