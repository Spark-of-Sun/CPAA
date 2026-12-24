#!/bin/bash
# One step: checks what is needed, runs all six tests and writes test.md.
#   ./tests/simulated_user/run_tests.sh          all tests
#   ./tests/simulated_user/run_tests.sh hi       only one
cd "$(dirname "$0")/../.." || exit 1
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
docker info >/dev/null 2>&1 || { echo "Start Docker first, then run this again."; exit 1; }
[ -n "$GEMINI_API_KEY" ] || grep -qE '^(GEMINI|GOOGLE)_API_KEY=.+' .env 2>/dev/null || { echo "Put GEMINI_API_KEY in .env first."; exit 1; }
echo "Running. With the free Gemini key all six take about 10 minutes."
"$PY" tests/simulated_user/benchmark.py "$@" 2>tests/simulated_user/run.log | grep -E --line-buffered '^(PASS|FAIL|RESULT|#|\||\*\*|- )|changing to'
[ "${PIPESTATUS[0]}" = 0 ] && echo "Done. Results are in tests/simulated_user/test.md" || { echo "It stopped with an error:"; tail -5 tests/simulated_user/run.log; exit 1; }
