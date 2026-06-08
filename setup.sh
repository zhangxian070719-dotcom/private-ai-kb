#!/bin/bash
set -e

echo "=============================="
echo " Private AI KB - 一键部署"
echo "=============================="
echo ""

# Check Docker
if ! command -v docker &> /dev/null; then
    echo "❌ 请先安装 Docker: https://docs.docker.com/engine/install/"
    exit 1
fi

if ! command -v docker compose &> /dev/null; then
    echo "❌ 请先安装 Docker Compose: https://docs.docker.com/compose/install/"
    exit 1
fi

echo "✅ Docker 已就绪"
echo ""

# Check system resources (rough)
total_mem=$(free -m 2>/dev/null | awk '/^Mem:/{print $2}' || echo "0")
if [ "$total_mem" -gt 0 ] && [ "$total_mem" -lt 6000 ]; then
    echo "⚠️  检测到内存小于8G 模型运行可能较慢 建议使用4核8G以上服务器"
    echo ""
fi

# Create necessary directories
mkdir -p data/documents data/chroma
echo "📁 目录结构已创建"
echo ""

# Build and start
echo "🚀 启动服务..."
echo "   首次启动会自动下载模型 (~4GB) 耗时5-15分钟 取决于网络"
echo ""

docker compose up -d

echo ""
echo "⏳ 等待服务就绪..."

# Wait for backend health
for i in $(seq 1 60); do
    if curl -sf http://localhost:8080/api/health > /dev/null 2>&1; then
        echo "✅ 服务已就绪!"
        echo ""
        echo "=============================="
        echo " 打开浏览器访问: http://localhost:8080"
        echo ""
        echo " 模型仍在后台下载中"
        echo " 可用 docker compose logs -f init 查看进度"
        echo "=============================="
        exit 0
    fi
    sleep 2
done

echo "⚠️  超时等待 请运行 docker compose logs 检查状态"
