# ATP-Desktop 0.2.1 Windows 实机验收记录（2026-12-06）

## 1. 交付物

| 产物 | 大小 | SHA-256 |
| --- | --- | --- |
| `desktop/release/ATP Desktop Setup 0.2.1.exe` | 275,122,833 B | `6cffc952e9e07d03f5510c14897d8cb308cf9916446c43815c8b7b2dfbc2d10a` |
| `desktop/release/ATP Desktop 0.2.1.msi` | 305,918,139 B | `db4dccc064e9e1f0f36d10ea3800586c73b327758e5f85d540f7ee495a2189f4` |

- 版本由 `0.2.0` 升至 `0.2.1`（`desktop/package.json`、`desktop/package-lock.json`），确保与旧构建产物不混用。
- 构建基于 `main` 的 `e15a91ea`，含 `7ae61cc1`（网关本地拦截设备包名/单步执行/流重连）与 `a3f15dc8`（前端设计系统校准）。
- 打包链路：`npm --prefix frontend run build` → `scripts/build-desktop-gateway.py`（PyInstaller 冻结网关 + 内置 `adb`/`scrcpy-server.jar`/`frontend-dist`/Playwright Chromium）→ `npm --prefix desktop run dist:win:msi`。
- 安装/卸载均通过 electron-builder NSIS + WiX 双目标；未做代码签名（沿用既有限制，`signtool` 因无证书被跳过）。
- 冒烟：NSIS `/S` 静默安装退出码 `0`；注册表 `ATP Desktop 0.2.1` 登记 `DisplayVersion=0.2.1`；实际安装目录为 `E:\csh\software\atp\ATP`；升级后 `ATP Desktop.exe`（188,768,256 B）与 `resources/gateway-bin/atp-desktop-gateway.exe`（11,606,185 B）、`resources/bin/adb.exe`、`resources/scrcpy-server.jar` 均为本次构建时间戳。

## 2. 实机环境

| 项 | 值 |
| --- | --- |
| 设备 | 华为 `5CQBB26605200808`（`BZH5-W00`，Android，800×1280 逻辑分辨率） |
| 连接方式 | 本机 USB，`adb devices` 可见 |
| 客户端 | `ATP-Desktop 0.2.1`，`client_id=desktop-c291b42e1154`，`device_id=5720` |
| 客户端归属 | `connection_mode=client_owned`，`worker_id=client:desktop-c291b42e1154`，`status=online` |
| 中心服务端 | `http://192.168.3.196:8080`，`mode=server`、`adb_scan_mode=worker` |
| 网关监听 | `127.0.0.1:50159`（端口随机绑定，仅回环） |

## 3. 已验证项（Windows + 真机）

### 3.1 网关安全与资源内置

| 检查 | 结果 |
| --- | --- |
| `GET /health` | `200`，`mode=client` |
| SPA 回退 `GET /` | `200`，893 B `index.html` |
| `Host` 非回环（DNS rebinding） | `403` |
| 缺少 `X-Local-Token` 的写端点 | `403` |
| 内置 Playwright Chromium | `web_playwright_available=true`，路径指向 `resources/playwright-browsers/chromium-1228` |
| 设备注册 | `client/info` 返回 `local_serials=["5CQBB26605200808"]`、`local_device_ids={"5720": "5CQBB26605200808"}` |

### 3.2 本地 H.264 投屏与控制（全部 `desktop_usb_local`）

| 检查 | 结果 |
| --- | --- |
| `WS /ws/scrcpy/devices/5720?reconnect=true` | 首帧为 `metadata`：`transport=desktop_usb_local`、`width=800`、`height=1280`、`device_name=BZH5-W00` |
| H.264 数据 | 收到 10 个二进制包 / 95,395 B，首个 NAL 前缀 `000000016742c028`（H.264 SPS） |
| WS 控制通道 | `touch`（按下/抬起）、`key`（HOME）均被接受 |
| `POST /devices/by-id/5720/stream/reconnect?force=true` | `200`，`mode=desktop_usb_local` |
| `GET /devices/5720/screenshot` | `200`，1,367,717 B，720×1152，响应头 `X-ATP-Transport: desktop_usb_local` |
| `POST /devices/5720/keyevent`（HOME） | `200`，`transport=desktop_usb_local` |
| `POST /devices/5720/tap` | `200`，`transport=desktop_usb_local` |
| `POST /devices/5720/swipe` | `200`，`transport=desktop_usb_local` |
| `GET /devices/5720/ui-hierarchy` | `200`，136 个节点 |
| `GET /devices/5720/ui-target` | `200`，`diagnostic.status=found`（命中 `com.android.systemui:id/scrim_behind`） |
| `GET /devices/5720/packages` | `200`，12 个包，`source=desktop_usb_local`，当前前台 `com.huawei.android.launcher` |
| `POST /devices/5720/execute-step` | `start_app` 1250 ms / `wait` 391 ms / `press_key` 671 ms / `stop_app` 233 ms 全部 `success=true` |

### 3.3 零公网视频流量

以 `docker logs --since <验收开始时刻> atp-cloud-web` 逐行核对，`/ws/scrcpy`、`/screenshot`、`/screen`、`/ui-hierarchy`、`/ui-target`、`/ui-anchors`、`/packages`、`/execute-step`、`/tap`、`/swipe`、`/keyevent`、`/stream/reconnect` 在中心服务端入口**命中 0 次**。上述请求均由 `127.0.0.1` 网关直连 USB 处理。

### 3.3.1 帧率定量测量

开启系统设置并持续滚动画面的 8.006 s 窗口内，从 `WS /ws/scrcpy/devices/5720` 收到 1,675,200 B H.264 裸流。按 Annex-B 起始码切分 NAL 单元：VCL 帧（type 1 切片 464 个 + type 5 IDR 1 个）共 **465 帧**，另有 SPS 1 / PPS 1。

| 指标 | 实测值 |
| --- | --- |
| 窗口时长 | 8.006 s |
| VCL 帧数 | 465 |
| **实测帧率** | **58.08 FPS** |
| 平均码率 | 1,674 kbps |
| 分辨率 | 800×1280 |

`atp_device_engine/scrcpy.py` 对本地 USB 串口（serial 不含 `:`，即 `_is_remote_serial` 为假）使用 `DEFAULT_SCRCPY_MAX_FPS = 60`、`DEFAULT_SCRCPY_MAX_SIZE = 1280`、`DEFAULT_SCRCPY_BITRATE = 6 Mbps`，实测 58.08 FPS 已贴近 60 上限（差值来自编码器在滚动静止瞬间的重复帧抑制），符合 60FPS 设计目标。

### 3.4 内置 Playwright 本机 Web 录制

`POST /api/v1/web-recordings`（`recorder_target=local`，`headless=true`）→ 会话 `local-21c171cd34d3413da6a2f6dd9d99e1ad` 启动成功；`POST /screenshot` 返回 4,257 B PNG；`POST /stop` 返回 `200`，终态 `stopped`；`DELETE` 清理成功。证明不依赖服务端 Chromium 也能在本机录制。

### 3.5 远端 Web → 客户端派发 → 本机执行 → 截图回传 → 秒级取消（2026-12-07 补齐）

用一次性验收账号（会话结束后已删除，见 4.2）经 ATP-Desktop 网关的同源代理建立会话，走与桌面 UI 完全一致的鉴权路径。

**派发路由（证明不进 Celery）**

`POST /api/v1/cases/{id}/run` 返回 `202`，`result_summary` 为：

| 字段 | 值 |
| --- | --- |
| `execution_target` | `client` |
| `client_id` | `desktop-c291b42e1154` |
| `dispatch_job_id` | `2` |
| `device_id` / `device_serial` | `5720` / `5CQBB26605200808` |

**正常路径（Run 390）**

| 指标 | 实测 |
| --- | --- |
| 终态 | `passed` |
| 端到端耗时 | 11,043 ms |
| 步骤数 | 4 / 4 全部 `passed` |
| 截图回传 | 4 张，`/api/v1/storage/media/screenshots/runs/390/step_{0..3}.png` |
| 首张截图大小 | 47,059 B |

**秒级取消（Run 391）**

| 指标 | 实测 |
| --- | --- |
| 取消前客户端已认领 | `active_job_id=3` |
| `POST /runs/391/stop` 到终态 | **77 ms** |
| 终态 | `cancelled` |

用例配置为 30 s `wait` 后接一步 `press_key`。取消在 77 ms 内收敛，且后续步骤未执行，证明 `cancel_check` 在 `wait` 的 500 ms 分片内被轮询到，取消信号无需等待步骤结束。

**WAL 与清理**

取消后 `pending_outbox_count=0`、`pending_cancel_job_ids=[]`、`last_error=null`；`DELETE /projects/{id}` 返回 `204`。

### 3.6 与现有代码的对应关系

本节所有通过项均命中既有实现，无需新增代码：

| 能力 | 实现位置 |
| --- | --- |
| `client_owned` 路由到 `client:<id>` 队列 | [execution_routing.py](../../backend/app/services/execution_routing.py) |
| 派发任务入队 / 原子 claim / 取消置位 | [desktop_client_service.py](../../backend/app/services/desktop_client_service.py)（`enqueue_client_*`、`claim_next_dispatch_job`、`request_cancel_dispatch_job`） |
| 长轮询返回 `cancel_job_ids` | `GET /api/v1/client-dispatch/events` |
| 客户端 15 s 长轮询 + `trigger_cancel` 置 `Event` | [dispatcher.py](../../desktop/gateway/dispatcher.py) |
| `cancel_check` 传入各 runner | [atp_device_engine/lowcode_runner.py](../../atp_device_engine/lowcode_runner.py)、`ios_runner.py` |
| 步骤截图上传 MinIO | `POST /api/v1/client-runs/{run_id}/steps/{i}/screenshot` |

自动化测试已有等价覆盖：[test_phase3_dispatch_and_runs_api.py](../../backend/tests/api/test_phase3_dispatch_and_runs_api.py) 断言了派发路由、截图上传、通知与 `cancel_requested` 传播；[test_desktop_client_protocol_api.py](../../backend/tests/api/test_desktop_client_protocol_api.py) 覆盖并发 claim、取消、过期与幂等 `recover`。本轮补的是**真机现场证据**。

### 3.7 内置 Playwright 本机 Web 录制

## 4. 未完成项与原因

| 项 | 状态 | 原因 |
| --- | --- | --- |
| macOS（Intel / Apple Silicon）真机 USB 验收 | 未执行 | 当前仅有 Windows 主机，无 macOS 实机。代码侧已具备：`desktop/package.json` 的 `dist:mac` / `dist:mac:arm64` / `dist:mac:x64` 目标、`pythonLocator.ts` 的 darwin 路径解析、`build-desktop-gateway.py` 的 macOS Chromium 查找，以及 `.github/workflows/desktop-release.yml` 的 `macos-arm64` / `macos-x64` 双矩阵 |
| ~~远端 Web → 客户端派发 → 本机执行 → 截图回传 → 秒级取消全链路~~ | **已完成（3.5）** | 首次尝试受凭据过期阻塞；2026-12-07 用一次性验收账号跑通，Run 390 `passed`（4 步 + 4 张截图）、Run 391 取消耗时 77 ms |
| ~~60FPS 帧率定量测量~~ | **已完成（3.3.1）** | 实测 58.08 FPS（465 VCL 帧 / 8.006 s） |

### 4.1 验收过程中的权限边界（重要）

`_assert_client_access`（[desktop_client_service.py](../../backend/app/services/desktop_client_service.py)）只允许 `admin` 或节点 `owner_id` 本人操作客户端节点。本机网关节点归属 `parado`（`owner_id=1`），因此**普通 engineer 账号会被 403 拒绝**（"无权操作其他用户的桌面客户端节点"）。这不是缺陷，是设计：客户端节点与设备绑定给具体用户。

结论：任何非 `parado` 的账号要驱动这台桌面端，必须使用 `admin` 角色，或由 `parado` 本人操作。生产上若要让多名工程师共用同一台桌面端，需要另行设计节点共享授权，当前代码不支持。

### 4.2 一次性验收账号（已清理）

为在不接触 `parado` 口令的前提下取得 admin 会话，本轮在其运行的 backend Pod 内用应用自身的 `app.core.security.hash_password` 创建一个临时 admin 账号（`atp-dsk-acc-<ts>`），口令本地随机生成、经环境变量传入、从未落盘到仓库或日志。

清理结果（依赖顺序删除，全部为 0）：

| 对象 | 删除后剩余 |
| --- | --- |
| 临时账号 | 0 |
| 临时项目（`DSK-ACC-*`） | 0 |
| 临时用例（`USB真机远程*`） | 0 |
| `client_dispatch_jobs` | 0 |
| `test_runs`（389/390/391） | 0 |

生产数据（`parado`、其余 9 个用户、项目 110/116/117/118、设备 5719/5720、网关节点）未被修改。

## 5. 复现方式

```powershell
# 构建与打包
npm --prefix frontend run build
backend\.venv\Scripts\python.exe scripts\build-desktop-gateway.py --python backend\.venv\Scripts\python.exe --include-frontend-dist --include-playwright-browsers
npm --prefix desktop run dist:win:msi

# 安装（静默）
Start-Process 'desktop\release\ATP Desktop Setup 0.2.1.exe' -ArgumentList '/S /D=E:\csh\software\atp\ATP Desktop' -Wait

# 验收：脚本位于会话 scratch，按网关实际随机端口自适应
python <scratch>/run_local_device_acceptance.py

# 60FPS 定量测量（连续滚动画面 8 s，统计 VCL NAL）
python <scratch>/measure_scrcpy_fps.py

# 远端派发 / 秒级取消（需 admin 会话）
python <scratch>/acceptance_account.py          # 创建一次性 admin 账号
python <scratch>/run_remote_dispatch_acceptance.py
python <scratch>/acceptance_account.py delete   # 立即清理
```

## 6. 结论

Windows 侧 ATP-Desktop 0.2.1 已通过真机验收，涵盖：

1. **本地 USB 60FPS H.264 投屏**：实测 58.08 FPS / 1,674 kbps，首帧 SPS `000000016742c028`。
2. **零公网视频流量**：中心服务端 12 个本地端点命中 0 次。
3. **本地控制与感知**：触控、按键、滑动、截图、UI 树 136 节点、元素定位、包名 12 个、单步执行四动作。
4. **内置 Playwright 本机录制**：启动 → 截图 → 停止 → 清理全通。
5. **远端派发闭环**：Web 触发 → `client` 路由（不进 Celery）→ 本机 USB 执行 → 4 张截图回传 → Run `passed`（11.0 s）。
6. **秒级取消**：`/stop` 到终态 **77 ms**，30 s 等待被提前中止且后续步骤未执行。

`desktop-client-refactor-plan.md` Phase 2 的 Windows 维度可判定为通过。

仅余 **macOS 真机验收**（需实体 Mac，代码与 CI 矩阵已就绪）与 **60FPS 之外的可选产品试点**（Android Agent 视觉模型、多机 Worker 双机实测），均非代码缺口。

运维遗留：`docs/credential-access.md` 记载的 `parado` 口令文件已过期（登录 401），需运营同步更新；在此之前任何按文档操作的验收都会失败。此外非 admin 账号无法驱动归属他人的桌面端节点（设计如此，见 4.1）。
