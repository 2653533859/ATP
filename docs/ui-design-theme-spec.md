# ATP 自动化测试平台 UI 视觉与动效主题规范（冰白澄蓝 · Sapphire Mist v2）

> 本文档在保留 [DESIGN.md](file:///d:/csh/MyProject/ATP/.stitch/DESIGN.md) 工程克制基调（单一蓝调品牌主色、中性色阶、双主题一致、禁用纯黑 `#000000` 与装饰性 Emoji）的前提下，针对历史界面“偏灰偏沉、纯线框偏死板、路由与组件切换硬切不丝滑”的痛点，正式确立 **「冰白澄蓝（Sapphire Mist v2）」** 作为全站统一视觉体系、主题 Token、动效编排与 Ant Design Vue 4 组件定制规范。后续所有前端视觉与交互改造均以本文档为唯一权威约束。

---

## 1. 文档定位与设计目标

- **设计语言**：**冰白澄蓝（Sapphire Mist v2）** —— 通透极简的精密工程工作台美学。以纯净冰白画布（`#fafbfc`）与高通透半透明发际线边框托起纯白卡片表面，主色采用清澈通透的澄净蓝（`#2563eb` / 深色 `#5b8cff`），配合克制的毛玻璃顶栏/浮层与统一物理弹簧动效，兼顾专业测试工具的高信息密度与轻盈高级感。
- **核心改进目标**：
  1. **消除硬切**：全站路由切换、Hub 子页签切换、懒加载等待、主题日夜切换、侧栏折叠均具备统一、连贯、可预测的微动效。
  2. **打破线框死板感**：拉开画布与卡片之间的明度差，激活顶栏毛玻璃通透感，建立 4 级表面深度（Elevation）区分静态容器、可交互卡片与悬浮浮层。
  3. **统一动效手感**：淘汰各页面零散的 `0.12s ease` / `0.16s ease` / `all 0.2s ease`，收拢到单一 Motion Token 体系。
  4. **零破坏平滑演进**：不改动后端接口、数据结构与业务逻辑，主要通过全局样式、布局外壳、`ConfigProvider` 与主题 Store 驱动全站升级。

---

## 2. 色彩、表面层级与微深度（Surface & Elevation）

### 2.1 双主题颜色 Token（写入 `frontend/src/styles/theme.css`）

#### 浅色主题（Light · 冰白澄蓝 Sapphire Mist）

| Token | 色值 | 语义与用途 |
| :--- | :--- | :--- |
| `--c-primary` | `#2563eb` | 唯一品牌主色（清澈澄蓝） |
| `--c-primary-hover` | `#1d4ed8` | 主按钮 / 主交互悬停态 |
| `--c-primary-active` | `#1e40af` | 主按钮按下态 |
| `--c-primary-soft` | `rgba(37, 99, 235, 0.075)` | 选中项底色、轻胶囊标签、活跃页签背景 |
| `--c-primary-ring` | `rgba(37, 99, 235, 0.16)` | 输入框/可聚焦控件键盘与焦点光环 |
| `--c-primary-border-hover` | `rgba(37, 99, 235, 0.28)` | 可交互卡片悬停时主色边框高亮 |
| `--c-bg-body` | `#fafbfc` | 纯净冰白主画布（去灰调，与纯白卡片形成轻盈分层） |
| `--c-bg-elevated` | `#ffffff` | 一级卡片、表格容器、抽屉、弹窗、侧栏底色 |
| `--c-bg-subtle` | `#f5f7fa` | 次级分组、悬停背景、未激活 Tab 背景、禁用态填充 |
| `--c-bg-muted` | `#edf0f5` | 按下/分隔槽背景、进度条轨道 |
| `--c-table-head-bg` | `rgba(15, 23, 42, 0.018)` | 轻透表头底色（避免实心灰块压迫感） |
| `--c-border` | `rgba(15, 23, 42, 0.075)` | 通透半透明 1px 轮廓分割线 |
| `--c-border-subtle` | `rgba(15, 23, 42, 0.048)` | 内部次级发际线 |
| `--c-border-strong` | `rgba(15, 23, 42, 0.14)` | 表单边框、悬停态强调边框 |
| `--c-text` | `#0f172a` | 一级正文、标题、KPI 数值 |
| `--c-text-secondary` | `#475569` | 次级标签、表头、导航文案 |
| `--c-text-tertiary` | `#8492a6` | 辅助说明、时间戳、占位符（禁止低于 12px 弱对比灰） |
| `--c-glass-bg` | `rgba(255, 255, 255, 0.84)` | 顶栏 `.app-header` 与悬浮条毛玻璃底色 |
| `--c-glass-border` | `rgba(15, 23, 42, 0.07)` | 毛玻璃区域边框 |
| `--c-sider-bg` | `#ffffff` | 侧边栏表面底色 |
| `--c-sider-border` | `rgba(15, 23, 42, 0.07)` | 侧边栏右分割线 |
| `--c-bezel` | `#14161b` | 设备镜像外壳物理深色框（禁止使用 `#000000`） |

#### 深色主题（Dark · 深空澄蓝）

| Token | 色值 | 语义与用途 |
| :--- | :--- | :--- |
| `--c-primary` | `#5b8cff` | 深色模式清澈澄蓝主色 |
| `--c-primary-hover` | `#7aa2ff` | 悬停态提亮 |
| `--c-primary-active` | `#3b72f6` | 按下态 |
| `--c-primary-soft` | `rgba(91, 140, 255, 0.13)` | 选中项底色、活跃页签背景 |
| `--c-primary-ring` | `rgba(91, 140, 255, 0.24)` | 焦点光环 |
| `--c-primary-border-hover` | `rgba(91, 140, 255, 0.42)` | 悬停态主色边框高亮 |
| `--c-bg-body` | `#090a0f` | 全局深色主画布（深蓝墨，非纯黑） |
| `--c-bg-elevated` | `#11131a` | 一级卡片、表格容器、弹窗表面 |
| `--c-bg-subtle` | `#171a24` | 次级槽、悬停/禁用背景 |
| `--c-bg-muted` | `#202534` | 分隔槽、进度条轨道 |
| `--c-table-head-bg` | `rgba(255, 255, 255, 0.024)` | 轻透深色表头底色 |
| `--c-border` | `rgba(255, 255, 255, 0.08)` | 通透 1px 轮廓线 |
| `--c-border-subtle` | `rgba(255, 255, 255, 0.048)` | 内部次级发际线 |
| `--c-border-strong` | `rgba(255, 255, 255, 0.15)` | 悬停态边框、默认输入轮廓 |
| `--c-text` | `#f4f6fb` | 一级文字 |
| `--c-text-secondary` | `#9aa3b2` | 次级文字 |
| `--c-text-tertiary` | `#6b7485` | 辅助说明与占位符 |
| `--c-glass-bg` | `rgba(17, 19, 26, 0.80)` | 深色顶栏与悬浮条毛玻璃底色 |
| `--c-glass-border` | `rgba(255, 255, 255, 0.08)` | 深色毛玻璃边框 |
| `--c-sider-bg` | `#0d0f15` | 深色侧边栏表面底色 |
| `--c-sider-border` | `rgba(255, 255, 255, 0.07)` | 深色侧边栏右分割线 |

#### 克制语义状态色（浅色 / 深色）

| 语义 | Light | Dark | Soft Tint |
| :--- | :--- | :--- | :--- |
| Success（通过/在线） | `#15805b` | `#34a87e` | `rgba(21, 128, 91, 0.10)` / `rgba(52, 168, 126, 0.15)` |
| Warning（忙碌/降级） | `#b96f1c` | `#d9943b` | `rgba(185, 111, 28, 0.10)` / `rgba(217, 148, 59, 0.15)` |
| Error（失败/异常） | `#b83232` | `#dc5a5a` | `rgba(184, 50, 50, 0.10)` / `rgba(220, 90, 90, 0.15)` |
| Info（进行中/WiFi） | `#1e6f9f` | `#4da3d4` | `rgba(30, 111, 159, 0.10)` / `rgba(77, 163, 212, 0.15)` |

### 2.2 四级表面深度（Elevation）契约

| 层级 | 适用对象 | 表面与阴影规则 |
| :--- | :--- | :--- |
| **L0 画布层** | `.app-content` 全局工作区底色 | `--c-bg-body`，无边框、无阴影 |
| **L1 静态面板层** | `.page-hero`、`.page-toolbar`、`.page-panel`、`.table-panel`、普通 `.ant-card` | `--c-bg-elevated` + `1px solid var(--c-border)` + 极轻环境托影 `--shadow-xs` |
| **L2 可交互卡片层** | `.kpi-card`、`.stat-card`、可点击快捷/聚合卡片 | 静止同 L1；Hover 时边框变为 `var(--c-primary-border-hover)`、阴影升至 `--shadow-sm`、`transform: translateY(-2px)` |
| **L3 悬浮与毛玻璃层** | `.app-header`、`Modal`、`Drawer`、命令面板、`Popover`、下拉浮层 | 顶栏采用 `--c-glass-bg` + `backdrop-filter: blur(12px) saturate(160%)`；浮层使用 `--shadow-lg` + `1px solid var(--c-border)`，弹窗遮罩带轻微 `backdrop-filter: blur(3px)` |

---

## 3. 排版、间距与圆角规范

### 3.1 字体族与数字对齐

- **正文字体（`--font-sans`）**：`'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`（与 [App.vue](file:///d:/csh/MyProject/ATP/frontend/src/App.vue) 的 AntD `fontFamily` 严格同步）。
- **等宽字体（`--font-mono`）**：`'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace`。
- **强约束**：
  - 所有 KPI 数值、耗时（ms/s）、版本号、用例编号、设备序列号、时间戳、URL 必须使用 `var(--font-mono)` 并开启 `font-variant-numeric: tabular-nums`（`.tabular-nums`）。
  - **离线可用字体策略**：优先加载 `frontend/public/fonts/` 下的本地 `woff2` 字体资源，无外网访问时自动安全回退系统字体，禁止请求外部 CDN。
  - **最小字号底线**：全站正文字号不低于 `12px`（清理历史 `9px`/`10px`/`11px` 微小字号标签，如旧 `.brand-tag` / `.search-kbd` 统一保持可读比例）。

### 3.2 4px 间距格栅与圆角层级

- **间距变量**：`--space-1: 4px`、`--space-2: 8px`、`--space-3: 12px`、`--space-4: 16px`、`--space-5: 24px`、`--space-6: 32px`。
- **圆角层级**：
  - `--radius-xs: 4px`：Tag、角标、内联微控件
  - `--radius-sm: 6px`：小型按钮、表格内操作、侧栏菜单项
  - `--radius-md: 8px`：标准按钮、输入框、选择器、默认卡片、Modal/Drawer 默认圆角（AntD `token.borderRadius: 8`）
  - `--radius-lg: 12px`：页面主面板（`.page-panel` / `.table-panel`）、`.page-hero`、命令面板容器
  - `--radius-full: 9999px`：胶囊头像、状态点、徽标

---

## 4. 统一动效与切换规范（Motion & Transition Choreography）

### 4.1 全局 Motion Token（写入 `frontend/src/styles/theme.css`）

```css
:root {
  --duration-instant: 100ms;
  --duration-fast: 150ms;
  --duration-base: 220ms;
  --duration-slow: 300ms;

  --ease-standard: cubic-bezier(0.2, 0, 0, 1);
  --ease-spring: cubic-bezier(0.22, 1, 0.36, 1);
  --ease-exit: cubic-bezier(0.4, 0, 1, 1);
}
```

### 4.2 六大统一切换模式规范

1. **主路由切换（[MainLayout.vue](file:///d:/csh/MyProject/ATP/frontend/src/layouts/MainLayout.vue)）**
   - 使用 Vue `<RouterView v-slot="{ Component, route }">` 配合 `<Transition name="atp-page" mode="out-in">` 包裹内部组件，保留 `:key="projectContextKey + ':' + routeTransitionKey"`。
   - **进入**：`200ms var(--ease-spring)`，`opacity: 0 -> 1` 与 `transform: translateY(6px) -> translateY(0)`。
   - **离开**：`120ms var(--ease-exit)`，`opacity: 1 -> 0` 与 `transform: translateY(0) -> translateY(-4px)`。
   - **同 TabbedHub 内切换约束**：当多个子路由共享同一个 `TabbedHubLayout` 时，由外层 `MainLayout` 识别同一 `hubId` 保持父布局不重播整页进入动画，避免顶栏 TabBar 重复闪烁。

2. **Hub 顶栏滑块指示器与方向感知内容切换（[TabbedHubLayout.vue](file:///d:/csh/MyProject/ATP/frontend/src/layouts/TabbedHubLayout.vue)）**
   - `.hub-tabbar` 内新增随活跃按钮定位的**平滑滑动胶囊/底线指示器**（通过 `offsetLeft` / `offsetWidth` 计算并使用 `transform: translate3d(...)` + `width` 过渡 `220ms var(--ease-spring)`）。
   - 子 `<RouterView />` 依据前后 Tab 索引自动切换 `atp-tab-next`（右入左出 `10px`）或 `atp-tab-prev`（左入右出 `10px`）过渡动画，时长 `200ms var(--ease-spring)`。

3. **懒加载路由顶部进度条（`RouteProgressBar.vue` + [router/index.ts](file:///d:/csh/MyProject/ATP/frontend/src/router/index.ts)）**
   - 全局固定顶部 `2px` 进度条（`z-index: 2000`，主色 `--c-primary`）。
   - **防闪烁阈值**：路由跳转超过 `80ms` 仍未解析完异步 chunk 时才显示并缓慢推进至 `85%`；`afterEach` / `onError` 立即推进至 `100%` 并 `180ms` 淡出复位。快速本地切换不闪现。

4. **深浅色主题平滑切换（[theme.ts](file:///d:/csh/MyProject/ATP/frontend/src/stores/theme.ts)）**
   - 切换主题时优先检测 `document.startViewTransition`：以触发按钮坐标（或视口右上角）为圆心做 `320ms var(--ease-spring)` 圆形扩散动画（`clip-path: circle(...)`），从视觉上消除 AntD token 与 CSS 变量不同步导致的跳闪。
   - 若用户启用 `prefers-reduced-motion: reduce` 或浏览器不支持 `startViewTransition`，自动退化为直接切换。

5. **侧栏折叠与菜单指示条（[MainLayout.vue](file:///d:/csh/MyProject/ATP/frontend/src/layouts/MainLayout.vue)）**
   - 侧栏展开/收起采用统一的 `220ms var(--ease-spring)`；`.brand-text` 与 `.sider-footer` 使用平滑 `opacity` + `transform` 过渡替代生硬显隐跳变。
   - 选中菜单项（`.ant-menu-item-selected`）增加左侧 `3px` 圆角主色指示条（`inset 3px 0 0 var(--c-primary)` 或伪元素滑出）。

6. **高频微交互契约**
   - **按钮触觉**：`.ant-btn:not(:disabled):active { transform: scale(0.98); }`，过渡时长 `var(--duration-fast)`。
   - **交互卡片**：`.kpi-card` / `.stat-card` / `.aggregate-report-card` 悬停轻微上浮 `-2px` + `--shadow-sm`，内部 `.kpi-icon` 柔和放大 `scale(1.04)`。
   - **状态呼吸点**：`.live-dot` 与 `.status-dot-ready` 仅在活跃运行/在线状态启用克制的 `2.2s ease-in-out infinite` 透明度与微缩放呼吸动效，离线/报错状态保持静止。
   - **浮层遮罩**：全局 `.ant-modal-mask` 与 `.ant-drawer-mask` 添加轻量 `backdrop-filter: blur(3px)`，提升主次景深。

### 4.3 性能与无障碍红线

- **合成层属性优先**：常规交互动画严格使用 `transform` 与 `opacity`；禁止对大面积列表、全页容器动画 `width`/`height`/`top`/`left`。
- **尊重减弱动态偏好**：必须在 [theme.css](file:///d:/csh/MyProject/ATP/frontend/src/styles/theme.css) 全局声明：

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

---

## 5. Ant Design Vue 4 组件主题配置规范（`App.vue`）

在 [App.vue](file:///d:/csh/MyProject/ATP/frontend/src/App.vue) 的 `ConfigProvider` 中统一收口基础 `token` 与 `components` 覆写，替代零散的 CSS `!important` 魔改：

- **全局 `token`**：
  - `colorPrimary`: `#2563eb`（light）/ `#5b8cff`（dark）
  - `colorBgLayout`: `#fafbfc` / `#090a0f`
  - `colorBgContainer`: `#ffffff` / `#11131a`
  - `colorBgElevated`: `#ffffff` / `#161923`
  - `colorBorder`: `rgba(15, 23, 42, 0.09)` / `rgba(255, 255, 255, 0.08)`
  - `colorBorderSecondary`: `rgba(15, 23, 42, 0.055)` / `rgba(255, 255, 255, 0.05)`
  - `borderRadius`: `8`、`borderRadiusSM`: `6`、`borderRadiusLG`: `12`
  - `motionDurationFast`: `'0.15s'`、`motionDurationMid`: `'0.22s'`、`motionDurationSlow`: `'0.30s'`
- **组件级 `components` 定制要点（兼容 Ant Design Vue 4.2 类型契约）**：
  - `Card`：`borderRadiusLG: 12`、`paddingLG: 18`
  - `Table`：`borderRadius: 12`、`colorFillAlter` 同步 `--c-table-head-bg`、`controlItemBgHover` 同步柔和悬停底色
  - `Modal` / `Drawer`：`borderRadiusLG: 12`、柔和边界与遮罩色
  - `Tabs` / `Segmented`：统一 `colorPrimary` 与 `borderRadius: 8` 胶囊圆角
  - `Button` / `Input` / `Select`：`borderRadius: 6`、`controlHeight: 32`
  - `Menu`：`radiusItem: 6`、`radiusSubMenuItem: 6` 与选中主色高亮

---

## 6. 工程约束与反模式清单

- **禁止硬编码颜色**：新代码与改造文件中禁止出现 `#000000`、`#1677FF`、`#1890FF`、`#52C41A`、`#FF4D4F`、`#722ED1` 等硬编码色值，一律使用 `--c-*` CSS 变量或主题 `token`。
- **禁止碎片化 `transition`**：新增样式必须引用 `--duration-fast / --duration-base / --duration-slow` 与 `--ease-spring / --ease-standard`，禁止再写裸写 `transition: all 0.2s ease`。
- **禁止使用 Emoji 充当 UI 图标**：提示、状态徽标、空状态统一使用 `@ant-design/icons-vue` 或单色 SVG 图标。
- **禁止在高频视图硬编码 `calc(100vh - xxx)`**：延续主壳层 flex 弹性高度管理，避免双滚动条。
- **兼容自动化与单元测试**：所有过渡组件与新特性必须在 jsdom（Vitest）及 Playwright 环境下安全运行，对 `window.matchMedia`、`ResizeObserver`、`document.startViewTransition` 均需做存在性兜底。

---

## 7. 分阶段改造计划与验收标准

### 阶段一：主题底座与统一动效基础设施（优先落地）
- **涉及文件**：`theme.css`、`App.vue`、`stores/theme.ts`、`router/index.ts`、`RouteProgressBar.vue`（新增）、`MainLayout.vue`、`TabbedHubLayout.vue`。
- **完成标准**：
  - 双主题色阶、4 级深度阴影、Motion Token 全部生效，顶栏呈现真实通透毛玻璃效果。
  - 主路由、Hub 子页签（带滑动指示器）、主题切换、侧栏折叠均平滑过渡且无闪白/跳动。
  - 异步路由加载超 80ms 自动出现顶部细进度条。

### 阶段二：页面外壳、卡片质感与浮层统一升级
- **涉及文件**：`page-shell.css`、`App.vue`（补全 AntD `components` 映射）、命令面板 `⌘K` 与常用通用组件（`ModuleTree.vue`、`BatchOperationBar.vue` 等）。
- **完成标准**：
  - `.page-hero`、`.page-toolbar`、`.kpi-card`、`.stat-card`、`.table-panel` 层次清晰，交互卡片具有跟手的微抬升与边框高亮反馈。
  - `Modal` / `Drawer` / `Dropdown` / `Popover` 统一圆角、微阴影与半透明毛玻璃遮罩。

### 阶段三：高频核心页面视觉与骨架屏打磨（按需推进）
- **涉及页面**：`DashboardView.vue`、`CaseList.vue` 及四大工作台（接口 / App / Web UI / 性能压测）。
- **完成标准**：
  - 首次加载以轻量骨架屏替代突然跳变；列表与工作台交互状态（选中条、执行呼吸点、卡片切换）完全遵循本文档规范。

### 统一验收门禁
1. `frontend` 目录执行 `npm run type-check`（`vue-tsc --noEmit`）通过。
2. `frontend` 目录执行 `npm run build`（`vite build`）通过。
3. `frontend` 目录执行 `npm run test`（Vitest 单元测试）全部通过。
4. 浅色 / 深色双主题下人工或浏览器抽检：主导航切换、Hub 子页签切换、主题切换、`⌘K` 搜索框、弹窗/抽屉开关无样式错位或卡顿闪烁。
