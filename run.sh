#!/usr/bin/env bash
# macOS 启动脚本 — 前台/后台/停止/仅后端
# 用法: ./run.sh [--daemon] [--stop] [--no-frontend]

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="${ROOT_DIR}/.venv"

# 查找 venv python
if [ -f "${VENV_DIR}/bin/python3" ]; then
    VENV_PYTHON="${VENV_DIR}/bin/python3"
elif [ -f "${VENV_DIR}/bin/python" ]; then
    VENV_PYTHON="${VENV_DIR}/bin/python"
else
    echo "[WARN] 未找到 .venv，使用系统 python3，建议先: ./setup.sh"
    VENV_PYTHON="python3"
fi

cd "$ROOT_DIR"
exec "$VENV_PYTHON" "${ROOT_DIR}/run.py" "$@"
