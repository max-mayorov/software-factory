# Install the software factory

You are a coding agent installing this factory into the user's project. Copy
what's generic, adapt what's repo-specific, verify it, and report. Work in the
project's root. Don't clone this repository.

The source is the folder the user pointed you at. On GitHub, read files from
`https://raw.githubusercontent.com/max-mayorov/software-factory/main/<path>`.

## 0. Check the project

Stop and tell the user if any of these fail:

- It's a git repo with an `origin` on GitHub, and `gh auth status` shows a user
  who can push to it and manage its labels.
- Its default branch (`gh api repos/{owner}/{repo} --jq .default_branch`)
  exists on `origin`.
- `claude --version` is 2.1.257 or later.
- `python3 --version` is 3.10 or later. The scripts use the standard library
  plus psycopg, for job state in Postgres (step 1).
- There is a Postgres for job state: Docker with `docker compose` for the
  bundled one, or a database the user gives you.
- None of the files in step 1 already exist. If one does, show the user the
  clash and ask before overwriting.

## 1. Copy

Copy these files to the same paths in the project, unchanged:

```
.claude/skills/factory/SKILL.md
.claude/agents/intake.md
.claude/agents/spec-writer.md
.claude/agents/builder.md
.claude/agents/reviewer-code.md
.claude/agents/reviewer-security.md
.claude/agents/reviewer-ux.md
.claude/agents/reviewer-ui.md
.claude/agents/approver.md
factory/config.json
factory/checks.sh
factory/bin/job
factory/bin/jobstore.py
factory/bin/gate
factory/bin/route
factory/bin/dashboard
factory/dashboard.html
docker-compose.yml
requirements.txt
```

```bash
SRC=https://raw.githubusercontent.com/max-mayorov/software-factory/main
for f in <the paths above>; do
  mkdir -p "$(dirname "$f")" && curl -fsSL "$SRC/$f" -o "$f"
done
chmod +x factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route factory/bin/dashboard
```

**Postgres.** Job state is a row per job in Postgres; the agents' files stay in
`factory/jobs/`. Start the bundled database and point the scripts at it:

```bash
docker compose up -d
export FACTORY_DATABASE_URL=postgresql://factory:factory@localhost:5432/factory
```

Without `FACTORY_DATABASE_URL` the scripts use the standard `PGHOST`, `PGPORT`,
`PGUSER`, `PGPASSWORD` and `PGDATABASE` variables; with neither, they stop and
say so. Tell the user to export it in the shell that runs Claude Code, so the
scripts, the builder's Stop hook and the dashboard all see it. The table is
created on first use.

Make psycopg importable for the scripts, which run under the `python3` on
PATH. Either create a venv at the project root, which `factory/bin/jobstore.py`
finds by itself:

```bash
python3 -m venv .venv && .venv/bin/pip install 'psycopg[binary]>=3.1,<4'
```

or install `psycopg[binary]>=3.1,<4` into the `python3` on PATH.

If the project already has factory job state in `factory/jobs/*/job.json`,
load it into the database with `factory/bin/job import`. It adds only the jobs
that aren't stored yet and leaves the files alone.

Don't copy `README.md`, `DESIGN.md`, `INSTALL.md`, `LICENSE`, `examples/` or
`docs/`. They describe the reference, not the user's project.

## 2. Adapt

**`factory/checks.sh`.** Replace the placeholder with the project's real
checks: install dependencies if a fresh worktree needs them, then lint,
typecheck, tests and build, whichever the project has. Find them in
`AGENTS.md`, `CLAUDE.md`, `package.json` scripts, `Makefile`, `pyproject.toml`
and CI config. The script runs with a job's worktree as its working directory.
It must be non-interactive, must not rewrite files (no `--fix`, no
`--update-snapshots`), and must exit non-zero on any failure. Keep
`set -euo pipefail`.

**`factory/config.json`.**

- `base_branch`: the default branch.
- `merge_method`: `merge`, `squash` or `rebase`, one the repo allows
  (`gh api repos/{owner}/{repo} --jq '{allow_merge_commit, allow_squash_merge, allow_rebase_merge}'`).
- `protected_paths`: keep the two factory entries and don't add the project's
  tests. Features legitimately change existing tests (a new required field
  changes every fixture), and a protected test blocks the job with no way
  through. The code reviewer catches weakened or special-cased tests instead.
  Add a path only when no job should ever change it. They are fnmatch
  patterns, so `*` also matches `/`.
- `ports`: move `base` if the project already uses ports 5100–5199.
- Leave `concurrency`, `max_rounds`, `routing`, `surface_reviewers` and
  `prices_usd_per_mtok` as they are unless the user asks.

**Agents.** The checklists are general on purpose. Tailor them to the stack
without changing their structure, file names, first-line formats or one-line
replies:

- `reviewer-security.md`: this project's hot spots (its auth, its data access
  rules, its payment and webhook code, where user input meets queries or HTML).
- `reviewer-ui.md`: where the design tokens, theme and shared components live.
- `reviewer-ux.md`: the kinds of users the app has.
- `approver.md`: what a human must always see in this project, added to the
  ESCALATE list.
- `intake.md`: one line under **Decide** saying what the project is for, so
  intake can tell what belongs.

**`AGENTS.md`** (or `CLAUDE.md`, whichever the project uses; create `AGENTS.md`
if neither exists). Every agent reads it. Make sure it says:

- how to set up a fresh checkout (install dependencies, env files to copy);
- how to start the dev server on a given port, if the project has one;
- the validation commands, matching `factory/checks.sh`.

Then add a short section:

```markdown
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
```

**`.gitignore`.** Append these two lines:

```gitignore
/factory/jobs/
/.worktrees/
```

`factory/jobs/` is runtime state (specs, reviews, check logs) local to the
machine running the factory. If you created `.venv/` for psycopg and the
project doesn't ignore it yet, add `/.venv/` too. Each job's worktree is a full
checkout in `.worktrees/<job-id>`. Neither belongs in the repo. Everything you
copied in step 1 does: the skill in `.claude/skills/factory/`, the agents in
`.claude/agents/` and the rest of `factory/` are part of the project and get
committed, so ignore only these two paths, never `.claude/` or `factory/`.

**Labels.** Create them on GitHub:

```bash
gh api repos/{owner}/{repo}/labels -f name=factory -f color=5319E7 -f description="Build this with the software factory"
gh api repos/{owner}/{repo}/labels -f name=factory:needs-info -f color=FBCA04 -f description="The factory asked the author a question"
gh api repos/{owner}/{repo}/labels -f name=factory:needs-human -f color=D93F0B -f description="The factory needs a human decision on the PR"
```

## 3. Verify

1. In the project root, on the current branch, `bash factory/checks.sh` exits 0.
   If it fails there, the factory can never pass a job: fix the
   script (not the project) or tell the user what's broken.
2. With `FACTORY_DATABASE_URL` set, `factory/bin/job queue` runs without an
   error.
3. Each file in `.claude/agents/` has only these frontmatter keys: `name`,
   `description`, `tools`, `model`, `effort` on intake, and `hooks` on the builder. Claude Code
   ignores unknown keys without a warning, so a typo silently changes behaviour.
4. `python3 -m json.tool factory/config.json` succeeds.
5. `git check-ignore factory/jobs/x .worktrees/x` prints both paths, and
   `git status --porcelain --untracked-files=all` lists every file from step 1
   (the skill, the agents and `factory/`) as committable.

## 4. Hand over

Stay on the branch the user is on: don't create or check out another branch.
Commit the install there with a one-line message and show the user the diff.
Ask before pushing: the factory branches every job from `origin/<base_branch>`,
so the install must be on that branch there before the first run.

Then tell the user, in a few lines:

- Label one or two small issues `factory`, then run `/factory run` in Claude
  Code from the project root.
- Every job ends as a PR. The approver merges what it approves; the rest wait
  labeled `factory:needs-human`. Approve one by merging it on GitHub, or tell
  the factory what to change with `/factory <anything>`.
- Intake runs on Opus 5.5 at high effort, once per issue.
- To start carefully, set `concurrency` to 1 in `factory/config.json` and read
  every PR until they trust it.
