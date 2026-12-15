# AGENTS.md

This repo is a software factory for Claude Code: a skill (`.claude/skills/factory/`),
agents (`.claude/agents/`), stdlib Python scripts (`factory/bin/`), a config
(`factory/config.json`) and a static dashboard (`factory/dashboard.html`).
`README.md`, `DESIGN.md` and `INSTALL.md` describe it; keep them in step with
any behaviour change.

## Setup

A fresh checkout needs only `python3` (3.10+), `git` and an authenticated `gh`.
If `requirements.txt` exists, `factory/checks.sh` installs it into `.venv/`.
Docker is available for local services.

## Dev server

The dashboard: `cd factory && python3 -m http.server <port>`, then open
`http://localhost:<port>/dashboard.html`. Copy `examples/jobs/` to
`factory/jobs/` to see example data.

## Validation

`bash factory/checks.sh` from the repo root. It compiles the Python scripts,
parses the shell scripts and `factory/config.json`, checks agent frontmatter
keys, and runs `python3 -m unittest discover -s tests -t .` when `tests/` exists.
Tests needing a service should start it themselves or skip with a clear
message when it is unavailable.

## Software factory

`/factory run` builds every open GitHub issue labeled `factory` through
intake → spec → build → gate → review → approve, one PR per issue. State is in
`factory/jobs/` (gitignored); `factory/bin/job` is its only writer. Checks:
`factory/checks.sh`. Dashboard: `cd factory && python3 -m http.server`, then
open http://localhost:8000/dashboard.html.

Each job works in its own git worktree, a full checkout of the repo at
`.worktrees/<job-id>` (gitignored). A tool run from the repo root that doesn't
read `.gitignore` sees those copies too; exclude `.worktrees/` in its config.
