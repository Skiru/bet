#!/bin/sh
# Sofa Control gates: the panel's own checks, then the pipeline's gates unchanged
# (CLAUDE.md "Gates before a commit"), then: no change under src/bet/sofa, scripts/sofa.
set -u
APP="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$APP/../.." && pwd)"
fail=0
step() { echo "== $*"; }
cd "$APP" || exit 2
step "panel pytest";  ./.venv/bin/python -m pytest || fail=1
step "panel ruff";    ./.venv/bin/ruff check sofa_control probes tests || fail=1
step "panel mypy";    ./.venv/bin/mypy || fail=1
cd "$REPO" || exit 2
step "pipeline diff (src/bet/sofa scripts/sofa) must be empty"
if [ -n "$(git status --porcelain -- src/bet/sofa scripts/sofa)" ]; then git status --porcelain -- src/bet/sofa scripts/sofa; fail=1; fi
if [ "${SKIP_PIPELINE_GATES:-0}" != "1" ]; then
  step "pipeline pytest"; .venv/bin/python -m pytest tests/sofa -q -p no:cacheprovider 2>&1 | tail -2 || fail=1
  step "pipeline ruff";   .venv/bin/python -m ruff check src/bet/sofa scripts/sofa || fail=1
  step "pipeline mypy";   .venv/bin/python -m mypy --strict --no-incremental src/bet/sofa scripts/sofa 2>&1 | tail -2 || fail=1
  step "test registry";   PYTHONPATH=src:. .venv/bin/python scripts/sofa/check_test_registry.py 2>&1 | tail -2 || fail=1
fi
[ $fail -eq 0 ] && echo "GATES: OK" || echo "GATES: FAILED"
exit $fail
