# 基于游戏化机制的人工智能学习路径系统

Django 5 + 模板渲染 + 游戏化（路径 / 关卡 / 副本 / 经验 / 徽章 / 排行榜）的学习平台。

仓库现已具备**企业级工程地基**：分层 settings、结构化日志、健康检查、Sentry 接入、ruff + pytest + GitHub Actions CI、Docker / docker-compose 一键起。

详细产品 / 技术 / 商业演进规划见 [`docs/ROADMAP.md`](docs/ROADMAP.md)。

---

## 主要功能

- 学生注册、登录、个人资料管理
- AI 学习路径：Python 基础 / 数学基础 / 机器学习入门 / 深度学习基础 / AI 项目实践
- 游戏化关卡任务、副本战斗（7 种小游戏）、徽章、排行榜
- Django Admin 后台

## 技术栈

| 层 | 技术 |
|---|---|
| 应用 | Python 3.10+ / Django 5 |
| 数据库 | 开发：SQLite；生产：PostgreSQL（推荐）或 MySQL |
| 缓存 | Redis（生产可选） |
| 静态托管 | WhiteNoise（生产自托管） |
| 进程模型 | Gunicorn |
| 监控 | Sentry（可选，配置 DSN 即启用） |
| CI | GitHub Actions（ruff lint + pytest） |
| 容器 | Docker / docker-compose |

---

## 快速开始（本地开发）

### 1. 准备环境

```bash
python -m venv .venv
.venv\Scripts\activate              # Windows
# source .venv/bin/activate         # macOS / Linux

pip install -r requirements/dev.txt
```

### 2. 配置环境变量

```bash
copy .env.example .env              # Windows
# cp .env.example .env              # macOS / Linux
```

默认值适合本地 SQLite 开发。如需切到 Postgres，先 `docker compose -f docker-compose.dev.yml up -d` 起依赖，然后改 `DATABASE_URL`。

### 3. 迁移 + 启动

```bash
python manage.py migrate
python manage.py seed_demo          # 可选：导入示例课程
python manage.py createsuperuser
python manage.py runserver
```

访问 `http://127.0.0.1:8000/`，健康检查见 `/livez`、`/readyz`。

### 4. 运行测试 / lint

```bash
pytest                              # 运行测试套件
ruff check .                        # lint
ruff format .                       # 自动格式化
pre-commit install                  # 装 git hooks（可选）
```

---

## 生产部署

### 选项 A：docker-compose（推荐起步）

```bash
cp .env.example .env
# 在 .env 中至少填写：
#   DJANGO_SECRET_KEY=<强随机字符串>
#   DJANGO_ALLOWED_HOSTS=your.domain.com
#   POSTGRES_PASSWORD=<强密码>
#   SENTRY_DSN=<可选>

docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

容器组：`web`（Django + Gunicorn）、`db`（Postgres 16）、`redis`（Redis 7）。

### 选项 B：手动部署

```bash
pip install -r requirements/prod.txt
export DJANGO_ENV=prod
export DJANGO_SETTINGS_MODULE=ai_path_system.settings.prod
export DJANGO_SECRET_KEY=...
export DJANGO_ALLOWED_HOSTS=your.domain.com
export DATABASE_URL=postgres://user:pw@host:5432/db

python manage.py migrate
python manage.py collectstatic --noinput
gunicorn ai_path_system.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

前置 Nginx 反代，转发 `X-Forwarded-Proto` 和 `X-Request-ID`。

---

## 配置参考

settings 通过 `DJANGO_ENV` 切换模块：

| `DJANGO_ENV` | 模块 | 用途 |
|---|---|---|
| `dev`（默认） | `ai_path_system.settings.dev` | 本地开发，DEBUG=True |
| `prod` | `ai_path_system.settings.prod` | 生产，HSTS / 强校验 / Redis 缓存 |
| `test` | `ai_path_system.settings.test` | pytest，内存 SQLite，MD5 hasher |

关键环境变量见 [`.env.example`](.env.example)。

### 可观测性

- **健康检查**：`GET /livez`（进程存活）、`GET /readyz`（DB 探活，503 表示未就绪）
- **请求追踪**：每个响应带 `X-Request-ID`；客户端可传入头部以贯通链路
- **结构化日志**：设置 `LOG_JSON=1` 后日志输出 JSON，可直接喂给 Loki / ELK
- **错误监控**：填 `SENTRY_DSN` 自动接入 Sentry

### 邮件 / 账号生命周期

注册即发送验证邮件；密码找回走 Django 内置链 + 自定义模板。

**dev**：默认 `console.EmailBackend`，邮件直接打印在 `runserver` 终端，方便复制链接。

**prod 配置（在 `.env`）**：
```env
DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=apikey-or-username
EMAIL_HOST_PASSWORD=<secret>
EMAIL_USE_TLS=1
DEFAULT_FROM_EMAIL=Liou <no-reply@your-domain.com>
SITE_URL=https://your-domain.com    # 邮件里链接的 origin，必须 https
```

部署后立即用以下命令自检 SMTP：

```bash
python manage.py send_test_email --to ops@your-domain.com --html
```

成功输出 `已发送 1 封测试邮件到 ...`；失败会以非零退出码 + 异常详情返回，适合接 CI 烟测。

可调参数：
- `EMAIL_VERIFICATION_TTL_HOURS`（默认 24）：验证链接有效期
- `EMAIL_RESEND_COOLDOWN_SECONDS`（默认 60）：重发节流，防刷邮件
- `PASSWORD_RESET_TIMEOUT`：Django 内置，密码重置链接 24 小时

---

## 目录结构

```
ai_path_system/
├── settings/              # 分层 settings（base/dev/prod/test）
├── middleware.py          # RequestIDMiddleware
├── logging_utils.py       # JSON 日志 + request-id filter
├── health.py              # /livez /readyz
├── urls.py
├── wsgi.py / asgi.py
learning/                  # 业务 app（路径 / 副本 / 战斗）
tests/                     # pytest 测试套件
requirements/
├── base.txt
├── dev.txt
└── prod.txt
docs/
├── ROADMAP.md             # 产品 / 技术 / 商业三轴路线图
└── plans/
.github/workflows/ci.yml   # ruff + pytest
Dockerfile
docker-compose.yml         # web + db + redis
docker-compose.dev.yml     # 仅 db + redis（本地依赖）
pyproject.toml             # ruff + pytest 配置
.pre-commit-config.yaml
.env.example
```

---

## 路线图节选

按季度推进，详见 [`docs/ROADMAP.md`](docs/ROADMAP.md)：

- **Q1 可用化（进行中）**：✅ 工程化地基 → 教师/班级/作业模型 → 标杆学校试点
- **Q2 体验与智能化**：DRF API + Next.js / Celery / WebSocket 实时对战 / AI 助教
- **Q3 商业化**：多租户 / 订阅计费 / 内容市场 / K8s
- **Q4 生态**：LTI 1.3 / 个性化推荐 / 出海

---

## 贡献

- 提交前请确保 `pytest` + `ruff check .` 通过
- 重大架构决策写 ADR 到 `docs/adr/NNNN-title.md`
- Commit message 遵循 conventional commits（`feat:` / `fix:` / `chore:` ...）
