#!/usr/bin/env bash
# macOS 一键初始化：创建虚拟环境 + 安装 Python/Node 依赖
# 用法: chmod +x setup.sh && ./setup.sh

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="${ROOT_DIR}/.venv"

echo "=== 初始化 QQQ GEX 系统 ==="
echo "目录: ${ROOT_DIR}"

# 1. 基础依赖检查
missing=false
for cmd in python3 node npm; do
    if ! command -v "$cmd" &>/dev/null; then
        echo "[ERR] 缺少: $cmd"
        missing=true
    fi
done
if [ "$missing" = true ]; then
    echo "请先安装缺失依赖: brew install python@3.12 node"
    exit 1
fi
echo "[OK] python3 / node / npm 就绪"

# TA-Lib 提醒
if command -v brew &>/dev/null && ! brew list ta-lib &>/dev/null 2>&1; then
    echo "[WARN] TA-Lib 未安装，pip install TA-Lib 可能失败，可先: brew install ta-lib"
fi

# 2. 创建虚拟环境
if [ -d "$VENV_DIR" ]; then
    echo "[SKIP] .venv 已存在"
else
    python3 -m venv "$VENV_DIR"
    echo "[OK] .venv 创建完成"
fi

# 定位 venv python
if [ -f "${VENV_DIR}/bin/python3" ]; then
    VENV_PYTHON="${VENV_DIR}/bin/python3"
else
    VENV_PYTHON="${VENV_DIR}/bin/python"
fi

# 3. 安装 Python 依赖
echo ">>> pip install -r requirements.txt"
"$VENV_PYTHON" -m pip install --upgrade pip --quiet
"$VENV_PYTHON" -m pip install -r "${ROOT_DIR}/requirements.txt"
echo "[OK] Python 依赖安装完成"

# 4. 安装前端依赖
FRONTEND_DIR="${ROOT_DIR}/frontend"
if [ -d "$FRONTEND_DIR" ]; then
    echo ">>> npm install (frontend)"
    cd "$FRONTEND_DIR" && npm install && cd "$ROOT_DIR"
    echo "[OK] 前端依赖安装完成"
else
    echo "[WARN] frontend 目录不存在，跳过"
fi

# 5. 检查 .env
if [ -f "${ROOT_DIR}/.env" ]; then
    echo "[OK] .env 已存在"
else
    echo "[WARN] .env 不存在，请从其他设备复制配置文件到此目录"
fi

echo ""
echo "=== 初始化完成 ==="
echo "启动: ./run.sh"
echo "后台: ./run.sh --daemon"
