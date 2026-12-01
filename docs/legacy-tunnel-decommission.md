# 旧设备接入方案与单机模式退场说明

随着 `ATP-Desktop`（`desktop/` + `atp_device_engine/`）全平台纯 HTTPS 架构上线并完成 Android（Windows/macOS）与 macOS iOS 真机闭环，ATP 平台默认收敛为以下两种正式模式：

1. **机房直连模式**：服务端容器直连或局域网固定池化设备（`connection_mode="direct"` / 默认池）。
2. **ATP-Desktop 客户端模式**：测试机通过本地 USB 连接 Windows / macOS 上的 `ATP-Desktop` 桌面客户端（`connection_mode="client_owned"` / iOS `appium_server_url="client://<client_id>/wda/<udid>"`），所有投屏与 ADB/WDA 执行均在本地完成，仅通过纯 HTTPS 与 Linux 中心控制面通信。

## 已默认下线项

- **`WS /ws/device-agent` 反向隧道与 `device_agent.py` 下载**：
  - [config.py](../backend/app/core/config.py) 新增开关 `LEGACY_DEVICE_AGENT_ENABLED`（默认 `False`）。
  - 服务端生命周期不再启动旧 `tunnel_hub` / `adb_keeper` 端口守护线程。
  - 访问 `GET /api/v1/device-agents/agent-script` 默认返回 `410 Gone`，连接 `WS /ws/device-agent` 立即返回 `deprecated_tunnel` 并以关闭码 `4410` 断开。
- **前端设备中心接入引导**：
  - [DeviceList.vue](../frontend/src/views/device/DeviceList.vue) 的远程接入引导已切换为 **ATP-Desktop 客户端接入（Windows `.exe`/`.msi` & macOS `.dmg`）**，不再引导用户下载或运行 `device_agent.py`。

## 待团队全员迁移安装包后彻底移除的兼容分支

为确保现有过渡期自动化门禁与平滑迁移，以下历史分支当前保持“默认关闭但兼容性保留”状态，建议在所有工位完成 `ATP-Desktop` 安装包替换后按清单移除：

1. `scripts/windows-android-worker.ps1`、`scripts/unix-android-worker.sh` 及 `scripts/device_agent.py`（及其配套文本契约测试）。
2. `ATP_LOCAL_MODE` 本地 SQLite 独立运行分支（[config.py](../backend/app/core/config.py)、[database.py](../backend/app/core/database.py)、[main.py](../backend/app/main.py) 中 `local_jobs`/`local_scope` 相关逻辑）。
3. `cloud_sync` 单向摘要同步与历史 `remote_nodes` 旧入口。
