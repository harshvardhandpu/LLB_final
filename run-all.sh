#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"
AI_VENV="$PROJECT_ROOT/.ai-venv"
BACKEND_JAR="$PROJECT_ROOT/backend-springboot/target/legal-document-analyzer-1.0.0.jar"
PID_DIR="$PROJECT_ROOT/.run"
LOG_DIR="$PID_DIR/logs"

AI_PORT="${AI_PORT:-5000}"
AUTH_PORT="${AUTH_PORT:-5001}"
BACKEND_PORT="${BACKEND_PORT:-8080}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
MONGO_PORT="${MONGO_PORT:-27017}"

for cmd in python3 java curl mvn npm ps; do
    if ! command -v "$cmd" >/dev/null; then
        echo "Missing required command: $cmd" >&2
        exit 1
    fi
done

port_is_open() {
    (echo >"/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1
}

is_running() {
    local pid_file="$PID_DIR/$1.pid"
    local pid state
    [[ -f "$pid_file" ]] || return 1
    read -r pid <"$pid_file" || return 1
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
    state="$(ps -p "$pid" -o stat=)"
    [[ -n "$state" && "$state" != Z* ]]
}

check_port() {
    local name="$1"
    local port="$2"
    if is_running "$name"; then
        local pid_file="$PID_DIR/$name.pid"
        local running_port
        running_port="$(sed -n '2p' "$pid_file")"
        if [[ "$running_port" != "$port" ]]; then
            echo "$name is already running with another configuration. Run ./stop-all.sh before changing ports." >&2
            exit 1
        fi
    elif port_is_open "$port"; then
        echo "Port $port is already in use. Stop the other $name service or choose a different port." >&2
        exit 1
    fi
}

wait_for() {
    local name="$1"
    local endpoint="$2"
    local attempts="$3"
    for ((i = 1; i <= attempts; i++)); do
        if [[ "$endpoint" == http://* ]]; then
            curl -fsS --max-time 2 "$endpoint" >/dev/null 2>&1 && return 0
        else
            port_is_open "$endpoint" && return 0
        fi
        if ! is_running "$name"; then
            break
        fi
        sleep 1
    done
    echo "$name failed to become ready. See $LOG_DIR/$name.log" >&2
    tail -n 12 "$LOG_DIR/$name.log" >&2 || true
    return 1
}

start_service() {
    local name="$1"
    local port="$2"
    shift 2
    if is_running "$name"; then
        echo "$name is already running."
        return
    fi
    echo "Starting $name..."
    nohup python3 -c 'import os, sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' "$@" \
        </dev/null >"$LOG_DIR/$name.log" 2>&1 &
    printf '%s\n' "$!" "$port" >"$PID_DIR/$name.pid"
}

check_port ai "$AI_PORT"
check_port auth "$AUTH_PORT"
check_port backend "$BACKEND_PORT"
check_port frontend "$FRONTEND_PORT"

if ! port_is_open "$MONGO_PORT" && ! command -v mongod >/dev/null; then
    echo "No MongoDB is listening on port $MONGO_PORT and mongod was not found." >&2
    echo "Install MongoDB Community Server or start MongoDB with Docker." >&2
    exit 1
fi

mkdir -p "$LOG_DIR" "$PID_DIR/mongo-data"
if [[ -z "${JWT_SECRET_KEY:-}" ]]; then
    secret_file="$PID_DIR/jwt-secret"
    if [[ ! -s "$secret_file" ]]; then
        (umask 077; python3 -c 'import secrets; print(secrets.token_hex(32))' >"$secret_file")
    fi
    JWT_SECRET_KEY="$(cat "$secret_file")"
fi
printf '%s' "$JWT_SECRET_KEY" | python3 -c 'import sys; sys.exit(0 if len(sys.stdin.buffer.read()) >= 32 else "JWT_SECRET_KEY must be at least 32 UTF-8 bytes.")'
export JWT_SECRET_KEY
export MONGO_URI="mongodb://127.0.0.1:$MONGO_PORT/${MONGO_DATABASE:-llb_mini}"

if [[ ! -x "$AI_VENV/bin/python" ]]; then
    python3 -m venv "$AI_VENV"
fi
if [[ "${SKIP_MODEL_LOAD:-0}" == 1 ]]; then
    if ! "$AI_VENV/bin/python" -c 'import flask, flask_cors' >/dev/null 2>&1; then
        "$AI_VENV/bin/python" -m pip install 'Flask>=3,<4' 'Flask-CORS>=4'
    fi
elif ! "$AI_VENV/bin/python" -c 'import flask, flask_cors, torch, transformers, sentencepiece' >/dev/null 2>&1; then
    "$AI_VENV/bin/python" -m pip install -r ai-service-python/requirements.txt
fi
if ! "$AI_VENV/bin/python" -c 'import flask_pymongo, flask_jwt_extended, pymongo' >/dev/null 2>&1; then
    "$AI_VENV/bin/python" -m pip install -r auth-service-python/requirements.txt
fi

if ! is_running frontend && [[ ! -d frontend/node_modules ]]; then
    npm --prefix frontend ci
fi
if ! is_running backend; then
    mvn -q -B -f backend-springboot/pom.xml -DskipTests package
fi

if port_is_open "$MONGO_PORT"; then
    echo "Using MongoDB on port $MONGO_PORT."
else
    start_service mongo "$MONGO_PORT" mongod --bind_ip 127.0.0.1 --port "$MONGO_PORT" --dbpath "$PID_DIR/mongo-data"
    wait_for mongo "$MONGO_PORT" 30
fi
start_service ai "$AI_PORT" env PYTHONUNBUFFERED=1 FLASK_DEBUG=0 AI_HOST=127.0.0.1 AI_PORT="$AI_PORT" \
    "$AI_VENV/bin/python" "$PROJECT_ROOT/ai-service-python/app/main.py"
start_service auth "$AUTH_PORT" env PYTHONUNBUFFERED=1 FLASK_DEBUG=0 AUTH_HOST=127.0.0.1 AUTH_PORT="$AUTH_PORT" \
    "$AI_VENV/bin/python" "$PROJECT_ROOT/auth-service-python/app.py"
start_service backend "$BACKEND_PORT" java -jar "$BACKEND_JAR" --server.address=127.0.0.1 --server.port="$BACKEND_PORT" \
    --spring.data.mongodb.uri="$MONGO_URI" --ai.service.url="http://127.0.0.1:$AI_PORT"
start_service frontend "$FRONTEND_PORT" env AUTH_SERVICE_URL="http://127.0.0.1:$AUTH_PORT" BACKEND_URL="http://127.0.0.1:$BACKEND_PORT" \
    npm --prefix "$PROJECT_ROOT/frontend" run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort

wait_for auth "http://127.0.0.1:$AUTH_PORT/api/auth/health" 30
wait_for backend "http://127.0.0.1:$BACKEND_PORT/api/documents/health" 60
wait_for frontend "http://127.0.0.1:$FRONTEND_PORT" 30
wait_for ai "http://127.0.0.1:$AI_PORT/health" 600
mode="$(curl -fsS "http://127.0.0.1:$AI_PORT/health" | python3 -c 'import json, sys; print(json.load(sys.stdin)["analysis_mode"])')"

echo "Open http://127.0.0.1:$FRONTEND_PORT (analysis mode: $mode)"
echo "Logs: $LOG_DIR"
echo "To stop this stack: ./stop-all.sh"
