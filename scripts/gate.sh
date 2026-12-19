#!/usr/bin/env bash
# The release gate: run every check and record the result against the exact commit, before a release.
#   ./scripts/gate.sh            -> appends one row to gate/records.csv; exits non-zero if any check fails
# A release (AUTO_RELEASE=1, or python -m harness.go <order>) should only follow a passing row for HEAD.
set -u
cd "$(dirname "$0")/.."
mkdir -p gate
commit=$(git rev-parse --short HEAD 2>/dev/null || echo unknown)
dirty=$(git status --porcelain -- harness tests 2>/dev/null | wc -l | tr -d ' ')
when=$(date -u +%Y-%m-%dT%H:%M:%SZ)
py=${PYTHON:-.venv/bin/python}
out=$(HARNESS_DATA=$(mktemp -d) "$py" -m pytest -q 2>&1 | tail -1)
status=$?
case "$out" in *failed*|*error*) result=fail ;; *passed*) result=pass ;; *) result=fail ;; esac
[ -f gate/records.csv ] || echo "utc,commit,uncommitted_code_files,result,pytest_summary" > gate/records.csv
echo "$when,$commit,$dirty,$result,\"$out\"" >> gate/records.csv
echo "gate: $result at $commit ($out)"
[ "$result" = pass ]
