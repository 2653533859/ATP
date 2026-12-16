# docs 索引

`docs/` 同时存放**现行手册**和**历史记录**。下面按「能不能照着做」分组；历史文档里的命令不保证还能执行。

## 1. 现状与入口

| 文档 | 用途 |
| --- | --- |
| [`../README.md`](../README.md) | 项目总览、构建/测试命令、CI 说明 |
| [`../PRD.md`](../PRD.md) | 产品目标与原始分期（非任务状态表） |
| [Task.md](../Task.md) | 当前进度、最新验收与发布待办 |
| [执行可靠性改造](execution-reliability-plan-2026-12-12.md) | 投递、回退、回归结果与发布顺序 |
| [`desktop-client-refactor-plan.md`](desktop-client-refactor-plan.md) | **当前客户端模式**（ATP-Desktop + 纯 HTTPS 控制面）路线图与验收状态 |
| [`legacy-tunnel-decommission.md`](legacy-tunnel-decommission.md) | 已退役架构清单（反向隧道、单机双模、`cloud_sync`）与文档去向 |

## 2. 现行运维与开发手册

- Windows 开发栈（进程在 Windows、基础设施在 WSL/Linux Docker）：[`windows-local-run.md`](windows-local-run.md)
- Android 真机联调：[`android-device-debugging.md`](android-device-debugging.md)；远端 Android 执行主机：[`android-windows-worker.md`](android-windows-worker.md)
- iOS 设备自动化：[`ios-device-automation-plan.md`](ios-device-automation-plan.md)、[`ios-appium-acceptance.md`](ios-appium-acceptance.md)
- 部署： [`deploy-helm.md`](deploy-helm.md)、[`external-infra-run.md`](external-infra-run.md)、[`migrations.md`](migrations.md)、[`disaster-recovery.md`](disaster-recovery.md)
- 配置与启动： [`startup-config.md`](startup-config.md)、[`user-settings.md`](user-settings.md)、[`credential-access.md`](credential-access.md)
- 队列与执行： [`celery-queues.md`](celery-queues.md)、[`worker-lifecycle.md`](worker-lifecycle.md)、[`execution-state-contract.md`](execution-state-contract.md)、[`backend-request-flow.md`](backend-request-flow.md)
- 质量与门禁： [`ci-workflows.md`](ci-workflows.md)、[`code-quality.md`](code-quality.md)、[`flaky-governance.md`](flaky-governance.md)、[`coverage-baseline-2026-q13.md`](coverage-baseline-2026-q13.md)
- 可观测与安全： [`observability-guide.md`](observability-guide.md)、[`tracing-guide.md`](tracing-guide.md)、[`slo-guide.md`](slo-guide.md)、[`security-scanning.md`](security-scanning.md)、[`dependency-security-rollback.md`](dependency-security-rollback.md)
- 使用手册： [`user-operation-manual.md`](user-operation-manual.md)

## 3. 架构与契约

[`domain-boundaries.md`](domain-boundaries.md) · [`multi-android-worker-contract.md`](multi-android-worker-contract.md) · [`command-dispatch-contract-2026-10-07.md`](command-dispatch-contract-2026-10-07.md) · [`frontend-bundle-decision.md`](frontend-bundle-decision.md) · [`ai-governance.md`](ai-governance.md) · [`dataset-v2.md`](dataset-v2.md) · [`mock-standalone.md`](mock-standalone.md) · [`web-recording-worker.md`](web-recording-worker.md)

- [性能压测中心](performance-testing-thin-slice.md) · [性能环境验收](performance-environment-acceptance.md)
- [Geist 设计基准](../DESIGN.md) · [ATP 双主题与动效](ui-design-theme-spec.md)

## 4. 历史记录（不要照着执行）

- [历史任务台账](archive/task-history-2026.md) · [10 月状态快照](project-status-2026-10-26.md) · [早期界面改造](ui-unslop-refactor-plan.md)
- [evidence/](evidence/) — 274 份现场/验收证据，按审计要求原样保留；`evidence-index-2026-10-15.md` 是其中一份索引。
- 能力基线：`capability-baseline-2026-08-07.md`、`current-capability-baseline-2026-10-07.md`、`current-capability-baseline-2026-10-15.md`
- 季度/阶段计划：`implementation-plan-2026-Q*.md`、`optimization-roadmap-2026*.md`、`development-plan-2026-08-25.md`、`development-plan-2026-09-08.md`、`development-task-plan-2026-10-07.md`
- 已归档的产品/状态快照：`product-navigation-roadmap-2026-08-24.md`、`status-2026-08-11.md`、`release-status-2026-08-25.md`、`q18-*.md`
- 发布说明：`v2.5.0` / `v2.6.0` / `v2.7.0` 三份 release notes，含当时门禁数值。

## 5. 已删除的文档（2026-12-07）

对应代码已在 2026-12-04 移除，留着会指导用户调用不存在的入口：

`windows-standalone.md`、`windows-pyinstaller-backend.md`、`windows-dual-mode-development-plan-2026-09-29.md`、`windows-desktop-cloud-result-sync-plan-2026-10-26.md`、`windows-local-feature-extension-2026-09-30.md`

## 6. 新增文档约定

- 一次性证据写 `docs/evidence/<主题>-<YYYY-MM-DD>.md|json`，不要改写成「当前状态」。
- 带日期的计划/状态文档在标题里保留日期；被新文档取代时在开头加一行指向继任者，不要直接改内容。
- 现行手册只描述当前代码能跑通的操作；退役内容统一登记到 [`legacy-tunnel-decommission.md`](legacy-tunnel-decommission.md)。
