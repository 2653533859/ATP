#!/usr/bin/env bash
# macOS / Linux Android Celery Worker launcher and diagnostics.
# Actions: up | down | restart | status | logs [tail] | doctor

set -euo pipefail

ACTION="${1:-up}"
TAIL_LINES="120"
if [[ "$#" -ge 2 ]]; then
  if [[ "$2" =~ ^[0-9]+$ ]]; then
    TAIL_LINES="$2"
  elif [[ "$2" == "--tail" && "$#" -ge 3 && "$3" =~ ^[0-9]+$ ]]; then
    TAIL_LINES="$3"
  fi
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
RUN_DIR="$REPO_ROOT/.local-run"
PID_FILE="$RUN_DIR/android-worker.pid"
STDOUT_LOG="$RUN_DIR/android-worker-out.log"
STDERR_LOG="$RUN_DIR/android-worker-err.log"
WORKER_ID_FILE="$RUN_DIR/android-worker-id"
DEFAULT_QUEUE_LIST="android,mobile_special"
VALIDATOR_SCRIPT="$REPO_ROOT/scripts/validate-android-worker-config.py"

ENV_FILE="${ATP_ENV_FILE:-$REPO_ROOT/.env}"
BACKEND_ENV_FILE="${ATP_BACKEND_ENV_FILE:-}"

add_optional_path() {
  local dir="$1"
  if [[ -d "$dir" ]] && [[ ":$PATH:" != *":$dir:"* ]]; then
    PATH="$dir:$PATH"
  fi
}

add_optional_path "$HOME/Library/Android/sdk/platform-tools"
add_optional_path "$HOME/Android/Sdk/platform-tools"
add_optional_path "/opt/homebrew/bin"
add_optional_path "/usr/local/bin"
export PATH

resolve_python() {
  if [[ -n "${ATP_PYTHON:-}" ]]; then
    echo "$ATP_PYTHON"
    return
  fi
  if [[ -x "$BACKEND_DIR/.venv/bin/python" ]]; then
    echo "$BACKEND_DIR/.venv/bin/python"
    return
  fi
  command -v python3 || command -v python || true
}

BACKEND_PYTHON="$(resolve_python)"

read_dotenv_var() {
  local key="$1"
  local default_val="${2:-}"
  if [[ ! -f "$ENV_FILE" ]] || [[ -z "$BACKEND_PYTHON" ]]; then
    echo "$default_val"
    return
  fi
  "$BACKEND_PYTHON" - "$ENV_FILE" "$key" "$default_val" <<'PY'
import re
import sys
from pathlib import Path

env_path, target_key, default_val = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
pattern = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
val = default_val
for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
    m = pattern.match(raw)
    if not m or m.group(1) != target_key:
        continue
    v = m.group(2)
    if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
        v = v[1:-1]
    val = v
print(val)
PY
}

load_dotenv_into_env() {
  if [[ ! -f "$ENV_FILE" ]] || [[ -z "$BACKEND_PYTHON" ]]; then
    return
  fi
  while IFS= read -r line; do
    local k="${line%%=*}"
    local v="${line#*=}"
    if [[ -n "$k" ]]; then
      export "$k=$v"
    fi
  done < <("$BACKEND_PYTHON" - "$ENV_FILE" <<'PY'
import re
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
pattern = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
    m = pattern.match(raw)
    if not m:
        continue
    k, v = m.group(1), m.group(2)
    if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
        v = v[1:-1]
    if k in {"PATH", "HOME"} and v.startswith("/app"):
        continue
    if "\n" in v or "\r" in v:
        continue
    print(f"{k}={v}")
PY
)
}

test_tcp_endpoint() {
  local host="$1"
  local port="$2"
  if [[ -z "$host" || -z "$port" ]] || [[ -z "$BACKEND_PYTHON" ]]; then
    return 1
  fi
  "$BACKEND_PYTHON" - "$host" "$port" <<'PY'
import socket
import sys

host = sys.argv[1]
port = int(sys.argv[2])
try:
    with socket.create_connection((host, port), timeout=1.5):
        pass
except OSError:
    sys.exit(1)
PY
}

get_worker_pid() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(tr -d ' \t\r\n' < "$PID_FILE" || true)"
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      echo "$pid"
      return
    fi
  fi
  echo ""
}

find_conflicting_workers() {
  local own_pid="${1:-}"
  ps -eo pid=,args= 2>/dev/null | awk -v own="$own_pid" '
    /celery/ && /app\.worker\.celery_app/ && (/(-Q|--queues)[ =][^[:space:]]*(android|mobile_special)/) {
      if ($1 != own) print $1
    }
  ' | tr '\n' ' ' | sed 's/[[:space:]]*$//'
}

resolve_worker_id() {
  local wid=""
  wid="$(read_dotenv_var ANDROID_WORKER_ID "")"
  if [[ -z "$wid" && -n "${ANDROID_WORKER_ID:-}" ]]; then
    wid="$ANDROID_WORKER_ID"
  fi
  if [[ -z "$wid" && -f "$WORKER_ID_FILE" ]]; then
    wid="$(tr -d ' \t\r\n' < "$WORKER_ID_FILE" || true)"
  fi
  if [[ -z "$wid" ]]; then
    local os_tag="linux"
    if [[ "$(uname -s)" == "Darwin" ]]; then
      os_tag="mac"
    fi
    local raw_host
    raw_host="$(hostname -s 2>/dev/null || hostname 2>/dev/null || echo host)"
    raw_host="$(printf '%s' "$raw_host" | tr -cs 'A-Za-z0-9._-' '-' | sed 's/^-//;s/-$//')"
    [[ -z "$raw_host" ]] && raw_host="host"
    wid="android-${os_tag}-${raw_host}"
    mkdir -p "$RUN_DIR"
    printf '%s' "$wid" > "$WORKER_ID_FILE"
  fi
  echo "$wid"
}

expected_queues() {
  local wid="$1"
  local multi_node_raw
  multi_node_raw="$(read_dotenv_var ANDROID_MULTI_NODE_ENABLED "${ANDROID_MULTI_NODE_ENABLED:-false}")"
  local multi_node
  multi_node="$(printf '%s' "$multi_node_raw" | tr '[:upper:]' '[:lower:]')"
  local exec_base
  exec_base="$(read_dotenv_var ANDROID_WORKER_QUEUE "${ANDROID_WORKER_QUEUE:-mobile_special}")"
  [[ -z "$exec_base" ]] && exec_base="mobile_special"

  if [[ "$multi_node" == "1" || "$multi_node" == "true" || "$multi_node" == "yes" ]] && [[ -n "$wid" ]]; then
    echo "android.${wid},${exec_base}.${wid}"
  else
    echo "$DEFAULT_QUEUE_LIST"
  fi
}

check_line() {
  local label="$1"
  local ok="$2"
  local hint="${3:-}"
  local required="${4:-1}"
  if [[ "$ok" == "1" ]]; then
    echo "[ok]   $label"
    return 0
  fi
  if [[ "$required" == "1" ]]; then
    echo "[fail] $label"
    [[ -n "$hint" ]] && echo "       $hint"
    return 1
  else
    echo "[warn] $label"
    [[ -n "$hint" ]] && echo "       $hint"
    return 0
  fi
}

show_doctor() {
  local failed=0

  if [[ -f "$ENV_FILE" ]]; then
    check_line ".env exists: $ENV_FILE" 1 "" 1 || true
  else
    check_line ".env exists: $ENV_FILE" 0 "Copy .env.example to .env and fill the public PostgreSQL, Redis and MinIO endpoints." 1 || failed=$((failed + 1))
  fi

  if [[ -n "$BACKEND_PYTHON" ]] && [[ -x "$BACKEND_PYTHON" ]]; then
    check_line "Python runtime: $BACKEND_PYTHON" 1 "" 1 || true
  else
    check_line "Python runtime: $BACKEND_DIR/.venv/bin/python" 0 "Create backend/.venv and install backend/requirements.txt." 1 || failed=$((failed + 1))
  fi

  local py_deps_ok=0
  if [[ -n "$BACKEND_PYTHON" ]] && "$BACKEND_PYTHON" -c "import celery, redis" >/dev/null 2>&1; then
    py_deps_ok=1
  fi
  check_line "Celery and Redis Python dependencies" "$py_deps_ok" "Install backend requirements in backend/.venv before starting the Android Worker." 1 || failed=$((failed + 1))

  if [[ -n "$BACKEND_ENV_FILE" ]]; then
    local pair_ok=0
    if [[ -f "$BACKEND_ENV_FILE" && -f "$ENV_FILE" && -f "$VALIDATOR_SCRIPT" && -n "$BACKEND_PYTHON" ]]; then
      if "$BACKEND_PYTHON" "$VALIDATOR_SCRIPT" --backend-env "$BACKEND_ENV_FILE" --agent-env "$ENV_FILE" >/dev/null 2>&1; then
        pair_ok=1
      fi
    fi
    check_line "Backend/Agent configuration pair" "$pair_ok" "Run validate-android-worker-config.py with the matching Backend and Agent env files; values are never printed." 1 || failed=$((failed + 1))
  fi

  local adb_bin
  adb_bin="$(command -v adb || true)"
  if [[ -n "$adb_bin" ]]; then
    check_line "adb is available: $adb_bin" 1 "" 1 || true
    local adb_out online unauth offline other has_dev
    adb_out="$("$adb_bin" devices 2>&1 || true)"
    online="$(printf '%s\n' "$adb_out" | awk 'NR>1 && NF>=2 && $2=="device"{c++} END{print c+0}')"
    unauth="$(printf '%s\n' "$adb_out" | awk 'NR>1 && NF>=2 && $2=="unauthorized"{c++} END{print c+0}')"
    offline="$(printf '%s\n' "$adb_out" | awk 'NR>1 && NF>=2 && $2=="offline"{c++} END{print c+0}')"
    other="$(printf '%s\n' "$adb_out" | awk 'NR>1 && NF>=2 && $2!="device" && $2!="unauthorized" && $2!="offline"{c++} END{print c+0}')"
    has_dev=0
    [[ "$online" -gt 0 ]] && has_dev=1
    check_line "at least one Android device is online" "$has_dev" "Connect USB debugging or run adb connect <device-ip>:5555." 0 || true
    echo "       ADB state counts: online=$online, unauthorized=$unauth, offline=$offline, other=$other"
  else
    check_line "adb is available" 0 "Install Android Platform Tools (e.g. brew install android-platform-tools on macOS) and add it to PATH." 1 || failed=$((failed + 1))
  fi

  local pg_host pg_port redis_host redis_port minio_host minio_port
  pg_host="$(read_dotenv_var POSTGRES_HOST "")"
  pg_port="$(read_dotenv_var POSTGRES_PORT "5432")"
  redis_host="$(read_dotenv_var REDIS_HOST "")"
  redis_port="$(read_dotenv_var REDIS_PORT "6379")"
  minio_host="$(read_dotenv_var MINIO_HOST "")"
  minio_port="$(read_dotenv_var MINIO_PORT "9000")"

  for entry in "PostgreSQL:$pg_host:$pg_port" "Redis:$redis_host:$redis_port" "MinIO:$minio_host:$minio_port"; do
    local label="${entry%%:*}"
    local rest="${entry#*:}"
    local host="${rest%%:*}"
    local port="${rest#*:}"
    if test_tcp_endpoint "$host" "$port"; then
      check_line "$label endpoint $host:$port" 1 "" 1 || true
    else
      check_line "$label endpoint $host:$port" 0 "Check the public endpoint, firewall and credentials in .env." 1 || failed=$((failed + 1))
    fi
  done

  if [[ "$failed" -eq 0 ]]; then
    local wid queues
    wid="$(resolve_worker_id)"
    queues="$(expected_queues "$wid")"
    echo "Doctor passed. The Unix Android Worker can consume $queues."
    return 0
  else
    echo "Doctor found $failed blocking issue(s)."
    return 1
  fi
}

start_worker() {
  mkdir -p "$RUN_DIR"
  local existing
  existing="$(get_worker_pid)"
  if [[ -n "$existing" ]]; then
    echo "Unix Android Worker is already running (PID $existing). Use status or restart." >&2
    exit 1
  fi

  if ! show_doctor; then
    echo "Unix Android Worker prerequisites failed. Fix the doctor errors before starting the Worker." >&2
    exit 1
  fi

  local conflicts
  conflicts="$(find_conflicting_workers "")"
  if [[ -n "$conflicts" ]]; then
    echo "A local Celery Worker is already running with the android or mobile_special queue (PID $conflicts)." >&2
    exit 1
  fi

  load_dotenv_into_env
  local wid queues host_name
  wid="$(resolve_worker_id)"
  queues="$(expected_queues "$wid")"
  export CELERY_QUEUES="$queues"
  export ADB_SCAN_ENABLED="true"
  export ANDROID_WORKER_ID="$wid"
  host_name="${wid}@%h"

  (
    cd "$BACKEND_DIR"
    nohup "$BACKEND_PYTHON" -m celery -A app.worker.celery_app worker \
      --loglevel=info --pool=solo --concurrency=1 \
      --hostname "$host_name" -Q "$queues" \
      >"$STDOUT_LOG" 2>"$STDERR_LOG" </dev/null &
    echo $! >"$PID_FILE"
  )

  sleep 2
  local pid
  pid="$(get_worker_pid)"
  if [[ -z "$pid" ]]; then
    rm -f "$PID_FILE"
    echo "Worker exited during startup. Check $STDOUT_LOG and $STDERR_LOG." >&2
    exit 1
  fi
  echo "Unix Android Worker started (PID $pid, id=$wid); queues: $queues"
}

stop_worker() {
  local pid
  pid="$(get_worker_pid)"
  if [[ -z "$pid" ]]; then
    rm -f "$PID_FILE"
    echo "Unix Android Worker is not running."
    return 0
  fi

  kill "$pid" 2>/dev/null || true
  for _ in 1 2 3 4 5; do
    if ! kill -0 "$pid" 2>/dev/null; then
      break
    fi
    sleep 1
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  echo "Unix Android Worker stopped (PID $pid)."
}

show_status() {
  local pid
  pid="$(get_worker_pid)"
  if [[ -z "$pid" ]]; then
    echo "Unix Android Worker: stopped"
  else
    echo "Unix Android Worker: running (PID $pid)"
  fi

  local identity_port
  identity_port="$(read_dotenv_var ANDROID_WORKER_LOCAL_IDENTITY_PORT "17321")"
  if [[ "$identity_port" != "0" ]] && [[ -n "$BACKEND_PYTHON" ]]; then
    "$BACKEND_PYTHON" - "$identity_port" <<'PY' || true
import json
import sys
import urllib.request

port = sys.argv[1]
url = f"http://127.0.0.1:{port}/identity"
try:
    with urllib.request.urlopen(url, timeout=2) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        print(f"Local identity: {url} -> worker_id={data.get('worker_id')} adb_ok={data.get('adb_ok')}")
except Exception:
    print(f"Local identity: unavailable on {url}")
PY
  fi

  local adb_bin
  adb_bin="$(command -v adb || true)"
  if [[ -z "$adb_bin" ]]; then
    echo "ADB: unavailable"
  else
    echo "ADB devices:"
    "$adb_bin" devices
  fi
}

show_logs() {
  for path in "$STDOUT_LOG" "$STDERR_LOG"; do
    if [[ ! -f "$path" ]]; then
      echo "No log file: $path"
      continue
    fi
    echo "--- $path ---"
    tail -n "$TAIL_LINES" "$path"
  done
}

case "$ACTION" in
  up)
    start_worker
    ;;
  down)
    stop_worker
    ;;
  restart)
    stop_worker
    start_worker
    ;;
  status)
    show_status
    ;;
  logs)
    show_logs
    ;;
  doctor)
    show_doctor
    ;;
  *)
    echo "Usage: $0 {up|down|restart|status|logs|doctor}" >&2
    exit 2
    ;;
esac
