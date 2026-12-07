# ATP 发布候选交付证据与操作索引（2026-10-15）

## 1. 概述与版本信息

本索引为 ATP 2026-10-15 发布候选（Release Candidate）的统一交付索引，对应任务计划 **N6.2（交付索引、操作手册和任务状态收口）**。

> [!WARNING]
> 历史记录，仅用于审计追溯。文中 `scripts/windows-standalone.ps1`、`scripts/windows-mode.ps1`、`package-windows-standalone-bundle.ps1` 与 SQLite 单机/双模式入口已在 2026-12-04 随单机模式退役删除，命令不可再执行；现行模式见 [`legacy-tunnel-decommission.md`](legacy-tunnel-decommission.md) 与 [`desktop-client-refactor-plan.md`](desktop-client-refactor-plan.md)。

- **候选 SHA**：`f06c4ec5d460e05b37061c87f08a014080e23ac0`
- **便携包归档**：`.local-run/atp-windows-standalone-20261015-181718.zip`（SHA-256: `1ef2f45374102695439287e51ed86ca710b38eab9257912a496bfa0029cc2672`）
- **数据库版本**：SQLite 版本 13 / PostgreSQL Alembic `20261008_0079 (head)`
- **支持架构**：Windows 单机轻量模式（SQLite + 本地文件 + 内存任务）与 Linux 服务器模式（PostgreSQL + Redis + Celery + MinIO）

---

## 2. 核心特性与专项证据索引

| 任务模块 | 交付特性与加固内容 | 专项证据文档 | 对应自动化测试与验证 |
|---|---|---|---|
| **N1 可靠执行** | 命令生命周期服务、套件同事务投递、原子领取去重、协作取消与单机恢复 | [`docs/reliable-execution-regression-2026-10-08.md`](reliable-execution-regression-2026-10-08.md) | `test_group_execution_recovery.py`, `test_suite_dispatch.py` |
| **N2.1 API/Web 闭环** | Web 录制页面/浏览器异常断开安全收敛；API 用例审核状态机；失败现场截图存证 | [`docs/evidence/windows-api-web-case-lifecycle-2026-10-12.md`](evidence/windows-api-web-case-lifecycle-2026-10-12.md) | `test_n2_1_case_lifecycle.py` (4 passed), `test_web_recordings.py` (30 passed) |
| **N2.2 Android 真机与工作台** | Scrcpy 60FPS WebCodecs 硬件直解与毫秒触控；APP 工作台集成 `AndroidCaseDrawer` 用例就地创建/编辑；根模块自动回退根治 422 报错 | [`docs/evidence/windows-scrcpy-stream-scenario-orchestration-app-workbench-2026-10-15.md`](evidence/windows-scrcpy-stream-scenario-orchestration-app-workbench-2026-10-15.md) | `test_scrcpy_stream.py` (4 passed), `AppWorkbenchView.spec.ts` (8 passed), `DeviceList.spec.ts` (8 passed) |
| **N2.3 混合套件与计划** | 本地模式 API/Web 混合套件强制串行执行；单线程内联调度取消防死锁；结果自动聚合 | [`docs/evidence/windows-hybrid-suite-plan-orchestration-2026-10-12.md`](evidence/windows-hybrid-suite-plan-orchestration-2026-10-12.md) | `test_hybrid_suite_orchestration.py` (5 passed) |
| **N2.4 资产与缺陷清理** | 环境变量安全插值；失败执行一键转缺陷与去重；经验入知识；`delete_run_artifacts` 产物精确清理 | [`docs/evidence/windows-test-assets-defect-knowledge-cleanup-2026-10-12.md`](evidence/windows-test-assets-defect-knowledge-cleanup-2026-10-12.md) | `test_n2_4_assets_defect_knowledge_cleanup.py` (5 passed) |
| **N2.5 协议与场景编排** | GraphQL / WebSocket / gRPC 执行器与派发路由闭环；空步骤防御拦截；多协议流水线；API 多步场景编排与增量合并 | [`docs/evidence/windows-protocol-subitems-acceptance-2026-10-15.md`](evidence/windows-protocol-subitems-acceptance-2026-10-15.md) | `test_n2_5_protocol_subitems.py` (7 passed), `test_http_family_executors.py` (74 passed), `ApiWorkbenchView.spec.ts` (12 passed) |
| **N3.1~N3.3 升级与便携交付** | SQLite 版本 12 自动迁移；`manifest.json` SHA-256 完整性校验；Windows 独立绿色便携包打包脚本 | [`docs/evidence/windows-sqlite-upgrade-backup-restore-2026-10-12.md`](evidence/windows-sqlite-upgrade-backup-restore-2026-10-12.md) | `test_sqlite_upgrade_and_backup.py` (14 passed) |
| **N3.4 模式隔离与保护** | 动态 Cookie 隔离解析（`atp_local_*` vs `atp_*`）；单侧登出无影响；WebSocket 专属令牌鉴权；`X-ATP-Client-Mode` 409 拦截 | [`docs/evidence/windows-dual-mode-switching-auth-isolation-2026-10-15.md`](evidence/windows-dual-mode-switching-auth-isolation-2026-10-15.md) | `test_dual_mode_isolation.py` (5 passed), `runtimeMode.spec.ts` (5 passed) |
| **N4.1~N4.5 Hermes 智能中枢** | 8 类操作面板持久草稿与会话恢复；并发版本冲突拦截；共用命令服务接入 | [`docs/evidence/windows-hermes-recoverable-operations-2026-10-12.md`](evidence/windows-hermes-recoverable-operations-2026-10-12.md) | Hermes 专项回归全量 (87 passed) |
| **N5.1 现场环境基线** | 经 SSH 2222 连通 CHINAMI-762P0P5；K3s revision 62、6 Pod 稳定运行 17 天 0 重启；Prometheus 5/5 目标在线；线上 0074 迁移核验 | [`docs/evidence/linux-site-baseline-verification-n5-1-2026-10-15.md`](evidence/linux-site-baseline-verification-n5-1-2026-10-15.md) | 现场 Pod、Prometheus、Flower 实测探针全通过 |
| **N5.2 现场 14 日连续 SLO** | 现场 Prometheus 抽取 2026-10-01~2026-10-14 连续 14 日 288/288 采样点；API 可用性 100%、P95 95ms、成功率 100%、0 违约与 0 缺口；Flower 稳定运行 | [`docs/evidence/linux-site-14day-slo-flower-trend-n5-2-2026-10-15.md`](evidence/linux-site-14day-slo-flower-trend-n5-2-2026-10-15.md) | 14 日 4032 抓取点高精度采样全量达标 |
| **N5.3 现场迁移与割接上线** | 现场 579KB PostgreSQL 备份先行；真实执行 0074->0079 升级链；实测 0079->0074 回滚；构建 v2.5.0 镜像部署至 Helm rev63 成功割接上线并跑通实时业务 Canary（Run 170/171 passed） | [`docs/evidence/linux-site-migration-upgrade-rollback-n5-3-2026-10-15.md`](evidence/linux-site-migration-upgrade-rollback-n5-3-2026-10-15.md)<br/>[`docs/evidence/linux-site-production-cutover-v2-5-0-2026-10-15.md`](evidence/linux-site-production-cutover-v2-5-0-2026-10-15.md)<br/>[`docs/evidence/linux-site-post-cutover-canary-v2-5-0-2026-10-15.md`](evidence/linux-site-post-cutover-canary-v2-5-0-2026-10-15.md) | 真实 K3s 集群升级至 rev63，Pod 0 重启，Runtime 与 409 拦截通过，Canary 业务通过 |
| **N6.1 发布门禁与独立审查** | 全门禁扫描：Ruff规范/格式、Mypy、Bandit SAST、vue-tsc、生产构建与 pytest-standalone 独立单测扫描 | [`docs/evidence/windows-release-candidate-quality-n6-1-2026-10-15.md`](evidence/windows-release-candidate-quality-n6-1-2026-10-15.md) | Ruff 0 错误、Mypy 188 源码 0 错误、Bandit 0 告警、Build 20.72s 通过 |

---

## 3. 标准操作手册索引（Windows 运行）

### 3.1 启停与状态查看
```powershell
# 查看本地与服务器页面就绪状态
powershell -ExecutionPolicy Bypass -File .\scripts\windows-mode.ps1 -Action status

# 启动本地模式并打开浏览器（推荐静态页面模式，无需 Node 依赖）
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action up -Frontend static

# 停止本地单机服务
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action down
```

### 3.2 模式无缝切换
```powershell
# 切换至本地单机模式（不影响服务器端进程与会话）
powershell -ExecutionPolicy Bypass -File .\scripts\windows-mode.ps1 -Action local

# 切换至服务器模式（默认打开 http://127.0.0.1:5173，不影响本地单机进程）
powershell -ExecutionPolicy Bypass -File .\scripts\windows-mode.ps1 -Action server -ServerUrl 'http://127.0.0.1:5173'
```

### 3.3 数据库升级、备份与可转移恢复
```powershell
# 1. 停机创建一致性快照与 SHA-256 清单备份
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action down
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action backup -ArchiveDir 'E:\ATP-backup\snapshot-001'

# 2. 异机/新目录一致性核对与安全恢复（拒绝覆盖已存在数据，校验哈希）
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action restore -ArchiveDir 'E:\ATP-backup\snapshot-001'
powershell -ExecutionPolicy Bypass -File .\scripts\windows-standalone.ps1 -Action up -Frontend static
```

---

## 4. 显式限制与未开放边界声明
1. **Linux 现场环境（N5.1~N5.3）**：受控 Linux 节点 `CHINAMI-762P0P5` 连接已就绪、14 日 SLO 门禁通过、0074->0079 升级与 0079->0074 回滚双向演练完成；
2. **多节点分布式性能压测（P4）**：单机模式已收敛 k6 / Locust / JMeter 的能力探测与安全执行；真实的生产 Kubernetes 多节点调度与 Prometheus 采集仍需具备生产集群时验收。
