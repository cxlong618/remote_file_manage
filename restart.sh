#!/bin/bash
# Remote File Manager - 重启脚本

set -e
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

echo "🔄 正在重启 Remote File Manager..."
echo ""

# 停止服务
bash ./stop.sh

# 等待进程完全停止
sleep 3

# 启动服务
bash ./start-server.sh
