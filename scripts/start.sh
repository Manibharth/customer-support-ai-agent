#!/usr/bin/env bash
# Start backend (127.0.0.1:8000) and frontend (127.0.0.1:5173) in the background.
# Never kills unrelated processes: if a port is taken by something else we stop and tell you.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
RUN="$ROOT/data/run"; LOGS="$ROOT/data/logs"
mkdir -p "$RUN" "$LOGS"
BACKEND_PORT="${BACKEND_PORT:-8000}"; FRONTEND_PORT="${FRONTEND_PORT:-5173}"

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[error]\033[0m %s\n' "$*"; exit 1; }

[ -x backend/.venv/bin/python ] || die "Run 'make setup' first."
[ -f backend/.env ] || die "backend/.env missing. Run 'make setup'."

running() { [ -f "$RUN/$1.pid" ] && kill -0 "$(cat "$RUN/$1.pid")" 2>/dev/null; }
port_busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

OLLAMA_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
if ! curl -fsS -m 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  if command -v ollama >/dev/null 2>&1; then
    say "Starting Ollama"
    if [ -d /Applications/Ollama.app ]; then open -a Ollama || true; else (nohup ollama serve > "$LOGS/ollama.log" 2>&1 &); fi
    sleep 3
  fi
  curl -fsS -m 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1 || printf '\033[1;33m[warn]\033[0m Ollama not reachable; AI answers will use verified templates.\n'
fi

if running backend; then
  say "Backend already running (pid $(cat "$RUN/backend.pid"))"
else
  port_busy "$BACKEND_PORT" && die "Port $BACKEND_PORT is used by another process: $(lsof -nP -iTCP:$BACKEND_PORT -sTCP:LISTEN | awk 'NR==2{print $1" pid "$2}'). Stop it or set BACKEND_PORT."
  say "Starting backend on http://127.0.0.1:$BACKEND_PORT"
  (cd backend && nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" --workers 1 \
      < /dev/null > "$LOGS/backend.out" 2>&1 & echo $! > "$RUN/backend.pid"; disown) 3>&- 4>&- 5>&-
fi

if running frontend; then
  say "Frontend already running (pid $(cat "$RUN/frontend.pid"))"
else
  port_busy "$FRONTEND_PORT" && die "Port $FRONTEND_PORT is used by another process: $(lsof -nP -iTCP:$FRONTEND_PORT -sTCP:LISTEN | awk 'NR==2{print $1" pid "$2}'). Stop it or set FRONTEND_PORT."
  say "Starting frontend on http://localhost:$FRONTEND_PORT"
  (cd frontend && VITE_BACKEND_URL="http://127.0.0.1:$BACKEND_PORT" nohup node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort \
      < /dev/null > "$LOGS/frontend.out" 2>&1 & echo $! > "$RUN/frontend.pid"; disown) 3>&- 4>&- 5>&-
fi

for _ in $(seq 1 40); do
  curl -fsS -m 2 "http://127.0.0.1:$BACKEND_PORT/api/v1/health" >/dev/null 2>&1 && break; sleep 1
done
curl -fsS -m 2 "http://127.0.0.1:$BACKEND_PORT/api/v1/health" >/dev/null 2>&1 || die "Backend did not become healthy; see $LOGS/backend.out"
for _ in $(seq 1 30); do curl -fsS -m 2 "http://127.0.0.1:$FRONTEND_PORT" >/dev/null 2>&1 && break; sleep 1; done

say "Ready:"
echo "    Frontend  http://localhost:$FRONTEND_PORT"
echo "    Backend   http://localhost:$BACKEND_PORT"
echo "    API docs  http://localhost:$BACKEND_PORT/docs"
echo "    Logs      $LOGS"
