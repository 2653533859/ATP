# ATP 自动化测试平台 UI 视觉与动效主题规范（Vercel Geist 双主题）

[DESIGN.md](../DESIGN.md) 提供视觉基准。ATP 将中性色用于布局层次，将蓝色语义变量用于操作和数据。工作台按钮使用应用控件圆角，正文优先使用 Geist，技术字段使用 `--font-mono`。`.graphite-page` 是现有布局类名。

## 1. 设计目标

测试人员打开统计看板后，应能直接定位失败执行、待审批用例和最近执行记录。用排版和分隔线组织内容，保留项目、类型与时间范围选择。蓝色用于链接、主操作和数据曲线，红色用于失败与错误。状态同时提供文字，不能只靠颜色区分。

- 页面主体与顶栏共用不透明背景。导航采用浅灰或炭灰底色，选中项通过中性背景和字重标记。
- 首屏展示今日执行、今日失败、待审批和通过率。总用例数、筛选窗口内执行总数以及近 7 日执行放在最近执行表下方。
- 最近执行按行对齐编号、用例、结果、耗时和时间。允许长用例名换行，窄屏每条记录分两行。保留详情键盘入口。
- 图表保留自定义顺序、懒加载和导出。管理员和工程师可见服务区，测试员的图表使用完整宽度。数据不可用时用占位符和文字说明区分真实零值。

### 核心业务页

用例管理、执行记录、执行详情、测试报告和接口测试工作台共用 `.graphite-page` 与 `.view-heading`。页面在 `page-shell.css` 中统一定义数据表、状态圆点和指标栏，模块自己的筛选逻辑与布局留在对应视图。

- 用例管理按目录、分类和筛选分层。用例名称是首要入口，类型与请求方法放在第二行。未执行、稳定和不稳定三种情况分别显示。
- 执行记录区分查询结果总量与当前页状态计数。执行详情在有错误时展示摘要和异常步骤，保留导出和排查操作。
- 测试报告并列显示质量评分、执行量、覆盖率和通过率。趋势图旁保留评分依据，窄屏下将其移到图表下方。
- API 工作台只保留一组模式切换按钮。请求和响应根据编辑区可用宽度并排或上下排列。切换模式时保留当前请求草稿。
- 业务表格在窄屏内独立横向滚动，避免固定操作列遮住内容。宽度不超过 680px 的指标区每行显示两个指标。

### APP 与 Web UI 自动化

- 工作台进入项目后，先展示用例及运行条件。列表用“用例已就绪”说明可执行内容已配置，设备可用性和录制服务状态单独显示。设备池按需展开，保留用户的展开偏好。
- 两端的用例抽屉使用同一套步骤列表，默认分栏，可切换为连续编辑。窄屏按列表、参数的顺序排列。拖动或移动步骤时按内部键维持选择，新增和复制后定位到新步骤。
- 新建低代码用例时，退出前可暂存已修改的步骤。设备离线不影响手动编辑。录制、脚本和执行设置继续由各端的编辑器管理。
- 从工作台使用“保存并运行”时，Web 打开环境确认，Android 在释放编辑租约后检查原设备和新保存的用例。条件不满足时保留保存结果并提示原因，不自动改选目标。

## 2. 主题色与表面

底层设计 Token 以根目录 [DESIGN.md](../DESIGN.md) 与 [design-tokens.css](../frontend/src/styles/design-tokens.css)（`--ds-*`）为基准，语义变量由 [theme.css](../frontend/src/styles/theme.css) 映射，Ant Design Vue 在 [App.vue](../frontend/src/App.vue) 同步，图表由 [chartTheme.ts](../frontend/src/utils/chartTheme.ts) 注册。更新配色时需同时检查这几个入口。

| 用途 | 浅色 | 深色 |
| --- | --- | --- |
| 画布底色 | `#fafafa` | `#0a0a0a` |
| 卡片与顶栏 | `#ffffff` | `#141414` |
| 侧栏 | `#fafafa` | `#0f0f0f` |
| 选中菜单项 | `#ebebeb` | `#262626` |
| 正文 | `#171717` | `#ededed` |
| 次要信息 | `#4d4d4d` | `#a1a1a1` |
| 分隔线 | `#ebebeb` | `#2a2a2a` |
| 文本强调 | `#0761d1` | `#52a8ff` |
| 白字实心主按钮 | `#0761d1` | `#0761d1` |
| 成功 | `#16794f` | `#46c88a` |
| 警告 | `#ab570a` | `#f5a623` |
| 错误 | `#c50000` | `#ff6166` |

深色模式的白字按钮使用独立的实心背景和悬停、按下色。表格与常驻面板使用分隔线，弹窗、抽屉、命令面板和下拉层可使用阴影。避免在面板内重复嵌套装饰性卡片。

## 3. 排版、间距与圆角规范

### 3.1 字体族与数字对齐

- **正文字体（`--font-sans`）**：`'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`（与 [App.vue](../frontend/src/App.vue) 的 AntD `fontFamily` 严格同步）。
- **等宽字体（`--font-mono`）**：`'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace`。
- **强约束**：
  - KPI 数值启用等宽数字。耗时（ms/s）、版本号、用例编号、设备序列号、时间戳、URL 必须使用 `var(--font-mono)` 并开启 `font-variant-numeric: tabular-nums`（`.tabular-nums`）。
  - **离线可用字体策略**：优先加载 `frontend/public/fonts/` 下的本地 `woff2` 字体资源，无外网访问时自动安全回退系统字体，禁止请求外部 CDN。
  - **最小字号底线**：全站正文字号不低于 `12px`（清理历史 `9px`/`10px`/`11px` 微小字号标签，如旧 `.brand-tag` / `.search-kbd` 统一保持可读比例）。

### 3.2 4px 间距格栅与圆角层级

- **间距变量**：`--space-1: 4px`、`--space-2: 8px`、`--space-3: 12px`、`--space-4: 16px`、`--space-5: 24px`、`--space-6: 32px`。
- **圆角层级**：
  - `--radius-xs: 4px`：Tag、角标、内联微控件
  - `--radius-sm: 5px`：小型按钮、表格内操作、侧栏菜单项
  - `--radius-md: 6px`：标准按钮、输入框、选择器
  - `--radius-lg: 8px`：页面主面板（`.page-panel` / `.table-panel`）、`.page-hero`、命令面板容器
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

1. **主路由切换（[MainLayout.vue](../frontend/src/layouts/MainLayout.vue)）**
   - 使用 Vue `<RouterView v-slot="{ Component, route }">` 配合 `<Transition name="atp-page" mode="out-in">` 包裹内部组件，保留 `:key="projectContextKey + ':' + routeTransitionKey"`。
   - **进入**：`200ms var(--ease-spring)`，`opacity: 0 -> 1` 与 `transform: translateY(6px) -> translateY(0)`。
   - **离开**：`120ms var(--ease-exit)`，`opacity: 1 -> 0` 与 `transform: translateY(0) -> translateY(-4px)`。
   - **同 TabbedHub 内切换约束**：当多个子路由共享同一个 `TabbedHubLayout` 时，由外层 `MainLayout` 识别同一 `hubId` 保持父布局不重播整页进入动画，避免顶栏 TabBar 重复闪烁。

2. **Hub 顶栏滑块指示器与方向感知内容切换（[TabbedHubLayout.vue](../frontend/src/layouts/TabbedHubLayout.vue)）**
   - `.hub-tabbar` 内新增随活跃按钮定位的**平滑滑动胶囊/底线指示器**（通过 `offsetLeft` / `offsetWidth` 计算并使用 `transform: translate3d(...)` + `width` 过渡 `220ms var(--ease-spring)`）。
   - 子 `<RouterView />` 依据前后 Tab 索引自动切换 `atp-tab-next`（右入左出 `10px`）或 `atp-tab-prev`（左入右出 `10px`）过渡动画，时长 `200ms var(--ease-spring)`。

3. **懒加载路由顶部进度条（`RouteProgressBar.vue` + [router/index.ts](../frontend/src/router/index.ts)）**
   - 全局固定顶部 `2px` 进度条（`z-index: 2000`，主色 `--c-primary`）。
   - **防闪烁阈值**：路由跳转超过 `80ms` 仍未解析完异步 chunk 时才显示并缓慢推进至 `85%`；`afterEach` / `onError` 立即推进至 `100%` 并 `180ms` 淡出复位。快速本地切换不闪现。

4. **深浅色主题平滑切换（[theme.ts](../frontend/src/stores/theme.ts)）**
   - 切换主题时优先检测 `document.startViewTransition`：以触发按钮坐标（或视口右上角）为圆心做 `320ms var(--ease-spring)` 圆形扩散动画（`clip-path: circle(...)`），从视觉上消除 AntD token 与 CSS 变量不同步导致的跳闪。
   - 若用户启用 `prefers-reduced-motion: reduce` 或浏览器不支持 `startViewTransition`，自动退化为直接切换。

5. **侧栏折叠与菜单选中态（[MainLayout.vue](../frontend/src/layouts/MainLayout.vue)）**
   - 侧栏展开/收起采用统一的 `220ms var(--ease-spring)`；`.brand-text` 与 `.sider-footer` 使用平滑 `opacity` + `transform` 过渡替代生硬显隐跳变。
   - 选中菜单项使用 `--c-sider-active-bg` 配合 `--c-sider-text-active`，保留可见的键盘焦点。

6. **高频微交互契约**
   - 主按钮用颜色区分悬停和按下状态，通用统计卡悬停只改变边框或底色。避免缩放图标和移动卡片。
   - **状态呼吸点**：`.live-dot` 与 `.status-dot-ready` 仅在活跃运行/在线状态启用克制的 `2.2s ease-in-out infinite` 透明度与微缩放呼吸动效，离线/报错状态保持静止。
   - **浮层遮罩**：全局 `.ant-modal-mask` 与 `.ant-drawer-mask` 添加轻量 `backdrop-filter: blur(3px)`，提升主次景深。

### 4.3 性能与无障碍红线

- **合成层属性优先**：常规交互动画严格使用 `transform` 与 `opacity`；禁止对大面积列表、全页容器动画 `width`/`height`/`top`/`left`。
- **尊重减弱动态偏好**：必须在 [theme.css](../frontend/src/styles/theme.css) 全局声明：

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

在 [App.vue](../frontend/src/App.vue) 的 `ConfigProvider` 中统一收口基础 `token` 与 `components` 覆写，替代零散的 CSS `!important` 魔改：

- 全局圆角依次为 4、6、8px，默认控件高度为 32px。侧栏菜单选中颜色与正文区的链接颜色分别管理。
- Card、Table、Modal 和 Drawer 使用统一边框和表面色。表头使用 `--c-table-head-bg`，行悬停用轻量的中性底色。
- 白字主按钮在深色模式下需检查默认、悬停和按下三种状态的对比度。

## 6. 工程约束与反模式清单

- **禁止硬编码颜色**：新代码与改造文件中禁止出现 `#000000`、`#1677FF`、`#1890FF`、`#52C41A`、`#FF4D4F`、`#722ED1` 等硬编码色值，一律使用 `--c-*` CSS 变量或主题 `token`。
- **禁止碎片化 `transition`**：新增样式必须引用 `--duration-fast / --duration-base / --duration-slow` 与 `--ease-spring / --ease-standard`，禁止再写裸写 `transition: all 0.2s ease`。
- **禁止使用 Emoji 充当 UI 图标**：提示、状态徽标、空状态统一使用 `@ant-design/icons-vue` 或单色 SVG 图标。
- **禁止在高频视图硬编码 `calc(100vh - xxx)`**：延续主壳层 flex 弹性高度管理，避免双滚动条。
- **兼容自动化与单元测试**：所有过渡组件与新特性必须在 jsdom（Vitest）及 Playwright 环境下安全运行，对 `window.matchMedia`、`ResizeObserver`、`document.startViewTransition` 均需做存在性兜底。

---

## 7. 验收

检查明暗模式下的导航折叠、项目选择、看板指标、列表跳转、服务权限、图表排序和导出。至少覆盖窄屏与桌面布局，确认长名称和英文筛选项可读、无页面级横向滚动。

### App 与 Web 用例编排

- 分栏模式在左侧展示步骤顺序和试跑状态，右侧编辑选中步骤。窄屏改为上下布局。连续编辑可按顺序展开所有步骤。
- 通过多选复制或删除步骤。撤销和重做仅针对本次打开抽屉后的步骤变更。焦点位于输入框时保留原生编辑快捷键。
- 低代码编辑自动暂存名称、模块和最多 300 个步骤，范围为当前浏览器标签页。按账号、项目、平台、用例和录制记录隔离，七天后或用例版本变化后失效。输入值和敏感参数需重新填写。手动暂存到录制历史是独立操作。
- Web 试跑使用独立浏览器会话，按顺序实际操作目标页面。相对地址需要完整的起始网址，未解析变量要先替换。单步等待支持 100 至 30000 毫秒。试跑操作不会写入录制步骤，空闲 5 分钟后自动释放会话。开始新录制前先结束调试。若释放失败，可再次点击「结束调试」。录制时可以追加文本和元素可见断言。
- Android 在设备租约有效后可录制、单步试跑或从选中步骤试跑。无设备时仍可编辑。验收需检查租约失效、失败定位、跳过禁用步骤和退出释放设备。

### 统一验收门禁
1. `frontend` 目录执行 `npm run type-check`（`vue-tsc --noEmit`）通过。
2. `frontend` 目录执行 `npm run build`（`vite build`）通过。
3. `frontend` 目录执行 `npm run test`（Vitest 单元测试）全部通过。
4. 浅色 / 深色双主题下人工或浏览器抽检：主导航切换、Hub 子页签切换、主题切换、`⌘K` 搜索框、弹窗/抽屉开关无样式错位或卡顿闪烁。
