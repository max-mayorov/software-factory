# AGENTS.md

This repo is a software factory for Claude Code: a skill (`.claude/skills/factory/`),
agents (`.claude/agents/`), stdlib Python scripts (`factory/bin/`), a config
(`factory/config.json`), a dashboard (`factory/dashboard.html`, served by
`factory/bin/dashboard`) and a Postgres for job state (`docker-compose.yml`).
`README.md`, `DESIGN.md` and `INSTALL.md` describe it; keep them in step with
any behaviour change.

## Setup

A fresh checkout needs `python3` (3.10+), `git` and an authenticated `gh`.
`factory/checks.sh` installs `requirements.txt` (psycopg) into `.venv/`, where
the scripts find it; outside the checks, run
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
Docker is available for local services. Job state is in Postgres: start it
with `docker compose up -d` and
`export FACTORY_DATABASE_URL=postgresql://factory:factory@localhost:5432/factory`.

## Dev server

The dashboard: `factory/bin/dashboard --port <port>` (with
`FACTORY_DATABASE_URL` set), then open `http://localhost:<port>/dashboard.html`.
To see example data, copy `examples/jobs/` to `factory/jobs/`, then run
`factory/bin/job import`.

## Validation

`bash factory/checks.sh` from the repo root. It compiles the Python scripts,
parses the shell scripts and `factory/config.json`, checks agent frontmatter
keys, and runs `python3 -m unittest discover -s tests -t .` when `tests/` exists.
Tests needing a service should start it themselves or skip with a clear
message when it is unavailable. The database tests use
`FACTORY_TEST_DATABASE_URL` when it is set, otherwise a throwaway `postgres:16`
Docker container; they never touch `FACTORY_DATABASE_URL`.

## Software factory

`/factory run` builds every open GitHub issue labeled `factory` through
intake → spec → build → gate → review → approve, one PR per issue. Job state
is in Postgres (`FACTORY_DATABASE_URL`); `factory/bin/job` is its only writer.
The agents' files are in `factory/jobs/` (gitignored). Checks:
`factory/checks.sh`. Dashboard: `factory/bin/dashboard`, then open
http://localhost:8000/dashboard.html.

Each job works in its own git worktree, a full checkout of the repo at
`.worktrees/<job-id>` (gitignored). A tool run from the repo root that doesn't
read `.gitignore` sees those copies too; exclude `.worktrees/` in its config.
