#!/usr/bin/env bash
# Runs every automated test in the project. No MongoDB, no AI model download needed.
#   ./run-tests.sh            -> all suites
#   ./run-tests.sh python     -> only the Python suites (AI + auth)
#   ./run-tests.sh backend    -> only the Spring Boot (JUnit) suite
#   ./run-tests.sh frontend   -> only frontend tests, lint and build

set -uo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$PROJECT_ROOT/.ai-venv"
ONLY="${1:-all}"
FAILED=()

run_python() {
    echo "=== Python: AI service + auth service ==="
    if [[ ! -x "$VENV/bin/python" ]]; then
        python3 -m venv "$VENV" || { FAILED+=("python-venv"); return; }
    fi
    "$VENV/bin/python" -m pip install -q -r "$PROJECT_ROOT/requirements-test.txt" || { FAILED+=("python-install"); return; }
    "$VENV/bin/python" -m pytest -q "$PROJECT_ROOT/ai-service-python/tests" || FAILED+=("ai-service")
    "$VENV/bin/python" -m pytest -q "$PROJECT_ROOT/auth-service-python/tests" || FAILED+=("auth-service")
}

run_backend() {
    echo "=== Spring Boot backend (JUnit) ==="
    (cd "$PROJECT_ROOT/backend-springboot" && mvn -q -B test) || FAILED+=("backend")
}

run_frontend() {
    echo "=== Frontend tests, lint and build ==="
    (cd "$PROJECT_ROOT/frontend" && { [[ -d node_modules ]] || npm ci; } && npm test && npm run lint && npm run build) || FAILED+=("frontend")
}

case "$ONLY" in
    python)   run_python ;;
    backend)  run_backend ;;
    frontend) run_frontend ;;
    all)      run_python; run_backend; run_frontend ;;
    *) echo "Unknown suite: $ONLY (use all|python|backend|frontend)"; exit 2 ;;
esac

echo
if [[ ${#FAILED[@]} -eq 0 ]]; then
    echo "ALL TESTS PASSED ($ONLY)"
else
    echo "FAILED: ${FAILED[*]}"
    exit 1
fi
