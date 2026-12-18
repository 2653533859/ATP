<template>
  <div class="graphite-page report-page">
    <header class="view-heading">
      <div class="heading-main">
        <div class="heading-title-row">
          <h1>{{ t('report_center.title') }}</h1>
          <span
            class="scope-pill"
            :class="{
              'is-project-scoped': Boolean(projectId),
              'is-scope-warning': Boolean(invalidProjectId || projectLoadError),
            }"
            :data-scope="projectLoadError ? 'error' : invalidProjectId ? 'invalid' : projectId ? 'project' : 'cross'"
            data-test="report-scope-indicator"
          >
            {{ scopeLabel }}
          </span>
        </div>
      </div>
      <div class="view-actions">
        <a-select
          v-model:value="days"
          :options="dayOptions"
          :aria-label="isEn ? 'Time range' : '统计周期'"
          class="days-select"
        />
        <a-button :loading="projectsLoading || loading" @click="handleRefreshClick">{{ t('report_center.refresh') }}</a-button>
        <a-button
          :loading="exporting"
          :disabled="projectsLoading || projectLoadError || Boolean(invalidProjectId)"
          @click="exportTrend"
        >
          {{ t('report_center.export_trend') }}
        </a-button>
        <a-dropdown :trigger="['click']" placement="bottomRight">
          <a-button data-test="report-quick-links-btn">
            {{ t('report_center.quick_links') }} <DownOutlined />
          </a-button>
          <template #overlay>
            <a-menu>
              <a-menu-item key="cases" data-test="quick-link-cases" @click="openAsset('/cases')">
                {{ t('menu.cases') }}
              </a-menu-item>
              <a-menu-item key="suites" data-test="quick-link-suites" @click="openAsset('/suites')">
                {{ t('menu.suites') }}
              </a-menu-item>
              <a-menu-item key="plans" data-test="quick-link-plans" @click="openAsset('/plans')">
                {{ t('menu.plans') }}
              </a-menu-item>
            </a-menu>
          </template>
        </a-dropdown>
      </div>
    </header>

    <section v-if="projectLoadError" class="report-error-card" data-test="report-projects-error-state" role="alert">
      <strong>{{ isEn ? 'Failed to load accessible projects' : '项目列表加载失败' }}</strong>
      <p>
        {{
          isEn
            ? 'Unable to verify project scope. Retry loading projects without widening to all projects.'
            : '无法校验当前统计范围，请重试加载项目列表（未静默扩大至全部项目）。'
        }}
      </p>
      <a-button type="primary" data-test="report-projects-retry-btn" @click="retryInitialLoad">
        {{ retryLabel }}
      </a-button>
    </section>

    <section v-else-if="invalidProjectId" class="report-error-card" data-test="report-invalid-project-state" role="alert">
      <strong>
        {{
          isEn
            ? `Project #${invalidProjectId} is inaccessible or does not exist. Please reselect.`
            : `项目 #${invalidProjectId} 不可访问或不存在，请重新选择`
        }}
      </strong>
      <p>
        {{
          isEn
            ? 'Select an accessible project in the top bar, or reset to all projects.'
            : '请在顶栏重新选择可访问项目，或点击下方按钮重置为全部项目（未静默扩大统计范围）。'
        }}
      </p>
      <div class="report-error-actions">
        <a-button type="primary" data-test="report-reset-all-projects-btn" @click="resetToAllProjects">
          {{ isEn ? 'Reset to all projects' : '重置为全部项目' }}
        </a-button>
      </div>
    </section>

    <a-spin v-else-if="reportState !== 'error'" :spinning="isInitialOrActiveLoading">
      <section class="metric-strip">
        <div data-test="metric-quality-score">
          <span>{{ t('report_center.score.title') }}</span>
          <strong>
            {{ qualityScoreDisplay }}<small v-if="hasExecutionSamples"> / 100</small>
          </strong>
          <small :class="qualityLabelClass" data-test="quality-label">{{ qualityLabel }}</small>
        </div>
        <div data-test="metric-total-runs">
          <span>{{ t('report_center.metrics.runs_in_period') }}</span>
          <strong>{{ reportState === 'loading' ? '—' : overview.total_runs }}</strong>
          <small>{{ t('report_center.metrics.passed') }} {{ reportState === 'loading' ? '—' : overview.passed_runs }}</small>
        </div>
        <div data-test="metric-coverage">
          <span>{{ t('report_center.metrics.case_coverage') }}</span>
          <strong>{{ coverageDisplay }}</strong>
          <small>{{ t('report_center.metrics.executed_cases') }} {{ reportState === 'loading' ? '—' : `${overview.executed_cases} / ${overview.total_cases}` }}</small>
        </div>
        <div data-test="metric-pass-rate">
          <span>{{ t('report_center.metrics.pass_rate') }}</span>
          <strong>{{ passRateDisplay }}</strong>
          <small
            v-if="hasExecutionSamples"
            :class="{ 'has-errors': overview.failed_runs + overview.error_runs > 0 }"
          >
            {{ t('report_center.metrics.failed_error') }} {{ overview.failed_runs + overview.error_runs }}
          </small>
          <small v-else class="quality-neutral">{{ noExecutionSampleShort }}</small>
        </div>
      </section>

      <div
        v-if="reportState === 'empty_sample'"
        class="report-empty-banner"
        data-test="report-empty-sample-banner"
      >
        <div class="report-empty-banner-copy">
          <strong>{{ emptySampleTitle }}</strong>
          <span>{{ emptySampleDescription }} {{ emptyChartsCollapsedNote }}</span>
        </div>
        <a-button
          v-if="canExpandTo30Days"
          size="small"
          type="link"
          class="expand-range-btn"
          data-test="expand-to-30-days-btn"
          @click="expandTo30Days"
        >
          {{ expandTo30DaysLabel }}
        </a-button>
      </div>

      <section :class="reportState === 'empty_sample' ? 'report-single-column' : 'report-two-column'">
        <article
          v-if="reportState !== 'empty_sample'"
          class="report-card trend-card"
          :class="{ 'is-empty-compact': !hasExecutionSamples || !hasTrendSamples }"
        >
          <div class="card-heading">
            <div>
              <h2>{{ t('report_center.trend.title') }}</h2>
            </div>
            <span class="card-note">{{ t('report_center.trend.note') }}</span>
          </div>
          <v-chart
            v-if="hasExecutionSamples && hasTrendSamples"
            :key="chartTheme"
            class="trend-chart"
            :option="trendOption"
            :theme="chartTheme"
            autoresize
          />
          <a-empty
            v-else
            data-test="trend-empty"
            class="report-empty-compact"
            :image-style="{ height: '36px' }"
            :description="t('report_center.runs.empty')"
          />
        </article>

        <article class="report-card health-card" :class="{ 'is-standalone-health': reportState === 'empty_sample' }">
          <div class="card-heading">
            <div>
              <h2>{{ t('report_center.health.title') }}</h2>
            </div>
          </div>
          <div class="score-breakdown">
            <div v-for="item in scoreBreakdown" :key="item.key" class="score-breakdown-item">
              <div class="breakdown-label">
                <span>{{ item.label }}</span>
                <strong>{{ item.display }}</strong>
              </div>
              <div class="breakdown-track"><span :style="{ width: `${Math.min(Math.max(item.percent, 0), 100)}%` }" /></div>
            </div>
          </div>
          <p class="health-note">{{ t('report_center.score.formula') }}</p>
          <div class="health-list">
            <div class="health-row">
              <span>{{ t('report_center.health.total_cases') }}</span>
              <strong>{{ reportState === 'loading' ? '—' : overview.total_cases }}</strong>
            </div>
            <div class="health-row">
              <span>{{ t('report_center.health.avg_duration') }}</span>
              <strong>{{ hasExecutionSamples ? formatDuration(overview.avg_duration_ms) : '—' }}</strong>
            </div>
            <div class="health-row" :class="{ 'value-warning': overview.open_defects }">
              {{ t('report_center.score.open_defects', { count: overview.open_defects }) }}
            </div>
          </div>
          <p class="health-note">{{ t('report_center.health.definition') }}</p>
        </article>
      </section>

      <section
        v-if="reportState !== 'empty_sample'"
        class="report-card protocol-card"
        :class="{ 'is-empty-compact': !hasExecutionSamples || !overview.case_type_stats.length }"
      >
        <div class="card-heading runs-heading">
          <div>
            <h2>{{ t('report_center.protocol.title') }}</h2>
          </div>
          <span class="card-note">{{ t('report_center.protocol.note') }}</span>
        </div>
        <div v-if="hasExecutionSamples && overview.case_type_stats.length" class="protocol-list">
          <div v-for="item in overview.case_type_stats" :key="item.case_type" class="protocol-row">
            <div class="protocol-row-top">
              <strong>{{ caseTypeLabel(item.case_type) }}</strong>
              <span>{{ formatProtocolPassRate(item) }}</span>
            </div>
            <div class="protocol-track"><span :style="{ width: `${protocolPassRatePercent(item)}%` }" /></div>
            <div class="protocol-meta">
              <span>{{ t('report_center.protocol.runs', { count: item.total_runs }) }}</span>
              <span>{{ t('report_center.protocol.result', { passed: item.passed_runs, failed: item.failed_runs + item.error_runs }) }}</span>
            </div>
          </div>
        </div>
        <a-empty
          v-else
          data-test="protocol-empty"
          class="report-empty-compact"
          :image-style="{ height: '36px' }"
          :description="t('report_center.protocol.empty')"
        />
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
            <label for="report-baseline-run">{{ t('report_center.compare.baseline') }}</label>
            <a-select
              id="report-baseline-run"
              v-model:value="baselineRunId"
              :options="runOptions"
              :placeholder="t('report_center.compare.select_run')"
              :aria-label="t('report_center.compare.baseline')"
              @change="syncCurrentRun"
            />
          </div>
          <span class="compare-arrow">→</span>
          <div class="compare-select">
            <label for="report-current-run">{{ t('report_center.compare.current') }}</label>
            <a-select
              id="report-current-run"
              v-model:value="currentRunId"
              :options="runOptions"
              :placeholder="t('report_center.compare.select_run')"
              :aria-label="t('report_center.compare.current')"
              @change="syncBaselineRun"
            />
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
    <section v-else class="report-error-card" data-test="report-error-state" role="alert">
      <strong>{{ t('report_center.load_failed') }}</strong>
      <p>{{ t('report_center.load_failed_hint') }}</p>
      <a-button type="primary" data-test="report-error-retry-btn" @click="loadReport">
        {{ retryLabel }}
      </a-button>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { DownOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import VChart from 'vue-echarts'
import { statisticsApi, projectApi, reportApi, type ProjectItem, type ReportCompareItem, type ReportOverviewItem } from '@/api'
import { useChartTheme } from '@/utils/chartTheme'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))
const emptySampleTitle = computed(() => (isEn.value ? 'Pending execution' : '待执行 · 暂无执行样本'))
const canExpandTo30Days = computed(
  () => reportState.value === 'empty_sample' && days.value < 30 && (overview.total_cases > 0 || overview.open_defects > 0),
)
const expandTo30DaysLabel = computed(() => (isEn.value ? 'View last 30 days' : '查看近 30 天'))
const emptySampleDescription = computed(() => {
  if (canExpandTo30Days.value) {
    return isEn.value
      ? `No completed runs in the last ${days.value} days, though this project has existing cases or history.`
      : `近 ${days.value} 天暂无已完成执行，但项目已有用例或历史记录，可扩大周期查看。`
  }
  return isEn.value
    ? 'No completed runs in this period yet. Run test cases to generate pass rates, quality score, and trends.'
    : '当前统计周期内暂无已完成的执行记录，完成首次执行后生成通过率、质量评分与趋势。'
})
const emptyChartsCollapsedNote = computed(() =>
  isEn.value
    ? 'Execution trend and case type distribution charts are collapsed until runs complete.'
    : '执行趋势与用例类型分布图表已收起，待周期内产生执行样本后展示。',
)
const noExecutionSampleShort = computed(() => (isEn.value ? 'No run samples' : '暂无执行样本'))
const route = useRoute()
const router = useRouter()
const { chartTheme } = useChartTheme()

const REPORT_DAYS_STORAGE_KEY = 'atp.reportCenter.days.v1'

const projects = ref<ProjectItem[]>([])
const projectsLoading = ref(false)
const projectsLoaded = ref(false)
const projectLoadError = ref(false)
const invalidProjectId = ref<number | undefined>(undefined)
const projectId = ref<number | undefined>(undefined)
const days = ref(resolveInitialDays(route.query.days))
const loading = ref(false)
const hasLoadedReport = ref(false)
const exporting = ref(false)
const loadError = ref(false)
const compareLoading = ref(false)
const compareError = ref('')
const baselineRunId = ref<number | undefined>()
const currentRunId = ref<number | undefined>()
const comparison = ref<ReportCompareItem | null>(null)
let requestSerial = 0
let compareRequestSeq = 0
let routeWatchReady = false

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

const currentProject = computed(() => projects.value.find((item) => item.id === projectId.value))
const scopeLabel = computed(() => {
  if (projectLoadError.value) {
    return isEn.value ? 'Project scope unavailable' : '项目范围加载失败'
  }
  if (invalidProjectId.value) {
    return isEn.value ? `Invalid project #${invalidProjectId.value}` : `项目 #${invalidProjectId.value} 不可访问`
  }
  if (projectId.value) {
    const projectName = currentProject.value?.name ?? `#${projectId.value}`
    return isEn.value ? `Project · ${projectName}` : `项目范围 · ${projectName}`
  }
  return isEn.value
    ? `Cross-project · ${t('report_center.all_projects')}`
    : `跨项目 · ${t('report_center.all_projects')}`
})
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
type ReportDataState = 'loading' | 'error' | 'empty_sample' | 'valid_value'

const isInitialOrActiveLoading = computed(
  () =>
    projectsLoading.value ||
    loading.value ||
    (!hasLoadedReport.value && !loadError.value && !projectLoadError.value && !invalidProjectId.value),
)

const reportState = computed<ReportDataState>(() => {
  if (isInitialOrActiveLoading.value) return 'loading'
  if (loadError.value) return 'error'
  if (overview.total_runs <= 0) return 'empty_sample'
  return 'valid_value'
})

const hasExecutionSamples = computed(() => reportState.value === 'valid_value')
const hasTrendSamples = computed(() => overview.trend.some((item) => item.total > 0))

const passRateValue = computed<number | null>(() => {
  if (!hasExecutionSamples.value) return null
  if (overview.passed_runs <= 0) return 0
  return Number.isFinite(overview.pass_rate)
    ? overview.pass_rate
    : (overview.passed_runs / overview.total_runs) * 100
})

const coverageRateValue = computed<number | null>(() => {
  if (reportState.value === 'loading' || reportState.value === 'error' || overview.total_cases <= 0) return null
  if (overview.executed_cases <= 0) return 0
  return Number.isFinite(overview.coverage_rate)
    ? overview.coverage_rate
    : (overview.executed_cases / overview.total_cases) * 100
})

const defectHealthValue = computed<number | null>(() => {
  if (reportState.value === 'loading' || reportState.value === 'error' || overview.total_cases <= 0) return null
  return Number.isFinite(overview.defect_health_rate) ? overview.defect_health_rate : 100
})

const qualityScoreDisplay = computed(() =>
  hasExecutionSamples.value ? overview.quality_score.toFixed(1) : '—',
)

const passRateDisplay = computed(() =>
  passRateValue.value == null ? '—' : `${passRateValue.value.toFixed(1)}%`,
)

const coverageDisplay = computed(() =>
  coverageRateValue.value == null ? '—' : `${coverageRateValue.value.toFixed(1)}%`,
)

const qualityLabel = computed(() => {
  if (reportState.value === 'loading') return isEn.value ? 'Loading…' : '加载中…'
  if (reportState.value === 'error') return isEn.value ? 'Load failed' : '加载失败'
  if (!hasExecutionSamples.value) return emptySampleTitle.value
  if (overview.quality_score >= 90) return t('report_center.score.excellent')
  if (overview.quality_score >= 75) return t('report_center.score.good')
  if (overview.quality_score >= 60) return t('report_center.score.watch')
  return t('report_center.score.risk')
})

const qualityLabelClass = computed(() => {
  if (!hasExecutionSamples.value) return 'quality-neutral'
  if (overview.quality_score < 60) return 'quality-risk'
  return ''
})

const scoreBreakdown = computed(() => [
  {
    key: 'pass',
    label: t('report_center.score.pass_rate'),
    display: passRateDisplay.value,
    percent: passRateValue.value ?? 0,
  },
  {
    key: 'coverage',
    label: t('report_center.score.coverage'),
    display: coverageDisplay.value,
    percent: coverageRateValue.value ?? 0,
  },
  {
    key: 'defect',
    label: t('report_center.score.defect_health'),
    display: defectHealthValue.value == null ? '—' : `${defectHealthValue.value.toFixed(1)}%`,
    percent: defectHealthValue.value ?? 0,
  },
])

function protocolPassRatePercent(item: ReportOverviewItem['case_type_stats'][number]): number {
  if (item.total_runs <= 0 || item.passed_runs <= 0) return 0
  const raw = Number.isFinite(item.pass_rate) ? item.pass_rate : (item.passed_runs / item.total_runs) * 100
  return Math.max(0, Math.min(raw, 100))
}

function formatProtocolPassRate(item: ReportOverviewItem['case_type_stats'][number]): string {
  if (item.total_runs <= 0) return '—'
  return `${protocolPassRatePercent(item).toFixed(1)}%`
}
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
    { name: t('report_center.trend.pass_rate'), type: 'line', yAxisIndex: 1, showSymbol: overview.trend.length < 15, symbolSize: 5, data: overview.trend.map((item) => (item.total > 0 ? item.pass_rate : null)) },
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

function parseReportDays(value: unknown): number | undefined {
  const parsed = positiveInt(value)
  return parsed === 7 || parsed === 30 || parsed === 90 || parsed === 365 ? parsed : undefined
}

function loadSavedReportDays(): number | undefined {
  try {
    return parseReportDays(window.sessionStorage.getItem(REPORT_DAYS_STORAGE_KEY))
  } catch {
    return undefined
  }
}

function saveReportDays(value: number) {
  try {
    window.sessionStorage.setItem(REPORT_DAYS_STORAGE_KEY, String(value))
  } catch {
    // ignore storage errors
  }
}

function resolveInitialDays(queryDays: unknown): number {
  const explicit = parseReportDays(queryDays)
  if (explicit !== undefined) {
    saveReportDays(explicit)
    return explicit
  }
  return loadSavedReportDays() ?? 30
}

function expandTo30Days() {
  days.value = 30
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

function syncRequestedProjectFromRoute() {
  const requestedPid = positiveInt(route.query.project_id)
  if (!requestedPid) {
    invalidProjectId.value = undefined
    projectId.value = undefined
    return
  }
  if (projects.value.some((p) => p.id === requestedPid)) {
    invalidProjectId.value = undefined
    projectId.value = requestedPid
    return
  }
  invalidProjectId.value = requestedPid
  projectId.value = undefined
}

async function loadProjects(): Promise<boolean> {
  projectsLoading.value = true
  projectLoadError.value = false
  try {
    projects.value = await projectApi.list()
    projectsLoaded.value = true
    syncRequestedProjectFromRoute()
    return true
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      projectsLoaded.value = true
      syncRequestedProjectFromRoute()
      return true
    }
    projects.value = []
    projectsLoaded.value = false
    projectLoadError.value = true
    return false
  } finally {
    projectsLoading.value = false
  }
}

async function retryInitialLoad() {
  routeWatchReady = false
  const projectsOk = await loadProjects()
  await nextTick()
  routeWatchReady = true
  if (projectsOk && !invalidProjectId.value) {
    await loadReport()
  }
}

async function handleRefreshClick() {
  if (projectLoadError.value || invalidProjectId.value) {
    await retryInitialLoad()
    return
  }
  await loadReport()
}

async function resetToAllProjects() {
  invalidProjectId.value = undefined
  projectId.value = undefined
  if (typeof router?.replace === 'function') {
    const nextQuery = { ...route.query }
    delete nextQuery.project_id
    await Promise.resolve(router.replace({ query: nextQuery })).catch(() => undefined)
  }
  if (projectsLoaded.value) {
    await loadReport()
  }
}

async function loadReport() {
  const serial = ++requestSerial
  compareRequestSeq += 1
  compareLoading.value = false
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
    if (serial === requestSerial) {
      hasLoadedReport.value = true
      loading.value = false
    }
  }
}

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
  if (projectLoadError.value || invalidProjectId.value) return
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

watch(
  () => route.query.project_id,
  () => {
    if (!projectsLoaded.value) return
    const wasInvalid = Boolean(invalidProjectId.value)
    const prevPid = projectId.value
    syncRequestedProjectFromRoute()
    if (wasInvalid && !invalidProjectId.value && projectId.value === prevPid && routeWatchReady) {
      void loadReport()
    }
  },
)

watch(
  () => route.query.days,
  (raw) => {
    const nextDays = parseReportDays(raw)
    if (nextDays !== undefined && nextDays !== days.value) {
      days.value = nextDays
      saveReportDays(nextDays)
    }
  },
)

watch([projectId, days], ([nextProjectId, nextDays]) => {
  saveReportDays(nextDays)
  const queryProjectId = nextProjectId
    ? String(nextProjectId)
    : invalidProjectId.value
      ? String(invalidProjectId.value)
      : undefined
  if (typeof router?.replace === 'function') {
    const nextQuery: Record<string, unknown> = {
      ...route.query,
      days: String(nextDays),
    }
    if (queryProjectId) {
      nextQuery.project_id = queryProjectId
    } else {
      delete nextQuery.project_id
    }
    void router.replace({ query: nextQuery as typeof route.query })
  }
  if (
    routeWatchReady &&
    projectsLoaded.value &&
    !projectLoadError.value &&
    !invalidProjectId.value &&
    (nextDays !== overview.days || (nextProjectId ?? null) !== (overview.project_id ?? null))
  ) {
    void loadReport()
  }
})

onMounted(async () => {
  if (!parseReportDays(route.query.days) && days.value !== 30 && typeof router?.replace === 'function') {
    void router.replace({
      query: {
        ...route.query,
        days: String(days.value),
      },
    })
  }
  const projectsOk = await loadProjects()
  await nextTick()
  routeWatchReady = true
  if (projectsOk && !invalidProjectId.value) {
    await loadReport()
  }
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

.heading-main {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}
.heading-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}
.scope-pill {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 2px var(--space-2);
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
  font-weight: 500;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.scope-pill.is-project-scoped {
  border-color: var(--c-primary-border-hover);
  background: var(--c-primary-soft);
  color: var(--c-primary);
}
.scope-pill.is-scope-warning {
  border-color: var(--c-warning);
  background: var(--c-warning-soft);
  color: var(--c-warning);
}
.days-select { width: 116px; }
.report-empty-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2) var(--space-3);
  margin-bottom: var(--space-4);
  padding: 12px 14px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  font-size: 13px;
  color: var(--report-muted);
}
.report-empty-banner-copy {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2) var(--space-3);
}
.report-empty-banner strong {
  color: var(--report-ink);
  font-weight: 600;
}
.expand-range-btn {
  padding-inline: 2px;
  height: auto;
  font-weight: 500;
}
.report-error-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.report-single-column {
  display: block;
}
.report-card.is-standalone-health {
  border-left: 0;
  padding-left: 0;
  border-top: 1px solid var(--report-line);
  padding-top: var(--space-5);
}
.report-card.is-empty-compact {
  padding-bottom: var(--space-3);
}
.report-card.is-empty-compact .card-heading {
  margin-bottom: var(--space-2);
}
.report-empty-compact {
  margin: 4px 0;
  padding: var(--space-2) 0;
}
.report-empty-compact :deep(.ant-empty-image) {
  height: 36px;
  margin-bottom: 6px;
}
.report-error-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-5);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  color: var(--report-muted);
}
.report-error-card p { margin: 0; }
.quality-neutral { color: var(--c-text-tertiary); }
.quality-risk { color: var(--c-error); font-weight: 500; }
.report-two-column {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(290px, 1fr);
  gap: var(--space-5);
}
.report-card { min-width: 0; padding-block: 6px var(--space-5); }
.health-card { border-left: 1px solid var(--report-line); padding-left: var(--space-5); }
section.report-card { border-top: 1px solid var(--report-line); padding-top: var(--space-5); }
.card-heading, .health-row, .breakdown-label, .protocol-row-top, .protocol-meta {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 6px 14px;
}
.card-heading { margin-bottom: 18px; flex-wrap: wrap; }
.card-heading h2 { margin: 0; font-size: 16px; color: var(--report-ink); font-weight: 600; }
.card-note, .health-note, .protocol-meta { font-size: 12px; color: var(--report-muted); overflow-wrap: anywhere; }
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
@container business (max-width: 1040px) {
  .report-two-column, .protocol-row { grid-template-columns: minmax(0, 1fr); gap: var(--space-4); }
  .health-card { padding: var(--space-4) 0 0; border: 0; border-top: 1px solid var(--report-line); }
  .compare-controls { align-items: stretch; flex-direction: column; }
  .compare-arrow { display: none; }
  .trend-chart { height: 240px; }
}
@media (max-width: 1120px) {
  .report-two-column, .protocol-row { grid-template-columns: minmax(0, 1fr); gap: var(--space-4); }
  .health-card { padding: var(--space-4) 0 0; border: 0; border-top: 1px solid var(--report-line); }
  .compare-controls { align-items: stretch; flex-direction: column; }
  .compare-arrow { display: none; }
  .trend-chart { height: 240px; }
}
</style>
