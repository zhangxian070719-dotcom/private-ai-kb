# Private AI KB - 启动清单

以下三项需要在你的电脑上完成 一个接一个来

---

## 1. GitHub 仓库

```bash
# 打开你的电脑 在终端执行：

cd ~/Desktop
git init private-ai-kb
cd private-ai-kb

# 把我写的代码从服务器拖下来
# (或者让我把文件传给你... 但最快的方式是直接在这台机器上克隆)

# 然后在 GitHub 网页新建仓库 叫 private-ai-kb
# 不要勾选README .gitignore License
# 建完之后:

git remote add origin https://github.com/你的用户名/private-ai-kb.git
git add .
git commit -m "init: private AI knowledge base MVP"
git push -u origin main
```

## 2. Docker Hub

去 hub.docker.com 注册账号 建一个公开仓库叫 `private-ai-kb`

建好后告诉我用户名和仓库名 我配置CI自动推送镜像

## 3. 域名

建议阿里云/腾讯云 买一个拼音或英文域名 备案要国内执照

如果不备案 用海外服务器 不需要域名也行 给IP就行 这个优先级最低

---

## 代码文件清单

这台服务器 `/root/.openclaw/workspace/private-ai-kb/` 下有:

| 文件 | 作用 |
|------|------|
| `docker-compose.yml` | 容器编排 |
| `setup.sh` | 一键部署脚本 |
| `backend/main.py` | 核心后端 |
| `backend/Dockerfile` | 后端镜像 |
| `backend/requirements.txt` | Python依赖 |
| `frontend/index.html` | 前端页面 |
| `frontend/nginx.conf` | 反向代理配置 |
| `README.md` | 产品介绍+定价 |

等你GitHub建好告诉我 我把代码推上去
