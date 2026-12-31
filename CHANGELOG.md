# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.16.0] - 2026-12-31

### Added
- `--table` prints a Markdown table of every variable for a README: the files that read it, and the comment above it or after its value in the example file. Variables the example file doesn't list yet come last

## [0.15.0] - 2026-12-30

### Added
- `--local` lists the names your code reads and the example file lists, but your own `.env` doesn't set, and exits with status 1 when there are any. Pass a file to check another one, like `--local .env.development`. Only names are read from it, never values

## [0.14.0] - 2026-12-29

### Added
- `--format sarif` writes the findings as SARIF 2.1.0, so they show up in GitHub code scanning. The Action has a matching `sarif` input that writes the file alongside the usual check

## [0.13.0] - 2026-12-28

### Added
- JavaScript and TypeScript: reads through a variable that holds the whole environment, like `env.X`, `env["X"]` and `const { X } = env` after `const env = process.env`. It works the same for `import.meta.env` and `Bun.env`

## [0.12.0] - 2026-12-27

### Added
- `--include-shell` also checks `.sh`, `.bash` and `.zsh` scripts for `$X`, `${X}` and `${X:-default}`. Only upper-case names count, names the script sets itself are skipped, and so are comments, single-quoted text and quoted heredocs. The Action has a matching `include-shell` input

## [0.11.0] - 2026-12-26

### Added
- Warns when a value in the example file looks like a real secret (Stripe live keys, AWS access keys, GitHub, GitLab and Slack tokens, Google API keys, private keys, long random strings). Only the name and line are reported, never the value. `--strict` fails on them

## [0.10.0] - 2026-12-25

### Added
- `--by-file` lists missing names under each file that reads them, with line numbers, instead of by name. It works with the text and github formats

## [0.9.0] - 2026-12-24

### Added
- Python: `os.environ.setdefault("X", ...)` counts as a read
- Python: fields of a pydantic `BaseSettings` class count as reads of the matching upper-case names, with `env_prefix` and `alias`/`validation_alias` taken into account

## [0.8.0] - 2026-12-21

### Added
- `--fix --remove-unused` comments out example entries nothing reads, including values that span several lines
- pre-commit hook definition, so `env-drift` can be used from `.pre-commit-config.yaml`

## [0.7.0] - 2026-12-14

### Added
- `--fix` adds missing names to the end of the example file, each with an empty value and a comment saying which files read it

## [0.6.0] - 2026-12-09

### Added
- Docker Compose files: `${X}`, `${X:-default}` and `$X` interpolation, plus names passed through with no value under `environment:` (`- X` or `X:`), count as reads

## [0.5.0] - 2026-12-05

### Added
- Elixir (`System.get_env`, `System.fetch_env`, `System.fetch_env!`), Swift (`ProcessInfo.processInfo.environment["X"]`) and Dart (`Platform.environment["X"]`) reads
- `const { X } = Deno.env.toObject()` destructuring

## [0.4.0] - 2026-12-02

### Added
- `--format markdown` prints the report as tables you can paste into a pull request, issue or wiki page

## [0.3.0] - 2026-11-22

### Added
- Skip a read by putting an `env-drift: ignore` comment on the same line
- Report example entries that are defined twice, or whose names differ only by case

## [0.2.0] - 2026-11-13

### Added
- Mark an example entry with `# env-drift: optional` so it's never reported as unused

## [0.1.0] - 2026-10-30

### Added
- Find environment variable reads in JavaScript, TypeScript, Python, Ruby, Go, Rust, PHP, Java, Kotlin, Scala and C#
- Compare them with `.env.example` (or `.env.sample`, `.env.template` and similar) and report missing and unused names
- `--ignore` names or globs, `--strict` to fail on unused entries
- Output as text, JSON, or GitHub annotations
- GitHub Action that marks missing variables on the pull request and writes a job summary
