# ATP 项目任务跟踪

## 当前阶段（2026-12-15）

执行可靠性改造已完成合并前隔离验收。发布前还需核对旧任务和在途投递，补验 Android、iOS USB 实机，再按兼容顺序升级。ATP-Desktop 0.2.1 的 Windows 实测覆盖远端派发和取消，macOS 两种架构的 USB 验收仍待实机。前端已切换到 [Geist 双主题](docs/ui-design-theme-spec.md)，并调整了 App、Web、Hermes 和性能工作台。

### 本轮维护验证（2026-12-15）

- 后端非集成测试在 Windows 上通过 4,662 项，覆盖率 82.43%。跳过的 2 项 Helm 渲染、Linux 进程组取消和 POSIX 文件权限检查在 Linux 容器中全部通过。最近变更涉及的 8 个调度和网关测试文件逐个独立运行通过。
- 从空库迁移到 `20261212_0099`，隔离 PostgreSQL、Redis 和 MinIO 集成测试 11 项通过。日备、周备分别从 MinIO 恢复到空库，1,000 行合成数据校验值与源库一致。
- 两个网关与服务端同时调度，在 PostgreSQL 留下一条领取记录和一条运行，模拟设备仅启动一次。Celery 真实队列验证双扫描、取消、释放执行租约和重复投递。离线补报、领取后中断和迁移冲突已覆盖回归测试。
- 经设备登记接口和 PostgreSQL 联调，模拟离线执行后登录过期，连续 12 次尝试仍保留 4 条待补报记录。切换账号时保留原记录，原账号重新登记后补报完成，设备只启动一次。旧版升级前按[离线补报与升级](desktop/README.md#离线补报与升级)清空待补报队列。
- 创建或编辑已启用的移动专项计划时，缺失 Cron、零步长和不存在的日期均返回 422。含 `R` 随机字段的表达式由服务端按已保存的下次执行时间派发。
- Windows 0.2.2 的未签名 EXE 与 MSI 已构建，2,066 个共有资源的 SHA-256 全部一致。从 MSI 解包目录实测网关互斥和崩溃重启。随包网关和独立安装的设备引擎 wheel 均用 Chromium 完成打开页面、等待 18 秒、点击的三步续录。
- 前端 745 项单元测试、43 项 Chromium 端到端测试和 5 项 Electron 测试通过。Hermes 在中英文来回切换时保留当前会话、标题和消息。前后端生产镜像已构建，前端容器的 `/cases` 路由返回 200。
- 本机 Chromium 的 5 次独立访问中，`/cases` 首屏静态传输均为 616,844 字节。5 个抽屉首次打开耗时 396～666 毫秒，历史抽屉重开耗时 374 毫秒，重新获取历史数据，静态资源传输为 0 字节。模拟设备接口和 Electron 桥接下，内嵌与独立投屏窗口均完成租约申请和释放。

### 本轮维护待验收

- 移动专项调度按[桌面网关说明](desktop/README.md)划分归属。升级前核对桌面与服务端版本、UTC 时钟和已派发任务。在真机上验证同一分钟只执行一次、离线重连补报和停用或迁移后的行为。
- 发布前按[升级顺序](docs/execution-reliability-plan-2026-12-12.md)核对在途任务和[Helm 配置](docs/deploy-helm.md)。本机 12 月 9 日留存的普通 Worker、性能 Worker 与 Beat 均使用 `140f876f`，在线集群标签待确认。
- Windows 0.2.1 至 0.2.2 的 MSI 升级规则已静态核对，仍需实测原位升级、用户数据保留、EXE 安装和 macOS 双架构安装包。

### 历史与专项索引

- [历史任务及验收记录](docs/archive/task-history-2026.md)保留原阶段顺序、勾选和证据。早期发布范围见 [9 月技术预览说明](docs/release-scope-2026-09-01.md)和 [Q14 完成度审计](docs/q14-completion-audit.md)。
- AutoDroid 对照计划已有 [A1/A2 规格验证](docs/evidence/autodroid-atp-api-real-spec-and-suggestions-a1-a2-2026-10-26.md)和 [M3 Android 真机验证](docs/evidence/autodroid-atp-android-m3-closed-loop-2026-10-26.md)。M4 iOS 可视化录制和 M5 探索路径试点的前置条件见[原计划](docs/autodroid-learning-development-plan-2026-10-25.md)。以下 Android 自然语言自动化使用独立的里程碑编号。
- [压测运行链路](docs/performance-testing-thin-slice.md)已接入分片告警、实时聚合、启动前 HA 改派、可选自动熔断和 Kubernetes Job。真实集群与跨主机切换待验收。

## 六批功能进度（2026-12-15）

| 批次 | 已接入的项目入口 | 验收范围 |
| --- | --- | --- |
| P0 第一批 | Web 续录、父级分片告警、Hermes 项目草稿 | 保留重复动作和已有步骤。接口用例、回归套件、Android 执行与总结支持编辑和确认，已确认草稿重复提交返回已有结果。 |
| P1 第二批 | 用例列表批量复制和标签任一或全部匹配、看板按月趋势与模块缺陷分布 | 复制到原模块并重置评审状态。按缺陷主用例分组，缺少关联时单列。 |
| P1 第三批 | Android 批量指标、管理员重启空闲设备、计划 Webhook | `env_id` 仅覆盖本次执行，省略时使用计划环境。设备重启待实机验证。 |
| P1 第四批 | Android Agent 桌面直连、Worker 节点路由、人工接管和严格回放 | 依赖 Redis 与包含 UIAutomator 的桌面端，跨主机和安装包待验收。 |
| P2 第五批 | 桌面 iOS WDA 截图录制、跨平台步骤过滤与覆盖、Monkey 路径导入 | 可复用单指点击和直线滑动，每次最多 500 步。iOS 和 Android 业务应用待实机验收。 |
| P2 第六批 | 压测中心与 Worker 实时汇总、熔断、HA、Kubernetes Job | k6 提供实时请求指标，其他执行器汇总资源和目标监控。熔断及 Kubernetes 默认关闭。 |

## 执行可靠性改造（2026-12-12）

分批实施与验收见[执行可靠性改造计划](docs/execution-reliability-plan-2026-12-12.md)。

- [x] A 执行状态、资格、空执行与指标
- [x] B 调度条件领取、服务端持久化投递与 Cron 校验
- [x] C 统一用例、套件与计划的执行参数，支持清空环境
- [x] D 计划汇总与 JUnit 状态
- [x] E 看板筛选、待审聚合、异常提示及套件与计划报告解耦
- [x] E 拆分桌面派发、设备同步、单用例报告与压测校验
- [x] 在隔离环境完成 PostgreSQL、Redis 和 Celery 联调，验证迁移升降级及桌面回退并发
- [x] Chromium 模拟接口验证管理员、工程师、测试员三种看板视图
- [x] 合并前复审的 6 项问题已修复，包含桌面任务归属、过期收口、上下文加密、失租写入、JUnit 和待审筛选
- [x] Windows 桌面网关及随包 Chromium 冒烟、真实 MinIO 截图与报告缓存验收
- [ ] 补验 Android 和 iOS USB 实机执行、截图与断线恢复
- [ ] 生产发布窗口内暂停新任务，核对在途意图，按兼容顺序升级并灰度观察

## ATP-Desktop 0.2.1 实机验收与构建发布（2026-12-06）

实施依据：[ATP 桌面端与纯 HTTPS 控制面改造计划](docs/desktop-client-refactor-plan.md)。

- [x] 2026-12-06 Windows 构建打包与本机安装升级：`main` 提交 `e15a91ea`（含 `7ae61cc1` 网关本地拦截、`a3f15dc8` 前端设计校准）构建 `ATP Desktop 0.2.1`，产出 NSIS `ATP Desktop Setup 0.2.1.exe`（275,122,833 B，SHA-256 `6cffc952e9e07d03f5510c14897d8cb308cf9916446c43815c8b7b2dfbc2d10a`）与 WiX `ATP Desktop 0.2.1.msi`（305,918,139 B，SHA-256 `db4dccc064e9e1f0f36d10ea3800586c73b327758e5f85d540f7ee495a2189f4`）；`desktop/package.json` 与 `package-lock.json` 版本升至 `0.2.1`；NSIS `/S` 静默升级退出码 0，注册表 `DisplayVersion=0.2.1`，网关与内置 `adb`/`scrcpy-server.jar` 均为本次构建时间戳；升级后启动客户端，网关监听 `127.0.0.1:50159` 并连通 `192.168.3.196:8080`。
- [x] 2026-12-06 Windows USB 真机本地链路验收：华为 `5CQBB26605200808`（`BZH5-W00`，`device_id=5720`，`connection_mode=client_owned`）通过本地 H.264 投屏（首帧 `metadata` 声明 `desktop_usb_local`、800×1280，收到 10 包 95,395 B、首个 NAL 前缀 `000000016742c028`）、WS 触控与按键、`stream/reconnect`、截图（1,367,717 B / 720×1152，`X-ATP-Transport: desktop_usb_local`）、`tap`/`swipe`/`keyevent`、UI 树 136 节点与 `ui-target`、包名 12 个、`execute-step` 四动作（1250/391/671/233 ms）全部成功；内置 Playwright Chromium 本机录制启动/截图/停止/清理全通过；`docker logs` 核对中心服务端 `/ws/scrcpy`、`/screenshot`、`/screen`、`/ui-hierarchy`、`/ui-target`、`/ui-anchors`、`/packages`、`/execute-step`、`/tap`、`/swipe`、`/keyevent`、`/stream/reconnect` 命中 0 次，零公网视频流量成立。也验证了 `Host` 非回环 403、缺少 `X-Local-Token` 的写端点 403。见[证据](docs/evidence/atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md)。
- [ ] 待办：macOS（Intel / Apple Silicon）USB Android 真机验收（当前无 macOS 实机；`dist:mac*` 目标、darwin 路径解析与 CI 双矩阵均已就绪，属环境依赖而非代码缺口）。
- [x] 2026-12-07 远端派发 / 秒级取消全链路现场验收：经网关同源代理用一次性 admin 账号跑通 —— `POST /cases/{id}/run` 返回 `202` 且 `result_summary` 为 `execution_target=client`、`client_id=desktop-c291b42e1154`、`dispatch_job_id=2`（证明不进 Celery）；Run 390 四步全 `passed`、耗时 11,043 ms、回传 4 张步骤截图（首张 47,059 B 可读）；Run 391 配 30 s `wait`，`POST /runs/391/stop` 到 `cancelled` 仅 **77 ms**，后续步骤未执行；收尾 `pending_outbox_count=0`、`last_error=null`、项目 `DELETE` 204。一次性账号与临时项目/用例/任务/运行已按依赖顺序清空，零残留。见[证据](docs/evidence/atp-desktop-0.2.1-windows-usb-acceptance-2026-12-06.md)。
- [x] 2026-12-07 60FPS 定量测量：连续滚动画面的 8.006 s 窗口内收到 1,675,200 B H.264 裸流，按 Annex-B 切 NAL 得 VCL 帧 465（type 1 ×464 + type 5 ×1），**实测 58.08 FPS / 1,674 kbps**；代码对本地 USB 串口使用 `max_fps=60`、`max_size=1280`、`6 Mbps`，实测贴近上限，60FPS 目标达成。见证据 3.3.1。
- [ ] 运维遗留：`docs/credential-access.md` 记载的 `parado` 口令文件已过期（登录返回 401），需同步更新；另 `_assert_client_access` 设计上仅允许 admin 或节点 owner 驱动桌面端节点，非 admin 账号对他人节点返回 403（非缺陷）。

## 旧分支与历史架构兼容代码清理（2026-12-04）

实施依据：[旧设备接入方案与单机模式退场说明](docs/legacy-tunnel-decommission.md)、[ATP 桌面端与纯 HTTPS 控制面改造计划](docs/desktop-client-refactor-plan.md)。

- [x] 2026-12-04 本地 Git 工作树/已合并分支清理与四大历史兼容分支彻底退役：
  - **Git 工作树与分支清理**：校验工作区干净且提交均已合入 `main` 后，移除 4 个闲置 worktree 并安全删除 7 个已合并本地分支（保留 `main`、未合并的 `feat/team-ai-edition` 及归档分支 `release/v2.7-stable`）。
  - **反向隧道与旧桌面端脚本退役**：移除 `backend/app/device_agents/`、`device_agents` 路由/模型、`scripts/device_agent.py`、工位外置 Worker 启动脚本（`windows-android-worker.ps1`、`unix-android-worker.sh`、`macos-ios-worker.sh`、`start-worker.bat`）及旧 Tauri / PyWebView / PyInstaller 本地单机壳（`frontend/src-tauri/`、`windows-standalone.ps1`、`windows-desktop.py`、`frozen_entry.py` 等）。
  - **云同步与旧远程节点代理退役**：移除 `cloud_sync` 与 `remote_nodes` 后端路由、ORM 模型、服务及前端 `CloudSyncDashboard`、`RemoteNodesView`。
  - **前后端本地单机双模分支退役**：移除 `ATP_LOCAL_MODE` / `VITE_ATP_LOCAL_MODE` 及 `local_schema`、`local_jobs`、`local_scope`、`local_object_store` 等单机 SQLite 模块，平台统一收敛为「机房直连/池化模式 + ATP-Desktop 客户端模式」。
- [x] 2026-12-07 退役架构文档清理：删除 5 份已无对应代码的前瞻性文档（`docs/windows-standalone.md`、`docs/windows-pyinstaller-backend.md`、`docs/windows-dual-mode-development-plan-2026-09-29.md`、`docs/windows-desktop-cloud-result-sync-plan-2026-10-26.md`、`docs/windows-local-feature-extension-2026-09-30.md`），同步改写 23 个文件的入链为历史纯文本/退场说明，`docs/windows-local-run.md`（Windows 进程 + WSL/Docker 基础设施开发栈）保留并按现行脚本校正 Android 档案、`windows-android-worker.ps1` 与 `VITE_ATP_LOCAL_MODE` 的过时指引；历史证据 `docs/evidence/*` 原样保留，仅在 `docs/evidence-index-2026-10-15.md` 与 `docs/v2.5.0-release-notes.md` 加不可执行告警。新增 `docs/README.md` 作为「现行手册／历史记录」分类索引。全仓 710 条本地 Markdown 链接零新增断链（仅余 2 条此前既有断链：venv 内第三方 README 与 `multi-android-worker-plan.md` 的 `file:///` 绝对链接），文档相关门禁 331 passed。

## 近期功能演进与全模块加固（2026-11-19 ~ 2026-11-25 代码同步）

- [x] **Web UI 录制、云端虚拟浏览器与执行动图（代码与单测同步）**：
  - **云端内嵌虚拟浏览器与桌面可见录制**：`WebRecorderModal.vue` 新增内嵌虚拟浏览器视口、地址栏导航、键盘/IME/鼠标/滚轮交互与坐标缩放校准，后端开放 `POST /api/v1/web-recordings/{session_id}/interact`、`/screenshot` 与 `DELETE /api/v1/web-recordings/{session_id}`；修复初始页面加载即注入录制脚本、补充桌面 UA 与 `domcontentloaded` 超时回退 `commit` 导航；`web_recording_transport.py` 优先选择 `is_desktop=True` 桌面录制节点，并新增 Windows 本地桌面一键启动工具 [`scripts/windows-web-recorder.ps1`](scripts/windows-web-recorder.ps1)、[`scripts/launch-local-web-recorder.ps1`](scripts/launch-local-web-recorder.ps1) 与 [`start-web-recorder.bat`](start-web-recorder.bat)。
  - **录制后 AI Web 断言建议**：新增 `backend/app/services/ai_case/web_assertion_suggestion.py`、`POST /api/v1/ai/cases/suggest-web-assertions` 与 `WebAssertionSuggestModal.vue`，支持基于录制步骤和页面摘要的 LLM + 启发式兜底断言推荐（仅限 `assert_text` / `assert_visible`，敏感步骤脱敏）。
  - **执行步骤动图 GIF 回放**：新增 `backend/app/services/gif_recorder.py` 与 `POST /api/v1/runs/{run_id}/generate-gif`，支持 Web/Android 低代码执行自动生成或手动补生成步骤水印 GIF（`gifs/runs/{run_id}/recording.gif`），并在 `RunDetail.vue` 提供预览、复制与下载。
  - **Web 并发与资产可靠性加固**：`BrowserContextPool` 改用按 `(browser_name, headless)` 分桶锁与引用计数优雅退役崩溃或超限浏览器实例；`web_executor.py` 加固进程树终止清理；修复 `web_assets.py`、`web_visuals.py`、`web_lowcode_executor.py`、`WebAssetsView.vue`、`WebCaseDrawer.vue` 与 `UiWorkbenchView.vue` 的生命周期与校验边界。
- [x] **多主机 Android Worker、Scrcpy Redis 中继与 APP 工作台加固（代码与单测同步）**：
  - **本地环回身份自动发现**：新增 `backend/app/services/android_worker_local_identity.py`（配置项 `ANDROID_WORKER_LOCAL_IDENTITY_PORT`，默认 `17321`），随 `@worker_ready` 在 `127.0.0.1` 提供只读 `GET /identity`（带 CORS 与 Private Network Access 响应头）；前端 `localAndroidWorker.ts` 与 `DeviceList.vue` 自动识别并选中本机 Android Worker。
  - **跨 Worker Scrcpy Redis 中继**：新增 `backend/app/services/scrcpy_relay.py`（基于 Redis DB 2 频道）与 `device_stream/router.py` 按设备 ID 路由的 `WS /ws/scrcpy/devices/{device_id}`、`POST /api/v1/devices/by-id/{device_id}/stream/reconnect`，在 Worker 模式下通过所属节点中继 H.264 视频帧与触控/按键/文本控制（保留租约、权限与 `instance_generation` 校验，旧按 `serial` 入口保持阻断）；`DeviceMirrorModal.vue` 禁用遮罩点击与 ESC 误关弹窗。
  - **APP 工作台与设备管理加固**：`AppWorkbenchView.vue` 重构为单屏标签页布局，新增在线设备筛选与一键清理离线设备（`DELETE /api/v1/devices/offline/purge`）；`adb_service.py` 新增单次 Shell 1-RTT 批量获取设备属性与失败回退；`devices.py` 与 `windows-android-worker.ps1` 增加 `worker_queue_mismatch` 快速失败校验，同步加固移动专项执行、事件归档、iOS 执行器与 Android Agent 会话生命周期。
- [x] **Hermes 统一工作台、LLM 协议精简与导航优化（代码与单测同步）**：
  - **Hermes 项目感知对话**：新增 `backend/app/services/ai_case/agent_chat.py` 与流式对话整合，`HermesAssistantView.vue` 统一对话流、历史会话、项目面板及需人工确认的 `[[ACTION_PROPOSAL]]` 操作卡，并修复用例创建约束与日志详情采集。
  - **LLM 协议适配与配置弹窗优化**：`services/ai_case/llm_client.py`、`api/v1/ai_llm_configs.py` 与 `AILLMConfigList.vue` 支持 `openai_compatible`、`openai_responses`（`/v1/responses`）、`anthropic` / `claude`、`deepseek`、`openai`、`qwen`、`ollama` 协议路由与分协议必填校验。
  - **侧栏导航与表单收敛**：完善 `navigation.ts` / `MainLayout.vue` 侧栏覆盖与折叠状态，精简多页面弹窗表单与冗长提示。
- [x] **全模块 CRUD 补齐、RBAC 统一、媒体代理与部署脚本加固（代码与单测同步）**：
  - **CRUD 与工作台修复**：补齐 `android_agent`、`api_request_files` / `web_files`（含 `project_file_assets.py` 列表/重命名/删除）、`runs` / `mobile_special` / `performance` 运行删除、`cases/{id}/snapshots/{snapshot_id}`、`hermes` 会话/草稿、`dashboard-alert-events`、`defects`、`users`、`remote_nodes` 授权与 `web_recordings` 的更新/删除端点；修复工作台待办 `active_todos`/`snoozed_todos` 计数对齐与失败运行待办删除。
  - **RBAC 统一与安全存储代理**：全链路统一 `ProjectRole.editor` 编辑权限与公共变量/断言辅助（`variable_loader.py`、`_assertion_helpers.py`），加固数据集/工作流 DAG/场景编排可靠性；新增安全同源媒体代理 `GET /api/v1/storage/media/{object_name:path}` 并规范化历史 `127.0.0.1:29000` 预签名地址。
  - **Linux 部署脚本加固**：`scripts/deploy-linux.sh` 标记可执行权限，`scripts/deploy-linux.ps1` 固化 K3s rollout 后再拉起 `cloud-web`，并持久化 80 端口及 Worker 访问 Redis(`26379`)/PostgreSQL(`25432`)/MinIO(`29000`) 的 `DOCKER-USER` / `PREROUTING` iptables 规则。
- [ ] **本轮增量环境验收边界**：以上 2026-11-19 ~ 2026-11-25 更新均已完成源码与对应单测落地；本轮文档同步未重新运行全量 `make test`，双机 Android Worker 与跨节点 Scrcpy 中继、云端虚拟浏览器、桌面本地录制及 K3s 线上发布仍待在目标环境复验。

## 多主机 Android Worker 并行在线改造与审查收口（2026-11-18，Phase 0–4 代码与自动化门禁闭环）

实施依据：[多主机 Android Worker 并行在线改造计划](docs/multi-android-worker-plan.md)、[Phase 0 冻结契约](docs/multi-android-worker-contract.md)。

- [x] 2026-11-18 多主机 Android Worker 隔离、专属队列路由与三批次审查修复：
  - **设备与节点身份（Phase 1）**：`devices` 表新增 `worker_id`、`worker_hostname` 与 `(worker_id, serial)` 唯一约束及待认领部分唯一索引 `uq_devices_unclaimed_serial`（Alembic `20261117_0092` + 本地 SQLite Schema v25）；修复 SQLite v25 建表迁移在 `PRAGMA foreign_keys=ON` 下的子表外键保留与 `foreign_key_check` 校验，并验证跨节点重复 `serial` 时的降级阻断保护。
  - **节点注册、独立心跳与扫描收敛（Phase 2）**：`android_worker_registry.py` 落地 `worker_id` 正则校验、`.local-run/android-worker-id` 持久化、`instance_generation` / `instance_token` Redis `SET NX EX` 原子抢占与 Lua 令牌校验；`AndroidWorkerHeartbeatThread` 独立于 Celery `solo` 执行槽续期，冲突或 Redis 异常在 `@worker_ready` 直接 `SystemExit(1)` 退出，挂载 `@worker_shutdown` 与 `@worker_process_shutdown` 释放锁，失联节点经 `ANDROID_WORKER_OFFLINE_GRACE_SECONDS` 与 Redis 二次确认后收敛设备离线（Redis 故障不误判），同节点扫描增加跨进程 Redis 互斥锁；设备 API 支持定向/全节点聚合扫描（`agg-<uuid>` 过期返回 `404 scan_expired`、`STARTED` 超时收敛 `timed_out`）及管理员设备认领接口 `POST /api/v1/devices/{id}/claim`（带租约保护、`force` 改绑保护与审计日志）。
  - **全链路执行路由与写门禁（Phase 3）**：用例（低代码 / pytest / AI 自愈重跑 / MCP）、Agent 草稿回放、套件/用例级跨节点 `device_matrix` 拆分、移动端专项测试（入库前校验 + 定时调度）、网络 ADB `connect/disconnect` 及镜像实时控制统一按 `device_id -> worker_id` 路由至 `execution.<worker_id>` / `android.<worker_id>`，Worker 侧二次校验归属、代次与 `DeviceLease`；API 层 `android_precheck` 在 Worker/多节点模式下校验 Redis 节点在线与 `adb_ok`（不再误调 API 主机本机 `adb`）；掉线恢复严格按 `device_id` / 租约绑定 Run 收敛，反向隧道设备隔离至 `tunnel.<slug>` 命名空间；多节点模式下前后端同步阻断无节点身份的 Scrcpy 直连与交互式 Agent 接管，同时保留本地直连模式 Scrcpy 能力。
  - **前端契约与 Linux 自动发布脚本加固（Phase 4）**：`/api/v1/runtime` 暴露 `adb_scan_mode` 与 `android_multi_node_enabled`；补齐 `DeviceList.vue` / `DeviceMatrixPanel.vue` 节点展示、认领弹窗、`partial_failed` 聚合扫描提示与 `device_id` 断开参数；补齐 `AndroidCaseDrawer.vue` 按 `device_id` 选机与矩阵存储、`AndroidAgentPanel.vue` 多节点禁用提示；加固 `scripts/deploy-linux.ps1` 与 `scripts/deploy-linux.sh`（移除覆盖线上 `ADB_SCAN_MODE: local` 硬编码、改用 `git archive HEAD` 干净打包、无 `pwsh` 或 `ATP_SKIP_DEPLOY=1` 时 `pre-push` 安全放行、跨平台 `npm` 与 `requirements.txt`/`nginx.conf` 变更同步）。
  - **自动化门禁终验**：`make lint`、`make format-check`（906 文件）、`make mypy`（232 文件）零错误；后端 `make test-backend` **4476 passed, 10 skipped**、`make test-backend-standalone` **468 passed, 0 failed**；前端 `vue-tsc --noEmit`、Vitest **93 文件 528 passed**、`vite build` 全部通过。双机物理实测待在两台 Windows Android Worker 主机上执行。

## Android 自然语言自动化（2026-11-06 细化，M1–M3 代码完成）

实施依据：[实施清单与接口契约](docs/plans/2026-11-06-android-agent-implementation-backlog.md)。本节登记计划与代码进度；除另有标注外，真机/模拟器验收与 v1 契约冻结仍未完成。

- [x] 2026-11-11 投屏控制与云端部署：修复投屏弹窗从不申请设备租约导致的 `409 设备控制需要先获取有效租约`（打开即申请、25s 心跳续期、关闭释放、TTL 90s，scrcpy WebSocket 追加 `?token=`）、`a-modal` 同时传 `title` 与 `#title` 时插槽被丢弃导致控制权标签/按钮不渲染、重复申请租约、冲突原因被 `http` 拦截器的字符串拒绝吞掉、云端容器内 `scrcpy-server.jar` 路径解析、远程 ADB server 下 scrcpy socket 连 ADB server 主机；冲突提示改为带占用者与剩余时间并在弹窗内常驻展示+重试。K3s 升级至 Helm revision 83（迁移头 `20261110_0087`），OPPO R11（`b01ac8cb`）在真实浏览器中验证：单次租约 200、返回键 200、关闭 204、WS 收到 H.264 帧，外部占用场景提示“设备已被“自动化用例执行”占用，预计 1 分 59 秒后释放”，释放后点重试即取得控制权。见[证据](docs/evidence/device-mirror-control-remote-adb-20261111.md)。

- [ ] M0 / A00–A03（进行中）：已实现协议/上下文校验、UI 树解析、环境预检、模型探测和受监督 UIAutomator 适配层；87 项相关回归通过。OPPO R11 重连后，直接中文输入“晴天”与两轮无模型搜索回放现场通过，31 次显式观察返回有效节点。该回放是独立实验脚本，尚未接入正式低代码执行器/TestRun；生产租约、持久协调器、模拟器及多场景矩阵仍待验收，未冻结 v1。见[最新现场证据](docs/evidence/android-agent-m0-uiautomator-replay-20261106.md)、[适配层实现记录](docs/evidence/android-agent-m0-adapter-20261106.md)。此前 ADB 输入与单步回放失败保留在[历史验证](docs/evidence/android-agent-m0-qishui-search-20261106.md)。
  - 正式链路接入（2026-11-06）：Android 低代码执行器已每步续期设备租约、写前复核取消/租约，`POST /runs/{id}/stop` 支持 Android 低代码运行；新增用例级 `strict_replay`（精确唯一定位、直接中文输入回读、`wait_until`、精确断言，无坐标兜底）并修复空断言误通过。自动化回归 4248 项通过、前端 439 项通过，隔离本地后端无设备冒烟通过；真机正式 TestRun 因设备断开待重连后补验。见[正式回放接入记录](docs/evidence/android-agent-m0-formal-replay-20261106.md)。
  - 写门禁与租约（2026-11-06）：新增写前复核门禁和模型单步闭环（仅替身测试，未调用真实模型）；修复 SQLite 下设备租约的时区报错、id 复用误删、提前提交等竞态，经独立审查和变异验证。PostgreSQL 行为仅靠读代码推断。见[记录](docs/evidence/android-agent-m0-control-20261106.md)。
- [~] M1 / A10–A13（代码完成，真机验收待补）：2026-11-10 `a1d7f0c6` 落地 `observation.py`（受控 UIAutomator 解析、大小/深度上限、密码节点脱敏）与 `device_adapter.py`（精确唯一目标、写入前 `assert_write_allowed` 复核、无坐标/IME 兜底、写后独立回读）；`control.py` 的 `DeviceControlGate` 在每次写入前复核租约、控制代次与取消标志。中文输入与特殊字符只在 M0 现场验证过，模拟器矩阵未跑。
- [~] M2 / A20–A23（代码完成，真机闭环待补）：
  - 数据模型与双数据库迁移：`a1d7f0c6` 新增迁移 `20261110_0086`（sessions/events/commands）与本地 SQLite v19；本次新增 `20261111_0088`（drafts/replays）与本地 SQLite v21，两侧字段一致。
  - 持久协调器与恢复：`coordinator.py` 实现状态机（created→prechecking→running→paused→终态）、`control_epoch` 代次、租约获取/续期/释放、预算计数与 `recover_orphaned_sessions` 崩溃收敛（不自动继续设备操作）。
  - API：`/api/v1/projects/{project_id}/android-agent` 提供创建/启动/查询/控制/人工动作/事件流 6 个端点，鉴权走 `assert_project_access`（viewer 只读、editor 操作）。
  - 最小控制页：本次新增 `frontend/src/views/workbench/AndroidAgentPanel.vue`，挂在 APP 工作台，提供表单、控制栏（暂停/接管/恢复/取消，带版本号乐观并发）、轨迹事件列表、草稿与回放入口；6 项组件单测通过。
  - 模型循环接入（2026-11-11）：新增 `services/android_agent/loop.py`，由持久协调器驱动"观察→模型→校验→再查代次与租约→执行→验证→写事件"，并开放 `POST /sessions/{id}/run` 与控制页"执行一轮"。未知结果不重发、暂停作废旧决策、重启不自动继续均有回归覆盖（循环 10 项 + 装配 4 项）。人工动作改为 `prepared` 并经 `dispatch_prepared_command` 门禁，接管控制器统一为 `manual`，恢复错误码统一为 `system_restarted_needs_review`。
  - **真机闭环（2026-11-11 已达成）**：在 OPPO R11（`b01ac8cb`，Android 9）上完成"目标→真实操作→验证→轨迹"闭环：5 次真实点击全部 `succeeded`，独立断言确认屏幕显示 `15`，轨迹完整落库；设备租约互斥与写门禁均生效。现场库副本 v16→v22 升级通过。见[真机验收证据](docs/evidence/android-agent-m2-real-device-20261111.md)。
  - 真机验证暴露并修复 7 个缺陷，其中 5 个是 **M2 与 M3 之间的集成断裂**：`complete_session` 全仓库无调用者（会话永远到不了 completed）、状态机缺 `paused→completed`、终态断言错误依赖模型 `finish.expected`（契约禁止模型定义成功）、`finish` 的 `not_executed` 被误判为失败步骤、轨迹建议值可直接充当断言。现已新增 `POST /sessions/{id}/complete` 与 `terminal_assertions` 列（迁移 `20261111_0089`、本地 SQLite v22），断言只能由用户确认写入。
  - 未完成：**视觉模型决策未验证**（库中模型凭据由第三个 `APP_SECRET_KEY` 加密，现有密钥均无法解密），本轮模型输出由读取真实观察的确定性规划器替代；真机回放执行、模拟器矩阵、PostgreSQL 亦未验证。
- [~] M3 / A30–A33（代码完成，真机回放待补）：
  - A30 轨迹编译：`services/android_agent/compiler.py` 把 `step_executed` 事件序列编译成低代码步骤，保留 `source_seq` 来源映射，输入参数只保留 `${var}` 引用不写明文，启动应用固定为注入的第一步；无法证明可自动转换的步骤进入 `needs_manual_review` 并生成阻断项。
  - A31 草稿版本：`android_agent_drafts` 表按 `(session_id, version)` 与 `(session_id, content_hash)` 唯一，编辑走 `PATCH /drafts/{id}` 生成新版本，`expected_version` 冲突返回 409，旧版本内容不变。
  - A32 独立回放：`POST /drafts/{id}/replays` 需 `initial_state_confirmed=true`，固定快照后创建回放用例与 `TestRun` 并走 `enqueue_case_run` 同一条 Android 低代码派发链路；`(draft_id, idempotency_key)` 唯一，重复请求返回同一回放。
  - A33 幂等保存：`POST /drafts/{id}/publish` 要求当前版本、当前内容哈希存在 `passed` 回放，保存后回填 `published_case_id`，重复请求返回同一用例；编辑/重新编译使旧验证资格失效。
  - 验证：新增 12 项后端定向回归（编译 3、API 8、迁移 1）、迁移与本地 schema 100 项通过、前端 457 项通过；真实 OpenAPI 契约冒烟 13 条路由全部声明。见[实施证据](docs/evidence/android-agent-m3-draft-replay-20261111.md)。
- [~] M4 / A40–A42（非真机工程能力与自动化回归已完成；真机试点与 Windows 打包升级/回退演练待实际机器验证）：
  - 安全开关与回退（A42，2026-11-13）：`ANDROID_AGENT_ENABLED` 配置及 `/api/v1/runtime/capabilities` 暴露开关；关闭时对新建/启动/执行轮次/恢复控制返回 `503 android_agent_disabled`，保留只读历史、取消/暂停与非 Agent 设备/用例能力。
  - 审计、模型清单与租约兜底（2026-11-13）：新增 `GET /api/v1/projects/{project_id}/android-agent/models` 脱敏只读列表（不含密钥与 `endpoint`）；为 `control`/`manual-action`/`complete`/首次 `publish` 写入 `AuditLog`；管理员租约接口 `POST /api/v1/devices/{device_id}/lease/force-takeover` 写入审计，原租约未释放或设备仍标记忙碌时拒绝接管；`DeviceMirrorModal.vue` 提供 `pagehide` keepalive 租约释放兜底。
  - 审查修复（2026-11-13）：停用开关使运行中决策失效并暂停会话；人工指令经租约和控制代次门禁执行，未知结果不自动重发，执行期间取消会保留租约至设备调用结束（进程异常时等待租约到期）；终态确认随会话和断言变化重置；关键 Agent 审计失败时业务事务回滚。人工操作及多进程设备控制仍需真机、PostgreSQL 场景验收。
  - 完整工作台收口与自动化闭环（A40，2026-11-13）：补齐 `AndroidAgentPanel.vue` 视觉模型选择、APK 快捷包名、`context_values` 变量、敏感信息提示、`paused + agent` 接管状态修复、`manualAction` 人工操作台、`completeSession` 终态断言确认、草稿版本切换与断言升版编辑、回放轮询与 `/runs/:id` `/cases/:id` 跳转（对齐 `zh-CN.ts` / `en-US.ts`），并补充 `frontend/e2e/android-agent.spec.ts` Playwright E2E。
  - 自动化验证（Mock/SQLite，2026-11-13）：后端 `pytest` 97 passed（8 个修改测试文件合计与 standalone 逐文件独立通过）、`ruff check` / `ruff format --check`（20 文件）/ `mypy`（229 文件）通过；前端 `vue-tsc --noEmit`、`vite build`（4140 modules）、Vitest 3 文件 43 tests（`AndroidAgentPanel.spec.ts` 19、`AppWorkbenchView.spec.ts` 12、`DeviceMirrorModal.spec.ts` 12）与 Playwright E2E `e2e/android-agent.spec.ts` 1 passed。
  - 待真实机器验证：真机/模拟器 3+ 典型流程试点、真机独立回放稳定性与 Windows 安装包升级/卸载回退实测。
