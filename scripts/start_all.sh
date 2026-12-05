#!/usr/bin/env bash
# SokoSweep — start/stop/status helper for the API + dashboard.
#
# The Python bridge serves both the JSON API and the built React dashboard on
# one origin, so a single process is enough for normal use. Pass --dev to also
# run the Vite dev server (hot reload) on port 8443 when Node is available.
#
# Usage:
#   scripts/start_all.sh [start] [--dev] [--offline]
#   scripts/start_all.sh stop
#   scripts/start_all.sh restart [--dev] [--offline]
#   scripts/start_all.sh status
#   scripts/start_all.sh logs [api|dashboard]
#   scripts/start_all.sh doctor
#
# Environment overrides:
#   SOKOSWEEP_API_HOST=0.0.0.0   expose the dashboard/API on the LAN
#   SOKOSWEEP_API_PORT=8000
#   SOKOSWEEP_DASHBOARD_PORT=8443
#   SOKOSWEEP_OFFLINE=1          skip network sync (weekend/CI)
#   SOKOSWEEP_HEALTH_TIMEOUT=120 seconds to wait for the API (cold import of ML deps)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="$ROOT/venv/bin/python"
API_HOST="${SOKOSWEEP_API_HOST:-127.0.0.1}"
API_PORT="${SOKOSWEEP_API_PORT:-8000}"
DASH_PORT="${SOKOSWEEP_DASHBOARD_PORT:-8443}"
RUN_DIR="$ROOT/run"
LOG_DIR="$ROOT/logs"
API_PID="$RUN_DIR/api_server.pid"
VITE_PID="$RUN_DIR/vite.pid"
API_LOG="$LOG_DIR/api_server.log"
VITE_LOG="$LOG_DIR/dashboard.log"
NODE_BIN="${SOKOSWEEP_NODE_BIN:-/tmp/opencode/node/bin}"

mkdir -p "$RUN_DIR" "$LOG_DIR"

WITH_VITE=0
OFFLINE="${SOKOSWEEP_OFFLINE:-0}"
COMMAND="start"
LOG_TARGET="api"
for arg in "$@"; do
  case "$arg" in
    start|stop|restart|status|logs|doctor) COMMAND="$arg" ;;
    --dev) WITH_VITE=1 ;;
    --offline) OFFLINE=1 ;;
    api|dashboard|vite) LOG_TARGET="$arg" ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

if [[ ! -x "$PY" ]]; then
  echo "error: virtualenv python not found at $PY" >&2
  echo "       create it with: python3 -m venv venv && ./venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

pid_alive() {
  [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null
}

stop_one() {
  local pidfile="$1" name="$2"
  if pid_alive "$pidfile"; then
    local pid
    pid="$(cat "$pidfile")"
    echo "stopping $name (pid $pid)"
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.25
    done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
  else
    echo "$name not running"
  fi
  rm -f "$pidfile"
}

wait_for_health() {
  local url="http://127.0.0.1:$API_PORT/api/health"
  # Importing pandas/scipy/sklearn/lightgbm can take a while on a cold disk, so
  # allow more than the old 30s before declaring failure.
  local timeout="${SOKOSWEEP_HEALTH_TIMEOUT:-120}"
  local attempts=$(( timeout * 2 ))
  echo -n "waiting for API on $url (up to ${timeout}s)"
  for _ in $(seq 1 "$attempts"); do
    if curl -fsS -m 2 "$url" >/dev/null 2>&1; then
      echo " — ready"
      return 0
    fi
    if ! pid_alive "$API_PID"; then
      echo
      echo "error: API process exited during startup; last log lines:" >&2
      tail -n 20 "$API_LOG" >&2 2>/dev/null || true
      return 1
    fi
    echo -n "."
    sleep 0.5
  done
  echo
  echo "error: API did not become healthy; see $API_LOG" >&2
  tail -n 20 "$API_LOG" >&2 2>/dev/null || true
  return 1
}

wait_for_scan() {
  # A cold scan can take a couple of minutes. The response is persisted, so
  # later restarts are instant; this only blocks the *first* start.
  local url="http://127.0.0.1:$API_PORT/api/signals?bias_timeframe=H1"
  local tmp
  tmp="$(mktemp)"
  echo -n "warming signal scan (first run can take ~2 min)"
  for _ in $(seq 1 40); do
    if curl -fsS -m 20 "$url" -o "$tmp" 2>/dev/null; then
      if "$PY" - "$tmp" <<'PY' >/dev/null 2>&1
import json, sys
rows = json.load(open(sys.argv[1]))
raise SystemExit(0 if isinstance(rows, list) and rows else 1)
PY
      then
        rm -f "$tmp"
        echo " — ready"
        return 0
      fi
    fi
    echo -n "."
    sleep 3
  done
  rm -f "$tmp"
  echo
  echo "warning: signal scan still warming; the dashboard will fill in shortly" >&2
  return 0
}

start_api() {
  if pid_alive "$API_PID"; then
    echo "api already running (pid $(cat "$API_PID"))"
    return 0
  fi
  echo "starting api + dashboard on http://$API_HOST:$API_PORT"
  SOKOSWEEP_OFFLINE="$OFFLINE" nohup "$PY" "$ROOT/api_server.py" \
    --host "$API_HOST" --port "$API_PORT" >>"$API_LOG" 2>&1 &
  echo $! >"$API_PID"
  wait_for_health
  wait_for_scan
}

start_fallback_dashboard() {
  if pid_alive "$VITE_PID"; then
    echo "dashboard dev server already running (pid $(cat "$VITE_PID"))"
    return 0
  fi
  echo "starting fallback dashboard server on http://127.0.0.1:$DASH_PORT (no Node/Vite)"
  nohup "$PY" "$ROOT/scripts/dev_fallback_server.py" --host 127.0.0.1 --port "$DASH_PORT" --dist "$ROOT/dashboard/dist" --api-base "http://127.0.0.1:$API_PORT" >>"$VITE_LOG" 2>&1 &
  echo $! >"$VITE_PID"
}

start_vite() {
  local vite="$ROOT/dashboard/node_modules/.bin/vite"
  if [[ -x "$vite" ]] && PATH="$NODE_BIN:$PATH" command -v node >/dev/null 2>&1; then
    if pid_alive "$VITE_PID"; then
      echo "dashboard dev server already running (pid $(cat "$VITE_PID"))"
      return 0
    fi
    ( cd "$ROOT/dashboard" && PATH="$NODE_BIN:$PATH" "$vite" build ) >>"$VITE_LOG" 2>&1 || {
      echo "warning: dashboard build failed; see $VITE_LOG" >&2
    }
    echo "starting Vite dev server on http://127.0.0.1:$DASH_PORT"
    (
      cd "$ROOT/dashboard"
      exec env PATH="$NODE_BIN:$PATH" "$vite" --host 0.0.0.0 --port "$DASH_PORT"
    ) >>"$VITE_LOG" 2>&1 &
    echo $! >"$VITE_PID"
    sleep 1
    return 0
  fi
  echo "warning: node/vite unavailable; starting fallback dashboard on :$DASH_PORT" >&2
  start_fallback_dashboard
}

show_status() {
  echo "SokoSweep status"
  echo "  api pid:       $(pid_alive "$API_PID" && cat "$API_PID" || echo stopped)"
  echo "  dashboard pid: $(pid_alive "$VITE_PID" && cat "$VITE_PID" || echo 'not running (API serves dist)')"
  if curl -fsS -m 3 "http://127.0.0.1:$API_PORT/api/health" 2>/dev/null; then
    echo
    curl -fsS -m 5 "http://127.0.0.1:$API_PORT/api/signals?bias_timeframe=H1" 2>/dev/null | "$PY" -c '
import json, sys
rows = json.load(sys.stdin)
ready = [r for r in rows if not r.get("error")]
print(f"  signals:       {len(ready)}/{len(rows)} pairs·timeframes ready")
if ready:
    models = [r.get("model") or {} for r in ready]
    validated = sum(1 for m in models if m.get("validated"))
    trades = sum(int(m.get("oos_trades") or 0) for m in models)
    print(f"  models:        {validated}/{len(ready)} validated · {trades} OOS trades")
' || echo "  signals:       warming"
  else
    echo "  api:           unreachable — see $API_LOG"
  fi
  echo "  dashboard:     http://127.0.0.1:$API_PORT/"
  echo "  logs:          $LOG_DIR"
}

doctor() {
  local ok=0
  echo "SokoSweep doctor"
  [[ -x "$PY" ]] && echo "  venv:          ok ($("$PY" --version 2>&1))" || { echo "  venv:          missing"; ok=1; }
  "$PY" -m compileall -q "$ROOT" >/dev/null 2>&1 && echo "  python:        compiles" || { echo "  python:        compile errors"; ok=1; }
  [[ -f "$ROOT/.env" ]] && echo "  .env:          present" || echo "  .env:          missing (alerts/news disabled)"
  [[ -f "$ROOT/dashboard/dist/index.html" ]] && echo "  dashboard:     built" || echo "  dashboard:     dist missing (run with --dev on a Node host)"
  [[ -d "$ROOT/models" ]] && echo "  models:        $(find "$ROOT/models" -name '*.joblib' ! -name '*.previous.joblib' | wc -l) artifacts" || echo "  models:        missing"
  [[ -d "$ROOT/data/historical" ]] && echo "  history:       $(find "$ROOT/data/historical" -name '*.parquet' | wc -l) parquet files" || echo "  history:       missing"
  if PATH="$NODE_BIN:$PATH" command -v node >/dev/null 2>&1; then
    echo "  node:          $(PATH="$NODE_BIN:$PATH" node -v)"
  else
    echo "  node:          not installed (optional; API serves the built dashboard)"
  fi
  if curl -fsS -m 3 "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1; then
    echo "  api :$API_PORT      responding"
  else
    echo "  api :$API_PORT      stopped"
  fi
  return "$ok"
}

case "$COMMAND" in
  start)
    start_api
    if (( WITH_VITE )); then start_vite; fi
    show_status
    ;;
  stop)
    stop_one "$VITE_PID" "dashboard dev server"
    stop_one "$API_PID" "api"
    ;;
  restart)
    stop_one "$VITE_PID" "dashboard dev server"
    stop_one "$API_PID" "api"
    start_api
    if (( WITH_VITE )); then start_vite; fi
    show_status
    ;;
  status) show_status ;;
  logs)
    case "$LOG_TARGET" in
      dashboard|vite) tail -n 100 -f "$VITE_LOG" ;;
      *) tail -n 100 -f "$API_LOG" ;;
    esac
    ;;
  doctor) doctor ;;
esac
