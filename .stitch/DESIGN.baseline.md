---
name: ATP Automation Platform
colors:
  background: '#f8f9fa'
  on-background: '#111827'
  surface: '#ffffff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f8f9fa'
  surface-container: '#f3f4f6'
  surface-container-high: '#e5e7eb'
  surface-container-highest: '#d1d5db'
  surface-dim: '#e5e7eb'
  surface-bright: '#ffffff'
  surface-variant: '#f3f4f6'
  on-surface: '#111827'
  on-surface-variant: '#4b5563'
  inverse-surface: '#16181d'
  inverse-on-surface: '#f9fafb'
  outline: '#d1d5db'
  outline-variant: '#e5e7eb'
  primary: '#2563eb'
  on-primary: '#ffffff'
  primary-container: '#eff6ff'
  on-primary-container: '#1e40af'
  inverse-primary: '#3b82f6'
  secondary: '#4b5563'
  on-secondary: '#ffffff'
  secondary-container: '#f3f4f6'
  on-secondary-container: '#111827'
  tertiary: '#0284c7'
  on-tertiary: '#ffffff'
  tertiary-container: '#e0f2fe'
  on-tertiary-container: '#075985'
  error: '#dc2626'
  on-error: '#ffffff'
  error-container: '#fee2e2'
  on-error-container: '#991b1b'
  success: '#059669'
  warning: '#d97706'
  info: '#0284c7'
typography:
  display-lg:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 26px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: '-0.02em'
  headline-md:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: '-0.02em'
  title-sm:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 15px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: '-0.01em'
  body-base:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
    letterSpacing: '0'
  body-bold:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 13px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: '0'
  label-sm:
    fontFamily: 'Plus Jakarta Sans, Inter, PingFang SC, sans-serif'
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: '0'
  stat-mono:
    fontFamily: 'JetBrains Mono, ui-monospace, Consolas, monospace'
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 26px
    letterSpacing: '0'
rounded:
  xs: 4px
  sm: 6px
  DEFAULT: 6px
  md: 8px
  lg: 12px
  xl: 16px
  full: 9999px
spacing:
  unit: 4px
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  gutter: 12px
  pagePaddingDesktop: 14px 16px
---

# Design System: ATP Automation Platform

> Note: Frontend stack uses **Vue 3 (`3.5.44`) + Vite (`8.1.3`) + Ant Design Vue (`4.2.0`) + ECharts (`6.1.0`)**. **Tailwind CSS is not installed** (`tailwind.config.*` does not exist in `frontend/`); styling relies on CSS custom properties in `frontend/src/styles/theme.css`, layout primitives in `frontend/src/styles/page-shell.css`, Ant Design Vue `ConfigProvider` tokens in `frontend/src/App.vue`, and component-level `<style scoped>` blocks.

## 1. Visual Theme & Atmosphere

ATP is an industrial engineering test automation platform built around a calm, structured **"Graphite Calm Light"** aesthetic (`#f8f9fa` canvas with `#ffffff` cards) paired with a high-contrast **"Graphite Slate Dark"** companion (`#0f1115` canvas with `#16181d` surfaces), toggled via `<html data-theme="light|dark">` in `src/stores/theme.ts`. Rather than decorative gradients or heavy elevation, surfaces communicate hierarchy through crisp `1px` hairline borders, subtle background steps, and controlled neutral shadows (`--shadow-glow: none`).

The overall density is **medium-to-high workbench density**: multi-pane split studios (`AppWorkbenchView`, `UiWorkbenchView`, `ApiWorkbenchView`, `CaseList`) pack device pools, module trees, dense data tables, and live remote mirrors side by side using 12px–16px gutters and 32px compact controls so QA engineers can inspect telemetry, edit steps, and run tests within a single viewport.

## 2. Color Palette & Roles

### Primary Foundation
- **Graphite Mist Canvas (`#f8f9fa` light / `#0f1115` dark)** — Root `body` and `.app-content` workspace backdrop (`--c-bg-body`).
- **Crisp Pure Surface (`#ffffff` light / `#16181d` dark)** — Elevated cards, panels, header, light-mode sidebar, modals, and tables (`--c-bg-elevated`).
- **Cool Slate Subtle (`#f3f4f6` light / `#1c1f26` dark)** — Nested containers, table headers, toolbars, quick search bar, and stage backgrounds (`--c-bg-subtle`).
- **Muted Zinc Surface (`#e5e7eb` light / `#252932` dark)** — Pressed/hover fills and primary structural hairline borders (`--c-bg-muted` / `--c-border`).
- **Hairline Graphite Border (`#e5e7eb` light / `#252932` dark)** — Default card and split-pane separator (`--c-border`), stepping up to `#d1d5db` / `#374151` (`--c-border-strong`) on hover.

### Accent & Interactive
- **Engineering Cobalt (`#2563eb` light / `#3b82f6` dark)** — Primary CTA buttons, active sidebar items, active tab borders, project context dots, and AI assistant accents (`--c-primary`, `--c-ai`).
- **Deep Royal Hover (`#1d4ed8` light / `#60a5fa` dark)** — Hover state (`--c-primary-hover`); `#1e40af` / `#2563eb` active state (`--c-primary-active`).
- **Cobalt Whisper Tint (`rgba(37, 99, 235, 0.08)` light / `rgba(59, 130, 246, 0.14)` dark)** — Selected list rows, active tabs, badge pills, and subtle icon containers (`--c-primary-soft`).

### Typography & Text Hierarchy
- **Carbon Charcoal (`#111827` light / `#f9fafb` dark)** — Primary headings, numeric KPIs, body values (`--c-text`).
- **Slate Ash (`#4b5563` light / `#9ca3af` dark)** — Secondary labels, table headers, nav submenus, subtitles (`--c-text-secondary`).
- **Cool Pebble (`#9ca3af` light / `#6b7280` dark)** — Metadata, timestamps, placeholders, subtle hints (`--c-text-tertiary`).

### Functional States
- **Emerald Pass (`#059669` light / `#10b981` dark)** — Online devices, passed assertions, healthy services (`--c-success`, `--c-success-soft`).
- **Amber Caution (`#d97706` light / `#f59e0b` dark)** — Busy/warning states, degraded workers, missing scripts (`--c-warning`, `--c-warning-soft`).
- **Crimson Alert (`#dc2626` light / `#ef4444` dark)** — Failures, errors, destructive confirmations (`--c-error`, `--c-error-soft`).
- **Cerulean Info (`#0284c7` light / `#38bdf8` dark)** — Informational banners, WiFi badges, active run states (`--c-info`, `--c-info-soft`).

## 3. Typography Rules

### Hierarchy & Weights
- **Declared UI Font Stack (`theme.css`)**: `'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`.
- **AntD ConfigProvider Stack (`App.vue`)**: `"-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'PingFang SC', sans-serif"`, base `fontSize: 13`, default AntD `controlHeight: 32`.
- **Monospace Stack (`chartTheme.ts`, `page-shell.css`, `DeviceMirrorStage.vue`)**: `'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace` used for KPI metrics, case codes, timestamps, URLs, and device resolutions (`11px`–`26px`, weight `600`).
- **Scale**:
  - KPI Numerals (`.kpi-value` / `.signal-card strong`): `22px`–`26px`, weight `600`, tight `line-height: 1.2`.
  - Page Titles (`.page-title` / `.detail-headline h2`): `18px`–`20px`, weight `600`, `letter-spacing: -0.02em`.
  - Section Headings (`h2` / panel titles): `14px`–`16px`, weight `600`.
  - Standard Body & Tabs: `13px`, weight `400`–`500`.
  - Metadata / Pills / Table Headers: `11px`–`12px`, weight `500`–`600`.

### Spacing Principles
- Tokenized on a **4px base grid** in `theme.css`: `--space-1: 4px`, `--space-2: 8px`, `--space-3: 12px`, `--space-4: 16px`, `--space-5: 24px`, `--space-6: 32px`.
- Workbench panes favor tight vertical rhythm (`8px`–`14px` vertical gaps) over marketing whitespace, reserving `24px`–`32px` padding only for auth cards (`LoginView.vue`) and empty-state placeholders.

## 4. Component Stylings

### Buttons
- Base AntD `.ant-btn` overridden globally in `theme.css`: `font-weight: 500`, `border-radius: 6px` (`--radius-sm`), subtle color transitions (`0.15s ease`).
- Primary buttons add minimal `--shadow-xs` (`0 1px 2px rgba(0, 0, 0, 0.05)`).
- Compact toolbars consistently pass `size="small"`; custom icon buttons (e.g., `.nav-key-btn`, `.side-tool-btn` at `30px × 27px`) use transparent hover backgrounds shifting to `--c-primary-soft`.

### Cards & Containers
- AntD `.ant-card`, `.stat-card`, and `.kpi-card` use `--radius-md` (`8px`), `1px solid var(--c-border)`, and `--shadow-xs`.
- `.page-hero`, `.page-panel`, `.table-panel`, and workbench `.panel` surfaces use `--radius-lg` (`12px`), `1px solid var(--c-border)`, flat `box-shadow: none`, shifting border to `--c-border-strong` on hover.

### Navigation
- Persistent left `a-layout-sider` (`208px` expanded, collapsible) with `60px` brand header (`30px × 30px` rounded-square cobalt mark + `PRO` micro-tag) and `50px` top `a-layout-header` (`MainLayout.vue`) featuring breadcrumb, global project switcher pill, command palette trigger (`⌘K`), theme toggle, locale select, and user chip.
- Secondary hub navigation via horizontal pill/button tabs (`TabbedHubLayout.vue` and `.workspace-tabs` inside `AppWorkbenchView` / `DeviceMirrorStage`).

### Inputs & Forms
- AntD form controls run at `controlHeight: 32` (`borderRadius: 6`) in default forms and `size="small"` inside workbench toolbars (`height ~24px`), plus custom bare HTML `<input class="dense-search-input">` in `AppWorkbenchView`.

### Domain-Specific Components
- **Device Mirror Console (`DeviceMirrorStage.vue`)**: Dark bezel phone frame (`#111318`, `border-radius: 18px`), inline preview/interaction mode switches, unified right-side vertical hardware/navigation rail (`.mirror-side-rail`), and a collapsible 4-tab copilot panel (`record`, `inspector`, `apps`, `diagnostics`).
- **Telemetry Signal Cards (`DashboardView.vue`, `AppWorkbenchView.vue`, `UiWorkbenchView.vue`)**: Horizontal KPI strips with icon containers (`--c-*-soft`) and monospace counters.

## 5. Layout Principles

### Grid & Structure
- Full-bleed fluid shell inside `MainLayout`: `208px` sider + fluid `.app-content` (`padding: 14px 16px`, no max-width cap).
- Workbenches use CSS Grid split layouts (`272px + minmax(0, 1fr)` in `AppWorkbenchView`, `260px + minmax(0, 1fr)` in `ApiWorkbenchView`, and dual-column stage + copilot grids in `DeviceMirrorStage` / `DeviceList`).

### Whitespace Strategy
- Outer content shell uses `14px 16px` padding; internal panels and table headers use compact `6px–16px` padding so high-density workflows fit cleanly on `1366×768` and `1920×1080 @ 125%` viewports.

### Alignment & Visual Balance
- Left-aligned dense tables and forms paired with right-aligned action clusters; KPI strips use 4-column equal-width grids (`repeat(4, minmax(0, 1fr))`) collapsing at mobile breakpoints.

### Responsive Behavior & Touch
- Desktop-first layout; common media query breakpoints split across views (`1180px`, `1024px`, `768px`, `480px`), with `page-shell.css` collapsing `.page-hero` and `.page-toolbar` vertically below `768px` and stacking 4-column KPI grids into 2×2 (`768px`) and 1-column (`480px`).

## 6. Design System Notes for Stitch Generation

### Language to Use
Describe interfaces as **"clean, high-density industrial engineering workspace in Graphite Calm Light (`#f8f9fa` / `#ffffff`) with Cobalt Blue (`#2563eb`) functional accents, 1px hairline `#e5e7eb` dividers, sharp 6px–8px corners, and monospace telemetry readouts."** Avoid decorative gradients, neon glows, or excessive glass blur.

### Color References
- Primary Brand / Action: Engineering Cobalt (`#2563eb`)
- Canvas / Surface / Subtle: Graphite Mist (`#f8f9fa`) / Crisp White (`#ffffff`) / Cool Slate (`#f3f4f6`)
- Text Primary / Secondary / Muted: Carbon (`#111827`) / Slate Ash (`#4b5563`) / Cool Pebble (`#9ca3af`)
- Pass / Warn / Fail / Info: `#059669` / `#d97706` / `#dc2626` / `#0284c7`

### Component Prompts
- **Workbench Split Console**: "Create a 2-column test engineering workbench with a 272px left device/resource rail and a tabbed right workspace panel using `#ffffff` cards bordered by 1px `#e5e7eb`, compact 32px controls, and `#2563eb` active tab highlights."
- **KPI Telemetry Strip**: "Create a 4-column horizontal KPI summary grid where each card uses 8px radius, 1px `#e5e7eb` border, 46px soft-tinted icon badge, and bold monospace metric figures."

---

## 7. Current Design Inconsistencies Audit (现状风格与规范不一致排查)

### A. Colors (颜色系统不一致)
1. **大量旧版 AntD 4 / 浏览器硬编码色值未迁移至 `theme.css` Token（暗黑模式会失效）**：
   - 主题基准为 `#2563eb`（主蓝）、`#059669`（绿）、`#d97706`（橙）、`#dc2626`（红），但多处核心视图仍写死旧版亮色系 HEX：
     - `ReportDetailView.vue`（47 处硬编码色值）：`#1677ff`、`#1890ff`、`#52c41a`、`#ff4d4f`、`#faad14`、`#fa8c16`、`#722ed1`、`#fa541c`；
     - `RunDetail.vue`（35 处硬编码色值）：`#ff4d4f`、`#52c41a`、`#fa8c16`、`#1890ff`、`#fff2f0 !important`、`#fff7e6 !important`、`#f0f0f0`、`#595959`、`#8c8c8c`（在 `dark` 模式下高危步骤背景 `#fff2f0` 会刺眼泛白）；
     - `CaseList.vue`（66 处硬编码色值）：同时混用 `--c-border` 的 fallback `#e2e8f0`（Slate 系）与 `theme.css` 的 `#e5e7eb`（Gray 系），以及 `#1677ff` / `#389e0d` / `#722ed1` / `#f6ffed` / `#e6f4ff` / `#f9f0ff`；
     - `AIGenerateDrawer.vue` / `AndroidCaseDrawer.vue` / `WebCaseDrawer.vue` / `CaseDetail.vue` / `CaseHistoryDrawer.vue`：内联 `style="color: #666 / #888 / #999 / #faad14 / #1677ff"` 与 `1px solid #f0f0f0`。
2. **中灰/青灰两套色阶并存**：`theme.css` 使用 Tailwind Neutral Gray 系（`#f8f9fa` / `#f3f4f6` / `#e5e7eb` / `#111827`），而 `chartTheme.ts` 与部分局部样式 fallback 使用 Tailwind Slate 系（`#0f172a` / `#1e293b` / `#64748b` / `#e2e8f0` / `#f1f5f9`），导致表格与图表边框冷暖度微弱偏移。
3. **语义绿值略微分裂**：`theme.css` 为 `#059669`，`AppWorkbenchView.vue`（`L2402`）用 `#10b981`、`ReportCenterView.vue`（`L817`）用 `#159a6b !important`、`DeviceList.vue` 用 `#52c41a`。

### B. Typography (字体与字号不一致)
1. **CSS 与 AntD ConfigProvider 主字体栈声明不一致，且声明的 Web 字体并未引入**：
   - `theme.css`（`L164`）写的是 `'Plus Jakarta Sans', 'Inter', ..., 'Microsoft YaHei', sans-serif`；
   - `App.vue`（`L24`）AntD Token 写的是 `"-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'PingFang SC', sans-serif"`（少了 `Plus Jakarta Sans`、`Inter`、`Microsoft YaHei`，多了 `Roboto`）；
   - `frontend/index.html` 与样式表中均**没有任何 Google Fonts 或 `@font-face` 引入 `Plus Jakarta Sans` / `Inter` / `JetBrains Mono`**，如果用户机器未本地安装这些字体，Windows 会直接回退到 `Segoe UI` + `Microsoft YaHei` + `Consolas`，导致声明与实际渲染字体跨环境不统一。
2. **等宽字体（Monospace）至少有 5 种不同写法**：
   - `'JetBrains Mono', monospace, sans-serif`（`page-shell.css`）
   - `'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace`（`chartTheme.ts`）
   - `ui-monospace, SFMono-Regular, Consolas, monospace`（`DeviceMirrorStage.vue`、`RunDetail.vue`、`LowcodeStepEditor.vue`）
   - `'JetBrains Mono', var(--font-sans)`（`CaseList.vue L1871` —— 注意 `--font-sans` 变量在全局 CSS 中**从未定义**，会直接失效）
   - 裸写 `monospace`（`WebRecorderModal`、`CaseFormDrawer`、`ApiLibraryPickerDrawer` 等）
   - 建议在 `theme.css` 统一收口 `--font-sans` 与 `--font-mono` 两个 CSS 变量。
3. **正文/副标题字号不统一**：AntD Token 全局基准是 `13px`，部分页面表单提示/徽标出现 `9px`、`10px`、`11.5px`、`12.5px`、`13.5px` 等非偶数碎片字号。

### C. Spacing & Viewport Sizing (间距与高度体系不一致)
1. **全局定义了 `--space-1..6`（4px 格栅），但大多页面仍硬编码像素**：
   - `theme.css` 已提供 `--space-1 (4px)` 到 `--space-6 (32px)`，且定义了两次（`L66-71` 在 light 块内，`L139-145` 在 `:root` 内重复声明）；
   - 但 `AppWorkbenchView.vue`、`ApiWorkbenchView.vue`、`MainLayout.vue`、`RunDetail.vue` 等大部分页面仍直接写死 `10px / 11px / 13px / 14px / 17px / 18px / 27px` 等非 4px 倍数。
2. **全屏容器 `calc(100vh - XXpx)` 口径五花八门，小屏易双滚动**：
   - `MainLayout.vue` `.content-card` 是 `min-height: calc(100vh - 78px)`，而子页面各自扣减：`AppWorkbenchView`（`calc(100vh - 88px)`）、`HermesAssistantView`（`calc(100vh - 88px)`）、`AiChatView`（`calc(100vh - 100px)`）、`ConfigurationCenterView`（`calc(100vh - 80px)`）、`ApiWorkbenchView`（`calc(100vh - 134px)` + `min-height: 580px`）、`CaseList`（`calc(100vh - 140px)`）。不同页面顶部工具栏或提示条一换行，就会与外层高度打架。

### D. Component Styling & Patterns (组件风格不一致)
1. **外壳类（`.page-shell` / `.page-hero`）覆盖不全且局部自成体系**：
   - 约 36 个视图使用 `.page-shell`，但同属一个体系下的 `CaseDetail.vue`（`.case-detail-page`）、`CompatPageSetsView.vue`（`.compat-page-sets`）、`CaseReviewWorkbench.vue`、`HermesAssistantView.vue` 自建页面根样式与头部卡片；`AppWorkbenchView` / `ApiWorkbenchView` / `UiWorkbenchView` 的顶部工具栏也各自拷贝一份 `.app-toolbar` / `.ui-toolbar`（样式接近但间距/圆角略有差异：`10px` vs `8px`）。
2. **圆角规范存在混用**：
   - `theme.css` 定义 `--radius-xs: 4px`、`sm: 6px`、`md: 8px`、`lg: 12px`、`xl: 16px`；AntD 按钮/输入框用 `6px`，卡片在 `theme.css` 用 `8px`，`.page-hero` 与 `.panel` 用 `12px`，而 `RunDetail.vue` / `AppWorkbenchView.vue` 额外出现 `2px`、`7px`、`10px` 等自定义圆角。
3. **弹窗 vs 内嵌舞台范式不统一**：
   - `AppWorkbenchView` 与 `DeviceList` 已完成向「内嵌式无遮罩舞台（`DeviceMirrorStage.vue`）」迁移；但 UI 自动化的 `WebRecorderModal.vue` 以及 `AndroidCaseDrawer.vue`（抽屉里再套 3 个 `<a-modal>`）仍依赖重型大弹窗/多层遮罩，容易在小屏触发双滚动或误触体验不一致。
4. **重复阴影与 `!important` 覆盖**：
   - `theme.css` 明确注释“平整发际线边框，无弹跳过度动画/无彩色发光”，但 `CaseList.vue`、`MainLayout.vue`、`RunDetail.vue`、`AppWorkbenchView.vue` 等多处仍靠 `!important` 强制覆盖 AntD 内部样式（14+ 文件存在 `!important` 覆盖）。
