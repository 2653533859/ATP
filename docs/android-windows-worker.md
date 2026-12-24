# Windows Android Worker / Agent

ATP 的 Android 执行器会在 Celery Worker 进程所在的机器上调用 `adb`。本方案把
Windows 电脑作为 Android Worker：Android 设备只连接 Windows，公网后端负责调度，
Worker 通过 PostgreSQL、Redis 和 MinIO 的出站连接领取任务并写回执行结果。

```mermaid
flowchart LR
  UI[ATP Web UI] --> API[公网 Backend]
  API --> Redis[(Redis Broker)]
  API --> DB[(PostgreSQL)]
  API --> MinIO[(MinIO)]
  Redis --> Agent[Windows Android Worker]
  Agent --> ADB[本机 adb.exe]
  ADB --> Device[Android 真机/模拟器]
  Agent --> DB
  Agent --> MinIO
```

## ADB 路径自动发现

Windows 启动脚本和网络诊断脚本会复用同一套 ADB 路径发现逻辑，不要求先修改系统 PATH。支持以下来源，按实际存在的 `adb.exe` 注入当前进程及其子 Worker：

- `ATP_ADB_HOME`：ADB 或 `platform-tools` 目录；
- `ANDROID_HOME` / `ANDROID_SDK_ROOT`：Android SDK 根目录下的 `platform-tools`；
- `%LOCALAPPDATA%\Android\Sdk\platform-tools`；
- `%LOCALAPPDATA%\ATP\tools\platform-tools`。

路径发现成功只代表 `adb.exe` 可执行，仍需 `adb devices` 显示 `device` 才能执行 Android 用例。执行主机如使用自定义 SDK 目录，请在自身 `.env` 或用户环境变量中设置 `ATP_ADB_HOME`，再启动监听 Android 队列的 Worker。

## 队列和执行范围

- `android`：普通 Android 用例、只包含 Android 用例的测试套件/计划，以及 ADB 扫描、Worker 心跳和设备镜像操作。
- `mobile_special`：需要真机执行的移动专项任务；专项调度检查、过期运行清理和设备租约回收由 Linux `maintenance` Worker 处理。
- Windows Worker 默认只消费 `android,mobile_special`，并使用 `solo + concurrency=1`，避免多个任务同时操作同一台设备。
- Web/API 用例继续由 `default` Worker 执行。包含 Web/API 与 Android 的混合套件仍由 `default` Worker 运行，不能依赖 Windows Android Worker。
- 执行结果、运行状态、截图/录像和轨迹仍沿用现有 PostgreSQL/MinIO 回传链路，前端不需要新增查看入口。

## 1. 准备 Windows 主机

建议 Windows 10/11、Python 3.12、Android Platform Tools 和 Git。先确认本机命令可用：

```powershell
python --version
adb version
adb devices
```

在项目目录安装后端依赖（Worker 使用项目现有执行器，不要只安装 Celery）：

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

将 `.env.example` 复制为 `.env`，只在 Windows 主机保存实际值。至少填写与公网后端相同的数据库、Redis、MinIO、`APP_SECRET_KEY` 和 `ENCRYPTION_KEY`；这些值不能提交到 Git。

```powershell
Copy-Item .env.example .env
```

Windows Worker 必须能够连接以下地址：

| 配置 | 用途 |
|---|---|
| `POSTGRES_HOST:POSTGRES_PORT` | 读取任务、设备租约和写回运行状态 |
| `REDIS_HOST:REDIS_PORT` | Celery Broker，领取 Android 任务 |
| `MINIO_HOST:MINIO_PORT` | 上传和读取截图、录像、执行轨迹 |

如果 MinIO 对外暴露的是浏览器访问地址，还要确认 Worker 使用的是 API 端口，而不是 Console 端口。

如果 Linux 上的依赖只监听回环地址，可以用密钥认证建立 Windows 后台 SSH 转发，再让
Backend/Agent 配对档案共同使用 `127.0.0.1`。以下示例会在 Windows 后台保留一个
`ssh.exe` 进程；重启电脑后需要重新执行，并通过监听端口和 Worker doctor 复核：

```powershell
ssh -f -N -o BatchMode=yes -o ExitOnForwardFailure=yes `
  -o ServerAliveInterval=15 -o ServerAliveCountMax=3 `
  -L 127.0.0.1:25432:127.0.0.1:25432 `
  -L 127.0.0.1:26379:127.0.0.1:26379 `
  -L 127.0.0.1:29000:127.0.0.1:29000 `
  root@192.168.3.196
Get-NetTCPConnection -State Listen -LocalPort 25432,26379,29000
```

不要把 SSH 密码写入脚本或 Git；必须使用已授权的 SSH key。停止转发前先停止 Android
Worker，再按命令行精确识别对应 `ssh.exe` PID，避免误停其他 SSH 会话。

## 2. 连接 Android 设备

USB 设备直接执行：

```powershell
adb start-server
adb devices
```

无线设备先在同一局域网内完成配对，或者使用已经启用 TCP 调试的设备：

```powershell
adb connect 192.168.1.50:5555
adb devices
```

状态必须是 `device`，不能是 `offline` 或 `unauthorized`。项目自带诊断脚本也可以检查网络设备：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\android-network-doctor.ps1 -Target 192.168.1.50:5555
```

## 3. 启动 Windows Worker

先确认 ADB 与依赖可用：

```powershell
adb devices
backend\.venv\Scripts\python.exe -c "import celery, redis"
```

执行主机在自身 `.env` 中设置 `ANDROID_WORKER_ID`（留空表示不注册节点）与 `CELERY_QUEUES`，然后在 `backend/`
目录下启动 Celery Worker——`-A app.worker.celery_app` 需要 `backend/` 在 `sys.path` 上，`-Q` 必须与
`CELERY_QUEUES` 一致：

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m celery -A app.worker.celery_app worker --loglevel=info --pool=solo -Q android,mobile_special
```

若服务端开启 `ANDROID_MULTI_NODE_ENABLED=true`，节点队列按 `worker_id` 隔离为
`android.<worker_id>` 与 `mobile_special.<worker_id>`（代码见 `worker_queues_for`），此时
`-Q` 要写这两个专属队列名，不要再用共享的 `android,mobile_special`，否则收不到任何任务。

没有连接 Android 设备只影响设备可用性，不阻止 Worker 启动，方便先启动进程再插设备。不要启动 Celery Beat：整个 ATP 部署只保留一个 Beat，通常运行在公网后端主机。填写 `ANDROID_WORKER_ID` 后，Worker 启动时会注册节点、抢占实例代次并通过独立后台线程按 `ANDROID_WORKER_HEARTBEAT_SECONDS` 刷新 Redis TTL 心跳；旧的 `scripts/windows-android-worker.ps1` 启动器已在 2026-12-04 退役删除。
设备管理页的 Android Worker 状态来自 `GET /api/v1/devices/workers`；停止进程后记录会在 `ANDROID_WORKER_TTL_SECONDS` 内自动过期。普通 Linux Worker 不配置 `ANDROID_WORKER_ID`，不会出现在这里。

- **本机环回身份自动发现**：Worker 在 `@worker_ready` 同时启动 `AndroidWorkerLocalIdentityServer`（[`android_worker_local_identity.py`](../backend/app/services/android_worker_local_identity.py)），仅监听 `127.0.0.1:${ANDROID_WORKER_LOCAL_IDENTITY_PORT}`（默认 `17321`，设为 `0` 关闭），向本机浏览器提供带 CORS 与 Private Network Access 响应头的只读 `GET /identity`（返回 `worker_id`、`hostname`、`adb_ok`、`instance_generation`、`queues`）。`DeviceList.vue` 通过 `localAndroidWorker.ts` 自动探测并默认选中本机节点。
- **跨 Worker Scrcpy Redis 中继**：Worker 在 `@worker_ready` 同步拉起 `ScrcpyWorkerRelayAgent`（[`scrcpy_relay.py`](../backend/app/services/scrcpy_relay.py)），通过 Redis DB 2 中继该节点所连设备的 H.264 视频流与触控/按键/文本控制（前端按设备 ID 连接 `WS /ws/scrcpy/devices/{device_id}`，API 经所属节点中继）；发生注册表代次冲突或进程退出时会自动停止本地身份服务与中继线程。
- **队列不匹配快速失败（`worker_queue_mismatch`）**：多节点模式下 Worker 需设置 `ANDROID_MULTI_NODE_ENABLED=true` 并消费专属队列 `android.<worker_id>` 与 `<ANDROID_WORKER_QUEUE>.<worker_id>`（默认 `mobile_special.<worker_id>`）。`POST /api/v1/devices/scan` 派发前会核对节点心跳上报的 `queues`；若未监听目标专属队列，接口直接返回 `503 worker_queue_mismatch`（聚合扫描则把该节点标为失败），提示在 Worker 端开启多节点开关并重启。

当后端配置 `ADB_SCAN_MODE=worker` 时，设备管理页面的“扫描设备”会把扫描任务投递到
`android` 控制队列，接口先返回 `queued` 和扫描任务 ID；前端随后轮询
`GET /api/v1/devices/scan/{scan_id}`，直到 Windows Worker 将 ADB 结果写回 PostgreSQL。
因此页面不会再把投递成功误报为扫描完成；Worker 未启动、任务失败或查询 Redis 结果后端异常时会显示对应错误。

Celery Beat 不直接向 Android 队列持续投递扫描。它先在 Linux `maintenance` 队列检查
TTL Worker 注册中心，只有存在在线 Android Worker 时才投递带过期时间的扫描；Worker
离线时不会形成历史扫描积压。共享 Redis 的旧部署必须停止其 Beat 和消费相同队列的
Worker，否则旧路由仍会污染当前部署。

## 4. 公网后端 Worker 队列配置

为了避免 Linux Worker 抢走需要本机 ADB 的任务，公网后端的普通 Worker 需要排除 `android,mobile_special`。
仓库提供了不含密钥的服务端模板
`config/deployment-profiles/android-worker-backend.env.example`，可作为 Docker Compose
或部署平台变量的起点。执行主机侧不再提供启动档案模板，直接在自身 `.env` 中设定：

- 服务端：`ADB_SCAN_MODE=worker`，`CELERY_QUEUES` 排除 `android,mobile_special`；
- 执行主机：`ADB_SCAN_MODE=local`，只消费 `android,mobile_special` 并调用本机 ADB。

服务端普通 Worker 需要达到以下配置：

```dotenv
CELERY_QUEUES=default,ios,ai,maintenance,performance
ADB_SCAN_MODE=worker
```

Windows 主机的脚本会强制使用：

```dotenv
CELERY_QUEUES=android,mobile_special
```

如果使用 Compose，确认 `backend`、普通 `worker` 和 `beat` 使用服务端模板，Windows
Agent 使用自己的启动档案；不要让两侧共享一个同时包含 `ADB_SCAN_MODE=local` 和
`ADB_SCAN_MODE=worker` 的文件。Web 录制若使用独立 Linux Worker，还需启动
`web-recorder` profile，并保持 `WEB_RECORDER_MODE=worker` 与 Redis 前缀一致。

在启动前可以对实际两份配置做无泄漏的配对检查。它会比较数据库、Redis、MinIO、
应用密钥/加密密钥是否一致，并检查 ADB 模式和队列是否分离；输出只包含字段名和状态，
不会打印密钥值：

```powershell
python .\scripts\validate-android-worker-config.py `
  --backend-env .\config\deployment-profiles\android-worker-backend.env `
  --agent-env <执行主机 .env> `
  --report .\.local-run\android-worker-config-pair.json
```

该检查只验证配置一致性；PostgreSQL、Redis、MinIO 的实际连通性仍由 doctor 单独检查。

修改后重启公网 Worker，并确认 Beat 仍在运行。若部署环境只有一个共享 Worker，不能保证 Android 任务落到 Windows 主机。

## 5. 验收流程

1. 在 Windows 执行 `adb devices`，确认目标设备状态为 `device`。
2. 执行配置配对检查，确认两侧数据库、Redis、MinIO、密钥与队列一致；再单独确认 PostgreSQL、Redis、MinIO 连通性和 `adb devices` 状态。
3. 先用当前发布的 `/health` 和 `/api/v1/runs` 确认 API 入口确实属于目标部署，再在 ATP 中触发一个 Android 用例；不要复用旧验收状态文件中的历史端口。
4. 查看 Windows Worker 日志，应出现 `android` 队列任务和对应的 `adb` 执行日志。
5. 在运行详情查看状态、步骤结果和 MinIO 证据。
6. 停止 Windows Worker 后再次触发，运行应保持 pending，恢复 Worker 后继续消费；不要让 Linux Worker 同时监听 Android 队列。

2026-09-10 的单机持续验收使用 K3s Backend `:8000`，在
`172.16.102.15:5555` 连续执行三轮无破坏的系统设置页低代码用例。run 103～105
均为 8/8 步骤通过，每步截图以及 device-info、logcat、MP4 录像均可下载，HTML/PDF
报告均返回 200。遗留 q19 Docker Backend `:29080` 不是本轮 K3s 验收入口；脱敏结果见
[`evidence/b4-android-lowcode-continuous-2026-09-10.json`](evidence/b4-android-lowcode-continuous-2026-09-10.json)。

Worker 在活动 Android 用例中异常退出时，执行租约会在 TTL 和 Maintenance 对账周期后
把运行收敛为 `error`。恢复逻辑同时按 `case-run:<run_id>` 精确释放该运行持有的 Android
设备租约，并把 `execution_recovery.device_lease_released=true` 写入运行摘要；不要把设备
继续保持 `busy` 到 15 分钟租约自然过期视为正常恢复。2026-09-10 的设备断连、Worker
强制退出、租约释放、同设备立即复用和有界稳定性结果见
[`evidence/b4-android-fault-recovery-2026-09-10.json`](evidence/b4-android-fault-recovery-2026-09-10.json)。

## 安全要求

- 不要把 ADB 5037 端口或设备 5555 端口暴露到公网；Windows Worker 应通过出站连接访问受保护的服务端点。
- PostgreSQL、Redis、MinIO 优先放在 VPN/专网中；若必须跨公网，使用防火墙白名单、强密码和 TLS/VPN，不要使用示例密码。
- Windows `.env` 包含数据库、对象存储和加密密钥，按机密文件保护，不要上传仓库或发送到群聊。
- 一个 Windows Worker 建议只绑定一个执行账号/工作目录；多台 Windows 主机使用独立虚拟环境和独立日志目录。
