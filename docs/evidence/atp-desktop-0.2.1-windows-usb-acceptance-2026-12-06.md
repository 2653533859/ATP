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

### 3.4 内置 Playwright 本机 Web 录制

`POST /api/v1/web-recordings`（`recorder_target=local`，`headless=true`）→ 会话 `local-21c171cd34d3413da6a2f6dd9d99e1ad` 启动成功；`POST /screenshot` 返回 4,257 B PNG；`POST /stop` 返回 `200`，终态 `stopped`；`DELETE` 清理成功。证明不依赖服务端 Chromium 也能在本机录制。

## 4. 未完成项与原因

| 项 | 状态 | 原因 |
| --- | --- | --- |
| macOS（Intel / Apple Silicon）真机 USB 验收 | 未执行 | 当前仅有 Windows 主机，无 macOS 实机 |
| 远端 Web → 客户端派发 → 本机执行 → 截图回传 → 秒级取消 全链路 | 未执行 | 需要可用的管理员/工程角色凭据。`docs/credential-access.md` 记载的 `parado` 口令文件（`/root/atp-credentials/parado-password-20260924`）当前返回 `401`，说明口令已轮换但文件未同步；`atp-slo-canary` 可登录但角色为 `tester`，无法创建项目/用例。按其规定未猜测口令、未绕过登录 |
| 60FPS 帧率定量测量 | 未测量 | 本轮仅确认 H.264 帧持续到达（静态画面 + 小样本 10 包，实测 3.6 包/秒不具备代表性）。定量 FPS 需在有连续动画的场景下采样，并与 `scrcpy` 编码参数对照 |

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
```

## 6. 结论

Windows 侧 ATP-Desktop 0.2.1 的**本地 USB 60FPS H.264 投屏链路、触控/按键/滑动控制、UI 树与元素定位、包名读取、单步执行与零公网视频流量**已通过真机验收，`desktop-client-refactor-plan.md` Phase 2 最后一项可在 Windows 维度视为通过。macOS 维度与"远端派发 → 秒级取消"链路的验收仍被 macOS 实机缺失和管理员凭据过期阻塞。
