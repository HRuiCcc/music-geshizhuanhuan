#!/usr/bin/env bash
# music-geshizhuanhuan 启动器（macOS/Linux）
# 不带参数:  ./run.sh              -> 网页版，自动打开 http://127.0.0.1:8686
# 网页版:    ./run.sh web            -> 同上，可跟 --port 9000 / --no-browser
# 命令行:    ./run.sh <文件或目录> [-o 输出目录] [--format mp3|flac|m4a|wav|ogg]
set -euo pipefail
cd "$(dirname "$0")"

# 首次运行自动创建虚拟环境并安装依赖
if [ ! -x .venv/bin/python ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 没有找到 python3，请先安装 Python 3.10 或更高版本。" >&2
    exit 1
  fi
  echo "[music-geshizhuanhuan] 首次运行：创建虚拟环境并安装依赖（只需一次，需要联网）…"
  python3 -m venv .venv
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -r requirements.txt
elif ! ./.venv/bin/python -c "import flask, mutagen, Crypto" >/dev/null 2>&1; then
  # 上次装依赖被中断过，这里补齐，避免运行时才报 ModuleNotFoundError
  echo "[music-geshizhuanhuan] 检测到依赖不完整，正在补齐…"
  ./.venv/bin/pip install -q -r requirements.txt
fi

if [ "${1:-}" = "web" ]; then
  shift
  exec ./.venv/bin/python web/server.py "$@"
fi

# 不带参数 = 网页版（和 Windows 双击 run.bat 一致）
if [ $# -eq 0 ]; then
  exec ./.venv/bin/python web/server.py
fi

exec ./.venv/bin/python unlocker.py "$@"
