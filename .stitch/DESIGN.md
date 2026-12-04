---
name: ATP Automation Platform (Calibrated)
colors:
  background: '#f8f9fa'
  on-background: '#18181b'
  surface: '#ffffff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f8f9fa'
  surface-container: '#f3f4f6'
  surface-container-high: '#e4e6eb'
  surface-container-highest: '#d4d7de'
  surface-dim: '#e4e6eb'
  surface-bright: '#ffffff'
  surface-variant: '#f3f4f6'
  on-surface: '#18181b'
  on-surface-variant: '#52525b'
  inverse-surface: '#16181d'
  inverse-on-surface: '#f4f4f5'
  outline: '#cbd0d8'
  outline-variant: '#e4e6eb'
  primary: '#2d5fbf'
  on-primary: '#ffffff'
  primary-container: '#eaf0fb'
  on-primary-container: '#1f448a'
  inverse-primary: '#5b87d9'
  secondary: '#52525b'
  on-secondary: '#ffffff'
  secondary-container: '#f3f4f6'
  on-secondary-container: '#18181b'
  tertiary: '#1e6f9f'
  on-tertiary: '#ffffff'
  tertiary-container: '#e6f2f8'
  on-tertiary-container: '#164e70'
  error: '#b83232'
  on-error: '#ffffff'
  error-container: '#fbeaea'
  on-error-container: '#7f1d1d'
  success: '#15805b'
  warning: '#b96f1c'
  info: '#1e6f9f'
typography:
  stat-lg:
    fontFamily: "'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: '-0.02em'
  page-title:
    fontFamily: "'Geist', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 26px
    letterSpacing: '-0.02em'
  section-heading:
    fontFamily: "'Geist', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: 15px
    fontWeight: '600'
    lineHeight: 22px
    letterSpacing: '-0.01em'
  body-base:
    fontFamily: "'Geist', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 22px
    letterSpacing: '0'
  body-bold:
    fontFamily: "'Geist', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: 14px
    fontWeight: '600'
    lineHeight: 22px
    letterSpacing: '0'
  caption-meta:
    fontFamily: "'Geist', 'PingFang SC', 'Microsoft YaHei', sans-serif"
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: '0'
rounded:
  xs: 4px
  sm: 6px
  DEFAULT: 6px
  md: 8px
  lg: 12px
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
  pagePaddingDesktop: 16px
---

# Design System: ATP Automation Platform (Calibrated)

> Optimized target specification derived from the codebase baseline ([DESIGN.baseline.md](DESIGN.baseline.md)) using **taste-design** calibration rules for Vue 3 + Ant Design Vue 4.2 + ECharts 6.

## 1. Visual Theme & Atmosphere

ATP is a precision test-engineering workbench crafted with a **cockpit-dense (7/10), structured asymmetric (5/10 variance), and fluid-restrained (4/10 motion)** visual personality. The interface evokes an uncluttered aerospace instrument panel: neutral Graphite Mist daylight surfaces (`#F8F9FA`) paired with Crisp Paper panels (`#FFFFFF`) in light mode, and Zinc Slate Graphite (`#0F1115` / `#16181D`) in dark mode, with **zero decorative gradients, zero colored outer glows, and zero pure black (`#000000`)**.

Information hierarchy relies on crisp `1px` structural hairline borders, calibrated neutral tonal steps, and **one disciplined Cobalt Slate accent (`#2D5FBF`, saturation 62%)** that guides focus exclusively to primary calls to action, active navigation, and live device-control states. Dense split-pane studios allow QA engineers to run tests, inspect UI hierarchies, and monitor real Android devices without modal interruption.

## 2. Color Palette & Roles

**Strict Palette Constraints:**
- **Single Brand Accent Rule:** Maximum **1** interactive brand accent (`#2D5FBF` light / `#5B87D9` dark), strictly calibrated below `80%` HSL saturation (`62%`). All legacy saturated blues (`#1677FF`, `#1890FF`), violet/purple accents (`#722ED1`, `#667EEA`), and `rgba` neon glows are retired.
- **Unified Zinc Neutral System:** Consolidates `theme.css` (Neutral Gray) and `chartTheme.ts` (Slate) onto a single Zinc-tinted neutral scale so tables, cards, and ECharts axes share identical tonal temperature.
- **No Pure Black:** Replace `#000` / `#000000` in phone bezels, dark viewports, and shadows with Deep Obsidian Zinc (`#14161B`).

### Primary Foundation (Light / Dark)
- **Graphite Mist Canvas (`#F8F9FA` light / `#0F1115` dark)** — Root application viewport and workspace canvas behind panels.
- **Crisp Pure Surface (`#FFFFFF` light / `#16181D` dark)** — Elevated cards, table bodies, forms, drawers, and sidebars.
- **Cool Zinc Subtle (`#F3F4F6` light / `#1C1F26` dark)** — Nested group headers, table column headers, toolbar pills, and inactive tabs.
- **Pressed Zinc Muted (`#E4E6EB` light / `#262932` dark)** — Secondary hover fills and structural `1px` panel dividers (`--c-border`).
- **Focused Chrome Border (`#CBD0D8` light / `#383D4A` dark)** — Interactive border hover and default form input outline (`--c-border-strong`).
- **Deep Obsidian Frame (`#14161B`)** — Physical bezel shell for live Android/Web mirror viewports (replaces `#000000`).

### Accent & Interactive (Singular Accent)
- **Steel Cobalt Accent (`#2D5FBF` light / `#5B87D9` dark, saturation 62%)** — Sole primary CTA fill, active sidebar text/indicator, active tab edge, and input focus rings.
- **Deep Cobalt Hover (`#244E9E` light / `#759BE0` dark)** — Primary button hover state (`#1F448A` / `#2D5FBF` on active press).
- **Cobalt Whisper Tint (`rgba(45, 95, 191, 0.08)` light / `rgba(91, 135, 217, 0.14)` dark)** — Selected table/list row background, active navigation item fill, and soft badge surface.

### Typography & Text Hierarchy
- **Zinc Charcoal Ink (`#18181B` light / `#F4F4F5` dark)** — Primary titles, form values, active labels, KPI numerals.
- **Muted Zinc Ash (`#52525B` light / `#A1A1AA` dark)** — Form labels above inputs, table headers, secondary metadata, navigation categories.
- **Subtle Steel Hint (`#71717A` light / `#71717A` dark)** — Helper captions, timestamps, disabled labels, placeholders (retires low-contrast `#999` / `#888` / `#9CA3AF` on light subtle backgrounds).

### Semantic Status Colors (Strictly Non-Brand, Desaturated < 75%)
- **Restrained Pass Emerald (`#15805B` light / `#34A87E` dark; soft `rgba(21, 128, 91, 0.10)`)** — Online devices, passed assertions, healthy services. Consolidates `#059669`, `#10B981`, `#159A6B`, `#52C41A`, `#389E0D`.
- **Muted Caution Amber (`#B96F1C` light / `#D9943B` dark; soft `rgba(185, 111, 28, 0.10)`)** — Busy/leased devices, degraded nodes, missing scripts. Consolidates `#D97706`, `#FAAD14`, `#FA8C16`.
- **Clinical Crimson Alert (`#B83232` light / `#DC5A5A` dark; soft `rgba(184, 50, 50, 0.10)`)** — Execution failures, validation errors, destructive confirms. Consolidates `#DC2626`, `#FF4D4F`, `#FFF2F0`.
- **Steel Teal Info (`#1E6F9F` light / `#4DA3D4` dark; soft `rgba(30, 111, 159, 0.10)`)** — WiFi transport badges, queued/running task markers.

## 3. Typography Rules

**Strict Font Governance:**
- **Banned Fonts:** `Inter` (explicitly banned across all stylesheets and tokens), `Roboto`, generic serifs (`Times New Roman`, `Georgia`, `Garamond`), bare `monospace` fallbacks, and undefined `var(--font-sans)`.
- **Unified CSS Variables (`theme.css` + `App.vue` ConfigProvider synced):**
  - `--font-sans`: `'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif` (served consistently across AntD tokens and custom styles).
  - `--font-mono`: `'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace` (**mandatory for every numeric telemetry figure, metric counter, case code, timestamp, resolution, and URL** in `density > 7` workbenches with `font-variant-numeric: tabular-nums`).

### Standardized 5-Tier Hierarchy (Eliminates `9px / 10px / 11.5px / 12.5px / 13.5px` Fragmentation)
| Role | Token / Usage | Font Family | Size | Weight | Line Height | Tracking |
|:---|:---|:---|:---|:---|:---|:---|
| **Numeric Telemetry (`stat-lg`)** | KPI cards, dashboard stats | `--font-mono` | `24px` (`1.5rem`) | `600` | `28px` (`1.17`) | `-0.02em` |
| **Page Title (`page-title`)** | `.page-title`, view headers | `--font-sans` | `20px` (`1.25rem`) | `600` | `26px` (`1.3`) | `-0.02em` |
| **Section / Panel Heading** | Card titles, split-pane heads | `--font-sans` | `15px` (`0.9375rem`) | `600` | `22px` (`1.45`) | `-0.01em` |
| **Body & Controls (`body-base`)** | Paragraphs, tables, inputs, tabs | `--font-sans` | `14px` (`0.875rem`) | `400` / `500` | `22px` (`1.55`) | `0` |
| **Caption & Meta (`caption-meta`)** | Form labels, table `<th>`, tags, hints | `--font-sans` / `--font-mono` | `12px` (`0.75rem`) | `500` | `16px` (`1.35`) | `0` |

- **Minimum Legibility Floor:** Never render UI text smaller than **`12px`** (ban `9px` / `10px` micro-badges like `.brand-tag` and `.user-role`). Constrain prose descriptions (`empty-card-text`, alerts) to `max-width: 65ch`.

## 4. Component Stylings & Interaction States

### Buttons
- **Shape & Sizing:** Consistent `6px` corners (`--radius-sm`), `font-weight: 500`, desktop `32px` height (`26px` only for `size="small"` dense inline table actions; `44px` tap target below `768px`).
- **State Machine:**
  - **Primary (`#2D5FBF`, `#FFFFFF` text):** Hover shifts smoothly (`150ms`) to `#244E9E`; Active applies tactile push `transform: scale(0.98)`; Focus shows `0 0 0 2px #FFFFFF, 0 0 0 4px rgba(45, 95, 191, 0.35)` without neon blur; Disabled reduces fill opacity to `0.45` with `cursor: not-allowed`.
  - **Secondary / Default:** `#FFFFFF` fill with `1px solid #CBD0D8`; Hover tints fill to `#F3F4F6` and border to `#9EA5B1`; Active `scale(0.98)`.
  - **Ghost / Toolbar Icon Buttons:** Transparent surface at rest -> Hover `rgba(45, 95, 191, 0.08)` + ink `#2D5FBF`; Destructive (`danger`) stays outlined (`#B83232`) at rest and fills solid `#B83232` only on confirmation CTAs.

### Cards & High-Density Containers (Strict Separation of Interactive vs. Structural)
- **Corner Radius Contract:** Strictly 3 panel tiers: `6px` (`--radius-sm`) for controls/tags, `8px` (`--radius-md`) for cards/dialogs, `12px` (`--radius-lg`) for top-level workbench containers. Eliminate ad-hoc `2px / 7px / 10px / 16px`.
- **1. Static Structural Panels & Table Shells (High-Density):** Flat `#FFFFFF` fill, `1px solid #E4E6EB`, **zero drop shadow**; sub-sections separated by `1px solid #E4E6EB` dividers or `12px`–`16px` negative space rather than nested bordered boxes.
- **2. Interactive Navigation Cards (e.g., Dashboard Shortcuts):**
  - *Rest:* `#F3F4F6` or `#FFFFFF` surface, `1px solid #E4E6EB`, flat.
  - *Hover:* Border transitions (`150ms`) to `#2D5FBF`, background elevates to `#FFFFFF`, tinted shadow `0 2px 6px rgba(24, 24, 27, 0.05)`.
  - *Active:* Subtle tactile press `transform: translateY(1px)` / `scale(0.995)`.
- **3. Selectable List / Device / Case Rows:**
  - *Hover:* `#F3F4F6` fill.
  - *Selected:* `rgba(45, 95, 191, 0.08)` fill with `inset 3px 0 0 #2D5FBF` accent bar and `#2D5FBF` title ink (remove outer ring `box-shadow` hacks).
  - *Disabled / Offline Row:* `opacity: 0.65`, neutral grayscale indicator (never apply `.offline` dim styling to `'busy'` active devices).

### Inputs & Forms (Strict Vertical Field Contract)
- **Structure:** Label **strictly above** field (`12px` weight `500`, `#18181B`, required asterisk in `#B83232`, `6px` label gap); optional muted helper hint (`12px`, `#71717A`) or validation error (`12px`, `#B83232`) **inline directly below** input. Never use floating labels or inline bare `<input>` differing from AntD geometry.
- **Interactive States:**
  - *Rest:* `#FFFFFF` background, `1px solid #CBD0D8`, `6px` radius, `32px` standard height (`40px` in Auth/Setup).
  - *Hover:* Border darkens cleanly to `#9EA5B1`.
  - *Focus:* Border `#2D5FBF`, crisp ring `0 0 0 2px rgba(45, 95, 191, 0.16)` (`box-shadow` tint, zero browser outline jump).
  - *Error / Invalid:* Border `#B83232`, focus ring `0 0 0 2px rgba(184, 50, 50, 0.14)`, concise inline message below.
  - *Disabled / Read-only:* `#F3F4F6` background, `#71717A` text, `1px solid #E4E6EB`, `cursor: not-allowed`.

### Loaders, Empty States & Alerts
- **Loaders:** Use dimension-matched skeletal shimmer blocks (`#F3F4F6` -> `#E4E6EB` animated via GPU `opacity`) for KPI rows and tables; reserve `<a-spin>` strictly for inline live stream handshakes and active button loading states.
- **Empty States:** Composed layout with crisp monochrome vector icon (`32px`, `#71717A`), concise single-line cause (`14px`), and **at most one primary action button** (`max-width: 48ch`).
- **Error Reporting:** Prefer inline contextual banners (`1px solid`, `--c-error-soft` fill) beside the failing pane rather than transient toast-only notifications.

## 5. Layout Principles

- **Viewport Containment Without Fragile `calc(100vh)` Hacks:** Replace per-view `calc(100vh - 88px / 100px / 134px / 140px)` arithmetic with a single root flex shell (`min-height: 100dvh` on `MainLayout` -> `flex: 1; min-height: 0` into workbenches). This prevents double scrollbars when alert banners wrap or Windows display scaling runs at `125%`.
- **Grid-First Studio Splits:** Standardize workbench split columns on `268px minmax(0, 1fr)` (sidebar + main studio) and equal 4-column telemetry KPI grids (`repeat(4, minmax(0, 1fr))` with `12px` gutter). Never stack 3 equal marketing feature cards in new layouts.
- **Strict 4px/8px Whitespace Rhythm:** Use exclusively `--space-1` (`4px`), `--space-2` (`8px`), `--space-3` (`12px`), `--space-4` (`16px`), `--space-5` (`24px`), `--space-6` (`32px`) — deleting the duplicate `:root` block in `theme.css`.
- **Responsive Collapse (`< 768px` Mandatory Single Column):** All split studios, `.studio-grid`, `.app-workspace`, and multi-column KPI rows collapse to single-column vertical flow below `768px` with zero horizontal page scroll and `44px` minimum touch height on primary triggers.
- **Inline Stage Paradigm Over Nested Modals:** Keep interactive device/web capture stages embedded inline inside workbench tabs (`DeviceMirrorStage`, planned `WebRecorderStage`) and eliminate multi-layer Drawer-plus-Modal stacking (`AndroidCaseDrawer` secondary modals -> collapsible inline sections).

## 6. Motion & Micro-Interactions

- **Calibrated Spring Easing:** Standard transitions use `150ms cubic-bezier(0.22, 1, 0.36, 1)` (weighty spring deceleration, simulating `stiffness: 100, damping: 20` without overshoot bounce).
- **GPU-Composited Properties Only:** Animate strictly via `transform` and `opacity`. Never animate `width`, `height`, `top`, `left`, or `box-shadow` spread on large containers.
- **Purposeful Perpetual Micro-Loops:** Limit infinite animations strictly to active telemetry status dots (live scrcpy connection, active test execution, active recording badge) via subtle `opacity` pulse (`2s ease-in-out infinite`), honoring `prefers-reduced-motion: reduce`.
- **Clean Unification Roadmap:** Retire all `!important` overrides against AntD internals by unifying tokens in `App.vue` + `:where(...)` rules in `theme.css`.

## 7. Anti-Patterns (Strictly Banned in ATP)

- **NEVER** use Unicode emojis (`⚠️`, `🚀`, `✅`, `💡`, `📱`) in UI hints, alerts, or empty states — always use AntD / monochrome SVG icons (`ExclamationCircleOutlined`, etc.).
- **NEVER** use `Inter`, `Roboto`, generic serifs (`Georgia`, `Times New Roman`), or undefined `var(--font-sans)`.
- **NEVER** hardcode pure `#000000`, legacy `#1677FF` / `#1890FF` / `#52C41A` / `#FF4D4F` / `#FAAD14` / `#666` / `#888` / `#999` / `#FFF2F0` in `<style>` or inline `style="..."` — always reference `--c-*` tokens so Dark Mode works everywhere.
- **NEVER** add neon/purple gradients, colored outer glows, or `AI` purple highlights (`#722ED1`, `#667EEA`).
- **NEVER** mount heavy interactive consoles inside `<a-modal>` overlays with dismissible masks when an inline studio tab or floating Electron window can host them.
- **NEVER** fabricate placeholder telemetry metrics (`99.98%`, `124ms`) in UI chrome or empty states.
