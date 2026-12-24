# ATP

ATP（Automated Testing Platform）是一个面向团队协作的自动化测试平台，覆盖接口测试、Web UI 测试、Android UI 测试，以及套件编排、计划调度、执行报告和通知集成。

## 当前状态

执行可靠性改造已完成隔离联调。ATP-Desktop 0.2.1 已通过 Windows USB 实测，0.2.2 已完成 Windows 打包和解包运行验证。当前进度、实机验收待办和版本记录见[项目任务台账](Task.md)。

Linux 生产现场记录包括 [10 月 16 日 v2.7.0 割接](docs/evidence/linux-site-production-cutover-v2-7-0-2026-10-16.md)、[10 月 27 日 v2.7.1 割接](docs/evidence/linux-site-production-cutover-v2-7-1-2026-10-27.md)及 [11 月 11 日设备控制验证](docs/evidence/device-mirror-control-remote-adb-20261111.md)。每份记录仅覆盖当次部署，当前环境版本需现场核对。

## 已实现能力

- **平台主线**：用户认证与统一项目角色权限（`ProjectRole.editor` / `viewer`）、项目/模块/用例管理、套件与计划调度、执行记录、动图 GIF 回放与报告、统计、通知、缺陷跟踪、对象文件资产管理、安全媒体代理和 Mock 服务。
- **测试执行**：HTTP/REST、GraphQL、WebSocket、gRPC、Web UI、Android；脚本与低代码执行、云端内嵌虚拟浏览器与桌面可见 Web 录制、截图/录像/GIF 和报告展示。
- **智能与设备**：Hermes 统一工作台与 MCP 工具、AI 用例生成与录制后 Web 断言建议、视觉断言与定位自愈、多节点 Android Worker 池（本机环回身份自动识别 + 跨 Worker Scrcpy Redis 中继）、Android Agent 与 iOS 设备资产及 WDA 会话自愈。
- **编排与可观测性**：多协议 DAG 工作流、数据流校验与单步调试，TraceContext 注入、Jaeger 瀑布图及异常归因。
- **治理与部署**：敏感数据脱敏、API Key 治理、灾备演练；Linux PostgreSQL/Redis/Celery/MinIO/K3s 服务器模式，以及通过 `ATP-Desktop` 桌面客户端接入的 Windows/macOS 本地 USB 真机模式（`connection_mode=client_owned`）。Windows SQLite 单机模式已于 2026-12-04 退役。

## 验收与后续工作

v2.7.0 发布时的 Ruff、格式检查、mypy、Bandit、专项测试和迁移头验证结果见发布说明。iOS 的 macOS/Xcode/WebDriverAgent/真机端到端环境仍须按 [`docs/ios-device-automation-plan.md`](docs/ios-device-automation-plan.md) 单独验收；其他外部服务和实时生产状态也需在目标环境复核。当前 `main` 没有 required status checks，CI 结果不会阻断推送，具体门禁和触发条件见 [`docs/ci-workflows.md`](docs/ci-workflows.md)。

2026-09-01 的历史发布范围及技术预览边界见 [`docs/release-scope-2026-09-01.md`](docs/release-scope-2026-09-01.md)；该记录不替代后续版本的实际验收证据。

## 项目结构

- `backend/`：FastAPI API、SQLAlchemy 模型、Celery 任务、执行器、服务层
- `frontend/`：Vue 3 + TypeScript 前端页面与交互
- `desktop/`、`atp_device_engine/`：Electron 客户端、本地网关与设备执行引擎
- `docker/`：容器相关补充资源
- `docs/`：设计与集成文档
- `backend/tests/`：后端 API / service / worker / migration 回归测试
- `Task.md`：按模块跟踪当前完成度
- `PRD.md`：产品范围与目标定义

## 技术栈

- 前端：Vue 3、TypeScript、Vite、Ant Design Vue、Pinia、Vue Router、Monaco Editor
- 后端：FastAPI、SQLAlchemy Async、Alembic、Pydantic Settings
- 调度与基础设施：Celery、Redis、PostgreSQL、MinIO、Flower、Docker Compose
- 执行器：httpx、websockets、grpcio、pytest、pytest-json-report、Playwright、uiautomator2

## 快速开始

### 1. 准备配置

复制根目录配置文件：

```bash
cp .env.example .env
```

Windows PowerShell 可使用：

```powershell
Copy-Item .env.example .env
```

首次启动前请至少修改：

- `APP_SECRET_KEY`
- `POSTGRES_PASSWORD`
- `MINIO_ROOT_PASSWORD`
- `FIRST_ADMIN_PASSWORD`

也可以登录前端后打开“系统管理 → 启动配置”快速编辑并下载 `.env`，详见 [`docs/startup-config.md`](docs/startup-config.md)。

数据库初始化默认走 Alembic，而不是应用启动时自动建表：

```bash
cd backend
alembic upgrade head
```

迁移、升级、回滚和 drift 排查流程见 `docs/migrations.md`。

只有在本地临时排障或首次手工引导且明确知道风险时，才建议短暂开启：

```env
APP_AUTO_CREATE_TABLES=true
```

#### 清理与存储治理（可选调整）

以下环境变量控制定期清理与告警，缺省值已是常规推荐：

- `FILE_RETENTION_DAYS` — 旧版统一保留天数；可被启用的 `StoragePolicy` 覆盖
- `RUN_CLEANUP_ENABLED` / `RUN_RETENTION_DAYS` / `RUN_CLEANUP_BATCH_SIZE` — 终态运行记录清理任务
- `STORAGE_ALERT_SIZE_GB` — MinIO bucket 总大小阈值（GB），超过时给管理员发站内通知；`0` 关闭告警
- `STORAGE_ALERT_INTERVAL_SECONDS` — 同一阈值告警最短间隔，默认 1 小时

如需邮件通知，还需配置：

- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASSWORD`
- `SMTP_FROM`
- `SMTP_SSL`
- `SMTP_TLS`

### 2. 使用 Docker Compose 启动

```bash
docker compose up --build
```

启动后常用入口：

- 平台入口：`http://localhost`
- Flower：`http://localhost:5555`
- MinIO Console：`http://localhost:9001`

首次启动会根据 `.env` 中的 `FIRST_ADMIN_*` 自动创建管理员账号。

### 3. 复用外部 PostgreSQL / Redis / MinIO 启动

如果基础设施已经在外部环境运行，不要直接使用默认的 `docker-compose.yml`。仓库已提供只启动应用服务的 compose 文件：

```bash
docker compose -f docker-compose.app.yml up --build -d
```

说明见：`docs/external-infra-run.md`

## 本地开发

### 推荐路径：Docker Compose 一键启动

```bash
cp .env.example .env
make dev
```

等价命令：

```bash
docker compose up --build
```

如果本机使用旧版 Compose，也可以运行 `docker-compose up --build`。`Makefile` 会自动探测 `docker compose` / `docker-compose`；必要时可用 `make COMPOSE="docker compose" dev` 覆盖。

启动后常用入口：

- 平台入口：`http://localhost`
- Flower：`http://localhost:5555`
- MinIO Console：`http://localhost:9001`
- Jaeger UI：`http://localhost:16686`

### 本地直跑：基础设施走 Docker，应用进程本机启动

```bash
cp .env.example .env
make infra-up
make migrate
```

然后分别启动后端、Worker、Beat 和前端：

```bash
make backend
make worker
make beat
make frontend
```

本地直跑入口：

- 后端 API：`http://localhost:8000`
- 前端开发服务：`http://localhost:5173`
- MinIO Console：`http://localhost:9001`

停止基础设施：

```bash
make infra-down
```

### 环境变量校准

`.env.example` 覆盖后端、前端、Worker、PostgreSQL、Redis、MinIO、ADB、AI 自愈、性能压测、清理任务、备份和 OTel/Jaeger 的常用变量。首次启动前至少修改：

- `APP_SECRET_KEY`
- `POSTGRES_PASSWORD`
- `MINIO_ROOT_PASSWORD`
- `FIRST_ADMIN_PASSWORD`
- `WEBHOOK_API_KEY`

生产或共享环境不要使用示例密码。

## 常用开发命令

### 前端

```bash
cd frontend
npm install
npm run dev
npm run build
```

### 后端

```bash
cd backend
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

### 测试

```bash
make test-backend
make test-frontend-build
```

更多测试命令：

| 场景 | 命令 | 说明 |
| --- | --- | --- |
| 后端单元 / 契约回归 | `make test-backend` | 跳过真实基础设施 integration 测试 |
| 前端类型检查 + 构建 | `make test-frontend-build` | 在 `frontend/` 执行 `npm run build`，包含类型检查和资源构建 |
| 前端 E2E | `make test-frontend-e2e` | 使用 Playwright，按 `frontend/playwright.config.ts` 启动 mock dev server |
| 集成测试 | `make test-integration` | 需要真实 PostgreSQL / Redis / MinIO，并设置 `ATP_INTEGRATION_TESTS=1` |
| 数据库迁移 | `make migrate` | 从当前库执行 `alembic upgrade head` |
| Release readiness | GitHub Actions 手动触发 `Release readiness` | 构建 backend / worker / frontend 镜像，并检查 worker 内置 k6 |

如本机 Python 命令不是 `python3`，可以用 `make PYTHON=/path/to/python ...` 覆盖；如 Compose 命令不同，可以用 `make COMPOSE="docker compose" ...` 覆盖。

## 文档

- [当前项目状态与待验收项](Task.md)、[历史任务归档](docs/archive/task-history-2026.md)、[执行可靠性验收](docs/execution-reliability-plan-2026-12-12.md)
- 当前进度与模块完成度：`Task.md`
- 单节点发布范围与技术预览边界：`docs/release-scope-2026-09-01.md`
- 产品需求与整体范围：`PRD.md`
- 平台详细操作手册：`docs/user-operation-manual.md`
- CI/CD 集成说明：`docs/cicd-integration.md`
- GitHub Actions 工作流说明：`docs/ci-workflows.md`
- Windows 本地开发栈（连 WSL/Linux Docker 基础设施）：`docs/windows-local-run.md`
- ATP-Desktop 桌面客户端与纯 HTTPS 控制面：`docs/desktop-client-refactor-plan.md`
- 文档分类索引（现行手册 / 历史记录）：`docs/README.md`
- 旧隧道／单机模式退场范围：`docs/legacy-tunnel-decommission.md`
- Android 真机联调说明：`docs/android-device-debugging.md`
- iOS 设备自动化与环境验收：`docs/ios-device-automation-plan.md`
- 外部基础设施运行说明：`docs/external-infra-run.md`
- Web 录制 Worker 与云端虚拟浏览器：`docs/web-recording-worker.md`
- Windows Android Worker 与多节点改造：`docs/android-windows-worker.md`、`docs/multi-android-worker-plan.md`
- Celery 队列与 AI 模型治理：`docs/celery-queues.md`、`docs/ai-governance.md`
- 前端到后端再到 Worker 的调用链：`docs/backend-request-flow.md`

## 持续集成

仓库已配置 GitHub Actions（`.github/workflows/ci.yml`），主 CI 每周日北京时间 10:00 定时运行，也可手动触发；当前不会在 `push` 或 `pull_request` 时自动运行。主 CI 包括：

- **空库迁移校验**：从干净 PostgreSQL 16 执行 `alembic upgrade head`，防止迁移链断裂
- **后端 pytest**：以 Postgres 16 + Redis 7 为 service container 运行非 integration 回归、82% 覆盖率门禁及单文件独立扫描
- **前端测试、type-check 与 build**：运行 Vitest 覆盖率、`vue-tsc --noEmit` 与 `vite build`

真实基础设施 integration、Playwright E2E 与 release readiness 目前仅手动运行。`main` 未配置 required status checks；触发方式、依赖服务和排查建议见 `docs/ci-workflows.md`。

## 说明

- 当前通知会在“测试套件”和“测试计划”执行完成后触发；单用例通知暂不在当前范围内。
- 前端已通过 `manualChunks` 把 `ant-design-vue`、`echarts`、`@ant-design/icons-vue`、`vuedraggable`、`monaco-editor` 拆为独立 chunk，按路由懒加载；首屏只载入用到的部分。后续若进一步追求体积，可改为 `ant-design-vue` 按需引入（需移除 `main.ts` 中的全局 `app.use(Antd)`）。
