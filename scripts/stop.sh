#!/usr/bin/env bash
# Stop only the process trees started by scripts/start.sh (tracked by pid files). Ollama is left running.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$ROOT/data/run"

descendants() {
  local kids
  kids=$(pgrep -P "$1" 2>/dev/null || true)
  for k in $kids; do descendants "$k"; echo "$k"; done
}

for svc in frontend backend; do
  f="$RUN/$svc.pid"
  if [ -f "$f" ]; then
    pid=$(cat "$f")
    if kill -0 "$pid" 2>/dev/null; then
      tree="$(descendants "$pid") $pid"
      kill -TERM $tree 2>/dev/null
      for _ in 1 2 3 4 5; do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
      kill -0 "$pid" 2>/dev/null && kill -KILL $tree 2>/dev/null
      echo "Stopped $svc (pid $pid)"
    else
      echo "$svc was not running"
    fi
    rm -f "$f"
  else
    echo "$svc: no pid file (not started by make start)"
  fi
done
