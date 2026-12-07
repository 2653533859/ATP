# 旧设备接入方案与单机模式退场说明

随着 `ATP-Desktop`（`desktop/` + `atp_device_engine/`）全平台纯 HTTPS 架构上线并完成 Android（Windows/macOS）与 macOS iOS 真机闭环，ATP 平台默认收敛为以下两种正式模式：

1. **机房直连模式**：服务端容器直连或局域网固定池化设备（`connection_mode="direct"` / 默认池）。
2. **ATP-Desktop 客户端模式**：测试机通过本地 USB 连接 Windows / macOS 上的 `ATP-Desktop` 桌面客户端（`connection_mode="client_owned"` / iOS `appium_server_url="client://<client_id>/wda/<udid>"`），所有投屏与 ADB/WDA 执行均在本地完成，仅通过纯 HTTPS 与 Linux 中心控制面通信。

## 已彻底移除的历史兼容分支（2026-12-04）

以下过渡期兼容模块、启动脚本、前端视图及单测已从代码库彻底移除（历史 Alembic 迁移文件按单向演进规范保留不动）：

1. **`WS /ws/device-agent` 反向隧道与旧桌面端启动/打包脚本**：
   - 移除 `backend/app/device_agents/`、`backend/app/api/v1/device_agents.py`、`backend/app/models/device_agent.py`、`scripts/device_agent.py` 及 `LEGACY_DEVICE_AGENT_ENABLED` 开关。
   - 移除工位外置 Worker 启动脚本（`scripts/windows-android-worker.ps1`、`scripts/unix-android-worker.sh`、`scripts/macos-ios-worker.sh`、`start-worker.bat`）及旧 Tauri / PyWebView / PyInstaller 本地单机打包壳（`frontend/src-tauri/`、`scripts/windows-standalone.ps1`、`scripts/windows-desktop.py`、`backend/frozen_entry.py` 等）。
2. **`ATP_LOCAL_MODE` / `VITE_ATP_LOCAL_MODE` 本地 SQLite 单机双模分支**：
   - 移除 `local_schema`、`local_jobs`、`local_scope`、`local_object_store`、`local_run_ids`、`local_workspace`、`local_artifact_cleanup`、`local_device_monitor`、`local_files`、`local_groups` 模块及前后端 `ATP_LOCAL_MODE` / `localMode` 分支。
   - `/api/v1/runtime` 统一返回 `mode="server"`，服务端 `verify_client_mode_header` 仅放行 `server` / `client` 请求头。
3. **`cloud_sync` 单向摘要同步与 `remote_nodes` 旧反向代理授权**：
   - 移除 `cloud_sync` / `remote_nodes` 后端路由、ORM 模型、同步服务及前端 `CloudSyncDashboard`、`RemoteNodesView` 页面。

## 同步清理的规划与操作文档（2026-12-07）

代码退役后，仍描述上述架构的前瞻性计划与操作手册已一并删除，避免按已不存在的入口操作：

- `docs/windows-standalone.md`（Windows SQLite 单机操作手册）
- `docs/windows-pyinstaller-backend.md`（PyInstaller 冻结后端与便携包构建说明）
- `docs/windows-dual-mode-development-plan-2026-09-29.md`（双模式 M0–M9 执行表）
- `docs/windows-desktop-cloud-result-sync-plan-2026-10-26.md`（`cloud_sync` 单向摘要同步计划）
- `docs/windows-local-feature-extension-2026-09-30.md`（本地 SQLite 扩展记录）

引用这些文档的 `Task.md`、状态页与计划页已改为纯文本历史提及，历史证据（`docs/evidence/*`）按审计要求原样保留。`docs/windows-local-run.md` 仍然有效——它描述的是「Windows 跑进程 + WSL/Linux Docker 基础设施」的日常开发栈，与已退役的单机 SQLite 模式无关。
