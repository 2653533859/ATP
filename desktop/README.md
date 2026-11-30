# ATP-Desktop

`ATP-Desktop` 是 ATP 自动化测试平台的跨平台桌面宿主（Windows + macOS），负责在本地电脑与 USB Android 真机之间构建闭环执行环境，并通过纯 HTTPS 协议与 Linux 中心控制面协同。

> 完整五阶段架构路线图与验收状态见 [../docs/desktop-client-refactor-plan.md](../docs/desktop-client-refactor-plan.md)。

## 目录规划

- **Phase 1（已完成服务端地基）**：
  - 独立零后端依赖设备引擎包：[../atp_device_engine](../atp_device_engine)
  - 中心服务端客户端协议 API：[../backend/app/api/v1/desktop_clients.py](../backend/app/api/v1/desktop_clients.py)
  - 持久化调度与客户端模型：[../backend/app/models/desktop_client.py](../backend/app/models/desktop_client.py)
- **Phase 2 – Phase 5（待建）**：
  - `desktop/electron/`：Electron 主进程、托盘常驻、服务端地址配置、多窗口悬浮投屏与 `preload` 能力桥
  - `desktop/gateway/`：本地 `127.0.0.1` Python 引擎网关（调用 `atp_device_engine` 提供 60FPS H.264 Scrcpy 投屏、元素审查与录制，并反代中心控制面请求）
  - `desktop/resources/`：随包内置各平台 `adb`（`platform-tools`）与 `scrcpy-server`
