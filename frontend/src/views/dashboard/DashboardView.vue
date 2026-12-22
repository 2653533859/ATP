<template>
  <div class="dashboard">
    <a-alert
      v-if="storageAlert"
      style="margin-bottom: 16px"
      type="warning"
      show-icon
      :message="t('dashboard.storage_alert_msg', { bucket: storageAlert.bucket, total: storageAlert.total_gb, threshold: storageAlert.threshold_gb })"
      :description="t('dashboard.storage_alert_desc', { at: formatAlertTime(storageAlert.triggered_at) })"
      closable
    />
    <a-alert
      v-if="dashboardAlertEvents.length"
      style="margin-bottom: 16px"
      type="error"
      show-icon
      :message="t('dashboard.dashboard_alert_msg', { count: dashboardAlertEvents.length })"
      :description="t('dashboard.dashboard_alert_desc', { at: formatAlertTime(dashboardAlertEvents[0]?.triggered_at) })"
    >
      <template #action>
        <a-button type="link" @click="goToDashboardAlerts">
          {{ t('dashboard.dashboard_alert_action') }}
        </a-button>
      </template>
    </a-alert>
    <header class="dashboard-toolbar dashboard-header">
      <div class="toolbar-left">
        <h1>{{ t('dashboard.title') }}</h1>
        <span
          class="scope-badge"
          :class="{ 'is-project': dashboardScope === 'project' }"
          :data-scope="dashboardScope"
          data-testid="dashboard-scope-badge"
        >
          {{ dashboardScopeLabel }}
        </span>
        <span v-if="workbenchUpdatedAt" class="updated-time">{{ t('dashboard.workbench.updated_at', { at: workbenchUpdatedAt }) }}</span>
      </div>
      <div class="toolbar-right">
        <a-segmented v-model:value="dashboardScope" :options="scopeOptions" />
        <a-select
          v-if="dashboardScope === 'project'"
          v-model:value="projectId"
          :placeholder="t('dashboard.select_project')"
          class="project-filter"
          :options="projectOptions"
        />
        <a-select
          data-testid="dashboard-case-type"
          v-model:value="caseType"
          :placeholder="t('dashboard.all_types')"
          allow-clear
          class="type-filter"
          :options="caseTypeOptions"
        />
        <a-select v-model:value="days" class="period-filter" :options="dayOptions" />
        <a-select v-model:value="aggregate" class="period-filter" :options="aggregateOptions" />
        <a-button @click="settingsOpen = true">
          <SettingOutlined class="settings-icon" /> {{ t('dashboard.layout_settings') }}
        </a-button>
      </div>
    </header>

    <div
      v-if="!workbenchLoading && !loading"
      class="workbench-verdict"
      :class="'workbench-verdict-' + workbenchVerdict.tone"
      role="status"
    >
      {{ workbenchVerdict.text }}
    </div>
    <section class="metrics" :aria-label="t('dashboard.workbench.title')">
      <button type="button" class="metric" @click="goToRuns">
        <span>{{ t('dashboard.workbench.today_runs') }}</span>
        <strong class="workbench-card-value">{{ workbenchLoadFailed || workbenchLoading ? '—' : workbench.todayRuns }}</strong>
      </button>
      <button
        type="button"
        class="metric"
        :class="{ 'has-failures': !workbenchLoading && workbench.todayFailed > 0 }"
        @click="focusFailureChart"
      >
        <span>{{ t('dashboard.workbench.today_failed') }}</span>
        <span class="failure-value">
          <strong class="workbench-card-value">{{ workbenchLoadFailed || workbenchLoading ? '—' : workbench.todayFailed }}</strong>
          <span v-if="workbench.todayFailed && !workbenchLoading" class="failure-link">
            {{ t(showFailureChart ? 'dashboard.workbench.view_failures' : 'dashboard.workbench.open_runs') }}
          </span>
        </span>
      </button>
      <button type="button" class="metric" @click="goToPendingReviews">
        <span>{{ t('dashboard.workbench.pending_reviews') }}</span>
        <strong class="workbench-card-value">{{ overviewLoadFailed || loading ? '—' : workbench.pendingReviews }}</strong>
      </button>
      <div class="metric" data-testid="pass-rate-metric">
        <span class="metric-label-row">
          <span>{{ t('dashboard.pass_rate') }}</span>
          <span class="metric-period-badge" data-testid="pass-rate-period">{{ selectedPeriodLabel }}</span>
        </span>
        <strong class="workbench-card-value">{{ overviewLoadFailed || loading || !overview.total_runs ? '—' : overview.pass_rate.toFixed(1) + '%' }}</strong>
      </div>
    </section>

    <section class="recent-runs">
      <div class="section-heading">
        <h2>{{ t('dashboard.workbench.recent_runs') }}</h2>
        <div class="recent-actions">
          <button type="button" class="text-action" @click="goToCaseManagement(effectiveProjectId)">{{ t('dashboard.workbench.open_cases') }}</button>
          <button type="button" class="text-action" @click="goToRuns">{{ t('dashboard.workbench.open_runs') }} <ArrowRightOutlined /></button>
        </div>
      </div>
      <a-skeleton v-if="workbenchLoading" active :paragraph="{ rows: 3 }" />
      <a-empty v-else-if="recentRuns.length === 0" :description="t(workbenchLoadFailed ? 'dashboard.workbench.verdict_unavailable' : 'dashboard.workbench.no_recent_runs')" />
      <table v-else class="runs-table" :aria-label="t('dashboard.workbench.recent_runs')">
        <thead>
          <tr>
            <th scope="col">{{ t('dashboard.workbench.run_id') }}</th>
            <th scope="col">{{ t('dashboard.workbench.case_name') }}</th>
            <th scope="col">{{ t('dashboard.workbench.result') }}</th>
            <th scope="col">{{ t('dashboard.workbench.duration') }}</th>
            <th scope="col">{{ t('dashboard.workbench.created_at') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="run in recentRuns"
            :key="run.id"
            tabindex="0"
            class="run-row"
            @click="goToRunDetail(run.id)"
            @keydown.enter.prevent="goToRunDetail(run.id)"
            @keydown.space.prevent="goToRunDetail(run.id)"
          >
            <td class="run-id">#{{ run.id }}</td>
            <td class="run-name">
              <button type="button" class="run-link" tabindex="-1" @click.stop="goToRunDetail(run.id)">
                {{ recentRunCaseLabel(run) }}
              </button>
              <div v-if="recentRunMeta(run)" class="run-meta">
                <span v-if="run.project_name" class="run-project-tag">{{ run.project_name }}</span>
                <span v-if="recentRunSecondaryLabel(run)" class="run-code-sub">{{ recentRunSecondaryLabel(run) }}</span>
              </div>
            </td>
            <td class="run-result">
              <span class="run-status" :class="'run-status-' + run.status">{{ runStatusLabel(run.status) }}</span>
            </td>
            <td class="run-duration">{{ formatDuration(run.duration_ms) }}</td>
            <td class="run-time">{{ formatRunTime(run.created_at) }}<RightOutlined aria-hidden="true" /></td>
          </tr>
        </tbody>
      </table>
    </section>

    <div class="totals">
      <span>{{ t('dashboard.total_cases') }} <b>{{ overviewLoadFailed || loading ? '—' : overview.total_cases }}</b></span>
      <span>{{ t('dashboard.total_runs') }} <b>{{ overviewLoadFailed || loading ? '—' : overview.total_runs }}</b></span>
      <span>{{ t('dashboard.recent_runs_7d') }} <b>{{ overviewLoadFailed || loading ? '—' : overview.recent_runs_7d }}</b></span>
    </div>

    <a-spin :spinning="loading">
      <div class="insights" :class="{ 'with-services': canSeeServices }">
        <aside v-if="canSeeServices" class="service-status">
          <div class="section-heading">
            <h2>{{ t('dashboard.workbench.services_title') }}</h2>
            <button type="button" class="text-action" @click="goToToolbox">{{ t('dashboard.workbench.services_open') }} <ArrowRightOutlined /></button>
          </div>
          <a-skeleton v-if="servicesLoading" active :title="false" :paragraph="{ rows: 2 }" />
          <template v-else-if="serviceChecks.length">
            <div v-if="serviceOverviewStatus && serviceOverviewStatus !== 'ok'" class="service-overall">
              {{ t(`dashboard.workbench.service_overall.${serviceOverviewStatus}`) }}
            </div>
            <div v-for="check in serviceChecks" :key="check.key" class="service-row">
              <span>{{ t(`remote_toolbox.check.${check.key}`) }}</span>
              <span class="service-state" :class="'service-state-' + check.status">{{ t(`remote_toolbox.status.${check.status}`) }}</span>
            </div>
          </template>
          <div v-else class="service-unavailable">{{ t('dashboard.workbench.services_unavailable') }}</div>
          <button type="button" class="service-row alert-link" @click="goToDashboardAlerts">
            <span>{{ t('dashboard.workbench.active_alerts') }}</span>
            <span>{{ !effectiveProjectId ? t('dashboard.workbench.alerts_select_project') : alertsLoadFailed ? '—' : workbench.alertCount }}</span>
          </button>
        </aside>

        <div v-if="!loading && !overviewLoadFailed && overview.total_runs === 0" class="empty-state">
          <a-empty :description="emptyDescription">
            <a-space>
              <a-button type="primary" @click="goToCaseManagement(effectiveProjectId)">{{ t('dashboard.go_cases') }}</a-button>
              <a-button @click="refreshDashboard()">{{ t('common.refresh') }}</a-button>
            </a-space>
          </a-empty>
        </div>
        <div v-else-if="visibleChartConfigs.length === 0" class="empty-state">
          <a-empty :description="t('dashboard.layout_empty')">
            <a-button type="primary" @click="resetDashboardLayout">{{ t('dashboard.layout_reset') }}</a-button>
          </a-empty>
        </div>
        <template v-else>
          <section
            v-for="(chart, index) in visibleChartConfigs"
            :key="chart.key"
            class="chart-section"
            :class="{ 'chart-wide': chart.span === 24, 'chart-lead': index === 0 }"
            :data-dashboard-chart="chart.dataAttr"
          >
            <LazyChartCard
              :title="chart.title"
              :min-height="index === 0 ? 210 : 280"
              @visible="onChartVisible(chart.lazyKey, chart.loader)"
            >
              <template #extra>
                <a-dropdown>
                  <a-button type="text" size="small" :aria-label="t('dashboard.workbench.export_chart') + ' · ' + chart.title">
                    <DownloadOutlined />
                  </a-button>
                  <template #overlay>
                    <a-menu @click="handleExportMenu(chart.exportKey, $event)">
                      <a-menu-item key="png">{{ t('dashboard.export_png') }}</a-menu-item>
                      <a-menu-item key="csv">{{ t('dashboard.export_csv') }}</a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown>
              </template>
              <!-- 主题变化时用当前完整数据重新挂载，避免只重绘初始空坐标轴。 -->
              <v-chart
                :key="chartTheme"
                :ref="el => setChartRef(chart.exportKey, el)"
                :option="chart.option.value"
                :theme="chartTheme"
                class="dashboard-chart-canvas"
                autoresize
                @click="params => handleChartClick(chart.key, params)"
              />
            </LazyChartCard>
          </section>
        </template>
      </div>
    </a-spin>
    <a-modal
      v-model:open="settingsOpen"
      :title="t('dashboard.layout_settings')"
      width="560px"
      :ok-text="t('common.ok')"
      :cancel-text="t('common.cancel')"
    >
      <Draggable
        v-model="dashboardLayout"
        item-key="key"
        handle=".drag-handle"
      >
        <template #item="{ element, index }">
          <div class="layout-row">
            <span class="drag-handle">☰</span>
            <a-checkbox v-model:checked="element.visible">
              {{ chartTitle(element.key) }}
            </a-checkbox>
            <a-space>
              <a-button size="small" :disabled="index === 0" @click="moveLayoutItem(index, -1)">↑</a-button>
              <a-button size="small" :disabled="index === dashboardLayout.length - 1" @click="moveLayoutItem(index, 1)">↓</a-button>
            </a-space>
          </div>
        </template>
      </Draggable>
      <template #footer>
        <a-button @click="resetDashboardLayout">{{ t('dashboard.layout_reset') }}</a-button>
        <a-button type="primary" @click="settingsOpen = false">{{ t('common.ok') }}</a-button>
      </template>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch, type ComponentPublicInstance } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import Draggable from 'vuedraggable'
import VChart from 'vue-echarts'
import { ArrowRightOutlined, DownloadOutlined, RightOutlined, SettingOutlined } from '@ant-design/icons-vue'
import LazyChartCard from '@/components/dashboard/LazyChartCard.vue'
import { useChartTheme } from '@/utils/chartTheme'
import { dashboardAlertApi, projectApi, remoteToolboxApi, runApi, statisticsApi, storageApi, userSettingsApi, type DashboardAlertEventItem, type RemoteToolboxCheckItem, type RunListItem, type StatisticsAggregateTrendItem, type StatisticsCaseTypeDistributionItem, type StatisticsExecutorTopItem, type StatisticsTriggerTypeStatItem, type StorageAlertPayload } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { hasAnyRole } from '@/utils/permissions'
import { supportsFeature } from '@/runtimeMode'
import { formatLocalDateTime } from '@/utils/dateTime'
import { downloadBlob } from '@/utils/download'
import {
  cloneDefaultDashboardLayout,
  fillTrendGaps,
  normalizeDashboardLayout,
  type DashboardLayoutItem,
} from '@/utils/dashboardView'

const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const { chartTheme } = useChartTheme()
const auth = useAuthStore()
const themeStore = useThemeStore()
const isDarkTheme = computed(() => themeStore.mode === 'dark' || chartTheme.value === 'atp-dark')

function runVolumeBarColor(): string {
  // 深色模式下提高执行量柱透明度与明度，保证与 --c-bg-elevated (#141414) 形成清晰对比
  return isDarkTheme.value ? 'rgba(148, 163, 184, 0.48)' : 'rgba(100, 116, 139, 0.28)'
}

function runVolumeBarBorderColor(): string {
  return isDarkTheme.value ? 'rgba(203, 213, 225, 0.68)' : 'rgba(100, 116, 139, 0.42)'
}

type DashboardCaseType = 'api' | 'graphql' | 'websocket' | 'grpc' | 'web' | 'android' | 'ios'
type Aggregate = 'daily' | 'weekly' | 'monthly'
type DashboardScope = 'global' | 'project'
type ExportChartKey = 'pass_rate_trend' | 'duration_trend' | 'failure_top' | 'executor_top' | 'trigger_type' | 'plan_trend' | 'suite_trend' | 'case_type_distribution' | 'module_defects'
type ExportAction = 'png' | 'csv'
type MenuClickInfo = { key: string | number }
type LayoutChartKey = ExportChartKey
type ChartRef = {
  getDataURL?: (options: { pixelRatio?: number; backgroundColor?: string }) => string
  chart?: {
    getDataURL?: (options: { pixelRatio?: number; backgroundColor?: string }) => string
  }
}

type DashboardParams = {
  project_id?: number
  days: number
  case_type?: DashboardCaseType
}

type TrendParams = DashboardParams & { aggregate: Aggregate }

type AggregateParams = {
  project_id?: number
  days: number
  aggregate: Aggregate
}

type OverviewData = {
  total_cases: number
  total_runs: number
  pass_rate: number
  recent_runs_7d: number
}

type WorkbenchData = {
  todayRuns: number
  todayFailed: number
  pendingReviews: number
  alertCount: number
}

type PassRateTrendItem = {
  date: string
  total: number
  passed: number
  rate: number | null
}

type DurationTrendItem = {
  date: string
  avg_duration_ms: number
  max_duration_ms: number
  run_count: number
}

type FailureTopItem = {
  case_id: number
  project_id: number
  module_id: number
  case_name: string
  case_type: string
  failure_count: number
}

type FailureTopChartPoint = {
  value: number
  _caseId: number
  _projectId: number
  _moduleId: number
}

type ExecutorTopItem = StatisticsExecutorTopItem

type FailureChartClickParams = {
  componentType?: string
  data?: FailureTopChartPoint | null
}

type TriggerTypeStatItem = StatisticsTriggerTypeStatItem

type AggregateTrendItem = StatisticsAggregateTrendItem

const DASHBOARD_SCOPE_KEY = 'atp:dashboard:scope'
const DASHBOARD_PROJECT_KEY = 'atp:dashboard:project_id'
const DASHBOARD_DAYS_KEY = 'atp:dashboard:days'
const DASHBOARD_CASE_TYPE_KEY = 'atp:dashboard:case_type'
const DASHBOARD_AGGREGATE_KEY = 'atp:dashboard:aggregate'
const DASHBOARD_LAYOUT_KEY = 'atp:dashboard:layout'
const DASHBOARD_LAYOUT_SETTING_KEY = 'dashboard.layout'

type LayoutItem = DashboardLayoutItem

const VALID_DAYS = new Set([7, 30, 90, 180, 365])
const VALID_CASE_TYPES = new Set<DashboardCaseType>(['api', 'graphql', 'websocket', 'grpc', 'web', 'android', 'ios'])
const VALID_AGGREGATES = new Set<Aggregate | 'auto'>(['auto', 'daily', 'weekly', 'monthly'])
const FILTER_QUERY_KEYS = new Set(['scope', 'project_id', 'days', 'case_type', 'aggregate'])

function querySingleValue(value: unknown): string | undefined {
  const raw = Array.isArray(value) ? value[0] : value
  return typeof raw === 'string' && raw.trim() ? raw.trim() : undefined
}

function initialScope(): DashboardScope {
  const fromQuery = querySingleValue(route?.query?.scope)
  if (fromQuery === 'project' || fromQuery === 'global') return fromQuery
  try {
    return localStorage.getItem(DASHBOARD_SCOPE_KEY) === 'project' ? 'project' : 'global'
  } catch {
    return 'global'
  }
}

function initialProjectId(): number | undefined {
  const fromQuery = querySingleValue(route?.query?.project_id)
  if (fromQuery) {
    const parsedQuery = Number(fromQuery)
    if (Number.isInteger(parsedQuery) && parsedQuery > 0) return parsedQuery
  }
  try {
    const raw = localStorage.getItem(DASHBOARD_PROJECT_KEY)
    const parsed = raw ? Number(raw) : undefined
    return Number.isFinite(parsed) ? parsed : undefined
  } catch {
    return undefined
  }
}

function initialDays(): number {
  const fromQuery = querySingleValue(route?.query?.days)
  if (fromQuery) {
    const parsed = Number(fromQuery)
    if (VALID_DAYS.has(parsed)) return parsed
  }
  try {
    const raw = localStorage.getItem(DASHBOARD_DAYS_KEY)
    const parsed = raw ? Number(raw) : NaN
    if (VALID_DAYS.has(parsed)) return parsed
  } catch {
  }
  return 30
}

function initialCaseType(): DashboardCaseType | undefined {
  const fromQuery = querySingleValue(route?.query?.case_type) as DashboardCaseType | undefined
  if (fromQuery && VALID_CASE_TYPES.has(fromQuery)) return fromQuery
  try {
    const raw = localStorage.getItem(DASHBOARD_CASE_TYPE_KEY) as DashboardCaseType | null
    if (raw && VALID_CASE_TYPES.has(raw)) return raw
  } catch {
  }
  return undefined
}

function initialAggregate(): Aggregate | 'auto' {
  const fromQuery = querySingleValue(route?.query?.aggregate) as Aggregate | 'auto' | undefined
  if (fromQuery && VALID_AGGREGATES.has(fromQuery)) return fromQuery
  try {
    const raw = localStorage.getItem(DASHBOARD_AGGREGATE_KEY) as (Aggregate | 'auto') | null
    if (raw && VALID_AGGREGATES.has(raw)) return raw
  } catch {
  }
  return 'auto'
}

function cloneDefaultLayout(): LayoutItem[] {
  return cloneDefaultDashboardLayout()
}

function loadDashboardLayoutFromLocal(): LayoutItem[] {
  try {
    const raw = localStorage.getItem(DASHBOARD_LAYOUT_KEY)
    if (!raw) return cloneDefaultLayout()
    return normalizeDashboardLayout(JSON.parse(raw))
  } catch {
    return cloneDefaultLayout()
  }
}

function saveDashboardLayoutLocal(layout: LayoutItem[]) {
  try {
    localStorage.setItem(DASHBOARD_LAYOUT_KEY, JSON.stringify(layout))
  } catch {
  }
}

const dashboardScope = ref<DashboardScope>(initialScope())
const projectId = ref<number | undefined>(initialProjectId())
const settingsOpen = ref(false)
const dashboardLayout = ref<LayoutItem[]>(loadDashboardLayoutFromLocal())
const days = ref(initialDays())
const caseType = ref<DashboardCaseType | undefined>(initialCaseType())
const loading = ref(false)
const workbenchLoading = ref(false)
const workbenchUpdatedAt = ref('')
// 加载失败时 resetWorkbench() 会把计数归零，若不单独标记，结论会显示「一切正常」——
// 那是假报平安。这个标记让结论退化成「数据不可用」而不是宣称没有失败。
const workbenchLoadFailed = ref(false)
const overviewLoadFailed = ref(false)
const alertsLoadFailed = ref(false)
// 服务状态复用远程工具箱的 /remote-toolbox/overview，不新增后端接口。
// 该端点是 require_engineer，tester/viewer 会拿到 403，因此按角色先行拦下，
// 并且请求失败时只置空、不弹错误——首页不该因为诊断接口不可用而报错。
const serviceChecks = ref<RemoteToolboxCheckItem[]>([])
const servicesLoading = ref(false)
const serviceOverviewStatus = ref<'ok' | 'degraded' | 'error' | null>(null)
const storageAlert = ref<StorageAlertPayload | null>(null)
const dashboardAlertEvents = ref<DashboardAlertEventItem[]>([])
const recentRuns = ref<RunListItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])
const passRateChartRef = ref<ChartRef | null>(null)
const durationChartRef = ref<ChartRef | null>(null)
const failureTopChartRef = ref<ChartRef | null>(null)
const executorTopChartRef = ref<ChartRef | null>(null)
const triggerTypeChartRef = ref<ChartRef | null>(null)
const planTrendChartRef = ref<ChartRef | null>(null)
const suiteTrendChartRef = ref<ChartRef | null>(null)
const caseTypeDistributionChartRef = ref<ChartRef | null>(null)
const moduleDefectsChartRef = ref<ChartRef | null>(null)
const applyingRemoteLayout = ref(false)
const scopeOptions = computed(() => [
  { label: t('dashboard.scope_global'), value: 'global' },
  { label: t('dashboard.scope_project'), value: 'project' },
])
const dayOptions = computed(() => [
  { label: t('dashboard.last_7_days'), value: 7 },
  { label: t('dashboard.last_30_days'), value: 30 },
  { label: t('dashboard.last_90_days'), value: 90 },
  { label: t('dashboard.last_180_days'), value: 180 },
  { label: t('dashboard.last_365_days'), value: 365 },
])
const caseTypeOptions = computed(() => [
  { label: t('dashboard.all_types'), value: undefined },
  { label: t('dashboard.case_types.api'), value: 'api' },
  { label: t('dashboard.case_types.graphql'), value: 'graphql' },
  { label: t('dashboard.case_types.websocket'), value: 'websocket' },
  { label: t('dashboard.case_types.grpc'), value: 'grpc' },
  { label: t('dashboard.case_types.web'), value: 'web' },
  { label: t('dashboard.case_types.android'), value: 'android' },
  ...(supportsFeature('ios') ? [{ label: t('dashboard.case_types.ios'), value: 'ios' as const }] : []),
])
const caseTypeLabel = (type: string) => t(`dashboard.case_types.${type}`)
const triggerTypeLabel = (type: string) => {
  const key = `dashboard.trigger_types.${type}`
  const translated = t(key)
  return translated === key ? type : translated
}

const aggregate = ref<Aggregate | 'auto'>(initialAggregate())
const aggregateOptions = computed(() => ['auto', 'daily', 'weekly', 'monthly'].map(value => ({
  value, label: t(`dashboard.aggregate.${value}`),
})))
const selectedPeriodLabel = computed(() =>
  dayOptions.value.find(option => option.value === days.value)?.label ?? t('dashboard.filter_window', { days: days.value }),
)
const effectiveAggregate = computed<Aggregate>(() => {
  if (aggregate.value !== 'auto') return aggregate.value
  return days.value > 90 ? 'weekly' : 'daily'
})
const effectiveProjectId = computed(() => dashboardScope.value === 'project' ? projectId.value : undefined)
const activeProjectName = computed(() => {
  if (dashboardScope.value !== 'project' || !projectId.value) return ''
  return projectOptions.value.find(option => option.value === projectId.value)?.label ?? `#${projectId.value}`
})
const dashboardScopeLabel = computed(() => {
  if (dashboardScope.value === 'global') {
    return `${t('dashboard.scope_global_label')} · ${t('dashboard.all_projects')}`
  }
  return t('dashboard.scope_project_label', {
    project: activeProjectName.value || t('dashboard.select_project'),
  })
})

const emptyDescription = computed(() => {
  return caseType.value
    ? t('dashboard.empty_no_runs_typed', { type: caseTypeLabel(caseType.value) })
    : t('dashboard.empty_no_runs')
})

function createEmptyOverview(): OverviewData {
  return { total_cases: 0, total_runs: 0, pass_rate: 0, recent_runs_7d: 0 }
}

function resetWorkbench() {
  workbench.todayRuns = 0
  workbench.todayFailed = 0
  workbench.alertCount = dashboardAlertEvents.value.length
}

function fillPassRateGaps(data: PassRateTrendItem[], numDays: number): PassRateTrendItem[] {
  const filled = fillTrendGaps(
    data,
    numDays,
    (date) => ({ date, total: 0, passed: 0, rate: null }),
    { aggregate: effectiveAggregate.value },
  )
  return filled.map(item => ({
    ...item,
    rate: item.total > 0 ? item.rate : null,
  }))
}

function fillDurationGaps(data: DurationTrendItem[], numDays: number): DurationTrendItem[] {
  return fillTrendGaps(
    data,
    numDays,
    (date) => ({ date, avg_duration_ms: 0, max_duration_ms: 0, run_count: 0 }),
    { aggregate: effectiveAggregate.value },
  )
}

function hasIsolatedSamplePoint(data: Array<{ total: number }>): boolean {
  return data.some((item, idx) =>
    item.total > 0
    && (idx === 0 || data[idx - 1].total === 0)
    && (idx === data.length - 1 || data[idx + 1].total === 0),
  )
}

function buildPassRateOption(data: PassRateTrendItem[] = []) {
  return {
    tooltip: { trigger: 'axis' as const },
    grid: { left: 4, right: 6, top: 36, bottom: 4, containLabel: true },
    legend: { top: 0, right: 0, itemWidth: 14, itemHeight: 8, data: [t('dashboard.charts.pass_rate'), t('dashboard.charts.run_count')] },
    xAxis: {
      type: 'category' as const,
      data: data.map(item => effectiveAggregate.value === 'monthly' ? item.date.slice(0, 7) : item.date),
      axisLabel: { formatter: (date: string) => date.replace(/^\d{4}-/, '').replace('-', '/') },
    },
    yAxis: [
      { type: 'value' as const, min: 0, max: 100, interval: 25, axisLabel: { formatter: '{value}%' } },
      { type: 'value' as const, splitLine: { show: false } },
    ],
    series: [
      {
        name: t('dashboard.charts.pass_rate'),
        type: 'line' as const,
        connectNulls: false,
        showSymbol: hasIsolatedSamplePoint(data),
        data: data.map(item => (item.total > 0 ? item.rate : null)),
      },
      {
        name: t('dashboard.charts.run_count'),
        type: 'bar' as const,
        yAxisIndex: 1,
        data: data.map(item => item.total),
        itemStyle: {
          color: runVolumeBarColor(),
          borderColor: runVolumeBarBorderColor(),
          borderWidth: 1,
        },
      },
    ],
  }
}

function buildDurationOption(data: DurationTrendItem[] = []) {
  return {
    tooltip: { trigger: 'axis' as const, valueFormatter: (value: number) => `${value} ms` },
    legend: { top: 0, data: [t('dashboard.charts.avg_duration'), t('dashboard.charts.max_duration')] },
    xAxis: {
      type: 'category' as const,
      data: data.map(item => effectiveAggregate.value === 'monthly' ? item.date.slice(0, 7) : item.date),
      axisLabel: { formatter: (date: string) => date.replace(/^\d{4}-/, '').replace('-', '/') },
    },
    yAxis: { type: 'value' as const, name: t('dashboard.charts.duration_y') },
    series: [
      {
        name: t('dashboard.charts.avg_duration'),
        type: 'bar' as const,
        data: data.map(item => item.avg_duration_ms),
        itemStyle: { color: '#71717a' },
      },
      {
        name: t('dashboard.charts.max_duration'),
        type: 'line' as const,
        smooth: true,
        data: data.map(item => item.max_duration_ms),
        itemStyle: { color: '#b96f1c' },
      },
    ],
  }
}

function buildFailureTopOption(data: FailureTopItem[] = []) {
  const sorted = [...data].reverse()

  return {
    tooltip: { trigger: 'axis' as const },
    grid: { left: '30%' },
    xAxis: { type: 'value' as const, name: t('dashboard.charts.failure_count') },
    yAxis: {
      type: 'category' as const,
      data: sorted.map(item => item.case_name.length > 15 ? item.case_name.slice(0, 15) + '...' : item.case_name),
      triggerEvent: true,
    },
    series: [
      {
        type: 'bar' as const,
        data: sorted.map(item => ({
          value: item.failure_count,
          _caseId: item.case_id,
          _projectId: item.project_id,
          _moduleId: item.module_id,
        })),
        itemStyle: { color: '#b83232' },
        cursor: 'pointer',
      },
    ],
  }
}

function buildExecutorTopOption(data: ExecutorTopItem[] = []) {
  const sorted = [...data].reverse()
  return {
    tooltip: { trigger: 'axis' as const },
    grid: { left: '24%' },
    xAxis: { type: 'value' as const, name: t('dashboard.charts.executor_count') },
    yAxis: {
      type: 'category' as const,
      data: sorted.map(item => item.username),
    },
    series: [
      {
        type: 'bar' as const,
        data: sorted.map(item => item.run_count),
      },
    ],
  }
}

function buildTriggerTypeOption(data: TriggerTypeStatItem[] = []) {
  return {
    tooltip: { trigger: 'item' as const },
    legend: { bottom: 0 },
    series: [
      {
        name: t('dashboard.charts.trigger_method'),
        type: 'pie' as const,
        radius: ['45%', '70%'],
        data: data.map(item => ({ value: item.count, name: triggerTypeLabel(item.trigger_type) })),
      },
    ],
  }
}

function caseTypeLabelForPie(value: string): string {
  return t(`dashboard.case_types.${value}`, value)
}

function buildModuleDefectsOption(data: Awaited<ReturnType<typeof statisticsApi.moduleDefects>> = []) {
  return {
    tooltip: { trigger: 'item' as const, renderMode: 'richText' as const },
    legend: { type: 'scroll' as const, bottom: 0 },
    series: [{
      name: t('dashboard.charts.module_defects'),
      type: 'pie' as const,
      radius: ['45%', '70%'],
      data: data.map(item => {
        const project = effectiveProjectId.value ? '' : `#${item.project_id} / `
        const module = item.module_id ? `${item.module_name} #${item.module_id}` : t('dashboard.unassigned')
        return { name: project + module, value: item.total }
      }),
    }],
  }
}

function buildCaseTypeDistributionOption(data: StatisticsCaseTypeDistributionItem[] = []) {
  return {
    tooltip: {
      trigger: 'item' as const,
      formatter: (params: { name: string; value: number; percent: number; data: { passed?: number; failed?: number; error?: number; pass_rate?: number } }) => {
        const d = params.data
        return `${params.name}<br/>${t('dashboard.charts.case_type_pie.total')}: ${params.value} (${params.percent}%)<br/>` +
          `${t('dashboard.charts.case_type_pie.passed')}: ${d.passed ?? 0}<br/>` +
          `${t('dashboard.charts.case_type_pie.failed')}: ${d.failed ?? 0}<br/>` +
          `${t('dashboard.charts.case_type_pie.error')}: ${d.error ?? 0}<br/>` +
          `${t('dashboard.charts.case_type_pie.pass_rate')}: ${d.pass_rate ?? 0}%`
      },
    },
    legend: { bottom: 0 },
    series: [
      {
        name: t('dashboard.charts.case_type_distribution'),
        type: 'pie' as const,
        radius: ['45%', '70%'],
        data: data.map(item => ({
          value: item.total,
          name: caseTypeLabelForPie(item.case_type),
          passed: item.passed,
          failed: item.failed,
          error: item.error,
          pass_rate: item.pass_rate,
        })),
      },
    ],
  }
}

function buildAggregateTrendOption(data: AggregateTrendItem[] = [], label: string) {
  return {
    tooltip: { trigger: 'axis' as const },
    legend: { top: 0, data: [`${label} ${t('dashboard.charts.pass_rate_suffix')}`, `${label} ${t('dashboard.charts.run_count_suffix')}`] },
    xAxis: {
      type: 'category' as const,
      data: data.map(item => effectiveAggregate.value === 'monthly' ? item.date.slice(0, 7) : item.date),
      axisLabel: { formatter: (date: string) => date.replace(/^\d{4}-/, '').replace('-', '/') },
    },
    yAxis: [
      { type: 'value' as const, name: t('dashboard.charts.pass_rate_y'), min: 0, max: 100 },
      { type: 'value' as const, name: t('dashboard.charts.run_count') },
    ],
    series: [
      {
        name: `${label} ${t('dashboard.charts.pass_rate_suffix')}`,
        type: 'line' as const,
        connectNulls: false,
        showSymbol: hasIsolatedSamplePoint(data),
        data: data.map(item => (item.total > 0 ? item.rate : null)),
      },
      {
        name: `${label} ${t('dashboard.charts.run_count_suffix')}`,
        type: 'bar' as const,
        yAxisIndex: 1,
        data: data.map(item => item.total),
        itemStyle: {
          color: runVolumeBarColor(),
          borderColor: runVolumeBarBorderColor(),
          borderWidth: 1,
        },
      },
    ],
  }
}

function goToCaseManagement(targetProjectId?: number, targetModuleId?: number) {
  if (targetProjectId) {
    void router.push({
      name: 'cases',
      query: {
        project_id: String(targetProjectId),
        ...(targetModuleId ? { module_id: String(targetModuleId) } : {}),
      },
    })
    return
  }

  void router.push({ name: 'cases' })
}

function goToDashboardAlerts() {
  void router.push({ name: 'system-dashboard-alerts' })
}

function goToRuns() {
  if (effectiveProjectId.value) {
    void router.push({ name: 'runs', query: { project_id: String(effectiveProjectId.value) } })
    return
  }
  void router.push({ name: 'runs' })
}

function goToToolbox() {
  void router.push({ name: 'system-toolbox' })
}

type RecentRunDisplayItem = RunListItem & {
  case_title?: string | null
}

function recentRunCaseLabel(run: RecentRunDisplayItem): string {
  const name = run.case_name?.trim() || run.case?.name?.trim() || run.case_title?.trim()
  if (name) return name
  const code = run.case_code?.trim() || run.case?.case_code?.trim()
  if (code) return code
  return `#${run.case_id}`
}

function recentRunSecondaryLabel(run: RecentRunDisplayItem): string {
  const name = run.case_name?.trim() || run.case?.name?.trim() || run.case_title?.trim()
  const code = run.case_code?.trim() || run.case?.case_code?.trim()
  if (name && code) return `${code} · #${run.case_id}`
  if (name || code) return `#${run.case_id}`
  return ''
}

function recentRunMeta(run: RecentRunDisplayItem): boolean {
  return Boolean(run.project_name?.trim() || recentRunSecondaryLabel(run))
}

function syncFiltersToRoute() {
  if (typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const nextQuery: Record<string, string | string[]> = {}
  for (const [key, value] of Object.entries(currentQuery)) {
    if (!FILTER_QUERY_KEYS.has(key) && value != null) {
      nextQuery[key] = value as string | string[]
    }
  }
  if (dashboardScope.value === 'project') {
    nextQuery.scope = 'project'
    if (projectId.value) nextQuery.project_id = String(projectId.value)
  }
  if (days.value !== 30) nextQuery.days = String(days.value)
  if (caseType.value) nextQuery.case_type = caseType.value
  if (aggregate.value !== 'auto') nextQuery.aggregate = aggregate.value
  if (JSON.stringify(currentQuery) !== JSON.stringify(nextQuery)) {
    void router.replace({ query: nextQuery })
  }
}

function goToRunDetail(runId: number) {
  syncFiltersToRoute()
  void router.push({ name: 'run-detail', params: { runId: String(runId) } })
}

function goToPendingReviews() {
  void router.push({
    name: 'cases',
    query: {
      review_status: 'pending',
      ...(caseType.value ? { case_type: caseType.value } : {}),
      ...(effectiveProjectId.value ? { project_id: String(effectiveProjectId.value) } : {}),
    },
  })
}

function focusFailureChart() {
  const el = document.querySelector('[data-dashboard-chart="failure_top"]')
  if (el) {
    el.scrollIntoView({ behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
    return
  }
  goToRuns()
}

function runStatusLabel(status: string) {
  const key = `dashboard.run_statuses.${status}`
  const translated = t(key)
  return translated === key ? status : translated
}

function formatRunTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function formatDuration(value?: number | null) {
  if (value == null) return '—'
  if (value < 1000) return `${value} ms`
  return `${(value / 1000).toFixed(2)} s`
}

function isToday(value: string) {
  const today = new Date().toISOString().slice(0, 10)
  return value === today
}

function handleFailureClick(params: unknown) {
  const event = params as FailureChartClickParams
  if (event.componentType === 'series' && event.data?._caseId) {
    goToCaseManagement(event.data._projectId, event.data._moduleId)
  }
}

function chartRefFor(chart: ExportChartKey) {
  return {
    pass_rate_trend: passRateChartRef,
    duration_trend: durationChartRef,
    failure_top: failureTopChartRef,
    executor_top: executorTopChartRef,
    trigger_type: triggerTypeChartRef,
    plan_trend: planTrendChartRef,
    suite_trend: suiteTrendChartRef,
    case_type_distribution: caseTypeDistributionChartRef,
    module_defects: moduleDefectsChartRef,
  }[chart]
}

function setChartRef(chart: ExportChartKey, el: Element | ComponentPublicInstance | null) {
  chartRefFor(chart).value = el as ChartRef | null
}

function handleChartClick(chart: LayoutChartKey, params: unknown) {
  if (chart === 'failure_top') {
    handleFailureClick(params)
  }
}

function downloadUrl(url: string, filename: string) {
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

function chartFilename(chart: ExportChartKey, extension: string) {
  const scope = dashboardScope.value === 'project' ? `project-${projectId.value ?? 'unknown'}` : 'global'
  return `${chart}-${scope}-${days.value}d.${extension}`
}

function downloadChartPng(chart: ExportChartKey) {
  const instance = chartRefFor(chart).value
  const backgroundColor = getComputedStyle(document.documentElement).getPropertyValue('--c-bg-body').trim()
  const options = { pixelRatio: 2, backgroundColor }
  const dataUrl = instance?.getDataURL?.(options) ?? instance?.chart?.getDataURL?.(options)
  if (!dataUrl) {
    message.warning(t('dashboard.export_chart_not_ready'))
    return
  }
  downloadUrl(dataUrl, chartFilename(chart, 'png'))
}

async function downloadChartCsv(chart: ExportChartKey) {
  try {
    const blob = await statisticsApi.exportCsv({
      chart,
      project_id: effectiveProjectId.value,
      days: days.value,
      case_type: caseType.value,
      aggregate: effectiveAggregate.value,
      top: 10,
    })
    downloadBlob(blob, chartFilename(chart, 'csv'))
  } catch {
    message.error(t('dashboard.export_failed'))
  }
}

function handleChartExport(chart: ExportChartKey, key: string | number) {
  const action = String(key) as ExportAction
  if (action === 'png') {
    downloadChartPng(chart)
    return
  }
  void downloadChartCsv(chart)
}

function handleExportMenu(chart: ExportChartKey, info: MenuClickInfo) {
  handleChartExport(chart, info.key)
}

function moveLayoutItem(index: number, direction: -1 | 1) {
  const target = index + direction
  if (target < 0 || target >= dashboardLayout.value.length) return
  const next = [...dashboardLayout.value]
  const [item] = next.splice(index, 1)
  next.splice(target, 0, item)
  dashboardLayout.value = next
}

function resetDashboardLayout() {
  dashboardLayout.value = cloneDefaultLayout()
}

function extractRemoteDashboardLayout(value: Record<string, unknown>): LayoutItem[] | null {
  const rawItems = value.items ?? value.layout
  if (!Array.isArray(rawItems)) return null
  return normalizeDashboardLayout(rawItems)
}

async function loadDashboardLayoutSetting() {
  try {
    const setting = typeof userSettingsApi.list === 'function'
      ? (await userSettingsApi.list()).find(item => item.key === DASHBOARD_LAYOUT_SETTING_KEY)
      : await userSettingsApi.get(DASHBOARD_LAYOUT_SETTING_KEY)
    if (!setting) return
    const remoteLayout = extractRemoteDashboardLayout(setting.value)
    if (!remoteLayout) return
    applyingRemoteLayout.value = true
    dashboardLayout.value = remoteLayout
    saveDashboardLayoutLocal(remoteLayout)
  } catch {
    // 未配置或未登录时继续使用 localStorage 降级。
  } finally {
    await nextTick()
    applyingRemoteLayout.value = false
  }
}

async function saveDashboardLayoutSetting(layout: LayoutItem[]) {
  try {
    await userSettingsApi.update(DASHBOARD_LAYOUT_SETTING_KEY, {
      items: layout,
      version: 1,
    })
  } catch {
    // 服务端偏好写入失败不阻断看板本地设置。
  }
}

const overview = reactive(createEmptyOverview())

// 筛选条件变化时递增；旧请求返回后按代号丢弃，避免慢响应覆盖新筛选的数据。
let loadGeneration = 0
function isCurrentLoad(generation: number): boolean {
  return generation === loadGeneration
}
const workbench = reactive<WorkbenchData>({
  todayRuns: 0,
  todayFailed: 0,
  pendingReviews: 0,
  alertCount: 0,
})
const passRateOption = ref(buildPassRateOption())
const durationOption = ref(buildDurationOption())
const failureTopOption = ref(buildFailureTopOption())
const executorTopOption = ref(buildExecutorTopOption())
const triggerTypeOption = ref(buildTriggerTypeOption())
const planTrendOption = ref(buildAggregateTrendOption([], t('dashboard.charts.plan')))
const suiteTrendOption = ref(buildAggregateTrendOption([], t('dashboard.charts.suite')))
const caseTypeDistributionOption = ref(buildCaseTypeDistributionOption())
const moduleDefectsOption = ref(buildModuleDefectsOption())

const loadedCharts = ref(new Set<string>())

type ChartKey = 'passRate' | 'duration' | 'failure' | 'executor' | 'trigger' | 'plan' | 'suite' | 'caseTypeDist' | 'moduleDefects'

function resetOverview() {
  Object.assign(overview, createEmptyOverview())
}

function currentDashboardParams(): DashboardParams {
  return {
    project_id: effectiveProjectId.value,
    days: days.value,
    case_type: caseType.value,
  }
}

function currentTrendParams(): TrendParams {
  return { ...currentDashboardParams(), aggregate: effectiveAggregate.value }
}

function currentAggregateParams(): AggregateParams {
  return {
    project_id: effectiveProjectId.value,
    days: days.value,
    aggregate: effectiveAggregate.value,
  }
}

function onChartVisible(key: ChartKey, loader: () => Promise<void>) {
  loadedCharts.value.add(key)
  void loader()
}

const chartLoaders: Record<ChartKey, (generation?: number) => Promise<void>> = {
  passRate: (generation) => loadPassRateTrend(generation),
  duration: (generation) => loadDurationTrend(generation),
  failure: (generation) => loadFailureTop(generation),
  executor: (generation) => loadExecutorTop(generation),
  trigger: (generation) => loadTriggerTypeStats(generation),
  plan: (generation) => loadPlanTrend(generation),
  suite: (generation) => loadSuiteTrend(generation),
  caseTypeDist: (generation) => loadCaseTypeDistribution(generation),
  moduleDefects: (generation) => loadModuleDefects(generation),
}

function chartTitle(key: LayoutChartKey): string {
  return {
    pass_rate_trend: t('dashboard.charts.pass_rate_trend'),
    duration_trend: t('dashboard.charts.duration_trend'),
    failure_top: t('dashboard.charts.failure_top'),
    executor_top: t('dashboard.charts.executor_top'),
    trigger_type: t('dashboard.charts.trigger_type'),
    plan_trend: t('dashboard.charts.plan_trend'),
    suite_trend: t('dashboard.charts.suite_trend'),
    case_type_distribution: t('dashboard.charts.case_type_distribution'),
    module_defects: t('dashboard.charts.module_defects'),
  }[key]
}

const chartDefinitions = computed(() => ({
  pass_rate_trend: {
    key: 'pass_rate_trend' as const,
    title: `${chartTitle('pass_rate_trend')} · ${selectedPeriodLabel.value}`,
    dataAttr: 'pass_rate_trend',
    lazyKey: 'passRate' as const,
    loader: loadPassRateTrend,
    exportKey: 'pass_rate_trend' as const,
    option: passRateOption,
    span: 24,
  },
  duration_trend: {
    key: 'duration_trend' as const,
    title: chartTitle('duration_trend'),
    dataAttr: 'duration_trend',
    lazyKey: 'duration' as const,
    loader: loadDurationTrend,
    exportKey: 'duration_trend' as const,
    option: durationOption,
    span: 12,
  },
  failure_top: {
    key: 'failure_top' as const,
    title: chartTitle('failure_top'),
    dataAttr: 'failure_top',
    lazyKey: 'failure' as const,
    loader: loadFailureTop,
    exportKey: 'failure_top' as const,
    option: failureTopOption,
    span: 12,
  },
  executor_top: {
    key: 'executor_top' as const,
    title: chartTitle('executor_top'),
    dataAttr: 'executor_top',
    lazyKey: 'executor' as const,
    loader: loadExecutorTop,
    exportKey: 'executor_top' as const,
    option: executorTopOption,
    span: 12,
  },
  trigger_type: {
    key: 'trigger_type' as const,
    title: chartTitle('trigger_type'),
    dataAttr: 'trigger_type',
    lazyKey: 'trigger' as const,
    loader: loadTriggerTypeStats,
    exportKey: 'trigger_type' as const,
    option: triggerTypeOption,
    span: 12,
  },
  plan_trend: {
    key: 'plan_trend' as const,
    title: chartTitle('plan_trend'),
    dataAttr: 'plan_trend',
    lazyKey: 'plan' as const,
    loader: loadPlanTrend,
    exportKey: 'plan_trend' as const,
    option: planTrendOption,
    span: 12,
  },
  suite_trend: {
    key: 'suite_trend' as const,
    title: chartTitle('suite_trend'),
    dataAttr: 'suite_trend',
    lazyKey: 'suite' as const,
    loader: loadSuiteTrend,
    exportKey: 'suite_trend' as const,
    option: suiteTrendOption,
    span: 12,
  },
  module_defects: {
    key: 'module_defects' as const,
    title: chartTitle('module_defects'),
    dataAttr: 'module_defects',
    lazyKey: 'moduleDefects' as const,
    loader: loadModuleDefects,
    exportKey: 'module_defects' as const,
    option: moduleDefectsOption,
    span: 12,
  },
  case_type_distribution: {
    key: 'case_type_distribution' as const,
    title: chartTitle('case_type_distribution'),
    dataAttr: 'case_type_distribution',
    lazyKey: 'caseTypeDist' as const,
    loader: loadCaseTypeDistribution,
    exportKey: 'case_type_distribution' as const,
    option: caseTypeDistributionOption,
    span: 12,
  },
}))

const showFailureChart = computed(() => dashboardLayout.value.some(item => item.key === 'failure_top' && item.visible))

const visibleChartConfigs = computed(() =>
  dashboardLayout.value
    .filter(item => item.visible)
    .map(item => chartDefinitions.value[item.key]),
)

async function loadProjects() {
  try {
    const list = await projectApi.list()
    projectOptions.value = list.map(project => ({ label: project.name, value: project.id }))
    if (dashboardScope.value === 'project' && !projectId.value && projectOptions.value.length) {
      projectId.value = projectOptions.value[0].value
    }
  } catch {
  }
}

async function loadFirstScreen(generation = loadGeneration) {
  loading.value = true
  try {
    await Promise.all([
      loadOverview(generation),
      loadPassRateTrend(generation),
    ])
  } finally {
    if (isCurrentLoad(generation)) loading.value = false
  }
}

const canSeeServices = computed(() => hasAnyRole(auth.user?.role, ['admin', 'engineer']))

const degradedServiceCount = computed(() => serviceChecks.value.filter(check => check.status !== 'ok').length)

// 历史事件只供查看，不能据此判定当前仍有故障。
const workbenchVerdict = computed(() => {
  if (workbenchLoadFailed.value || workbenchLoading.value || loading.value) {
    return { tone: 'warning', text: t('dashboard.workbench.verdict_unavailable') }
  }
  if (workbench.todayFailed > 0) {
    return { tone: 'error', text: t('dashboard.workbench.verdict_failed', { count: workbench.todayFailed }) }
  }
  if (overviewLoadFailed.value || alertsLoadFailed.value ||
    (canSeeServices.value && (servicesLoading.value || !serviceOverviewStatus.value))) {
    return { tone: 'warning', text: t('dashboard.workbench.verdict_unavailable') }
  }
  if (degradedServiceCount.value > 0) {
    return { tone: 'warning', text: t('dashboard.workbench.verdict_services', { count: degradedServiceCount.value }) }
  }
  if (canSeeServices.value && serviceOverviewStatus.value !== 'ok') {
    return { tone: 'warning', text: t('dashboard.workbench.verdict_unavailable') }
  }
  return { tone: 'ok', text: t('dashboard.workbench.verdict_ok') }
})

async function loadServices() {
  if (!canSeeServices.value) return
  servicesLoading.value = true
  try {
    const overview = await remoteToolboxApi.overview()
    serviceOverviewStatus.value = overview.status
    // 有问题的排前面，但一项都不隐藏：截断会让「全绿」读起来像是已经全面检查过。
    const rank: Record<RemoteToolboxCheckItem['status'], number> = { error: 0, warning: 1, ok: 2 }
    serviceChecks.value = [...overview.checks].sort((a, b) => rank[a.status] - rank[b.status])
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      serviceOverviewStatus.value = 'ok'
      serviceChecks.value = [
        { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.2, resources: [] },
        { key: 'redis', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 2.1, resources: [] },
        { key: 'minio', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 3.5, resources: [] },
        { key: 'android_worker', category: 'execution', status: 'ok', code: 'online', latency_ms: 1.8, resources: [] },
      ]
      return
    }
    serviceOverviewStatus.value = null
    serviceChecks.value = []
  } finally {
    servicesLoading.value = false
  }
}

async function loadWorkbench(generation = loadGeneration) {
  workbenchLoading.value = true
  workbenchLoadFailed.value = false
  try {
    const params = currentTrendParams()
    const [trend, runs] = await Promise.all([
      statisticsApi.passRateTrend({ ...params, days: Math.min(params.days, 7), aggregate: 'daily' }),
      runApi.list({ page: 1, page_size: 5, project_id: params.project_id, case_type: params.case_type }),
    ])
    if (!isCurrentLoad(generation)) return
    const today = trend.find(item => isToday(item.date))
    workbench.todayRuns = today?.total ?? 0
    workbench.todayFailed = today ? Math.max(today.total - today.passed, 0) : 0
    workbench.alertCount = dashboardAlertEvents.value.length
    recentRuns.value = runs.items
    workbenchUpdatedAt.value = new Date().toLocaleTimeString(locale.value, { hour: '2-digit', minute: '2-digit' })
  } catch {
    if (!isCurrentLoad(generation)) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      workbench.todayRuns = 18
      workbench.todayFailed = 0
      workbench.pendingReviews = 2
      workbench.alertCount = 0
      recentRuns.value = [
        { id: 104, case_id: 12, case_title: '用户登录流程 - 账密正常鉴权', status: 'passed', created_at: new Date(Date.now() - 1000 * 60 * 15).toISOString(), duration_ms: 1840 },
        { id: 103, case_id: 15, case_title: '商品详情页加载与结算校验', status: 'passed', created_at: new Date(Date.now() - 1000 * 60 * 42).toISOString(), duration_ms: 3210 },
        { id: 102, case_id: 8, case_title: 'API 契约测试 - /v1/auth/token', status: 'passed', created_at: new Date(Date.now() - 1000 * 60 * 78).toISOString(), duration_ms: 450 },
      ] as unknown as RunListItem[]
      workbenchUpdatedAt.value = new Date().toLocaleTimeString(locale.value, { hour: '2-digit', minute: '2-digit' })
      return
    }
    workbenchLoadFailed.value = true
    recentRuns.value = []
    resetWorkbench()
  } finally {
    if (isCurrentLoad(generation)) workbenchLoading.value = false
  }
}

async function refreshLoadedCharts(generation = loadGeneration) {
  const tasks: Promise<void>[] = []
  for (const key of loadedCharts.value) {
    const loader = chartLoaders[key as ChartKey]
    if (loader) tasks.push(loader(generation))
  }
  if (tasks.length) await Promise.all(tasks)
}

async function loadOverview(generation = loadGeneration) {
  const params = currentDashboardParams()
  try {
    const data = await statisticsApi.overview(params)
    if (!isCurrentLoad(generation)) return
    overviewLoadFailed.value = false
    workbench.pendingReviews = data.pending_reviews
    Object.assign(overview, data)
  } catch {
    if (!isCurrentLoad(generation)) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      Object.assign(overview, {
        total_cases: 128,
        total_runs: 1420,
        pass_rate: 98.6,
        recent_runs_7d: 356,
      })
      return
    }
    overviewLoadFailed.value = true
    resetOverview()
  }
}

async function loadPassRateTrend(generation = loadGeneration) {
  const params = currentTrendParams()
  try {
    const data = await statisticsApi.passRateTrend(params)
    if (!isCurrentLoad(generation)) return
    const filled = fillPassRateGaps(data, params.days)
    passRateOption.value = buildPassRateOption(filled)
  } catch {
    if (isCurrentLoad(generation)) passRateOption.value = buildPassRateOption()
  }
}

async function loadDurationTrend(generation = loadGeneration) {
  const params = currentTrendParams()
  try {
    const data = await statisticsApi.durationTrend(params)
    if (!isCurrentLoad(generation)) return
    const filled = fillDurationGaps(data, params.days)
    durationOption.value = buildDurationOption(filled)
  } catch {
    if (isCurrentLoad(generation)) durationOption.value = buildDurationOption()
  }
}

async function loadFailureTop(generation = loadGeneration) {
  const params = currentDashboardParams()
  try {
    const data = await statisticsApi.failureTop({ ...params, top: 10 })
    if (!isCurrentLoad(generation)) return
    failureTopOption.value = buildFailureTopOption(data)
  } catch {
    if (isCurrentLoad(generation)) failureTopOption.value = buildFailureTopOption()
  }
}

async function loadExecutorTop(generation = loadGeneration) {
  const params = currentDashboardParams()
  try {
    const data = await statisticsApi.executorTop({ ...params, top: 10 })
    if (!isCurrentLoad(generation)) return
    executorTopOption.value = buildExecutorTopOption(data)
  } catch {
    if (isCurrentLoad(generation)) executorTopOption.value = buildExecutorTopOption()
  }
}

async function loadTriggerTypeStats(generation = loadGeneration) {
  try {
    const data = await statisticsApi.triggerTypeStats({ project_id: effectiveProjectId.value, days: days.value })
    if (!isCurrentLoad(generation)) return
    triggerTypeOption.value = buildTriggerTypeOption(data)
  } catch {
    if (isCurrentLoad(generation)) triggerTypeOption.value = buildTriggerTypeOption()
  }
}

async function loadPlanTrend(generation = loadGeneration) {
  const params = currentAggregateParams()
  try {
    const data = await statisticsApi.planTrend(params)
    if (!isCurrentLoad(generation)) return
    planTrendOption.value = buildAggregateTrendOption(data, t('dashboard.charts.plan'))
  } catch {
    if (isCurrentLoad(generation)) planTrendOption.value = buildAggregateTrendOption([], t('dashboard.charts.plan'))
  }
}

async function loadSuiteTrend(generation = loadGeneration) {
  const params = currentAggregateParams()
  try {
    const data = await statisticsApi.suiteTrend(params)
    if (!isCurrentLoad(generation)) return
    suiteTrendOption.value = buildAggregateTrendOption(data, t('dashboard.charts.suite'))
  } catch {
    if (isCurrentLoad(generation)) suiteTrendOption.value = buildAggregateTrendOption([], t('dashboard.charts.suite'))
  }
}

async function loadCaseTypeDistribution(generation = loadGeneration) {
  const params = currentDashboardParams()
  try {
    const data = await statisticsApi.caseTypeDistribution({ project_id: params.project_id, days: params.days })
    if (!isCurrentLoad(generation)) return
    caseTypeDistributionOption.value = buildCaseTypeDistributionOption(data)
  } catch {
    if (isCurrentLoad(generation)) caseTypeDistributionOption.value = buildCaseTypeDistributionOption()
  }
}

async function loadModuleDefects(generation = loadGeneration) {
  try {
    const data = await statisticsApi.moduleDefects({ project_id: effectiveProjectId.value, days: days.value })
    if (isCurrentLoad(generation)) moduleDefectsOption.value = buildModuleDefectsOption(data)
  } catch {
    if (isCurrentLoad(generation)) moduleDefectsOption.value = buildModuleDefectsOption()
  }
}

async function refreshDashboard() {
  const generation = ++loadGeneration
  await loadFirstScreen(generation)
  if (!isCurrentLoad(generation)) return
  await loadDashboardAlerts(generation)
  if (!isCurrentLoad(generation)) return
  await loadWorkbench(generation)
  if (!isCurrentLoad(generation)) return
  await refreshLoadedCharts(generation)
}

watch(
  () => [querySingleValue(route?.query?.scope), querySingleValue(route?.query?.project_id)] as const,
  ([nextScope, rawProjectId]) => {
    const parsedId = rawProjectId ? Number(rawProjectId) : undefined
    const validId = parsedId && Number.isInteger(parsedId) && parsedId > 0 ? parsedId : undefined
    if (nextScope === 'project' && validId) {
      if (projectId.value !== validId) projectId.value = validId
      if (dashboardScope.value !== 'project') dashboardScope.value = 'project'
    } else if (nextScope === 'global' || (!nextScope && !validId)) {
      if (dashboardScope.value !== 'global') dashboardScope.value = 'global'
    } else if (!nextScope && validId && dashboardScope.value === 'project' && projectId.value !== validId) {
      projectId.value = validId
    }
  },
)

watch([dashboardScope, projectId, days, caseType, aggregate], async () => {
  syncFiltersToRoute()
  await refreshDashboard()
})

watch(dashboardScope, (scope) => {
  try {
    localStorage.setItem(DASHBOARD_SCOPE_KEY, scope)
  } catch {
  }
  if (scope === 'project' && !projectId.value && projectOptions.value.length) {
    projectId.value = projectOptions.value[0].value
  }
})

watch(projectId, (id) => {
  try {
    if (id) localStorage.setItem(DASHBOARD_PROJECT_KEY, String(id))
    else localStorage.removeItem(DASHBOARD_PROJECT_KEY)
  } catch {
  }
})

watch([days, caseType, aggregate], ([nextDays, nextCaseType, nextAggregate]) => {
  try {
    localStorage.setItem(DASHBOARD_DAYS_KEY, String(nextDays))
    if (nextCaseType) localStorage.setItem(DASHBOARD_CASE_TYPE_KEY, nextCaseType)
    else localStorage.removeItem(DASHBOARD_CASE_TYPE_KEY)
    if (nextAggregate !== 'auto') localStorage.setItem(DASHBOARD_AGGREGATE_KEY, nextAggregate)
    else localStorage.removeItem(DASHBOARD_AGGREGATE_KEY)
  } catch {
  }
})

function withUpdatedVolumeBarTheme<
  S extends { type: string },
  T extends { series: S[] },
>(option: T): T {
  if (option.series.length < 2) return option
  return {
    ...option,
    series: option.series.map((seriesItem, idx) =>
      idx === 1 && seriesItem.type === 'bar'
        ? {
            ...seriesItem,
            itemStyle: {
              color: runVolumeBarColor(),
              borderColor: runVolumeBarBorderColor(),
              borderWidth: 1,
            },
          }
        : seriesItem,
    ),
  }
}

watch(isDarkTheme, () => {
  passRateOption.value = withUpdatedVolumeBarTheme(passRateOption.value)
  planTrendOption.value = withUpdatedVolumeBarTheme(planTrendOption.value)
  suiteTrendOption.value = withUpdatedVolumeBarTheme(suiteTrendOption.value)
})

watch(dashboardLayout, (layout) => {
  saveDashboardLayoutLocal(layout)
  if (!applyingRemoteLayout.value) {
    void saveDashboardLayoutSetting(layout)
  }
}, { deep: true })

// 语言切换：重新拉取数据以让 echarts 配置中的 t() 文案刷新
watch(locale, async () => {
  const generation = ++loadGeneration
  await loadFirstScreen(generation)
  if (!isCurrentLoad(generation)) return
  await refreshLoadedCharts(generation)
})

onMounted(() => {
  syncFiltersToRoute()
  void loadDashboardLayoutSetting()
  void loadProjects()
  void loadFirstScreen()
  void loadStorageAlert()
  void loadServices()
  const generation = loadGeneration
  void loadDashboardAlerts(generation).then(() => {
    if (isCurrentLoad(generation)) void loadWorkbench(generation)
  })
})

async function loadStorageAlert() {
  try {
    const resp = await storageApi.getAlert()
    storageAlert.value = resp?.alert ?? null
  } catch {
    storageAlert.value = null
  }
}

async function loadDashboardAlerts(generation = loadGeneration) {
  alertsLoadFailed.value = false
  if (!canSeeServices.value || dashboardScope.value !== 'project' || !projectId.value) {
    if (!isCurrentLoad(generation)) return
    dashboardAlertEvents.value = []
    workbench.alertCount = 0
    return
  }
  try {
    const data = await dashboardAlertApi.listEvents({
      project_id: projectId.value,
      limit: 3,
    })
    if (!isCurrentLoad(generation)) return
    dashboardAlertEvents.value = data
    workbench.alertCount = dashboardAlertEvents.value.length
  } catch {
    if (!isCurrentLoad(generation)) return
    alertsLoadFailed.value = true
    dashboardAlertEvents.value = []
    workbench.alertCount = 0
  }
}

function formatAlertTime(value?: string | null) {
  return formatLocalDateTime(value)
}
</script>

<style scoped>
.dashboard {
  container-type: inline-size;
  padding: 10px clamp(0px, 2vw - 8px, 26px) 30px;
  color: var(--c-text);
  font-variant-numeric: tabular-nums;
}
.dashboard-toolbar, .toolbar-left, .toolbar-right, .section-heading, .recent-actions, .totals {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.dashboard-toolbar, .section-heading {
  justify-content: space-between;
}
.dashboard h1, .dashboard h2 {
  margin: 0;
  color: inherit;
  font-weight: 600;
  line-height: 1.45;
}
.dashboard h1 {
  font-size: 23px;
  letter-spacing: -0.02em;
}
.dashboard h2 { font-size: 16px; }
.toolbar-left { gap: 12px; }
.scope-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.scope-badge.is-project {
  border-color: var(--c-primary-border-hover);
  background: var(--c-primary-soft);
  color: var(--c-primary);
}
.toolbar-right { max-width: 100%; }
.project-filter { width: 160px; }
.type-filter { width: 130px; }
.period-filter { width: 128px; }
.updated-time, .totals {
  color: var(--c-text-tertiary);
  font-size: 13px;
}
.workbench-verdict {
  margin-top: 6px;
  font-size: 13px;
  color: var(--c-text-secondary);
}
.workbench-verdict-warning, .service-overall, .service-unavailable { color: var(--c-warning); }
/* 失败数已有醒目的操作入口，避免重复显示相同告警。 */
.workbench-verdict-error {
  position: absolute;
  clip-path: inset(50%);
  width: 1px;
  height: 1px;
  overflow: hidden;
}
.dashboard button:not(.ant-btn) {
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  font-family: inherit;
  transition: color var(--duration-fast), background-color var(--duration-fast);
}
.dashboard button:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}
.metrics {
  margin: 18px 0 22px;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.dashboard .metrics .metric {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  color: var(--c-text-tertiary);
  text-align: start;
  min-width: 0;
  padding: 16px 18px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  transition: border-color var(--duration-fast), box-shadow var(--duration-fast);
}
.dashboard .metrics .metric:hover {
  border-color: var(--c-border-strong);
  box-shadow: var(--shadow-xs);
}
.metric-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-width: 0;
}
.metric-period-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
}
.workbench-card-value {
  color: var(--c-text);
  font-size: 30px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.025em;
  overflow-wrap: anywhere;
}
.metrics button:hover .workbench-card-value { color: var(--c-primary); }
.failure-value {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.has-failures .workbench-card-value, .failure-link { color: var(--c-error); }
.failure-link {
  padding: 2px 6px;
  border-radius: var(--radius-xs);
  background: var(--c-error-soft);
  font-size: 12px;
}
.has-failures:hover .failure-link { text-decoration: underline; }
.section-heading { margin-bottom: 10px; }
.recent-actions { gap: 18px; }
.text-action {
  min-height: 30px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--c-primary);
}
.text-action:hover { color: var(--c-primary-hover); text-decoration: underline; }
.runs-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}
.runs-table th, .runs-table td {
  text-align: left;
  padding: 10px 14px;
  border-bottom: 1px solid var(--c-border-subtle);
}
.runs-table th {
  padding-block: 8px;
  background: var(--c-table-head-bg);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.runs-table tr { position: relative; }
.runs-table tbody tr { cursor: pointer; }
.runs-table tbody tr:hover, .runs-table tbody tr:focus-within { background: var(--c-bg-subtle); }
.runs-table tbody tr:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: -2px;
}
.run-name { width: 41%; }
.run-link {
  text-align: left;
  font-weight: 500;
  font-size: 14px;
  color: var(--c-text);
  overflow-wrap: anywhere;
}
.run-link::after {
  content: '';
  position: absolute;
  inset: 0;
}
.run-link:hover { color: var(--c-primary); }
.run-meta {
  position: relative;
  z-index: 1;
  pointer-events: none;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.run-project-tag {
  display: inline-flex;
  align-items: center;
  padding: 0 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 11px;
  line-height: 1.5;
}
.run-code-sub {
  font-family: var(--font-mono);
  font-size: 11px;
}
.run-id, .run-time, .run-duration {
  font: 13px/1.55 var(--font-mono);
  color: var(--c-text-secondary);
  white-space: nowrap;
}
.run-time .anticon {
  float: right;
  margin: 5px 0 0 10px;
  font-size: 11px;
  color: var(--c-text-tertiary);
}
.run-status, .service-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--c-text-secondary);
  white-space: nowrap;
}
.run-status::before, .service-state::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.run-status-passed, .service-state-ok { color: var(--c-success); }
.run-status-running { color: var(--c-info); }
.run-status-failed, .run-status-error, .service-state-error { color: var(--c-error); }
.service-state-warning { color: var(--c-warning); }
.totals {
  margin: 14px 0 26px;
  gap: 6px 24px;
}
.totals b { margin-left: 5px; font-weight: 600; color: var(--c-text); }
.insights {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 26px;
}
.service-status {
  grid-column: 9 / -1;
  grid-row: 1;
  padding-inline-start: 26px;
  border-inline-start: 1px solid var(--c-border);
  font-size: 13px;
}
.service-row, .dashboard .service-row.alert-link {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  gap: 12px;
  padding-block: 10px;
  border-bottom: 1px solid var(--c-border-subtle);
  overflow-wrap: anywhere;
}
.alert-link { text-align: left; color: var(--c-text-secondary); }
.alert-link span:last-child { text-align: right; }
.alert-link:hover { color: var(--c-primary); }
.chart-section {
  min-width: 0;
  grid-column: span 6;
  scroll-margin-top: 68px;
}
.chart-wide, .empty-state { grid-column: 1 / -1; }
.with-services .chart-lead, .with-services .empty-state { grid-column: 1 / 9; grid-row: 1; }
.chart-section :deep(.ant-card) {
  background: transparent;
  box-shadow: none;
  border: 0;
}
.chart-section :deep(.ant-card-head) {
  padding: 0;
  min-height: 30px;
  border: 0;
  color: var(--c-text);
}
.chart-section :deep(.ant-card-body) { padding: 12px 0 0; }
.dashboard-chart-canvas { width: 100%; height: 280px; }
.chart-lead[data-dashboard-chart="pass_rate_trend"] .dashboard-chart-canvas { height: 210px; }
@container (max-width: 970px) {
  .insights { gap: 24px 16px; }
  .service-status { padding-inline-start: 16px; grid-column: 8 / -1; }
  .with-services .chart-lead, .with-services .empty-state { grid-column: 1 / 8; }
  .runs-table th, .runs-table td { padding-inline: 8px; }
  .run-name { width: 34%; }
}
@container (max-width: 780px) {
  .insights { grid-template-columns: minmax(0, 1fr); }
  .chart-section, .with-services .chart-lead, .with-services .empty-state, .service-status {
    grid-column: 1;
    grid-row: auto;
  }
  .chart-lead, .empty-state { order: -1; }
  .service-status { padding: 0; border: 0; }
  .workbench-card-value { font-size: 26px; }
  .failure-link { display: none; }
  .runs-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .runs-table tbody, .runs-table { display: block; }
  .runs-table tr {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 4px 12px;
    align-items: center;
    grid-template-areas: "name name result" "id time duration";
    border-bottom: 1px solid var(--c-border);
    padding: 10px 0;
  }
  .runs-table td { border: 0; padding: 0; width: auto; }
  .runs-table .run-result { grid-area: result; text-align: right; }
  .run-name { grid-area: name; min-width: 0; }
  .run-id { grid-area: id; font-size: 12px; }
  .run-time { grid-area: time; font-size: 12px; white-space: normal; }
  .run-time .anticon { display: none; }
  .runs-table .run-duration { grid-area: duration; font-size: 12px; text-align: right; }
}
@container (min-width: 701px) and (max-width: 800px) {
  .toolbar-right { gap: 8px; }
  .project-filter { width: 112px; }
  .type-filter { width: 104px; }
}
@container (max-width: 700px) {
  .toolbar-right {
    display: grid;
    width: 100%;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .toolbar-right > * { width: 100%; min-width: 0; }
  .toolbar-right:has(.project-filter) > :first-child { grid-column: 1 / -1; }
  .toolbar-right :deep(.ant-btn) { padding-inline: 6px; font-size: 13px; }
  .settings-icon { display: none; }
  .toolbar-right :deep(.ant-segmented-item-label) { padding-inline: 5px; }
  .toolbar-right :deep(.ant-segmented-item) { flex: 1; text-align: center; }
}
@container (max-width: 595px) {
  .metrics { grid-template-columns: 1fr 1fr; gap: 10px; }
  .section-heading, .recent-actions { gap: 8px; }
  .dashboard h1 { font-size: 21px; }
  .totals { gap: 6px 14px; }
  .service-row, .dashboard .service-row.alert-link, .text-action { min-height: 40px; }
}
.layout-row {
  min-height: 44px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--c-border-subtle);
}
.drag-handle {
  cursor: grab;
  color: var(--c-text-tertiary);
  font-size: 16px;
}
</style>
