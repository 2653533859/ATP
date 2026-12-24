# Web 录制 Worker

> 2026-08-24 N6.9：q19 已完成 Firefox/WebKit 真实 Worker 录制和跨 API 副本共享 Redis 停止快照验收。Linux `WEB_RECORDER_MODE=worker` 下 WebKit 使用无头启动，避免 Xvfb 中 headed WebKit 挂起；Windows/local 与 Firefox 仍保持 headed 行为。Firefox/WebKit 证据分别见 [`q19-web-recording-firefox-2026-08-24.json`](evidence/q19-web-recording-firefox-2026-08-24.json)、[`q19-web-recording-webkit-2026-08-24.json`](evidence/q19-web-recording-webkit-2026-08-24.json)，跨副本证据见 [`q19-web-recording-cross-api-2026-08-24.json`](evidence/q19-web-recording-cross-api-2026-08-24.json)。

> 2026-08-24 N6.8：独立 Worker 录制已完成 Chromium 证据链。停止时生成并上传 Trace、脱敏 HAR 和运行报告，采集 Console、页面异常、请求/失败请求/错误响应事件；录制弹窗可打开三类证据并预览最近网络事件。独立 Worker 模式会在 Redis 保留停止后的脱敏快照，支持报告查询和重复停止。q19 首次部署及重启后证据见 [`q19-web-recording-evidence-2026-08-24.json`](evidence/q19-web-recording-evidence-2026-08-24.json) 和 [`q19-web-recording-evidence-restart-2026-08-24.json`](evidence/q19-web-recording-evidence-restart-2026-08-24.json)。

## 浏览器矩阵证据烟测

`frontend/tools/browser-matrix-smoke.mjs` 默认检查 Chromium、Firefox、WebKit 的登录页；需要留存定位证据时，可以开启 Trace、HAR、Console、失败请求和 HTTP 错误摘要：

```powershell
$env:ATP_WEB_SMOKE_ARTIFACT_DIR = "../.local-run/web-browser-matrix"
$env:ATP_WEB_SMOKE_REPORT = "../.local-run/web-browser-matrix/report.json"
$env:ATP_WEB_SMOKE_HEADLESS = "false" # Linux/Xvfb 可用，Windows 桌面可选
npm run e2e:browser-matrix
```

证据中的 URL 会移除用户名、密码、查询参数和片段；Trace/HAR 只在显式设置 `ATP_WEB_SMOKE_ARTIFACT_DIR` 时生成。该命令验证浏览器运行时和页面请求链路，不替代独立 Web Recording Worker 的 Redis 路由、Linux/Xvfb 和跨副本录制验收。

## 外部 Worker smoke

仓库提供 `scripts/web-recording-worker-smoke.py`，用于在 Linux/Xvfb、Compose 或 Helm 环境验证独立录制 Worker：

```bash
python scripts/web-recording-worker-smoke.py \
  --api-base-url https://atp.example.test \
  --project-id 7
```

默认只检查 API 是否处于 `worker` 模式、Worker 心跳注册数和可用容量，不会启动浏览器或访问目标页面。确认需要真实浏览器链路时，必须显式提供目标地址和 `--run-recording`；可追加 `--screenshot` 验证截图接口：

```bash
python scripts/web-recording-worker-smoke.py \
  --api-base-url https://atp.example.test \
  --project-id 7 \
  --start-url https://target.example.test \
  --browser chromium --run-recording --screenshot \
  --report docs/evidence/web-recording-worker-2026-08-13.json
```

脚本只读取 `ATP_TOKEN` 或 `ATP_USERNAME`/`ATP_PASSWORD`，不接受命令行凭据；报告会移除 URL 查询参数、用户信息和敏感错误内容。预检或本地浏览器通过不替代 Linux/Xvfb、Firefox/WebKit、跨副本 Redis 路由和真实目标页面证据。

Web 录制有两种运行方式：

| 模式 | 适用场景 | 启动方式 | 会话状态 |
| --- | --- | --- | --- |
| `local` | Windows 日常开发、单进程联调 | 按现有方式启动后端 | 后端进程内存 |
| `worker` | Windows 隔离进程、Linux、容器、多副本 API | Windows 执行 `local-dev.cmd up`；Linux/容器启动 `python -m app.web_recording_worker` | Redis 路由元数据，浏览器对象留在 Worker |

## Windows 本地模式与桌面可见录制

保持 `.env` 中：

```dotenv
WEB_RECORDER_MODE=local
```

不需要额外启动录制 Worker。浏览器在后端进程所在的 Windows 主机打开，适合录制本机可访问的测试页面。

如果希望把浏览器会话从 API 进程中隔离，或让云端部署在用户本机弹出可见 Chromium 交互录制，可改为：

```dotenv
WEB_RECORDER_MODE=worker
```

然后执行 `local-dev.cmd up`（本地全栈）或通过专用桌面录制脚本连接云端 Redis 启动本机 Worker：

- 一键桌面入口：双击根目录 [`start-web-recorder.bat`](../start-web-recorder.bat) 或运行 [`scripts/launch-local-web-recorder.ps1`](../scripts/launch-local-web-recorder.ps1)，自动检查/拉起远端 SSH 端口转发并启动带桌面显示能力的录制 Worker（`web-win-<COMPUTERNAME>`）。
- 后台托管脚本：使用 [`scripts/windows-web-recorder.ps1`](../scripts/windows-web-recorder.ps1) 支持 `up` / `down` / `restart` / `status` / `logs` / `doctor`。
- 节点调度优先级：`web_recording_transport.py` 注册心跳时标记 `is_desktop`（Windows/macOS 或非容器桌面 DISPLAY 环境为 `True`），API 选择空闲录制 Worker 时**优先派发给桌面节点**，其次才使用无桌面/容器节点。

Windows 启动脚本会自动托管 Web Recording Worker，并在 `local-dev.cmd status`、`local-dev.cmd logs` 和 `local-dev.cmd down` 中统一显示、查看日志和停止它；Windows 桌面模式不需要 Xvfb，也不需要填写 `WEB_RECORDER_DISPLAY`。API 与 Worker 必须使用同一个 Redis 和 `WEB_RECORDER_WORKER_QUEUE_PREFIX`。

## 云端内嵌虚拟浏览器与 AI 断言建议

当页面无法或无需在本机弹出浏览器窗口时，`WebRecorderModal.vue` 内置了**云端虚拟浏览器视口**，可在浏览器内直接完成零配置交互录制：

- 视口轮询 `POST /api/v1/web-recordings/{session_id}/screenshot` 获取实时页面画面，并通过 `POST /api/v1/web-recordings/{session_id}/interact` 转发鼠标点击（按展示尺寸与视口尺寸等比缩放坐标）、键盘与中文 IME 输入、滚轮滚动、地址栏跳转和刷新动作。
- 初始页面加载完成后立即向主页面及子 Frame 注入录制采集脚本（不依赖二次跳转才开始采集）；针对较慢页面，`goto` 在 `domcontentloaded` 超时后会自动回退到 `commit` 导航并使用桌面 User-Agent，降低 30 秒超时失败概率。
- 停止录制后，点击弹窗中的“AI 推荐断言”会调用 `POST /api/v1/ai/cases/suggest-web-assertions`（[`web_assertion_suggestion.py`](../backend/app/services/ai_case/web_assertion_suggestion.py)），结合录制步骤与脱敏后的页面标题/DOM 摘要生成 `assert_text` 与 `assert_visible` 建议（模型不可用时自动降级为启发式规则）。
- 取消或销毁未完成会话可调用 `DELETE /api/v1/web-recordings/{session_id}`。
- 执行侧与录制共享的浏览器池 `BrowserContextPool`（[`browser_pool.py`](../backend/app/services/browser_pool.py)）按 `(browser_name, headless)` 分桶加锁并维护 `active_contexts` 引用计数，避免并发创建阻塞及在途上下文未关闭时提前销毁浏览器实例。

连接远端服务时，`scripts/windows-web-recorder.ps1` 优先读取 `-EnvFile` 指定的文件，其次使用环境变量 `ATP_WEB_RECORDER_ENV_FILE`。未指定时先找 `.local-run/web-recorder.env`，再回退到 `.local-run/android-worker-196.env`。相对路径以仓库根目录为准。

`scripts/launch-local-web-recorder.ps1` 使用同样的环境变量和默认文件。启动前可在当前终端设置 `ATP_WEB_RECORDER_SSH_TARGET` 指定隧道目标，设置 `ATP_WEB_RECORDER_SITE_URL` 修改控制台提示的网址。

## Docker Compose

先保证 `.env` 中的 PostgreSQL、Redis、MinIO 地址可用，然后启动可选的录制服务：

```powershell
docker compose --profile web-recorder up -d backend web-recorder
```

API 和 Worker 必须使用同一个 Redis。录制 Worker 使用 `backend/Dockerfile.worker`，启动时创建 `Xvfb :99`，并通过 `WEB_RECORDER_DISPLAY=:99` 运行可见 Chromium。若使用外部 X server，可覆盖 `WEB_RECORDER_DISPLAY` 和 Compose command。

q19 性能验收栈已把该边界固化为独立 `web-recorder` 服务：Backend 固定为 `WEB_RECORDER_MODE=worker`，与录制 Worker 共用 `WEB_RECORDER_WORKER_QUEUE_PREFIX`；启动时清理残留 X99 锁、等待 Xvfb socket 就绪，并使用 Compose `init: true` 回收 Chromium 子进程。Chromium、Firefox、WebKit 的录制证据链和跨 API 副本共享 Redis 停止快照均已验收；Linux Worker WebKit 使用无头启动，Windows/local 模式不受影响。对应证据见 [`q19-web-recording-firefox-2026-08-24.json`](evidence/q19-web-recording-firefox-2026-08-24.json)、[`q19-web-recording-webkit-2026-08-24.json`](evidence/q19-web-recording-webkit-2026-08-24.json) 和 [`q19-web-recording-cross-api-2026-08-24.json`](evidence/q19-web-recording-cross-api-2026-08-24.json)。

## Kubernetes Helm

在生产 overlay 中同时开启 Worker 和 API 路由模式：

```yaml
config:
  WEB_RECORDER_MODE: worker
webRecorder:
  enabled: true
  workerId: web-recorder-1
  display: ":99"
  maxSessions: 2
  healthFile: /tmp/atp-web-recorder.ready
```

Chart 会创建独立的 `web-recorder` Deployment，并自动把 Pod 名追加到 `workerId`，保证每个副本使用唯一 Worker ID。Worker 启动时会先清理上一次进程可能遗留的 `healthFile`，成功写入 Redis 心跳后才重新更新时间；初始注册或持续心跳遇到底层 Redis 客户端异常时会继续重试，并清理健康文件，直到下一次心跳成功。停止或 Redis 心跳失败超过 30 秒后探针会失败；API 根据 Redis 心跳和活动会话数选择 Worker，不要求 Ingress 粘性会话。Worker 心跳 key 过期后不会被选择承载新会话。

单节点 overlay 还应为 API 与 K3s Recorder 设置独立的 `WEB_RECORDER_WORKER_QUEUE_PREFIX`，避免宿主机遗留 Compose
Recorder 注册到同一 Worker 池。Chart 会对生成的 ConfigMap（以及由 Chart 创建的 Secret）计算 Pod template 校验值，配置
变化会触发长期运行 Deployment 更新。`hostNetwork=true` 时 Recorder 使用无 surge 策略，启动脚本由 Tini 托管，并在
配置 display 被旧 X11 抽象套接字短暂占用时，从该编号起进行最多 11 次有界回退；只有 Xvfb 进程和 socket 同时就绪后才
启动 Worker。

2026-09-09 当前 K3s Helm revision 18 已验证仅注册 1 个隔离 Worker。Chromium、Firefox、WebKit 的录制、截图、停止、
Trace/HAR/运行报告与停止后查询均通过；可解析但不可访问目标失败后活动会话恢复到基线。脱敏证据见
[`b2-web-recording-chromium-2026-09-09.json`](evidence/b2-web-recording-chromium-2026-09-09.json)、
[`b2-web-recording-firefox-2026-09-09.json`](evidence/b2-web-recording-firefox-2026-09-09.json)、
[`b2-web-recording-webkit-2026-09-09.json`](evidence/b2-web-recording-webkit-2026-09-09.json) 和
[`b2-web-recording-unreachable-2026-09-09.json`](evidence/b2-web-recording-unreachable-2026-09-09.json)。该结果关闭 B2.1，
不替代 B2.2 三浏览器用例回放，也不替代 B2.3 浏览器崩溃、登录失效和取消清理。

B2.3 已在 2026-09-09 补齐 Web 回放协作式取消：`POST /api/v1/runs/{run_id}/stop` 仅接受编辑者可见的
`pending`/`running` Web Run，通过 Redis 有界标记通知 Worker。Worker 在步骤执行期间轮询取消与浏览器连接状态，
无论取消、浏览器崩溃或断言失败都进入同一 `finally` 收尾，关闭 context/browser/Playwright、上传可用证据并删除临时目录。

## 关键配置

- `WEB_RECORDER_WORKER_QUEUE_PREFIX`：API 与 Worker 必须一致，默认 `atp:web-recording:commands`。
- `WEB_RECORDER_WORKER_MAX_SESSIONS`：单个 Worker 的浏览器并发上限，超过后返回 409，不会排队创建不可控会话。
- `WEB_RECORDER_WORKER_HEARTBEAT_SECONDS` / `WEB_RECORDER_WORKER_TTL_SECONDS`：Worker 注册和失联检测周期。
- `WEB_RECORDER_COMMAND_TIMEOUT_SECONDS`：API 等待 Worker 启动、截图和停止响应的上限。
- `WEB_RECORDER_SESSION_TTL_SECONDS`：Redis 会话路由元数据 TTL；前端轮询、截图和停止操作会刷新 TTL。
- `WEB_RECORDER_DISPLAY`：Linux/Xvfb 的 display。没有可用 display 时启动会明确失败并释放浏览器资源。
- `WEB_RECORDER_HEALTH_FILE`：容器编排探针读取的健康标记路径；只有 Redis 注册/心跳成功时才会持续更新时间，默认 Compose/Helm 路径为 `/tmp/atp-web-recorder.ready`。

API 仍负责登录态、项目编辑权限和录制元素资产持久化；Worker 只处理 Playwright 浏览器命令。启动参数、会话快照和步骤不包含密码输入值，密码输入仍按敏感值处理。录制导航和子资源继续使用共享网络守卫，阻止本机、私网、链路本地和保留地址请求。

当多个 API 副本同时创建会话时，API 先按心跳中的活动会话数选择候选 Worker；如果候选 Worker 在最终容量检查中明确返回 `busy` 或 `not_ready`，API 会切换到下一个可用 Worker。超时或未知错误不会盲目重试，避免同一个录制命令已经被接受但响应丢失时产生重复浏览器会话。

## 故障排查

打开 Web 录制弹窗后，界面会先读取 `GET /api/v1/web-recordings/workers`：

- `local` 模式显示 API 进程本地录制已就绪，不需要独立 Worker。
- `worker` 模式显示已注册 Worker 数量和可用容量；没有空闲容量时“开始录制”会被禁用。
- Worker 列表只返回不可逆的 Worker 编号摘要、活动会话数、容量和可用状态，不返回原始 Worker ID、主机名或进程号。
- 状态读取失败时可以点击“刷新 Worker 状态”；这只代表状态接口不可用，不会把 Worker 误判为可用。

1. API 返回“没有可用的 Web 录制 Worker”：检查 Redis 连通性、`WEB_RECORDER_MODE`、队列前缀和 Worker 心跳 key。
2. API 返回“Worker 响应超时”：检查 Worker 日志、Xvfb display、Chromium 启动依赖和 `WEB_RECORDER_COMMAND_TIMEOUT_SECONDS`。
3. 录制开始后页面不动：确认 API 与 Worker 使用同一个 Redis；Helm 部署会自动生成唯一的 `WEB_RECORDER_WORKER_ID`，非 Helm 部署仍需自行保证唯一。
4. 录制结束但资产没有写入：检查 API 数据库迁移和项目编辑权限；Worker 不直接写资产，资产由 API 在停止会话后事务化保存。

真实 Android Worker/真机、性能节点、通知和外部缺陷平台仍需在发布环境验收；Windows `local` 模式的健康检查不能替代 Linux Worker 或跨副本录制验收。
