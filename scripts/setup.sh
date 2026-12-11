#!/usr/bin/env bash
# One-time setup for macOS (Apple Silicon). Idempotent; never installs anything system-wide
# and never uses sudo. Re-run any time.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[error]\033[0m %s\n' "$*"; exit 1; }

# --- Python ---------------------------------------------------------------------------
PY=""
for cand in python3.12 /opt/homebrew/bin/python3.12 python3.13 /opt/homebrew/bin/python3.13 python3.11 python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    v=$("$cand" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
    case "$v" in 3.11|3.12|3.13) PY="$cand"; break;; esac
  fi
done
[ -n "$PY" ] || die "Python 3.11-3.13 is required. Install it with: brew install python@3.12"
say "Using $($PY --version) ($PY)"

if [ ! -x backend/.venv/bin/python ]; then
  say "Creating virtual environment backend/.venv"
  "$PY" -m venv backend/.venv
fi
say "Installing backend dependencies (locked versions)"
backend/.venv/bin/python -m pip install -q --upgrade pip
if [ -f backend/requirements.lock.txt ]; then
  backend/.venv/bin/python -m pip install -q -r backend/requirements.lock.txt
else
  backend/.venv/bin/python -m pip install -q -r backend/requirements.txt
fi

# --- Environment file with a freshly generated secret ----------------------------------
if [ ! -f backend/.env ]; then
  say "Generating backend/.env with a random SECRET_KEY"
  SECRET=$(backend/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')
  sed "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET}|" backend/.env.example > backend/.env
  chmod 600 backend/.env
elif ! grep -Eq '^SECRET_KEY=.{32,}' backend/.env; then
  say "backend/.env has no valid SECRET_KEY; generating one (current access tokens become invalid)"
  SECRET=$(backend/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')
  if grep -q '^SECRET_KEY=' backend/.env; then
    sed -i '' "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET}|" backend/.env
  else
    printf 'SECRET_KEY=%s\n' "$SECRET" >> backend/.env
  fi
  chmod 600 backend/.env
else
  say "backend/.env already exists (kept)"
fi
mkdir -p data/uploads data/chromadb data/sqlite data/logs

# --- Node / frontend --------------------------------------------------------------------
command -v node >/dev/null 2>&1 || die "Node.js 20+ is required. Install it with: brew install node"
say "Installing frontend dependencies (npm ci)"
(cd frontend && if [ -f package-lock.json ]; then npm ci --no-fund --no-audit; else npm install --no-fund --no-audit; fi)

# --- Ollama -------------------------------------------------------------------------------
OLLAMA_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
if command -v ollama >/dev/null 2>&1; then
  if ! curl -fsS -m 3 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
    say "Starting Ollama in the background (ollama serve)"
    if [ -d /Applications/Ollama.app ]; then open -a Ollama || true; else (nohup ollama serve > data/logs/ollama.log 2>&1 &); fi
    for _ in $(seq 1 20); do curl -fsS -m 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1 && break; sleep 1; done
  fi
  if curl -fsS -m 3 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
    for m in "${OLLAMA_MODEL:-qwen2.5:3b}" "${EMBEDDING_MODEL:-nomic-embed-text}"; do
      if ollama list | awk 'NR>1{print $1}' | grep -Eq "^${m}(:latest)?$"; then say "Model $m present"; else say "Pulling $m"; ollama pull "$m"; fi
    done
  else
    warn "Ollama is not reachable at $OLLAMA_URL. The app will run, but AI answers use verified templates until it is."
  fi
else
  warn "Ollama is not installed (brew install ollama). Non-AI features still work."
fi

say "Applying database migrations"
(cd backend && .venv/bin/python -c 'from app.database.init_db import upgrade_db; upgrade_db()')
say "Setup complete. Next: make seed && make start"
