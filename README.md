# env-drift

Find the environment variables your code reads that `.env.example` doesn't mention, and the entries in `.env.example` that nothing reads anymore.

New teammates clone the repo, copy `.env.example`, and the app crashes on a variable nobody wrote down. Or the example file keeps listing keys that were removed a year ago. `env-drift` checks the two against each other in under a second.

```
$ env-drift
Missing from .env.example (your code reads these):
  STRIPE_WEBHOOK_SECRET  api/webhooks.ts:14
  SENTRY_DSN             src/sentry.ts:3, worker/main.py:8

Unused in .env.example (nothing reads these):
  LEGACY_API_URL         .env.example:12

2 missing, 1 unused, 9 documented and used.
```

## Quick start

Requires Python 3.9 or newer. No dependencies.

```bash
pipx install git+https://github.com/nicoleyangcoding/env-drift
cd your-project
env-drift
```

It exits with status 1 when something is missing, so it works as a check in [CI](#github-action) or a [pre-commit hook](#pre-commit).

## What it understands

| Language | Reads it finds |
| --- | --- |
| JavaScript, TypeScript, Vue, Svelte, Astro | `process.env.X`, `process.env["X"]`, `const { X } = process.env`, `env.X` after `const env = process.env`, `import.meta.env.X`, `Deno.env.get("X")`, `const { X } = Deno.env.toObject()`, `Bun.env.X` |
| Python | `os.environ["X"]`, `os.environ.get("X")`, `os.environ.setdefault("X", ...)`, `os.getenv("X")`, and the fields of a pydantic `BaseSettings` class |
| Ruby | `ENV["X"]`, `ENV.fetch("X")` |
| Go | `os.Getenv("X")`, `os.LookupEnv("X")` |
| Rust | `env::var("X")`, `env!("X")`, `option_env!("X")` |
| PHP | `getenv("X")`, `env("X")`, `$_ENV["X"]` |
| Java, Kotlin, Scala, C# | `System.getenv("X")`, `Environment.GetEnvironmentVariable("X")` |
| Elixir | `System.get_env("X")`, `System.fetch_env("X")`, `System.fetch_env!("X")` |
| Swift | `ProcessInfo.processInfo.environment["X"]` |
| Dart | `Platform.environment["X"]` |
| Docker Compose | `${X}`, `${X:-default}`, `$X`, and `- X` or `X:` with no value under `environment:` |
| Shell (`.sh`, `.bash`, `.zsh`), with `--include-shell` | `$X`, `${X}`, `${X:-default}`, `${#X}` |

A `BaseSettings` field like `database_url: str` counts as a read of `DATABASE_URL`, with the class's `env_prefix` added in front. A field with `Field(alias="X")` or `validation_alias="X"` counts as a read of `X`.

Compose files are found by name: `compose.yaml`, `docker-compose.yml` and variants like `docker-compose.override.yml`. An `environment:` entry with a fixed value, like `LOG_LEVEL: info`, isn't a read, so it's never reported.

Shell scripts are only read with `--include-shell`, since most of what they expand is their own variables. To keep the noise down, only upper-case names count, a name stops counting once the script sets it (`X=...`, `export X=...`, `for X in`, `read X`), and comments, single-quoted text and quoted heredocs (`<<'EOF'`) are skipped. `X=${X:-default}` still counts as a read, and shell variables like `IFS`, `RANDOM` and `BASH_SOURCE` are never reported.

The example file is the first of `.env.example`, `.env.sample`, `.env.template`, `.env.dist`, `example.env` or `.env.defaults` it finds, or whatever you pass with `--example`.

It skips files git ignores, plus `node_modules`, virtual environments and build folders. Variables set by the system, CI or your host (`PATH`, `NODE_ENV`, `CI`, `GITHUB_*`, `VERCEL_*` and similar) are never reported.

## Options

```bash
env-drift services/api                       # check one folder of a monorepo
env-drift --example config/.env.sample       # use a different example file
env-drift --ignore 'DEBUG_*' --ignore LOCAL  # skip names or globs
env-drift --fix                              # add missing names to the example file
env-drift --fix --remove-unused              # also comment out entries nothing reads
env-drift --strict                           # also fail on unused, repeated or secret-looking entries
env-drift --format json                      # for scripts
env-drift --format markdown                  # tables to paste into a pull request or wiki
env-drift --format sarif                     # for GitHub code scanning
env-drift --by-file                          # list missing names under each file that reads them
env-drift --include-shell                    # also check .sh, .bash and .zsh scripts
env-drift --local                            # also list names your own .env doesn't set
env-drift --table                            # a Markdown table of every variable, for a README
```

`--by-file` turns the missing list around, which helps when you're working through one file at a time:

```
Missing from .env.example, by the file that reads them:
  api/webhooks.ts
    14  STRIPE_WEBHOOK_SECRET
  src/sentry.ts
    3  SENTRY_DSN
  worker/main.py
    8  SENTRY_DSN
```

`--fix` adds each missing name to the end of the example file with an empty value, so all that's left is to fill in a sensible placeholder. Nothing already in the file changes:

```
# used in api/webhooks.ts
STRIPE_WEBHOOK_SECRET=
# used in src/sentry.ts, worker/main.py
SENTRY_DSN=
```

Add `--remove-unused` to comment out the entries nothing reads. They're kept as comments rather than deleted, so you can bring one back by removing the `#`:

```
# LEGACY_API_URL=https://old.example.com
```

env-drift also points out entries that appear twice in the example file, or whose names differ only by case (`API_KEY` and `Api_Key`), since only one of them can be the one your code reads.

It also warns when a value in the example file looks like a real secret rather than a placeholder: a Stripe live key, an AWS access key, a GitHub, GitLab or Slack token, a Google API key, a private key, or a long random string. Only the name and line are shown, never the value:

```
Possible real secrets in .env.example (replace them with placeholders):
  STRIPE_SECRET_KEY  line 4 (looks like a Stripe live key)
  SESSION_SECRET     line 9 (looks like a long random string)
```

Values with words like `example`, `your` or `changeme`, Stripe test keys and publishable keys are left alone. If a key really was committed, rotate it as well, since it stays in the git history.

`--local` checks your own setup too. It lists the names your code reads and the example file lists, but your `.env` doesn't set, so you know what to add after pulling someone else's changes. Pass a file to check a different one, like `--local .env.development`. Only the names in `.env` are read, never the values, and nothing about it is printed except the names it lacks:

```
Not set in .env (your code reads these and .env.example lists them):
  STRIPE_WEBHOOK_SECRET  .env.example:7
```

It exits with status 1 when something is missing, so `env-drift --local && npm run dev` stops before a confusing startup error.

`--table` prints a Markdown table of every variable to paste into your README: where each one is used and what the example file says about it. The description is the comment right above an entry, or the one after its value. Variables your code reads that the example file doesn't list come last:

```
| Variable | Used in | Description |
| --- | --- | --- |
| `DATABASE_URL` | `src/db.ts`, `worker/main.py` | Postgres connection string |
| `PORT` | `src/server.ts` | The port the server listens on |
| `SENTRY_DSN` | `src/sentry.ts` | Optional. Errors are only reported when it's set |
| `STRIPE_WEBHOOK_SECRET` | `api/webhooks.ts` | *Not in `.env.example` yet* |
```

Some entries are fine to leave unused, like a setting only one deploy needs. Mark them in the example file and they won't be reported:

```
SENTRY_DSN=  # env-drift: optional
```

To skip a read in code, like a variable only your local scripts use, add an `env-drift: ignore` comment on the same line:

```ts
const token = process.env.LOCAL_DEBUG_TOKEN // env-drift: ignore
```

## GitHub Action

```yaml
name: env
on: pull_request

jobs:
  env-drift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: nicoleyangcoding/env-drift@v0
```

Missing variables are marked on the exact line of the pull request, and the summary lands on the job page. Inputs: `path`, `example`, `ignore` (space-separated), `strict` and `include-shell` (`true`/`false`), and `sarif`.

To keep the findings in the repository's Security tab as well, write a SARIF file and upload it:

```yaml
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@v7
      - uses: nicoleyangcoding/env-drift@v0
        with:
          sarif: env-drift.sarif
      - uses: github/codeql-action/upload-sarif@v4
        if: always()
        with:
          sarif_file: env-drift.sarif
```

Paths in the SARIF file are relative to the folder you run `env-drift` from, so run it from the repository root.

## pre-commit

To check before every commit, add this to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/nicoleyangcoding/env-drift
    rev: v0.16.0
    hooks:
      - id: env-drift
```

Pass options with `args`, for example `args: [--strict, --ignore, "DEBUG_*"]`.

## Limits

`env-drift` reads code; it doesn't run it. A name built at runtime, like `process.env[name]`, can't be seen. Those reads are skipped rather than guessed at.

## Privacy

It reads variable *names* from your source code, and names and values from the example file, so it can warn when a value there looks like a real secret. It only opens `.env` when you pass `--local`, and then reads just the names in it. It never prints values, and makes no network requests. It only writes to a file when you pass `--fix`, and then only to the example file.

## Contributing

Support for another language is usually a single regular expression. See [CONTRIBUTING.md](CONTRIBUTING.md). Planned work is in [ROADMAP.md](ROADMAP.md).

## License

[MIT](LICENSE)
