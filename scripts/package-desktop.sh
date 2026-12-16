#!/usr/bin/env bash
# Package ATP-Desktop (.dmg / .zip for macOS Intel & Apple Silicon) with frozen Python gateway, adb, and scrcpy-server.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DESKTOP_DIR="$REPO_ROOT/desktop"
PYTHON_BIN="${ATP_PYTHON:-$REPO_ROOT/backend/.venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || command -v python)"
fi

TARGET="${ATP_DESKTOP_MAC_TARGET:-dist:mac}"
STAGE_ONLY="${ATP_STAGE_ONLY:-0}"

if [[ "${SKIP_FRONTEND_BUILD:-0}" != "1" ]]; then
  echo "[package-desktop] Building frontend/dist..."
  npm --prefix "$REPO_ROOT/frontend" run build
fi

EXTRA_ARGS=("--python" "$PYTHON_BIN" "--include-frontend-dist" "--include-playwright-browsers")
if [[ "$STAGE_ONLY" == "1" ]]; then
  EXTRA_ARGS+=("--stage-only")
fi
if [[ -n "${ATP_ADB_PATH:-}" ]]; then
  EXTRA_ARGS+=("--adb-path" "$ATP_ADB_PATH")
fi

echo "[package-desktop] Building/staging Python gateway, adb, and scrcpy-server..."
"$PYTHON_BIN" "$REPO_ROOT/scripts/build-desktop-gateway.py" "${EXTRA_ARGS[@]}"

echo "[package-desktop] Packaging macOS DMG ($TARGET)..."
npm --prefix "$DESKTOP_DIR" run "$TARGET"
echo "[package-desktop] Installers ready under: $DESKTOP_DIR/release"
