# ATP Desktop 第三轮验收取证报告（2026-12-19）

本报告对应 [ATP Desktop 第三轮验收与优化方案](../desktop-ui-round-3-optimization-plan.md)，记录线上只读数据核查、真实 Chromium 1228 多视口/浅深色/角色实测、官方 Playwright E2E 及后端门禁验证结果。

## 1. 基线与交付环境

- **代码基线**：`98ae619b`（`feat: complete round-3 desktop UI optimizations (P2-01..03, P3-01..03) and ponytail-review fixes`）
- **本轮本地未提交修复**（待用户确认是否提交、部署及重打安装包）：
  - `frontend/src/views/case/CaseReviewWorkbench.vue`：操作列由 `<a-space wrap>`（`width: 156`）改为单行紧凑 `.review-row-actions`（中文 `width: 176` / `tableScroll.x: 980`，英文复用 `isEnglish` 自适应为 `228` / `1032`），提升 `.ant-table-middle` 单元格 `padding: 8px 12px` 选择器特异性并将 `.case-cell` `min-height` 设为 `47px`（修复首轮复验发现的 `Q01` 行高 `77–79px` 超标缺陷及英文操作列溢出风险）。
  - `frontend/playwright.config.ts`：新增可选 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` 环境变量支持，并在 `use` 中固定 `locale: 'zh-CN'`，使 Chromium 默认语言与中文桌面端断言一致。
- **桌面端安装包**：`desktop/release/ATP Desktop Setup 0.2.3.exe`
  - 大小：`291,138,569` 字节
  - 修改时间：`2026-12-18 23:20:20 +08:00`
  - SHA256：`1CEB727CEAB7EB6AB9F3CA94AC097973551E83AB255650BD69A4D54BDE752842`
- **远端服务环境（`172.16.102.195`）**：
  - Helm release：`atp-single-node` Revision `206`（`2026-12-18 23:15:06 +08:00`），`frontend:98ae619b`
  - Pod 状态：6/6 Running `1/1`（0 restart）；`:8000/health` HTTP `200 {"status":"ok"}`；`:8080/` HTTP `200`
  - Alembic head：`20261217_0100`
- **测试主机与浏览器**：Windows `10.0.26200`（build 26200），Playwright Chromium `chromium-1228`（`chrome.exe`），`adb devices`：**0 台在线设备**

## 2. 线上只读数据核查（脱敏）

只读连接 `172.16.102.195` PostgreSQL `atp_acceptance`（`default_transaction_read_only=on`，DB 时区 UTC）。

### P2-01 原始时间字段与审批轮次核查

共 2 个项目：项目 117（新数字人管理后台）6 条用例全部为已通过状态（待审/驳回各 0）；项目 123（数字武装）0 条用例。

| case_id | 编号尾号 | `submitted_at` | `reviewed_at` (UTC / +08:00) | `updated_at` (UTC / +08:00) | 审批日志轮次 | 分类 |
|---|---|---|---|---|---|---|
| 137 | `API-0001` | `NULL` | `12-02 09:02:43` / `17:02:43` | `12-02 10:02:12` / `18:02:12`（+59m） | `approve`×1（快照 v1 pending） | (a)+(b) |
| 138 | `API-0002` | `NULL` | `12-02 09:39:47` / `17:39:47` | `12-02 10:02:12` / `18:02:12`（+22m） | 无 | (a)+(b) |
| 139 | `API-0003` | `NULL` | `12-02 09:39:47` / `17:39:47` | `12-02 10:02:12` / `18:02:12`（+22m） | 无 | (a)+(b) |
| 140 | `API-0004` | `NULL` | `12-02 09:39:47` / `17:39:47` | `12-02 10:02:12` / `18:02:12`（+22m） | 无 | (a)+(b) |
| 141 | `API-0005` | `NULL` | `12-02 08:59:46` / **`16:59:46`** | `12-02 10:02:12` / **`18:02:12`**（+62m） | `approve`×1 | (a)+(b) |
| 142 | `WEB-0001` | `NULL` | `12-03 06:43:51.78` / `14:43:51` | `12-03 06:43:51.79`（+2ms） | 创建即通过 | (a) |

**结论**：原截图中的「`18:02:12` 提交、`16:59:46` 已处理」系 **(a) `submitted_at` 为空（6/6）被旧前端回退逻辑遮蔽 + (b) 审批后批量编辑共享同一 `updated_at`（`10:02:12.629244Z`）** 所致。线上存活记录中 **(c) 重提轮次 = 0**、**(d) 同轮 `reviewed_at < submitted_at` 真实异常 = 0**。已删除的历史用例（如 id 103、76）在 `audit_logs` 中留有多轮提交/驳回记录，新 UI 的 (c)/(d) 行为由单元测试与 Chromium 模拟用例验证。

### P2-03 / P3-01 线上样本核查

- **P2-03**：`performance_tests` 与 `performance_runs` 在项目 117、123 均为 **0**（历史曲线与竞态场景通过 Chromium 模拟数据验收）。
- **P3-01**：线上 `test_runs` 共 **5** 条（全部归属项目 117，对应 `case_id` 137～141），`case_code` 均为 36 位标准编码（尾号 `API-0001`～`API-0005`）。`formatShortCaseCode` 准确提取类型与带前导零序号，`fullText` 与复制逻辑保留完整原始编号。

## 3. 自动化与真实 Chromium 实测汇总

### 3.1 工程门禁与官方 E2E

| 验证项 | 命令 | 结果 |
|---|---|---|
| 后端 lint | `ruff check backend/app/api/v1/case_reviews.py backend/tests/api/test_case_review_workbench.py` | 通过（`All checks passed`） |
| 后端类型检查 | `python -m mypy`（仓库配置） | 通过（267 文件，0 问题） |
| 后端测试 | `pytest backend/tests/api/test_case_review_workbench.py backend/tests/api/test_case_review_workflow.py` | 通过（10 passed，6.8s） |
| 前端单测（改动回归） | `npx vitest run src/views/case/CaseReviewWorkbench.spec.ts src/views/run/RunList.spec.ts` | 通过（2 文件 / 30 passed） |
| 前端类型检查 + 构建 | `npm run build`（`vue-tsc --noEmit && vite build`） | 通过（经 E2E 完整重建） |
| 官方 Playwright E2E | `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=... npx playwright test e2e/run-list.spec.ts`（`locale: 'zh-CN'`） | **通过（3/3 passed，31.7s）** |
| 英文操作列实测 | Chromium 1228 `/case-reviews?project_id=1&review_status=approved&lang=en`（`1426×893`） | **通过**（`tdWidth=228`，按钮 `196.6px` 单行 `fitsInCell=true`，行高 `69–71px`，`scrollWidth=clientWidth=1112`，0 报错） |

### 3.2 逐项验收结果与实测指标

| 条目 | 用例 | 结果 | 实测关键指标与说明 |
|---|---|---|---|
| **P2-01** | T01～T04 | **通过** | T01 列表 `09:00:00` / `10:00:00` 不含编辑时间 `11:00:00`，详情单列「最后更新」；T02 空提交/处理人显示 `—`，无 `#null`/`Invalid Date`；T03 待评审无旧时间，历史保留 4 条轮次；T04 不同时区等价时刻 0 误报，真实倒置在列表与详情均显示「时间待核对」并保留原值 |
| **P2-02** | D01～D04 | **部分通过（D04 缺实机未验证）** | D01（1426/1366/1920 × 浅深色）收起态仅 1 个「接入设备」主入口，`hScroll=0`；D02 键盘 Enter/Space 展开收起，池内区分 `扫描设备`/`WiFi 连接`/`远程节点`，正文无重复按钮，6 个页签切换正常；D03 区分「内置 ADB 就绪 · 0 台已连接」与「ADB 不可用」恢复提示；D04 模拟断连下草稿（2 步）与 `localStorage` 保留、录制/执行禁用且展示恢复指引，**物理真机热插拔未验证（当前 `adb devices` 为 0 台）** |
| **P2-03** | F01～F04 | **通过** | F01（1426/1366/1920 × 浅深色）仅 1 个「快速新建」，空趋势面板高度 `98px`（`is-compact`，无空白画布），周期可切换；F02 有场景无记录与无场景有历史趋势（图表 `240px` / 面板 `339px`）独立渲染；F03 切周期恢复图表，慢响应（`1800ms`）不覆盖新项目；F04 趋势 500 展示错误与重试按钮并可恢复，全失败显示 `0%`（与零样本 `—` 区分），只读角色隐藏「快速新建」并禁用发起压测 |
| **P3-01** | C01～C04 | **通过** | 12 组矩阵（1426/1366/1920 × 浅深色 × 侧栏展开/收起）：`API-0004`/`API-0005` 及 `用例 #141`/`#142` `scrollWidth<=clientWidth`，`tableScrollDelta=0`，`docScrollDelta=0`；单项目省略重复项目名；自定义/缺字段零空分隔符；键盘聚焦 Tooltip 展示完整原值，菜单「复制完整编号」剪贴板等于原值，检索匹配完整/缩写/自定义编号；`960×768` 窄屏横滚可读全时间列且 `minTimeGap>=25.4px` |
| **P3-02** | A01～A04 | **通过** | A01（1426×893 浅深色）创建按钮 `bottom=824.4 ≤ 893`、不可用原因 `bottom=816.8 ≤ 893`，空变量区 `height=24px`；A02 预算 `55/77` 与变量折叠保值，摘要与模型单行显示，「达到任一预算即停止」单行无悬字；A03 缺必填项/空与 `0` 预算拦截 POST，边界 `1/1` 与 `100/120` 正常提交（注：`<a-input-number>` 失焦自动将 >max 值 clamp 到上限，未发出非法请求）；A04（960×768 / 1366×768）17 次 Tab 到达创建按钮，`coveredCount=0`、`noFocusRingCount=0`、隐私提示可见、双击仅 1 次 POST |
| **P3-03** | Q01～Q04 | **通过（含本地待提交修复）** | 修复前实测 6 行高 `77–79px`（超 `76px`）；修复后 12 组矩阵（1426/1366/1920 × 浅深色 × 侧栏展开/收起）全部达标：无处理人行 `64px`，常规已通过行 `69–70px`，异常提示行 `93px`（允许增高），`1426×893` 全部 4 组 `row6.bottom=773.6 ≤ 893`（`1366×768` 下 `773.6 > 768` 为预期滚动），Tab 17 次焦点环可见；Q02 单/跨项目归属清晰，Q03 长名称悬浮/详情完整且摘要列表隐藏详情完整，Q04 摘要搜索、翻页（第 2 页）、勾选及详情返回筛选状态全部保留 |
| **二轮 P1 回归** | P1-01/P1-02 | **通过** | P1-01 `/runs?project_id=1` 及 `/reports?project_id=1` 经平台页返回仍保持项目 1，显式切「全部项目」后返回仍为全部项目；P1-02 执行时间双行不裁切、`_401`/`_403` 后缀保留、错误摘要 Popover 与窄屏滚动正常 |

## 4. 截图核验说明

本轮在本地 Chromium `1228` 下共采集并人工核验 14 张 `1426×893`（及 `960×768` 窄窗）整窗截图，覆盖：
- 用例评审已通过队列（修复后浅色、深色）
- 执行记录全部项目（浅色、深色）
- APP 工作台零设备状态（浅色、深色）及 `D04` 模拟断连态
- AI 探索首屏（浅色、深色）、预算与变量展开态及 `960×768` 底部操作区焦点态
- 性能工作台空态（浅色、深色）及趋势 500 错误重试态

为避免将本机临时目录路径与用户名写入仓库历史，原始截图保留在本地验收会话目录，不直接入库；如需长期留档，可将脱敏截图迁入 `docs/evidence/` 后以相对路径引用。

## 5. 后续待办

1. 如需将本地 `Q01` 行高修复（`CaseReviewWorkbench.vue`）及 `playwright.config.ts` 的 `zh-CN` 固定配置同步生效至线上与安装包，执行提交推送、部署 `172.16.102.195` 并重打 `ATP Desktop Setup 0.2.3.exe`。
2. 接入 Android 测试真机后补做 **P2-02 `D04`** 物理热插拔实测签收。
