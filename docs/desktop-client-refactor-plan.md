# ATP 桌面端与纯 HTTPS 控制面改造计划（Phase 1 – Phase 5）

本文件用于持久化追踪 ATP 从现有外置 Worker / WebSocket 反向隧道架构向 **「ATP-Desktop（`desktop/`）+ Linux 中心 HTTPS 控制面」** 架构演进的全过程、技术决策与验收记录。

## 1. 已确认核心决策

1. **桌面端工程归属**：直接放在 ATP Monorepo 根目录下的 `desktop/`（Electron + 嵌入式本地 Python 引擎网关，与服务端共享同一份 `frontend/dist` 及 `atp_device_engine/`）。
2. **设备平台优先级**：优先全量打通 **Android（Windows + macOS 双端直连 USB Android 手机）**；iOS 真机支持安排在 Phase 4.5 / Phase 5 后续跟进。
3. **演进目标与退场策略**：以最终产品体验、稳定性与可维护性为准，不做最小妥协。最终只保留 **「机房直连模式」** 与 **「ATP-Desktop 客户端模式」**（按 `devices.connection_mode` / `client_id` 路由）；待客户端模式全量上线稳定后，下线旧 `WS /ws/device-agent` 反向隧道、外置 Celery Worker 脚本（`windows-android-worker.ps1` / `unix-android-worker.sh`）、`ATP_LOCAL_MODE` 单机库分支、`cloud_sync` 单向摘要与内存态 `remote_nodes`。

## 2. 目标架构与关键约束

```mermaid
flowchart LR
  subgraph LocalPC["本地电脑 (Windows / macOS)"]
    Electron["ATP-Desktop (Electron + frontend/dist)"] -->|"同源 127.0.0.1 + X-Local-Token"| Gateway["本地 Python 引擎网关"]
    Gateway -->|"调用 atp_device_engine"| ADB["本机 ADB / scrcpy-server"]
    ADB --> Phone["本地 USB Android 真机"]
    Gateway <-->|"本地事件 & 断点缓存"| WAL["SQLite WAL Outbox + 产物缓存"]
  end

  subgraph LinuxServer["Linux 中心服务端 (仅开放 HTTPS)"]
    Gateway -->|"HTTPS 业务反代 / 心跳 / claim / 回传 / 流式上传"| API["ATP FastAPI 中心控制面"]
    API --> PG["(PostgreSQL)"]
    API --> MinIO["(MinIO 对象存储)"]
    Beat["Celery Beat (超时离线 & 租约回收)"] --> PG
  end

  WebUser["Web 浏览器用户"] -->|"HTTPS 发起执行 / 查看实时进度与报告"| API
```

### 2.1 客户端 HTTPS 协议接口清单

| 协议分组 | 端点 | 用途 |
|---|---|---|
| 客户端身份 | `POST /api/v1/client/register`、`GET /api/v1/client/nodes` | 桌面端实例登记（`client_id` / `platform` / `capabilities`）与归属查询 |
| 设备上报与心跳 | `POST /api/v1/client-devices/register`、`/heartbeat`、`/logout` | 扫描本机 ADB 后上报与接管设备归属；周期续活；退出时立即离线并释放租约 |
| 任务调度与续租 | `GET /api/v1/client-dispatch/events`、`POST /jobs`、`/claim`、`/{id}/progress`、`/cancel`、`/recover` | 长轮询唤醒、原子防抢单 `claim`、90 秒 `DeviceLease` 续租、远程取消与断网重连幂等补传 |
| UI 用例与模板 | `POST /api/v1/client-runs`、`/steps`、`/finish`、`POST /api/v1/client-templates` | 分阶段回传步骤详情与截图、完结生成报告与通知、上传录制控件模板图 |
| 移动专项与产物 | `POST /api/v1/client-special`、`/finish`、`/artifacts`、`GET /api/v1/client-tasks` | 专项运行创建/完成/指标与异常事件入库、FastAPI 流式接收转存 MinIO、定时任务同步 |

### 2.2 关键工程约束

- **流式上传走 FastAPI 转存 MinIO**：ATP 现有 [minio_client.py](../backend/app/core/minio_client.py#L114-L124) 的 `presigned_url` 统一返回 `/api/v1/storage/media/...` 代理路径，外网桌面端无法直连 K3s 内网 `minio:9000`；大文件通过 FastAPI `UploadFile` 分块流式写入临时文件后再上传 MinIO 并返回访问 URL。
- **双库兼容与时区规范**：Alembic 对已有 `devices` 表的改造使用 `op.batch_alter_table("devices")` 兼容 PostgreSQL 与 SQLite 迁移测试；所有服务层时间比较前统一转 UTC aware `datetime`。
- **并发防抢单与幂等重放**：`claim` 通过单条条件 `UPDATE ... WHERE id=:id AND status='queued'` 保证同一任务仅被一个客户端领取；`steps`/`finish`/`artifacts`/`recover` 均校验 `client_id` 归属并通过 `client_idempotency_records` 表防止重传写入重复数据。

---

## 3. 分阶段里程碑与任务追踪

### Phase 1：独立引擎抽离 & 中心 HTTPS 协议地基
- [x] 创建独立零后端依赖包 `atp_device_engine/`（`pyproject.toml`、`models.py`、`sink.py` 含 `ExecutionSink`/`LocalWalOutboxSink`、`adb_driver.py`、`client_protocol.py`）
- [x] 新增服务端模型 `client_nodes`、`client_dispatch_jobs`、`client_idempotency_records` 及扩展 `devices`（`client_id`、`owner_id`、`connection_mode`），注册到 `__init__.py` 与 `bootstrap.py`
- [x] 新增可逆 Alembic 迁移 `backend/alembic/versions/20261130_0095_add_desktop_client_protocol.py` 并通过单头与零状态升级校验
- [x] 实现 Pydantic Schemas（`desktop_client.py`）与服务层（`desktop_client_service.py`：长轮询唤醒、设备接管、原子 `claim`、90s 租约续租、取消信号、幂等 `recover`、超时巡检）
- [x] 实现 FastAPI 路由（`desktop_clients.py`）并挂载至 `/api/v1`，注册 Celery Beat 任务 `reconcile_desktop_clients`
- [x] 初始化 `desktop/README.md` 工程骨架说明
- [x] 补齐迁移测试、独立引擎测试及并发/幂等/RBAC API 测试，确保 `ruff`、`mypy`、`pytest` 全通过

### Phase 2：ATP-Desktop（Electron）+ 本地 60FPS H.264 投屏录制闭环
- [x] 搭建 `desktop/` Electron 工程（主进程生命周期、托盘常驻、服务端地址配置与切换、独立悬浮投屏窗）
- [x] 实现本地 Python 引擎网关（监听 `127.0.0.1` + `X-Local-Token`，拦截本地 `WS /ws/scrcpy/{serial}` 与镜像/元素审查，业务请求反代至远端服务端）
- [x] 前端落地 `GET /api/v1/client/info` 自动识别客户端模式（`useClientApp()`），移除对构建期 `VITE_ATP_LOCAL_MODE` 的强依赖
- [x] 验证 Windows 本地 USB Android 真机投屏、触控与元素抓取零公网视频流量（2026-12-06/07 Windows 真机通过：华为 `5CQBB26605200808` H.264 投屏实测 **58.08 FPS / 1,674 kbps**，触控/按键/滑动、UI 树 136 节点、元素定位、包名读取、单步执行均为 `desktop_usb_local`，中心服务端 12 个本地端点命中 0 次；远端派发 Run 390 四步全 `passed` 并回传 4 张截图，`/stop` 到 `cancelled` 仅 77 ms。证据见 [atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md](evidence/atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md)）
- [ ] 验证 macOS（Intel / Apple Silicon）本地 USB Android 真机 60FPS H.264 投屏、触控与元素抓取零公网视频流量（待 macOS 实机；代码与 CI 矩阵已就绪）

### Phase 3：UI 用例本地执行 + 秒级远程下发 + 实时取消
- [x] 将 `android_lowcode_executor` / `android_executor` 接入 `ExecutionSink` 抽象（服务端用 `DirectServerSink`，桌面端用 `LocalWalHttpSink`）
- [x] 桌面端启动长轮询唤醒 + 降级轮询器，`cases.run` / `suites.run` 按设备 `client_id` 自动分流至 `client_dispatch_jobs`
- [x] 打通 `client-runs` 分阶段步骤与截图回传、`client-templates` 上传及完结自动生成报告与通知
- [x] 打通 `cancel_requested` 信号联动，支持 Web 端秒级中止桌面端正在执行的本地真机任务

### Phase 4：移动专项全能力 + 断网无损 `recover`
- [x] 冷热启动 / 流畅度（Perfetto Trace）/ 稳定性（Fastbot/Monkey）执行器接入 `atp_device_engine` 与 `LocalWalHttpSink`
- [x] 完善大视频 / Perfetto Trace 断点分阶段回传与本地 SQLite WAL Outbox 网络恢复自动 `recover`
- [x] 接入 `GET /api/v1/client-tasks` 实现本地客户端定时专项任务同步与结果回写

### Phase 5：全平台安装包交付 & 旧接入方案退场（含 iOS 跟进）
- [x] 打通 Windows（`.exe` / `.msi`）与 macOS（`.dmg`）安装包自动构建，内嵌 Python 引擎与 `adb` / `scrcpy-server` 零依赖分发
- [x] 下线并彻底移除旧 `WS /ws/device-agent` 反向隧道、外置工位 Worker 脚本、旧 Tauri/PyWebView 单机壳、`cloud_sync`/`remote_nodes` 及前后端 `ATP_LOCAL_MODE` 本地 SQLite 双模分支（详见 [legacy-tunnel-decommission.md](legacy-tunnel-decommission.md)）
- [x] Phase 4.5 / Phase 5 扩展 macOS 真机 iOS（WDA / `pymobiledevice3`）客户端接入支持

---

## 4. 执行记录与验收日志

| 日期 | 阶段 | 完成内容 | 测试与质量门禁证据 | 备注 |
|---|---|---|---|---|
| 2026-11-30 | Phase 1 | 完成 `atp_device_engine/` 独立包、模型与 `20261130_0095` 迁移、Schemas/Service、`desktop_clients` 纯 HTTPS 路由、Beat 巡检及 `desktop/README.md` 骨架 | `alembic heads` 单头 `20261130_0095`；迁移+引擎+API 组合 19 passed；3 个新测试文件 standalone 均通过；`ruff check`/`format` 通过；`mypy` 265 个文件 0 错误 | 已提交 `e3c14c7c` 并部署线上 `192.168.3.196` |
| 2026-11-30 | Phase 2 | 完成 `atp_device_engine`（`mirror.py`、`scrcpy.py`）、`desktop/gateway/`（本地引擎网关与同源 Cookie 重写反代）、`desktop/electron/`（主进程、托盘、配置页、独立悬浮投屏窗、Preload）、后端 `GET /api/v1/client/info` 及前端 `useClientApp` / 顶栏与设备投屏状态联动 | Python `test_desktop_gateway` 2 passed、`test_atp_device_engine` 4 passed、`test_desktop_client_protocol_api` 3 passed；`ruff check` / `format` 通过；`mypy` 274 个文件 0 错误；`desktop` `tsc` + Node 测试 4 passed；前端 `vue-tsc && vite build` 与 Vitest 5 个测试文件 51 passed | 已提交 `77013ce7` 并部署线上 `192.168.3.196` |
| 2026-11-30 | Phase 3 | 完成 `DirectServerSink` 接入 `android_lowcode_executor`/`android_executor`、纯引擎 `lowcode_runner` + `LocalWalHttpSink`、`execution_routing`/`cases.run`/`suites.run` 按 `client_owned` 自动下发至 `client_dispatch_jobs`、桌面端长轮询 `DesktopDispatchWorker` 与取消 watcher、`/client-runs/{run_id}/steps/{step_index}/screenshot` 与独立运行 HTML 报告/通知、`runs/{run_id}/stop` 与套件级 `cancel_requested` 联动 | Pytest 7 文件 93 passed（含 `test_phase3_dispatch_and_runs_api` 2 passed、`test_phase3_client_execution` 3 passed、`test_desktop_client_protocol_api` 3 passed、`test_desktop_gateway` 2 passed 及 Android 执行器/控制回归 83 passed，新文件 standalone 均通过）；`ruff check`/`format` 通过；`mypy` 277 个文件 0 错误；前端 `vue-tsc && vite build` 与 Vitest 3 文件 13 passed | 待提交推送并部署后衔接 Phase 4 专项全能力 |
| 2026-11-30 | Phase 4 | 完成 `atp_device_engine` 独立专项解析与执行器（冷/温/热启动 `execute_startup_test`、性能采样 `execute_perf_test`、流畅度与 `Perfetto` 抓包 `execute_fluency_test`、Monkey/Fastbot 稳定性 `execute_stability_test`）、`LocalWalHttpSink` 分片断点续传（`/client-special/{run_id}/artifacts/chunk` + SHA-256 校验）与离线负 ID WAL 映射补传、`mobile-special` 按 `client_owned` 自动分流/取消/定时同步及桌面端 `DesktopTaskScheduler` | Pytest 12 文件 **114 passed**（`test_phase4_special_runners_and_wal` 4 passed standalone、`test_phase4_special_dispatch_and_recovery_api` 3 passed standalone 及 Phase 1-3 + 移动专项回归全过）；`ruff check`/`format`（26 文件）全通过；`mypy` 281 个文件 0 错误 | 已提交 `72e1e5a0` / `0cb6f4e0` 并部署线上 `192.168.3.196` |
| 2026-12-01 | Phase 5 | 完成零依赖全平台桌面安装包构建方案（PyInstaller 冻结网关 `build-desktop-gateway.py`、`pythonLocator.ts`/`gatewayRunner.ts`、`desktop/package.json` Win `.exe`/`.msi` & macOS `.dmg` 目标、`package-desktop.ps1`/`.sh` 与 `.github/workflows/desktop-release.yml`）；新增 iOS 真机引擎（`ios_driver.py`、`ios_runner.py`）与桌面端/服务端 `ios_devices` 同步及 `ios_case_run` 派发；默认关闭旧 `WS /ws/device-agent` 反向隧道与 `device_agent.py`（`4410`/`410 Gone`）并升级 [DeviceList.vue](../frontend/src/views/device/DeviceList.vue) 引导及 [legacy-tunnel-decommission.md](legacy-tunnel-decommission.md) | Pytest 12 文件 **38 passed**（`test_phase5_ios_and_packaging` 3 passed standalone、`test_phase5_ios_dispatch_and_decommission_api` 2 passed standalone 及 `test_device_agents_api` 9 passed、Phase 1-4 核心全过）；`ruff check`/`format` 全通过；`mypy` 283 个文件 0 错误；`desktop` `tsc` + Node 测试 **5 passed**；前端 `vue-tsc && vite build` 与 Vitest 3 文件 13 passed | 待确认后提交推送并触发发布 |
| 2026-12-04 | 旧分支与兼容代码清理 | 清理 4 个已合并闲置 Git worktree 与 7 个已合并本地分支；彻底移除 `device_agents` 反向隧道、工位外置 Worker 与旧本地桌面打包壳（`frontend/src-tauri/`、`windows-standalone.ps1` 等）、`cloud_sync` / `remote_nodes` 模块及前后端 `ATP_LOCAL_MODE` 本地单机双模分支，平台正式收敛为「机房直连/池化模式 + ATP-Desktop 客户端模式」 | 前后端类型检查、单测与构建门禁验证通过 | 仅保留 `main`、`feat/team-ai-edition`（未合并）与 `release/v2.7-stable` 分支 |
| 2026-12-06 | Phase 2 Windows 实机 | `ATP Desktop 0.2.1` 基于 `e15a91ea` 重打（NSIS `ATP Desktop Setup 0.2.1.exe` 275,122,833 B / MSI `ATP Desktop 0.2.1.msi` 305,918,139 B），NSIS 静默升级退出码 0 并已启动客户端与网关；华为 `5CQBB26605200808` 真机通过本地 H.264 投屏（首帧 SPS `000000016742c028`）、触控/按键/滑动、UI 树 136 节点、包名 12 个、单步执行四动作、内置 Playwright 本机录制；中心服务端 `/ws/scrcpy`、`/screenshot`、`/execute-step` 等本地端点命中 0 次 | 证据见 [atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md](evidence/atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md) | macOS 实机与“远端派发→秒级取消”链路分别被 macOS 机器缺失与管理员口令过期阻塞 |
| 2026-12-07 | Windows 实机补验 | 远端派发后本机执行通过，4 张步骤截图回传，取消耗时 77 ms，投屏实测 58.08 FPS | [现场记录 3.5 与第 4 节](evidence/atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md) | 0.2.1 仍待 macOS 实机，后续可靠性改造的 USB 复验见[任务台账](../Task.md) |
