<template>
  <div class="graphite-page report-page">
    <header class="view-heading">
      <h1>{{ t('report_center.title') }}</h1>
      <div class="view-actions">
        <a-select
          v-model:value="projectId"
          allow-clear
          show-search
          :filter-option="filterProject"
          :placeholder="t('report_center.all_projects')"
          :options="projectOptions"
          class="project-select"
        />
        <a-select v-model:value="days" :options="dayOptions" class="days-select" />
        <a-button :loading="loading" @click="loadReport">{{ t('report_center.refresh') }}</a-button>
        <a-button :loading="exporting" @click="exportTrend">{{ t('report_center.export_trend') }}</a-button>
        <a-button type="text" @click="openAsset('/cases')">{{ t('menu.cases') }}</a-button>
        <a-button type="text" @click="openAsset('/suites')">{{ t('menu.suites') }}</a-button>
        <a-button type="text" @click="openAsset('/plans')">{{ t('menu.plans') }}</a-button>
      </div>
    </header>

    <a-alert
      v-if="loadError"
      class="report-alert"
      type="warning"
      show-icon
      :message="t('report_center.load_failed')"
      :description="t('report_center.load_failed_hint')"
    />

    <a-spin :spinning="loading">
      <section class="metric-strip">
        <div>
          <span>{{ t('report_center.score.title') }}</span>
          <strong>{{ overview.quality_score.toFixed(1) }}<small> / 100</small></strong>
          <small>{{ qualityLabel }}</small>
        </div>
        <div>
          <span>{{ t('report_center.metrics.runs_in_period') }}</span>
          <strong>{{ overview.total_runs }}</strong>
          <small>{{ t('report_center.metrics.passed') }} {{ overview.passed_runs }}</small>
        </div>
        <div>
          <span>{{ t('report_center.metrics.case_coverage') }}</span>
          <strong>{{ overview.coverage_rate.toFixed(1) }}%</strong>
          <small>{{ t('report_center.metrics.executed_cases') }} {{ overview.executed_cases }} / {{ overview.total_cases }}</small>
        </div>
        <div>
          <span>{{ t('report_center.metrics.pass_rate') }}</span>
          <strong>{{ overview.pass_rate.toFixed(1) }}%</strong>
          <small :class="{ 'has-errors': overview.failed_runs + overview.error_runs }">
            {{ t('report_center.metrics.failed_error') }} {{ overview.failed_runs + overview.error_runs }}
          </small>
        </div>
      </section>

      <section class="report-two-column">
        <article class="report-card trend-card">
          <div class="card-heading">
            <div>
              <h2>{{ t('report_center.trend.title') }}</h2>
            </div>
            <span class="card-note">{{ t('report_center.trend.note') }}</span>
          </div>
          <v-chart :key="chartTheme" class="trend-chart" :option="trendOption" :theme="chartTheme" autoresize />
        </article>

        <article class="report-card health-card">
          <div class="card-heading">
            <div>
              <h2>{{ t('report_center.health.title') }}</h2>
            </div>
          </div>
          <div class="score-breakdown">
            <div v-for="item in scoreBreakdown" :key="item.key" class="score-breakdown-item">
              <div class="breakdown-label">
                <span>{{ item.label }}</span>
                <strong>{{ item.value.toFixed(1) }}%</strong>
              </div>
              <div class="breakdown-track"><span :style="{ width: `${Math.min(item.value, 100)}%` }" /></div>
            </div>
          </div>
          <p class="health-note">{{ t('report_center.score.formula') }}</p>
          <div class="health-list">
            <div class="health-row">
              <span>{{ t('report_center.health.total_cases') }}</span>
              <strong>{{ overview.total_cases }}</strong>
            </div>
            <div class="health-row">
              <span>{{ t('report_center.health.avg_duration') }}</span>
              <strong>{{ formatDuration(overview.avg_duration_ms) }}</strong>
            </div>
            <div class="health-row" :class="{ 'value-warning': overview.open_defects }">
              {{ t('report_center.score.open_defects', { count: overview.open_defects }) }}
            </div>
          </div>
          <p class="health-note">{{ t('report_center.health.definition') }}</p>
        </article>
      </section>

      <section class="report-card protocol-card">
        <div class="card-heading runs-heading">
          <div>
            <h2>{{ t('report_center.protocol.title') }}</h2>
          </div>
          <span class="card-note">{{ t('report_center.protocol.note') }}</span>
        </div>
        <div v-if="overview.case_type_stats.length" class="protocol-list">
          <div v-for="item in overview.case_type_stats" :key="item.case_type" class="protocol-row">
            <div class="protocol-row-top">
              <strong>{{ caseTypeLabel(item.case_type) }}</strong>
              <span>{{ item.pass_rate.toFixed(1) }}%</span>
            </div>
            <div class="protocol-track"><span :style="{ width: `${Math.max(0, Math.min(item.pass_rate, 100))}%` }" /></div>
            <div class="protocol-meta">
              <span>{{ t('report_center.protocol.runs', { count: item.total_runs }) }}</span>
              <span>{{ t('report_center.protocol.result', { passed: item.passed_runs, failed: item.failed_runs + item.error_runs }) }}</span>
            </div>
          </div>
        </div>
        <a-empty v-else :description="t('report_center.protocol.empty')" />
      </section>

      <section class="report-card runs-card">
        <div class="card-heading runs-heading">
          <div>
            <h2>{{ t('report_center.runs.title') }}</h2>
          </div>
          <span class="card-note">{{ t('report_center.runs.note') }}</span>
        </div>
        <a-table v-if="overview.recent_runs.length" class="records-table" :scroll="{ x: 760 }" :data-source="overview.recent_runs" :columns="runColumns" :pagination="false" row-key="id" size="small">
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'run'">
              <button class="run-link" type="button" @click="openRun(record.id)">
                <span>#{{ record.id }}</span>
                <strong>{{ record.case_name }}</strong>
              </button>
            </template>
            <template v-else-if="column.key === 'case_type'">
              {{ caseTypeLabel(record.case_type) }}
            </template>
            <template v-else-if="column.key === 'status'">
              <span class="record-state" :data-status="record.status">{{ statusLabel(record.status) }}</span>
            </template>
            <template v-else-if="column.key === 'duration'">
              {{ formatDuration(record.duration_ms) }}
            </template>
            <template v-else-if="column.key === 'created_at'">
              {{ formatTime(record.created_at) }}
            </template>
          </template>
        </a-table>
        <a-empty v-if="!loading && !overview.recent_runs.length" :description="t('report_center.runs.empty')" />
      </section>

      <section class="report-card compare-card">
        <div class="card-heading runs-heading">
          <div>
            <h2>{{ t('report_center.compare.title') }}</h2>
          </div>
          <span class="card-note">{{ t('report_center.compare.note') }}</span>
        </div>
        <div class="compare-controls">
          <div class="compare-select">
            <label>{{ t('report_center.compare.baseline') }}</label>
            <a-select v-model:value="baselineRunId" :options="runOptions" :placeholder="t('report_center.compare.select_run')" @change="syncCurrentRun" />
          </div>
          <span class="compare-arrow">→</span>
          <div class="compare-select">
            <label>{{ t('report_center.compare.current') }}</label>
            <a-select v-model:value="currentRunId" :options="runOptions" :placeholder="t('report_center.compare.select_run')" @change="syncBaselineRun" />
          </div>
          <a-button type="primary" :disabled="!canCompare" :loading="compareLoading" @click="compareRuns">
            {{ t('report_center.compare.action') }}
          </a-button>
        </div>
        <a-alert v-if="compareError" type="warning" show-icon :message="compareError" />
        <div v-if="comparison" class="comparison-result">
          <div class="comparison-banner" :class="comparison.has_regression ? 'is-regression' : 'is-improved'">
            <strong>{{ comparison.has_regression ? t('report_center.compare.regression') : t('report_center.compare.no_regression') }}</strong>
            <span>{{ comparison.current.case_name }} · #{{ comparison.baseline.id }} → #{{ comparison.current.id }}</span>
          </div>
          <a-table class="records-table" :scroll="{ x: 540 }" :data-source="comparison.metrics" :columns="compareColumns" :pagination="false" row-key="key" size="small">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'delta'">
                <span :class="metricDeltaClass(record)">{{ formatDelta(record.delta, record.unit) }}</span>
              </template>
            </template>
          </a-table>

          <div v-if="stepDiffSummaryTags.length || (comparison.step_diffs && comparison.step_diffs.length)" class="step-diff-section">
            <div class="step-diff-header">
              <strong>{{ t('report_center.compare.step_diff_title') }}</strong>
              <div class="step-diff-tags">
                <a-tag v-for="item in stepDiffSummaryTags" :key="item.key" :color="item.color">
                  {{ item.label }}: {{ item.count }}
                </a-tag>
              </div>
            </div>
            <a-table
              v-if="comparison.step_diffs && comparison.step_diffs.length"
              :data-source="comparison.step_diffs"
              :columns="stepDiffColumns"
              :pagination="false"
              row-key="step_order"
              size="small"
              :scroll="{ x: 860 }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'step_name'">
                  <span>{{ record.step_name }}</span>
                  <a-tag v-if="record.name_changed" color="purple" class="step-rename-tag">
                    {{ t('report_center.compare.name_changed') }}
                  </a-tag>
                </template>
                <template v-else-if="column.key === 'change'">
                  <a-tag :color="stepChangeColor(record.change)">
                    {{ t(`report_center.compare.changes.${record.change}`, record.change) }}
                  </a-tag>
                </template>
                <template v-else-if="column.key === 'base'">
                  <template v-if="record.base">
                    <span class="record-state" :data-status="record.base.status">{{ statusLabel(record.base.status) }}</span>
                    <span class="step-duration-text">{{ formatDuration(record.base.duration_ms) }}</span>
                  </template>
                  <span v-else>-</span>
                </template>
                <template v-else-if="column.key === 'current'">
                  <template v-if="record.current">
                    <span class="record-state" :data-status="record.current.status">{{ statusLabel(record.current.status) }}</span>
                    <span class="step-duration-text">{{ formatDuration(record.current.duration_ms) }}</span>
                  </template>
                  <span v-else>-</span>
                </template>
                <template v-else-if="column.key === 'duration_delta_ms'">
                  <span
                    v-if="record.duration_delta_ms != null"
                    :class="record.duration_delta_ms > 0 ? 'delta-bad' : record.duration_delta_ms < 0 ? 'delta-good' : 'delta-neutral'"
                  >
                    {{ formatDelta(record.duration_delta_ms, 'ms') }}
                  </span>
                  <span v-else>-</span>
                </template>
                <template v-else-if="column.key === 'error_detail'">
                  <span v-if="record.current?.error_message || record.base?.error_message" class="step-error-text">
                    {{ record.current?.error_message || record.base?.error_message }}
                  </span>
                  <span v-else>-</span>
                </template>
              </template>
            </a-table>
            <a-empty v-else :description="t('report_center.compare.no_step_diffs')" />
          </div>
        </div>
      </section>
    </a-spin>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import VChart from 'vue-echarts'
import { statisticsApi, projectApi, reportApi, type ProjectItem, type ReportCompareItem, type ReportOverviewItem } from '@/api'
import { useChartTheme } from '@/utils/chartTheme'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const { chartTheme } = useChartTheme()

const projects = ref<ProjectItem[]>([])
const projectId = ref<number | undefined>(positiveInt(route.query.project_id))
const days = ref(reportDays(route.query.days))
const loading = ref(false)
const exporting = ref(false)
const loadError = ref(false)
const compareLoading = ref(false)
const compareError = ref('')
const baselineRunId = ref<number | undefined>()
const currentRunId = ref<number | undefined>()
const comparison = ref<ReportCompareItem | null>(null)
let requestSerial = 0

const emptyOverview = (selectedProjectId = projectId.value, selectedDays = days.value): ReportOverviewItem => ({
  project_id: selectedProjectId ?? null,
  days: selectedDays,
  total_cases: 0,
  executed_cases: 0,
  coverage_rate: 0,
  total_runs: 0,
  passed_runs: 0,
  failed_runs: 0,
  error_runs: 0,
  pass_rate: 0,
  avg_duration_ms: null,
  open_defects: 0,
  defect_health_rate: 100,
  quality_score: 0,
  trend: [],
  case_type_stats: [],
  recent_runs: [],
})
const overview = reactive<ReportOverviewItem>(emptyOverview())

const projectOptions = computed(() => projects.value.map((item) => ({ label: item.name, value: item.id })))
const dayOptions = computed(() => [
  { label: t('report_center.days.7'), value: 7 },
  { label: t('report_center.days.30'), value: 30 },
  { label: t('report_center.days.90'), value: 90 },
  { label: t('report_center.days.365'), value: 365 },
])
function buildRunOptions() {
  return overview.recent_runs.map((run) => ({
    label: `#${run.id} · ${run.case_name} · ${statusLabel(run.status)}`,
    value: run.id,
  }))
}
const runOptions = computed(() => buildRunOptions())
const qualityLabel = computed(() => {
  if (overview.quality_score >= 90) return t('report_center.score.excellent')
  if (overview.quality_score >= 75) return t('report_center.score.good')
  if (overview.quality_score >= 60) return t('report_center.score.watch')
  return t('report_center.score.risk')
})
const scoreBreakdown = computed(() => [
  { key: 'pass', label: t('report_center.score.pass_rate'), value: overview.pass_rate },
  { key: 'coverage', label: t('report_center.score.coverage'), value: overview.coverage_rate },
  { key: 'defect', label: t('report_center.score.defect_health'), value: overview.defect_health_rate },
])
const canCompare = computed(() => {
  const baseline = overview.recent_runs.find((run) => run.id === baselineRunId.value)
  const current = overview.recent_runs.find((run) => run.id === currentRunId.value)
  return Boolean(baseline && current && baseline.id !== current.id && baseline.case_id === current.case_id)
})

const trendOption = computed(() => ({
  grid: { left: 44, right: 42, top: 44, bottom: 28 },
  tooltip: { trigger: 'axis' },
  legend: { top: 0, right: 0, data: [t('report_center.trend.runs'), t('report_center.trend.pass_rate')] },
  xAxis: { type: 'category', axisLabel: { hideOverlap: true, formatter: (date: string) => date.slice(5) }, data: overview.trend.map((item) => item.date) },
  yAxis: [
    { type: 'value', minInterval: 1 },
    { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' }, splitLine: { show: false } },
  ],
  series: [
    { name: t('report_center.trend.runs'), type: 'bar', yAxisIndex: 0, barMaxWidth: 22, itemStyle: { opacity: 0.38 }, data: overview.trend.map((item) => item.total) },
    { name: t('report_center.trend.pass_rate'), type: 'line', yAxisIndex: 1, showSymbol: overview.trend.length < 15, symbolSize: 5, data: overview.trend.map((item) => item.pass_rate) },
  ],
}))

const runColumns = computed(() => [
  { title: t('report_center.runs.run'), key: 'run' },
  { title: t('report_center.runs.type'), key: 'case_type', width: 110 },
  { title: t('report_center.runs.status'), key: 'status', width: 110 },
  { title: t('report_center.runs.duration'), key: 'duration', width: 120 },
  { title: t('report_center.runs.created_at'), key: 'created_at', width: 170 },
])
const compareColumns = computed(() => [
  { title: t('report_center.compare.metric'), dataIndex: 'label', key: 'label' },
  { title: t('report_center.compare.baseline_value'), dataIndex: 'baseline', key: 'baseline' },
  { title: t('report_center.compare.current_value'), dataIndex: 'current', key: 'current' },
  { title: t('report_center.compare.delta'), key: 'delta' },
])
const stepDiffColumns = computed(() => [
  { title: t('report_center.compare.step_order'), dataIndex: 'step_order', key: 'step_order', width: 76 },
  { title: t('report_center.compare.step_name'), dataIndex: 'step_name', key: 'step_name', width: 220 },
  { title: t('report_center.compare.change_type'), key: 'change', width: 110 },
  { title: t('report_center.compare.baseline_step'), key: 'base', width: 150 },
  { title: t('report_center.compare.current_step'), key: 'current', width: 150 },
  { title: t('report_center.compare.duration_delta'), key: 'duration_delta_ms', width: 110 },
  { title: t('report_center.compare.error_detail'), key: 'error_detail' },
])
const stepDiffSummaryTags = computed(() => {
  const summary = comparison.value?.step_summary as
    | (NonNullable<typeof comparison.value>['step_summary'] & { status_changed?: number })
    | undefined
  if (!summary) return []
  const entries = [
    { key: 'regressed', count: summary.regressed, color: 'red' },
    { key: 'fixed', count: summary.fixed, color: 'green' },
    { key: 'still_failing', count: summary.still_failing, color: 'orange' },
    { key: 'status_changed', count: summary.status_changed ?? 0, color: 'gold' },
    { key: 'added', count: summary.added, color: 'blue' },
    { key: 'removed', count: summary.removed, color: 'purple' },
    { key: 'unchanged', count: summary.unchanged, color: 'default' },
  ]
  return entries
    .filter((item) => item.count > 0)
    .map((item) => ({
      ...item,
      label: t(`report_center.compare.changes.${item.key}`),
    }))
})

function stepChangeColor(change: string) {
  return (
    {
      regressed: 'red',
      fixed: 'green',
      still_failing: 'orange',
      status_changed: 'gold',
      added: 'blue',
      removed: 'purple',
      unchanged: 'default',
    } as Record<string, string>
  )[change] || 'default'
}

function positiveInt(value: unknown) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function reportDays(value: unknown) {
  const parsed = positiveInt(value)
  return parsed === 7 || parsed === 30 || parsed === 90 || parsed === 365 ? parsed : 30
}

function filterProject(input: string, option: any) {
  return String(option.label || '').toLowerCase().includes(input.toLowerCase())
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function formatDuration(value?: number | null) {
  if (value == null) return '-'
  if (value < 1000) return `${Math.round(value)} ms`
  return `${(value / 1000).toFixed(1)} s`
}

function formatDelta(value: number, unit?: string | null) {
  const prefix = value > 0 ? '+' : ''
  return `${prefix}${Number.isInteger(value) ? value : value.toFixed(1)}${unit ? ` ${unit}` : ''}`
}

function metricDeltaClass(record: Record<string, any>) {
  const bad = record.key === 'failed_steps' || record.key === 'error_steps' || record.key === 'duration_ms'
  if (!bad || record.delta === 0) return 'delta-neutral'
  return record.delta > 0 ? 'delta-bad' : 'delta-good'
}

function statusLabel(status: string) {
  return t(`report_center.status.${status}`, status)
}

function caseTypeLabel(caseType: string) {
  return t(`report_center.case_type.${caseType}`, caseType)
}

function findComparableRunPair(runs: ReportOverviewItem['recent_runs']) {
  for (const current of runs) {
    const baseline = runs.find((candidate) => candidate.id !== current.id && candidate.case_id === current.case_id)
    if (baseline) return { baselineId: baseline.id, currentId: current.id }
  }
  return { baselineId: undefined, currentId: undefined }
}

function setComparableRunPair(runs: ReportOverviewItem['recent_runs']) {
  const baseline = runs.find((run) => run.id === baselineRunId.value)
  const current = runs.find((run) => run.id === currentRunId.value)
  if (baseline && current && baseline.id !== current.id && baseline.case_id === current.case_id) return
  const pair = findComparableRunPair(runs)
  baselineRunId.value = pair.baselineId
  currentRunId.value = pair.currentId
}

function syncCurrentRun() {
  comparison.value = null
  compareError.value = ''
  const baseline = overview.recent_runs.find((run) => run.id === baselineRunId.value)
  if (!baseline) {
    currentRunId.value = undefined
    return
  }
  currentRunId.value = overview.recent_runs.find(
    (run) => run.case_id === baseline.case_id && run.id !== baseline.id,
  )?.id
}

function syncBaselineRun() {
  comparison.value = null
  compareError.value = ''
  const current = overview.recent_runs.find((run) => run.id === currentRunId.value)
  if (!current) {
    baselineRunId.value = undefined
    return
  }
  baselineRunId.value = overview.recent_runs.find(
    (run) => run.case_id === current.case_id && run.id !== current.id,
  )?.id
}

function openRun(runId: number) {
  void router.push({
    name: 'run-detail',
    params: { runId },
    query: projectId.value ? { project_id: String(projectId.value) } : undefined,
  })
}

function openAsset(path: '/cases' | '/suites' | '/plans') {
  void router.push({
    path,
    query: projectId.value ? { project_id: String(projectId.value) } : undefined,
  })
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      projectId.value = 1
      void loadReport()
      return
    }
    projects.value = []
  }
}

async function loadReport() {
  const serial = ++requestSerial
  loading.value = true
  loadError.value = false
  try {
    const result = await reportApi.overview({ project_id: projectId.value, days: days.value, recent_limit: 20 })
    if (serial !== requestSerial) return
    Object.assign(overview, result)
    setComparableRunPair(result.recent_runs)
    comparison.value = null
    compareError.value = ''
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      Object.assign(overview, {
        project_id: projectId.value || 1,
        days: days.value,
        quality_score: 96.8,
        total_cases: 128,
        executed_cases: 126,
        coverage_rate: 98.4,
        total_runs: 1420,
        passed_runs: 1400,
        failed_runs: 15,
        error_runs: 5,
        pass_rate: 98.6,
        avg_duration_ms: 1420,
        trend: [
          { date: '2026-09-01', total_runs: 180, passed_runs: 178, pass_rate: 98.8, avg_duration_ms: 1400 },
          { date: '2026-09-02', total_runs: 210, passed_runs: 206, pass_rate: 98.1, avg_duration_ms: 1450 },
          { date: '2026-09-03', total_runs: 195, passed_runs: 192, pass_rate: 98.5, avg_duration_ms: 1420 },
          { date: '2026-09-04', total_runs: 220, passed_runs: 218, pass_rate: 99.1, avg_duration_ms: 1390 },
          { date: '2026-09-05', total_runs: 205, passed_runs: 202, pass_rate: 98.5, avg_duration_ms: 1410 },
          { date: '2026-09-06', total_runs: 230, passed_runs: 228, pass_rate: 99.1, avg_duration_ms: 1380 },
          { date: '2026-09-07', total_runs: 180, passed_runs: 176, pass_rate: 97.8, avg_duration_ms: 1430 },
        ],
        failure_categories: [
          { category: 'assertion', count: 12, percentage: 60 },
          { category: 'timeout', count: 5, percentage: 25 },
          { category: 'environment', count: 3, percentage: 15 },
        ],
        recent_runs: [
          { id: 104, case_id: 101, case_name: 'Android 客户端登录鉴权流程', status: 'passed', total_steps: 5, passed_steps: 5, failed_steps: 0, error_steps: 0, duration_ms: 1850, created_at: new Date().toISOString() },
          { id: 103, case_id: 102, case_name: '支付结算优惠券抵扣校验', status: 'passed', total_steps: 6, passed_steps: 6, failed_steps: 0, error_steps: 0, duration_ms: 3200, created_at: new Date(Date.now() - 3600000).toISOString() },
        ],
      })
      loadError.value = false
      setComparableRunPair(overview.recent_runs)
      return
    }
    if (serial === requestSerial) {
      loadError.value = true
      Object.assign(overview, emptyOverview())
      baselineRunId.value = undefined
      currentRunId.value = undefined
      comparison.value = null
      compareError.value = ''
    }
  } finally {
    if (serial === requestSerial) loading.value = false
  }
}

let compareRequestSeq = 0

async function compareRuns() {
  if (!canCompare.value || !baselineRunId.value || !currentRunId.value) return
  const seq = ++compareRequestSeq
  compareLoading.value = true
  compareError.value = ''
  try {
    const res = await reportApi.compare({ baseline_run_id: baselineRunId.value, current_run_id: currentRunId.value })
    if (seq === compareRequestSeq) {
      comparison.value = res
    }
  } catch {
    if (seq === compareRequestSeq) {
      comparison.value = null
      compareError.value = t('report_center.compare.failed')
    }
  } finally {
    if (seq === compareRequestSeq) {
      compareLoading.value = false
    }
  }
}

async function exportTrend() {
  exporting.value = true
  try {
    const blob = await statisticsApi.exportCsv({ chart: 'pass_rate_trend', project_id: projectId.value, days: days.value, aggregate: 'daily' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `atp-report-trend-${days.value}d.csv`
    anchor.click()
    URL.revokeObjectURL(url)
    message.success(t('report_center.export_success'))
  } catch {
    message.error(t('report_center.export_failed'))
  } finally {
    exporting.value = false
  }
}

watch([projectId, days], ([nextProjectId, nextDays]) => {
  void router.replace({
    query: {
      ...route.query,
      project_id: nextProjectId ? String(nextProjectId) : undefined,
      days: String(nextDays),
    },
  })
  if (nextDays !== overview.days || nextProjectId !== overview.project_id) void loadReport()
})

onMounted(async () => {
  await loadProjects()
  await loadReport()
})
</script>

<style scoped>
.report-page {
  --report-ink: var(--c-text);
  --report-muted: var(--c-text-secondary);
  --report-line: var(--c-border);
  min-height: calc(100vh - 132px);
  color: var(--report-ink);
}

.project-select { width: 184px; }
.days-select { width: 116px; }
.report-alert { margin-bottom: 16px; }
.report-two-column {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(290px, 1fr);
  gap: 24px;
}
.report-card { min-width: 0; padding-block: 6px 24px; }
.health-card { border-left: 1px solid var(--report-line); padding-left: 24px; }
section.report-card { border-top: 1px solid var(--report-line); padding-top: 22px; }
.card-heading, .health-row, .breakdown-label, .protocol-row-top, .protocol-meta {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 6px 14px;
}
.card-heading { margin-bottom: 18px; flex-wrap: wrap; }
.card-heading h2 { margin: 0; font-size: 16px; color: var(--report-ink); font-weight: 600; }
.card-note, .health-note, .protocol-meta { font-size: 12px; color: var(--report-muted); }
.trend-chart { width: 100%; height: 302px; }
.score-breakdown { display: grid; gap: 12px; }
.breakdown-label, .health-row { color: var(--report-muted); font-size: 13px; }
.breakdown-label strong, .health-row strong { color: var(--report-ink); font-weight: 500; }
.breakdown-track, .protocol-track { height: 4px; background: var(--c-bg-muted); border-radius: 2px; }
.breakdown-track { margin-top: 6px; }
.breakdown-track span, .protocol-track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--c-primary);
  opacity: .8;
}
.health-note { margin: 14px 0 0; line-height: 1.6; }
.health-list { border-top: 1px solid var(--report-line); margin-top: 14px; }
.health-row { margin-top: 8px; }
.value-warning { color: var(--c-warning); }
.protocol-list { display: grid; gap: 15px; }
.protocol-row {
  display: grid;
  grid-template-columns: minmax(156px, 18%) 1fr minmax(300px, 32%);
  gap: 20px;
  align-items: center;
  font-size: 13px;
}
.protocol-row-top strong { font-weight: 500; }
.run-link {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
  padding: 0;
  border: 0;
  color: var(--report-ink);
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.run-link span { color: var(--report-muted); font: 12px var(--font-mono); }
.run-link strong { font-weight: 500; overflow-wrap: anywhere; }
.run-link:hover strong { color: var(--c-primary); }
.compare-controls { display: flex; align-items: flex-end; gap: 12px; }
.compare-select { display: flex; min-width: 0; flex: 1; flex-direction: column; gap: 7px; }
.compare-select label { color: var(--report-muted); font-size: 12px; font-weight: 600; }
.compare-arrow { padding-bottom: 7px; color: var(--c-primary); font-size: 22px; }
.comparison-result { margin-top: 20px; }
.comparison-banner { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 12px; padding: 12px 14px; border-radius: var(--radius-md); color: var(--c-success); background: var(--c-success-soft); font-size: 12px; }
.comparison-banner.is-regression { color: var(--c-warning); background: var(--c-warning-soft); }
.comparison-banner strong { font-size: 14px; }
.delta-bad { color: var(--c-error); font-weight: 600; font-variant-numeric: tabular-nums; }
.delta-good { color: var(--c-success); font-weight: 600; font-variant-numeric: tabular-nums; }
.delta-neutral { color: var(--report-ink); font-weight: 600; font-variant-numeric: tabular-nums; }
.step-diff-section { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--report-line); }
.step-diff-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.step-diff-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.step-rename-tag { margin-left: 6px; }
.step-duration-text { margin-left: 6px; font-size: 12px; color: var(--report-muted); font-variant-numeric: tabular-nums; }
.step-error-text { font-size: 12px; color: var(--c-error); word-break: break-word; }

.run-link:focus-visible { outline: 2px solid var(--c-primary); outline-offset: 2px; }
@container business (max-width: 800px) {
  .report-two-column, .protocol-row { grid-template-columns: minmax(0, 1fr); gap: 6px; }
  .health-card { padding: 20px 0; border: 0; border-top: 1px solid var(--report-line); }
  .compare-controls { align-items: stretch; flex-direction: column; }
  .compare-arrow { display: none; }
  .trend-chart { height: 240px; }
  .project-select { flex: 1; min-width: 122px; }
  .report-page .view-actions :deep(.ant-btn-text) { padding-inline: 5px; }
}
</style>
