# ATP-Desktop

`ATP-Desktop` 是 ATP 自动化测试平台的跨平台桌面宿主（Windows + macOS），负责在本地电脑与 USB Android 真机之间构建闭环执行环境，并通过纯 HTTPS 协议与 Linux 中心控制面协同。

> 完整五阶段架构路线图与验收状态见 [../docs/desktop-client-refactor-plan.md](../docs/desktop-client-refactor-plan.md)。

## 移动专项调度

绑定 `client_owned` 设备 ID 且触发时间确定的五字段 Cron 任务由桌面网关按 UTC 执行，服务端推进计划时间。仅指定序列号、含随机字段（如 `R(0-10)`）或使用六、七字段的任务由服务端派发。两端使用 `croniter==3.0.3`。五字段任务以 `cron-special:{任务 ID}:{YYYY-MM-DDTHH:MM}` 标识计划分钟。

网关在设备操作前把领取记录写入本地 SQLite。重连时沿用原 `claim_id`，按创建运行、上传结果和附件、结束运行的顺序补报。已领取的任务若缺少终态，下次启动会补报失败，设备可能已完成部分操作，请先核对现场再决定是否手动执行。

同一数据目录只允许一个后台网关。正常退出时网关会请求取消并等待执行线程写完记录，进程崩溃后系统自动释放锁。离线网关仍按上次同步的配置执行。迁移设备时先停用计划，等原网关同步并完成补报后，再切换归属并启用计划。

## 离线补报与升级

网关按服务器地址、客户端 ID 和登记用户保存待补报记录。补报遇到 HTTP 401 时，网关暂停发送并保留重试次数。使用原账号重新登录并完成设备登记后，网关继续发送该账号的记录。

1. 升级前停用计划，在旧版网关上以原账号连接原服务器，完成同步并确认 `/api/v1/client/info` 中的 `pending_outbox_count` 为 0。退出网关后备份用户数据目录。
2. 按[执行可靠性说明](../docs/execution-reliability-plan-2026-12-12.md)升级。首次启动新版网关时重新登录，完成设备登记和计划同步后再恢复调度。
3. 旧版积压记录缺少账号归属，新版网关会留在本地。遇到此情况，先退出新版网关，核对原服务器和账号，用旧版网关与升级前的数据副本补报，并核对运行结果。

## 本地 Web 续录打包

Windows 和 macOS 发布包都带 Chromium。打包前在网关使用的 Python 环境安装 `backend/requirements.txt` 与 `backend/requirements-build.txt` 中的依赖，执行 `python -m playwright install chromium --no-shell`。Windows 使用 `scripts/package-desktop.ps1`，macOS 使用 `scripts/package-desktop.sh`。CI 在 [desktop-release.yml](../.github/workflows/desktop-release.yml) 中安装网关所需的依赖子集。

构建脚本按冻结网关所用 Python 环境中的 Playwright 查找 Chromium。Windows 的 `-PlaywrightBrowsersPath` 可指向缓存根目录或匹配的 `chromium-<版本号>` 目录。缺少对应可执行文件时，脚本会在更新资源前退出。

## 目录

- **Phase 1（已完成服务端地基）**：
  - 独立零后端依赖设备引擎包：[../atp_device_engine](../atp_device_engine)
  - 中心服务端客户端协议 API：[../backend/app/api/v1/desktop_clients.py](../backend/app/api/v1/desktop_clients.py)
  - 持久化调度与客户端模型：[../backend/app/models/desktop_client.py](../backend/app/models/desktop_client.py)
- **桌面宿主与网关**
  - `desktop/electron/`：Electron 主进程、托盘常驻、服务端地址配置、多窗口悬浮投屏与 `preload` 能力桥
  - `desktop/gateway/`：本地 `127.0.0.1` Python 引擎网关（调用 `atp_device_engine` 提供 60FPS H.264 Scrcpy 投屏、元素审查与录制，并反代中心控制面请求）
  - `desktop/resources/`：随包内置各平台 `adb`（`platform-tools`）与 `scrcpy-server`
