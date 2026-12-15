#!/usr/bin/env bash
# The repo's checks. Exit 0 only when the branch is fit to review.
#
# The gate runs this script from the main checkout with the job's worktree as
# the working directory. Keep it fast, deterministic and non-interactive: no
# watch modes, no prompts, nothing that rewrites files.
#
# This repo is the factory itself, so the checks cover its scripts, config,
# agents and any Python tests under tests/.
set -euo pipefail

PY=python3
# Dependencies, if the branch declares any, go in a per-worktree venv.
if [ -f requirements.txt ]; then
  [ -x .venv/bin/python ] || python3 -m venv .venv
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
  PY=.venv/bin/python
fi

# Python scripts compile (bin/* have no .py suffix).
for f in factory/bin/*; do
  if head -1 "$f" | grep -q python; then
    "$PY" -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$f"
  fi
done
find . -name '*.py' -not -path './.venv/*' -not -path './.worktrees/*' -print0 \
  | xargs -0 -r "$PY" -m py_compile

# Shell scripts parse.
for f in factory/checks.sh factory/bin/*; do
  if head -1 "$f" | grep -q -E 'bash|sh$'; then bash -n "$f"; fi
done

# JSON config parses.
"$PY" -m json.tool factory/config.json > /dev/null

# Agent frontmatter uses only known keys.
"$PY" - <<'PY'
import pathlib, sys
allowed = {"name", "description", "tools", "model", "effort", "hooks"}
bad = []
for p in sorted(pathlib.Path(".claude/agents").glob("*.md")):
    lines = p.read_text().split("\n")
    assert lines[0] == "---", f"{p}: no frontmatter"
    end = lines.index("---", 1)
    for line in lines[1:end]:
        if line and not line[0].isspace() and ":" in line:
            key = line.split(":", 1)[0]
            if key not in allowed:
                bad.append(f"{p}: unknown frontmatter key {key!r}")
if bad:
    sys.exit("\n".join(bad))
PY

# Tests, if any.
if [ -d tests ]; then
  "$PY" -m unittest discover -s tests -t . -v
fi

echo "checks: ok"
