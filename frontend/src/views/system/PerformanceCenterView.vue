<template>
  <div class="graphite-page performance-center">
    <header class="view-heading">
      <h1>{{ t('performance.title') }}</h1>
      <div class="view-actions">
        <a-button :loading="loading" @click="refreshAll">
          <template #icon><ReloadOutlined /></template>
          {{ t('common.refresh') }}
        </a-button>
        <a-button :disabled="!projectId" @click="openScriptManager">
          <template #icon><FolderOpenOutlined /></template>
          {{ t('performance.manage_scripts') }}
        </a-button>
        <a-button type="primary" :disabled="!projectId || !canModify" @click="openCreate">
          <template #icon><PlusOutlined /></template>
          {{ t('performance.create') }}
        </a-button>
      </div>
    </header>

    <PerformanceNodePanel
      :nodes="nodes"
      :loading="nodesLoading"
      :can-modify="canModify"
      @refresh="loadNodes"
      @create="openNodeCreate"
      @edit="openNodeEdit"
      @delete="deleteNode"
    />

    <a-empty v-if="!projectId" class="project-empty" :description="t('performance.select_project')" />

    <template v-else>
      <div class="section-toolbar">
      <h2 class="section-title">{{ t('performance.runs_title') }}</h2>
      <a-space>
        <span class="muted compare-hint">{{ t('performance.compare_hint') }}</span>
        <a-button size="small" :disabled="selectedRunIds.length === 0 || !projectId" @click="capacityOpen = true">
          {{ t('performance.capacity_analyze') }} ({{ selectedRunIds.length }})
        </a-button>
      </a-space>
    </div>

    <a-table
      class="records-table"
      :columns="runColumns"
      :data-source="runs"
      :loading="runsLoading"
      :pagination="{ pageSize: 10 }"
      :row-selection="runRowSelection"
      :scroll="runs.length ? { x: 'max-content' } : undefined"
      row-key="id"
      :locale="{ emptyText: t('performance.empty_runs') }"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'id' || column.key === 'performance_test_id'">
          <span class="mono tabular-nums">{{ record[column.key] }}</span>
        </template>
        <template v-else-if="column.key === 'status'">
          <a-tag :color="performanceStatusColor(record.status)">{{ statusLabel(record.status) }}</a-tag>
        </template>
        <template v-else-if="column.key === 'node'">
          <a-tag v-if="record.performance_node_id" color="geekblue">
            {{ nodeName(record.performance_node_id) || `#${record.performance_node_id}` }}
          </a-tag>
          <span v-else class="muted">{{ t('performance.no_node') }}</span>
        </template>
        <template v-else-if="column.key === 'progress'">
          <div v-if="isActivePerformanceStatus(record.status)" class="run-progress">
            <a-progress
              :percent="performanceProgressPercent(asPerfRun(record))"
              size="small"
              :status="progressStatus(asPerfRun(record))"
            />
            <div class="muted tabular-nums">{{ progressLabel(asPerfRun(record)) }}</div>
          </div>
          <span v-else class="mono tabular-nums">{{ performanceProgressPercent(asPerfRun(record)) }}%</span>
        </template>
        <template v-else-if="column.key === 'metrics'">
          <a-space wrap class="tabular-nums">
            <a-statistic
              :title="t('performance.rps')"
              :value="statisticMetric(record.summary.rps)"
              :precision="isFiniteNumber(record.summary.rps) ? 2 : undefined"
              :formatter="isFiniteNumber(record.summary.rps) ? undefined : formatMissingStatistic"
            />
            <a-statistic
              :title="t('performance.p95')"
              :value="statisticMetric(record.summary.p95_ms)"
              :precision="isFiniteNumber(record.summary.p95_ms) ? 0 : undefined"
              :suffix="isFiniteNumber(record.summary.p95_ms) ? 'ms' : undefined"
              :formatter="isFiniteNumber(record.summary.p95_ms) ? undefined : formatMissingStatistic"
            />
            <a-statistic
              :title="t('performance.error_rate')"
              :value="statisticPercent(record.summary.error_rate)"
              :precision="isFiniteNumber(record.summary.error_rate) ? 2 : undefined"
              :suffix="isFiniteNumber(record.summary.error_rate) ? '%' : undefined"
              :formatter="isFiniteNumber(record.summary.error_rate) ? undefined : formatMissingStatistic"
            />
          </a-space>
        </template>
        <template v-else-if="column.key === 'duration'">
          <span class="mono tabular-nums">{{ formatPerformanceDuration(record.duration_ms) }}</span>
        </template>
        <template v-else-if="column.key === 'created_at'">
          <span class="mono tabular-nums">{{ record.created_at }}</span>
        </template>
        <template v-else-if="column.key === 'actions'">
          <a-space>
            <a-tooltip :title="t('common.view_detail')">
              <a-button
                size="small"
                :aria-label="t('common.view_detail')"
                @click="openRunDetail(asPerfRun(record))"
              >
                <template #icon><FileSearchOutlined /></template>
              </a-button>
            </a-tooltip>
            <a-popconfirm
              v-if="isActivePerformanceStatus(record.status)"
              :disabled="!canModify"
              :title="t('performance.msg.stop_confirm')"
              @confirm="stopRun(asPerfRun(record))"
            >
              <a-tooltip :title="t('performance.stop')">
                <a-button
                  size="small"
                  danger
                  :disabled="!canModify"
                  :aria-label="t('performance.stop')"
                  :loading="stoppingRunId === record.id"
                >
                  <template #icon><StopOutlined /></template>
                </a-button>
              </a-tooltip>
            </a-popconfirm>
            <a-tooltip v-if="record.status === 'success'" :title="t('performance.set_baseline')">
              <a-button
                size="small"
                :disabled="!canModify"
                :aria-label="t('performance.set_baseline')"
                @click="setBaseline(asPerfRun(record))"
              >
                <template #icon><StarOutlined /></template>
              </a-button>
            </a-tooltip>
            <a-popconfirm
              v-if="canModify && !isActivePerformanceStatus(record.status)"
              :title="t('common.confirm_delete')"
              @confirm="deleteRun(asPerfRun(record))"
            >
              <a-tooltip :title="t('performance.delete_run')">
                <a-button
                  size="small"
                  danger
                  :aria-label="t('performance.delete_run')"
                  :loading="deletingRunId === record.id"
                >
                  <template #icon><DeleteOutlined /></template>
                </a-button>
              </a-tooltip>
            </a-popconfirm>
          </a-space>
        </template>
      </template>
    </a-table>

    <div class="section-toolbar">
      <h2 class="section-title" data-test="perf-tests-title">{{ testsSectionTitle }}</h2>
    </div>

    <PerformanceTestsTable
      :tests="tests"
      :loading="loading"
      :can-modify="canModify"
      :deleting-test-id="deletingTestId"
      @run="openRun"
      @edit="openEdit"
      @schedule="openSchedule"
      @clear-baseline="clearBaseline"
      @delete="deleteTest"
    />

    <PerformanceTrendSection
      v-model:trend-days="trendDays"
      :trend="trend"
      :trend-loading="trendLoading"
      :compare-rows="compareRows"
      @change-days="loadTrend"
    />
    </template>

    <PerformanceTestEditorDrawer
      v-model:open="editorOpen"
      :editing="editing"
      :form="testForm"
      :executor-options="executorOptions"
      :selected-executor="selectedExecutor"
      :dataset-options="datasetOptions"
      :script-accept="scriptAccept"
      :script-uploading="scriptUploading"
      :saving="testSaving"
      @executor-change="handleExecutorChange"
      @upload-script="uploadScript"
      @save="saveTest"
    />

    <PerformanceNodeEditorModal
      v-model:open="nodeEditorOpen"
      :editing="nodeEditing"
      :saving="nodeSaving"
      :form="nodeForm"
      :executor-options="nodeExecutorOptions"
      @save="saveNode"
    />

    <PerformanceRunLaunchModal
      v-model:open="runOpen"
      :loading="triggering"
      :target="runTarget"
      :form="runForm"
      :environment-options="environmentOptions"
      :node-options="runNodeOptions"
      :dataset-label="runTarget?.dataset_id ? datasetName(runTarget.dataset_id) : ''"
      @confirm="triggerRun"
    />

    <PerformanceCapacityModal
      v-model:open="capacityOpen"
      :loading="capacityLoading"
      :selected-count="selectedRunIds.length"
      :form="capacityForm"
      :result="capacityResult"
      @analyze="analyzeCapacity"
    />

    <PerformanceScheduleModal
      v-model:open="scheduleOpen"
      :saving="scheduleSaving"
      :target="scheduleTarget"
      :form="scheduleForm"
      :environment-options="environmentOptions"
      :node-options="scheduleNodeOptions"
      :next-run-label="scheduleTarget?.next_run_at ? formatPerformanceDate(scheduleTarget.next_run_at) : ''"
      @save="saveSchedule"
    />

    <PerformanceRunDetailDrawer
      v-model:open="detailOpen"
      v-model:metric-source="metricSource"
      v-model:resource-metric="resourceMetric"
      :run="selectedRun"
      :node-name="selectedRun?.performance_node_id ? nodeName(selectedRun.performance_node_id) : ''"
      :can-create-defect="canCreateInternalDefect(selectedRun)"
      :creating-defect="creatingInternalDefect"
      :internal-defects="internalDefects"
      :exporting-format="exportingFormat"
      :baseline-comparison="baselineComparison"
      :baseline-alert-type="baselineComparison ? baselineComparisonAlertType(baselineComparison) : 'success'"
      :baseline-summary="baselineComparison ? baselineComparisonSummary(baselineComparison) : ''"
      :metric-samples="metricSamples"
      @create-defect="createInternalDefect"
      @open-defects="openInternalDefects"
      @export-json="exportRun($event, 'json')"
      @export-csv="exportRun($event, 'csv')"
      @open-raw="openRawResult"
    />

    <PerformanceScriptManagerModal
      v-model:open="scriptDrawerOpen"
      :loading="scriptsLoading"
      :scripts="scripts"
      :can-modify="canModify"
      :deleting-script-name="deletingScriptName"
      @delete="deleteUploadedScript"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getActivePinia } from 'pinia'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import {
  DeleteOutlined,
  FileSearchOutlined,
  FolderOpenOutlined,
  PlusOutlined,
  ReloadOutlined,
  StarOutlined,
  StopOutlined,
} from '@ant-design/icons-vue'
import {
  datasetApi,
  defectApi,
  environmentApi,
  performanceApi,
  projectApi,
  type DatasetListItem,
  type DefectItem,
  type EnvironmentItem,
  type PerformanceBaselineComparisonItem,
  type PerformanceCapacityAnalysis,
  type PerformanceExecutorItem,
  type PerformanceMetricSampleItem,
  type PerformanceNodeItem,
  type PerformanceRunItem,
  type PerformanceTestItem,
  type PerformanceTrendItem,
  type ProjectItem,
} from '@/api'
import { useAuthStore } from '@/stores/auth'
import { canEditProjectByRole } from '@/utils/permissions'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import {
  createPerformanceIdempotencyKey,
  displayPerformanceMetric,
  displayPerformancePercent,
  extractPerformanceErrorMessage,
  formatNodeExecutors,
  formatPerformanceDate,
  formatPerformanceDuration,
  isActivePerformanceStatus,
  isFiniteNumber,
  nodeExecutorNames,
  numericPerformanceMetric,
  performanceProgressPercent,
  performanceStatusColor,
  statisticPerformanceMetric,
  statisticPerformancePercent,
} from '@/utils/performanceFormat'
import {
  buildPerformanceOptions,
  createDefaultPerformanceScenario,
  generatePerformanceK6Script,
} from '@/utils/performanceScriptGenerator'
import PerformanceNodePanel from './components/PerformanceNodePanel.vue'
import PerformanceTestsTable from './components/PerformanceTestsTable.vue'
import PerformanceTrendSection from './components/PerformanceTrendSection.vue'
import PerformanceTestEditorDrawer from './components/PerformanceTestEditorDrawer.vue'
import PerformanceNodeEditorModal from './components/PerformanceNodeEditorModal.vue'
import PerformanceRunLaunchModal from './components/PerformanceRunLaunchModal.vue'
import PerformanceCapacityModal from './components/PerformanceCapacityModal.vue'
import PerformanceScheduleModal from './components/PerformanceScheduleModal.vue'
import PerformanceRunDetailDrawer from './components/PerformanceRunDetailDrawer.vue'
import PerformanceScriptManagerModal from './components/PerformanceScriptManagerModal.vue'
import type {
  PerformanceCapacityForm,
  PerformanceCompareRow,
  PerformanceNodeForm,
  PerformanceRunForm,
  PerformanceScheduleForm,
  PerformanceScriptItem,
  PerformanceTestForm,
  SelectOption,
} from './components/performanceCenterTypes'
import {
  buildOptionsWithTargetMetrics,
  clonePerformanceScenario,
  createDefaultNodeForm,
  createDefaultTargetMetrics,
  isPerformanceScenario,
  parseJsonObject,
  parseNodeAllowlist,
  slugifyPerformanceName,
  targetMetricsFromOptions,
} from './components/performanceCenterHelpers'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asPerfRun = (record: unknown) => record as PerformanceRunItem

const { t, locale } = useI18n()
const isEn = computed(() => locale?.value === 'en-US')
const testsSectionTitle = computed(() => (isEn.value ? 'Performance definitions' : '压测定义'))
const route = useRoute()
const router = useRouter()

function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function resolveInitialQueryProjectId(): number | null {
  const fromRoute = positiveInt(route?.query?.project_id)
  if (fromRoute) return fromRoute
  if (typeof window !== 'undefined') {
    return positiveInt(new URLSearchParams(window.location.search).get('project_id'))
  }
  return null
}

const projectId = ref<number | null>(resolveInitialQueryProjectId())
const projects = ref<ProjectItem[]>([])
const currentProject = computed(() => projects.value.find((p) => p.id === projectId.value))
const canModify = computed(() => {
  if (!getActivePinia()) return true
  const auth = useAuthStore()
  return canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role)
})

const environmentOptions = ref<SelectOption<number>[]>([])
const datasetOptions = ref<SelectOption<number>[]>([])
const datasets = ref<DatasetListItem[]>([])
const nodes = ref<PerformanceNodeItem[]>([])
const executors = ref<PerformanceExecutorItem[]>([])
const tests = ref<PerformanceTestItem[]>([])
const runs = ref<PerformanceRunItem[]>([])
const trend = ref<PerformanceTrendItem | null>(null)
const trendDays = ref(30)
const trendLoading = ref(false)
const loading = ref(false)
const runsLoading = ref(false)
const nodesLoading = ref(false)

const nodeEditorOpen = ref(false)
const nodeSaving = ref(false)
const nodeEditing = ref<PerformanceNodeItem | null>(null)
const editorOpen = ref(false)
const runOpen = ref(false)
const detailOpen = ref(false)
const scheduleOpen = ref(false)
const capacityOpen = ref(false)
const capacityLoading = ref(false)
const capacityResult = ref<PerformanceCapacityAnalysis | null>(null)
const triggering = ref(false)
const scheduleSaving = ref(false)
const stoppingRunId = ref<number | null>(null)
const exportingFormat = ref<'json' | 'csv' | null>(null)
const scriptUploading = ref(false)
const testSaving = ref(false)
const editing = ref<PerformanceTestItem | null>(null)
const runTarget = ref<PerformanceTestItem | null>(null)
const selectedRun = ref<PerformanceRunItem | null>(null)
const internalDefects = ref<DefectItem[]>([])
const creatingInternalDefect = ref(false)
const baselineComparison = ref<PerformanceBaselineComparisonItem | null>(null)
const metricSamples = ref<PerformanceMetricSampleItem[]>([])
const metricSource = ref('performance-worker')
const resourceMetric = ref('cpu_percent')
const scheduleTarget = ref<PerformanceTestItem | null>(null)
const selectedRunIds = ref<number[]>([])
const scriptDrawerOpen = ref(false)
const scriptsLoading = ref(false)
const scripts = ref<PerformanceScriptItem[]>([])
const deletingScriptName = ref<string | null>(null)
const deletingTestId = ref<number | null>(null)
const deletingRunId = ref<number | null>(null)

const capacityForm = ref<PerformanceCapacityForm>({
  max_error_rate_percent: 1,
  max_p95_ms: undefined,
  min_stable_runs: 1,
})

// 仅在存在进行中的压测时轮询；标签页隐藏时暂停，上一轮未结束时不叠加请求
const runPolling = useVisiblePolling(() => loadRuns({ silent: true }), 2000)
let projectsSequence = 0
let testsSequence = 0
let runsSequence = 0
let trendSequence = 0
let scriptsSequence = 0

const nodeForm = ref<PerformanceNodeForm>(createDefaultNodeForm())

const testForm = ref<PerformanceTestForm>({
  mode: 'visual',
  executor: 'k6',
  name: '',
  description: '',
  script_object_name: '',
  dataset_id: undefined,
  defaultOptionsText: '{\n  "env": {\n    "TARGET_URL": "https://example.test"\n  }\n}',
  scenario: createDefaultPerformanceScenario(),
  targetMetrics: createDefaultTargetMetrics(),
})

const runForm = ref<PerformanceRunForm>({
  environment_id: undefined,
  performance_node_ids: [],
  dispatch: 'celery',
  shards: 1,
  circuit_breaker: false,
  idempotency_key: '',
  optionsText: '{}',
})

const scheduleForm = ref<PerformanceScheduleForm>({
  enabled: false,
  cron_expression: '',
  timezone: 'Asia/Shanghai',
  environment_id: undefined,
  performance_node_id: undefined,
  optionsText: '{}',
})

const executorOptions = computed(() =>
  executors.value.map((executor) => ({
    label: executor.label,
    value: executor.name,
    disabled: !executor.ready,
    title: executor.description,
  })),
)

const nodeExecutorOptions = computed(() => {
  const knownExecutors = new Map(executors.value.map((executor) => [executor.name, executor]))
  return (['k6', 'locust', 'grpc', 'jmeter'] as const).map((name) => {
    const executor = knownExecutors.get(name)
    return {
      label: executor?.label || name,
      value: name,
      disabled: executor ? !executor.ready : false,
    }
  })
})

const selectedExecutor = computed(() => executors.value.find((item) => item.name === testForm.value.executor))
const scriptAccept = computed(() => (selectedExecutor.value?.script_extensions || ['.js', '.mjs']).join(','))

function buildNodeOptions(executor?: string | null) {
  return nodes.value.map((node) => {
    const executorUnavailable = !!executor && !nodeExecutorNames(node).includes(executor)
    const disabled = node.status !== 'online' || !node.enabled || executorUnavailable
    const label = `${node.name} (${node.node_id}) · ${nodeStatusLabel(node.status)} · ${formatNodeExecutors(node)}`
    return {
      label: executorUnavailable
        ? `${label} · ${t('performance.node_executor_unavailable', { value: executor })}`
        : label,
      value: node.id,
      disabled,
      title: executorUnavailable ? t('performance.node_executor_unavailable', { value: executor }) : undefined,
    }
  })
}

const runNodeOptions = computed(() => buildNodeOptions(runTarget.value?.executor))
const scheduleNodeOptions = computed(() => buildNodeOptions(scheduleTarget.value?.executor))

const runColumns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
  { title: t('performance.test_id'), dataIndex: 'performance_test_id', key: 'performance_test_id', width: 110 },
  { title: t('common.status'), key: 'status', width: 110 },
  { title: t('performance.node'), key: 'node', width: 150 },
  { title: t('performance.progress'), key: 'progress', width: 180 },
  { title: t('performance.metrics'), key: 'metrics', width: 360 },
  { title: t('performance.duration'), key: 'duration', width: 120 },
  { title: t('common.created_at'), dataIndex: 'created_at', key: 'created_at', width: 180 },
  { title: t('common.actions'), key: 'actions', width: 175 },
])

const runRowSelection = computed(() => ({
  selectedRowKeys: selectedRunIds.value,
  onChange: (keys: Array<string | number>) => {
    selectedRunIds.value = keys.map(Number).filter(Number.isFinite).slice(-4)
  },
}))

const selectedCompareRuns = computed(() => {
  const byId = new Map(runs.value.map((run) => [run.id, run]))
  return selectedRunIds.value.map((id) => byId.get(id)).filter((run): run is PerformanceRunItem => !!run)
})

const compareRows = computed<PerformanceCompareRow[]>(() => {
  const base = selectedCompareRuns.value[0]
  const baseP95 = base ? numericPerformanceMetric(base.summary.p95_ms) : null
  return selectedCompareRuns.value.map((run, index) => {
    const p95 = numericPerformanceMetric(run.summary.p95_ms)
    const diff = baseP95 !== null && p95 !== null ? p95 - baseP95 : null
    const delta = index === 0 || diff === null
      ? t('performance.baseline')
      : `${diff > 0 ? '+' : ''}${displayPerformanceMetric(diff, 'ms')}`
    return {
      id: run.id,
      status: run.status,
      rps: displayPerformanceMetric(run.summary.rps),
      p95: displayPerformanceMetric(run.summary.p95_ms, 'ms'),
      p99: displayPerformanceMetric(run.summary.p99_ms, 'ms'),
      errorRate: displayPerformancePercent(run.summary.error_rate),
      duration: formatPerformanceDuration(run.duration_ms),
      delta,
      deltaClass: delta.startsWith('+') ? 'delta-bad' : delta.startsWith('-') ? 'delta-good' : 'muted',
    }
  })
})

// 保留在父组件上以维持单测对 vm.* 的直接访问契约
const statisticMetric = statisticPerformanceMetric
const statisticPercent = statisticPerformancePercent

function formatMissingStatistic() {
  return '-'
}

function baselineComparisonAlertType(comparison: PerformanceBaselineComparisonItem): 'success' | 'warning' | 'error' {
  if (comparison.verdict === 'regression') return 'error'
  if (comparison.verdict === 'insufficient_data' || comparison.verdict === 'no_baseline') return 'warning'
  return 'success'
}

function baselineComparisonSummary(comparison: PerformanceBaselineComparisonItem): string {
  if (comparison.summary_verdict) return comparison.summary_verdict
  const key = comparison.verdict || 'passed'
  return t(`performance.baseline_verdict_${key}`)
}

function syncRouteProjectQuery(nextProjectId: number | null) {
  if (typeof router?.replace !== 'function') return
  const currentQueryId = positiveInt(route?.query?.project_id)
  if (currentQueryId === nextProjectId) return
  const nextQuery = { ...(route?.query || {}) } as Record<string, unknown>
  if (nextProjectId) {
    nextQuery.project_id = String(nextProjectId)
  } else {
    delete nextQuery.project_id
  }
  void router.replace({ query: nextQuery as Record<string, string> })
}

async function loadProjects() {
  const sequence = ++projectsSequence
  try {
    const items = await projectApi.list()
    if (sequence !== projectsSequence) return
    projects.value = items
    const queryProjectId = resolveInitialQueryProjectId()
    const hasQueryProject = Boolean(queryProjectId && items.some((item) => item.id === queryProjectId))
    if (hasQueryProject) {
      projectId.value = queryProjectId
    } else if (!projectId.value || !items.some((item) => item.id === projectId.value)) {
      projectId.value = items[0]?.id ?? null
    }
    if (projectId.value) {
      syncRouteProjectQuery(projectId.value)
      await refreshAll()
    } else {
      await handleProjectChange()
    }
  } catch (error) {
    if (sequence === projectsSequence) {
      message.error(extractPerformanceErrorMessage(error, t('workbench.projects_load_failed')))
    }
  }
}

async function handleProjectChange() {
  stopRunPolling()
  scriptsSequence += 1
  testsSequence += 1
  runsSequence += 1
  trendSequence += 1
  detailOpen.value = false
  selectedRun.value = null
  selectedRunIds.value = []
  capacityResult.value = null
  baselineComparison.value = null
  metricSamples.value = []
  internalDefects.value = []
  scripts.value = []
  tests.value = []
  runs.value = []
  trend.value = null
  environmentOptions.value = []
  datasetOptions.value = []
  datasets.value = []
  await refreshAll()
}

watch(
  () => route?.query?.project_id,
  (rawProjectId) => {
    const nextProjectId = positiveInt(rawProjectId)
    if (nextProjectId === projectId.value) return
    projectId.value = nextProjectId
    void handleProjectChange()
  },
)

async function refreshAll() {
  await Promise.all([loadTests(), loadRuns(), loadTrend(), loadEnvironments(), loadDatasets(), loadNodes(), loadExecutors()])
}

async function loadExecutors() {
  try {
    executors.value = await performanceApi.listExecutors()
  } catch {
    executors.value = []
  }
}

async function loadTests() {
  const currentProjectId = projectId.value
  const sequence = ++testsSequence
  if (!currentProjectId) {
    tests.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const items = await performanceApi.listTests(currentProjectId)
    if (sequence !== testsSequence || projectId.value !== currentProjectId) return
    tests.value = items
  } catch (error) {
    if (sequence === testsSequence && projectId.value === currentProjectId) {
      message.error(extractPerformanceErrorMessage(error, t('performance.msg.load_tests_failed')))
    }
  } finally {
    if (sequence === testsSequence) loading.value = false
  }
}

async function loadRuns(options: { silent?: boolean } = {}) {
  const currentProjectId = projectId.value
  const sequence = ++runsSequence
  if (!currentProjectId) {
    runs.value = []
    runsLoading.value = false
    stopRunPolling()
    return
  }
  if (!options.silent) runsLoading.value = true
  try {
    const items = await performanceApi.listRuns(currentProjectId)
    if (sequence !== runsSequence || projectId.value !== currentProjectId) return
    runs.value = items
    selectedRunIds.value = selectedRunIds.value.filter((id) => runs.value.some((run) => run.id === id))
    if (selectedRun.value) {
      const wasActive = isActivePerformanceStatus(selectedRun.value.status)
      selectedRun.value = runs.value.find((run) => run.id === selectedRun.value?.id)
        || (selectedRun.value.project_id === currentProjectId ? selectedRun.value : null)
      if (wasActive && detailOpen.value && selectedRun.value) {
        await loadResourceMetrics(selectedRun.value, true)
      }
    }
  } catch (error) {
    if (!options.silent && sequence === runsSequence && projectId.value === currentProjectId) {
      message.error(extractPerformanceErrorMessage(error, t('performance.msg.load_runs_failed')))
    }
  } finally {
    if (sequence === runsSequence) {
      if (!options.silent) runsLoading.value = false
      syncRunPolling()
    }
  }
}

async function loadTrend() {
  const currentProjectId = projectId.value
  const sequence = ++trendSequence
  if (!currentProjectId) {
    trend.value = null
    trendLoading.value = false
    return
  }
  trendLoading.value = true
  try {
    const result = await performanceApi.getTrend(currentProjectId, trendDays.value)
    if (sequence !== trendSequence || projectId.value !== currentProjectId) return
    trend.value = result
  } catch (error) {
    if (sequence !== trendSequence || projectId.value !== currentProjectId) return
    trend.value = null
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.load_trend_failed')))
  } finally {
    if (sequence === trendSequence) trendLoading.value = false
  }
}

async function loadEnvironments() {
  const currentProjectId = projectId.value
  if (!currentProjectId) {
    environmentOptions.value = []
    return
  }
  try {
    const items = await environmentApi.list(currentProjectId)
    if (projectId.value !== currentProjectId) return
    environmentOptions.value = items.map((env: EnvironmentItem) => ({ label: env.name, value: env.id }))
  } catch {
    if (projectId.value === currentProjectId) environmentOptions.value = []
  }
}

async function loadDatasets() {
  const currentProjectId = projectId.value
  if (!currentProjectId) {
    datasets.value = []
    datasetOptions.value = []
    return
  }
  try {
    const items = await datasetApi.list(currentProjectId)
    if (projectId.value !== currentProjectId) return
    datasets.value = items
    datasetOptions.value = items.map((dataset: DatasetListItem) => ({
      label: `${dataset.name} (${dataset.row_count})`,
      value: dataset.id,
    }))
  } catch {
    if (projectId.value === currentProjectId) {
      datasets.value = []
      datasetOptions.value = []
    }
  }
}

async function loadNodes() {
  nodesLoading.value = true
  try {
    nodes.value = await performanceApi.listNodes()
  } catch (error) {
    nodes.value = []
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.load_nodes_failed')))
  } finally {
    nodesLoading.value = false
  }
}

function openNodeCreate() {
  if (!canModify.value) return
  nodeEditing.value = null
  nodeForm.value = createDefaultNodeForm()
  nodeEditorOpen.value = true
}

function openNodeEdit(node: PerformanceNodeItem) {
  if (!canModify.value) return
  nodeEditing.value = node
  nodeForm.value = {
    node_id: node.node_id,
    name: node.name,
    queue_name: node.queue_name,
    enabled: node.enabled,
    executors: nodeExecutorNames(node),
    max_vus: node.max_vus ?? undefined,
    max_concurrency: node.max_concurrency ?? undefined,
    egress_allowlist: node.egress_allowlist.join('\n'),
  }
  nodeEditorOpen.value = true
}

async function saveNode() {
  if (!canModify.value) return
  const nodeId = nodeForm.value.node_id.trim()
  const name = nodeForm.value.name.trim()
  const queueName = nodeForm.value.queue_name.trim()
  const executorNames = [...new Set(nodeForm.value.executors.map((item) => item.trim()).filter(Boolean))]
  if (!nodeId || !name || !queueName || executorNames.length === 0) {
    message.warning(t('performance.msg.node_required'))
    return
  }
  const payload = {
    name,
    queue_name: queueName,
    enabled: nodeForm.value.enabled,
    capabilities: {
      ...(nodeEditing.value?.capabilities || {}),
      executors: executorNames,
    },
    max_vus: nodeForm.value.max_vus ?? null,
    max_concurrency: nodeForm.value.max_concurrency ?? null,
    egress_allowlist: parseNodeAllowlist(nodeForm.value.egress_allowlist),
  }
  nodeSaving.value = true
  try {
    if (nodeEditing.value) {
      await performanceApi.updateNode(nodeEditing.value.id, payload)
    } else {
      await performanceApi.createNode({ node_id: nodeId, ...payload })
    }
    message.success(nodeEditing.value ? t('performance.msg.node_update_success') : t('performance.msg.node_create_success'))
    nodeEditorOpen.value = false
    await loadNodes()
  } catch (error) {
    message.error(
      extractPerformanceErrorMessage(
        error,
        nodeEditing.value ? t('performance.msg.node_update_failed') : t('performance.msg.node_create_failed'),
      ),
    )
  } finally {
    nodeSaving.value = false
  }
}

async function deleteNode(node: PerformanceNodeItem) {
  if (!canModify.value) return
  try {
    await performanceApi.deleteNode(node.id)
    message.success(t('performance.msg.node_delete_success'))
    await loadNodes()
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.node_delete_failed')))
  }
}

function openCreate() {
  if (!canModify.value) return
  editing.value = null
  testForm.value = {
    mode: 'visual',
    executor: 'k6',
    name: '',
    description: '',
    script_object_name: '',
    dataset_id: undefined,
    defaultOptionsText: '{\n  "env": {\n    "TARGET_URL": "https://example.test"\n  }\n}',
    scenario: createDefaultPerformanceScenario(),
    targetMetrics: createDefaultTargetMetrics(),
  }
  editorOpen.value = true
}

function openEdit(record: PerformanceTestItem) {
  editing.value = record
  const scenarioValue = record.default_options?.atp_scenario
  const visual = isPerformanceScenario(scenarioValue)
  const executor = record.executor === 'locust'
    ? 'locust'
    : record.executor === 'grpc'
      ? 'grpc'
      : record.executor === 'jmeter'
        ? 'jmeter'
        : 'k6'
  testForm.value = {
    mode: visual && executor === 'k6' ? 'visual' : 'script',
    executor,
    name: record.name,
    description: record.description || '',
    script_object_name: record.script_object_name,
    dataset_id: executor === 'grpc' ? undefined : record.dataset_id ?? undefined,
    defaultOptionsText: JSON.stringify(record.default_options || {}, null, 2),
    scenario: visual ? clonePerformanceScenario(scenarioValue) : createDefaultPerformanceScenario(),
    targetMetrics: targetMetricsFromOptions(record.default_options),
  }
  editorOpen.value = true
}

function handleExecutorChange(value: unknown) {
  if (value !== 'k6' && value !== 'locust' && value !== 'grpc' && value !== 'jmeter') return
  const previousExecutor = testForm.value.executor
  testForm.value.executor = value
  if (value !== 'k6') testForm.value.mode = 'script'
  if (value === 'grpc') testForm.value.dataset_id = undefined
  if (value === 'grpc' && previousExecutor !== 'grpc') {
    testForm.value.defaultOptionsText = JSON.stringify({
      target: 'localhost:50051',
      service: 'package.Service',
      method: 'Method',
      mode: 'unary',
      request: {},
      concurrency: 1,
      duration_seconds: 30,
      timeout_seconds: 10,
      metadata: {},
    }, null, 2)
  }
}

function openSchedule(record: PerformanceTestItem) {
  if (!canModify.value) return
  scheduleTarget.value = record
  scheduleForm.value = {
    enabled: record.schedule_enabled,
    cron_expression: record.cron_expression || '',
    timezone: record.schedule_timezone || 'Asia/Shanghai',
    environment_id: record.schedule_environment_id ?? undefined,
    performance_node_id: record.schedule_node_id ?? undefined,
    optionsText: JSON.stringify(record.schedule_options || {}, null, 2),
  }
  scheduleOpen.value = true
}

async function saveSchedule() {
  if (!scheduleTarget.value || !canModify.value) return
  const options = parseJsonObject(scheduleForm.value.optionsText, t('performance.msg.options_invalid'))
  if (!options) return
  if (scheduleForm.value.enabled && !scheduleForm.value.cron_expression.trim()) {
    message.warning(t('performance.msg.cron_required'))
    return
  }
  scheduleSaving.value = true
  try {
    await performanceApi.updateSchedule(scheduleTarget.value.id, {
      enabled: scheduleForm.value.enabled,
      cron_expression: scheduleForm.value.cron_expression.trim() || null,
      timezone: scheduleForm.value.timezone.trim() || 'Asia/Shanghai',
      environment_id: scheduleForm.value.environment_id ?? null,
      performance_node_id: scheduleForm.value.performance_node_id ?? null,
      options,
    })
    message.success(t('performance.msg.schedule_saved'))
    scheduleOpen.value = false
    await loadTests()
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.schedule_failed')))
  } finally {
    scheduleSaving.value = false
  }
}

function applyTargetMetrics(options: Record<string, unknown>) {
  return buildOptionsWithTargetMetrics(options, testForm.value.targetMetrics, t)
}

async function saveTest() {
  if (!projectId.value || !canModify.value) return
  const name = testForm.value.name.trim()
  if (!name) {
    message.warning(t('performance.msg.required'))
    return
  }

  let scriptObjectName = testForm.value.script_object_name.trim()
  let defaultOptions: Record<string, unknown> | null
  if (testForm.value.mode === 'visual') {
    if (!testForm.value.scenario.url.trim()) {
      message.warning(t('performance.msg.visual_required'))
      return
    }
    defaultOptions = buildPerformanceOptions(testForm.value.scenario)
    defaultOptions = applyTargetMetrics(defaultOptions)
    if (!defaultOptions) return
    const filename = `performance-${slugifyPerformanceName(name)}.js`
    scriptUploading.value = true
    try {
      const script = generatePerformanceK6Script(testForm.value.scenario)
      const file = new File([script], filename, { type: 'application/javascript' })
      const result = await performanceApi.uploadScript(projectId.value, file, 'k6')
      scriptObjectName = result.script_object_name
    } catch (error) {
      message.error(extractPerformanceErrorMessage(error, t('performance.msg.upload_failed')))
      return
    } finally {
      scriptUploading.value = false
    }
  } else {
    if (!scriptObjectName) {
      message.warning(t('performance.msg.required'))
      return
    }
    defaultOptions = parseJsonObject(testForm.value.defaultOptionsText, t('performance.msg.options_invalid'))
    if (!defaultOptions) return
    defaultOptions = applyTargetMetrics(defaultOptions)
    if (!defaultOptions) return
  }

  testSaving.value = true
  try {
    const payload = {
      name,
      description: testForm.value.description || null,
      executor: testForm.value.executor,
      script_object_name: scriptObjectName,
      dataset_id: testForm.value.dataset_id ?? null,
      default_options: defaultOptions,
    }
    if (editing.value) {
      await performanceApi.updateTest(editing.value.id, payload)
      message.success(t('performance.msg.update_success'))
    } else {
      await performanceApi.createTest({ project_id: projectId.value, ...payload })
      message.success(t('performance.msg.create_success'))
    }
    editorOpen.value = false
    await loadTests()
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.save_failed')))
  } finally {
    testSaving.value = false
  }
}

function isSupportedScript(file: File) {
  const extensions = selectedExecutor.value?.script_extensions || ['.js', '.mjs']
  return extensions.some((extension) => file.name.toLowerCase().endsWith(extension))
}

async function uploadScript(file: File) {
  if (!projectId.value) {
    message.warning(t('performance.msg.select_project_first'))
    return false
  }
  if (!isSupportedScript(file)) {
    message.warning(t('performance.msg.script_type_invalid'))
    return false
  }
  scriptUploading.value = true
  try {
    const result = await performanceApi.uploadScript(projectId.value, file, testForm.value.executor)
    testForm.value.script_object_name = result.script_object_name
    message.success(t('performance.msg.upload_success'))
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.upload_failed')))
  } finally {
    scriptUploading.value = false
  }
  return false
}

function openRun(record: PerformanceTestItem) {
  if (!canModify.value) return
  runTarget.value = record
  runForm.value = {
    environment_id: undefined,
    performance_node_ids: [],
    dispatch: 'celery',
    shards: 1,
    circuit_breaker: false,
    idempotency_key: createPerformanceIdempotencyKey('performance'),
    optionsText: '{}',
  }
  runOpen.value = true
}

async function triggerRun() {
  if (!runTarget.value || !canModify.value) return
  const options = parseJsonObject(runForm.value.optionsText, t('performance.msg.options_invalid'))
  if (!options) return
  const { dispatch, shards, performance_node_ids, circuit_breaker } = runForm.value
  if (dispatch !== 'celery' && (!Number.isInteger(shards) || shards < 1 || (dispatch === 'ha' && shards >= performance_node_ids.length))) {
    message.warning(t('performance.invalid_shards'))
    return
  }
  triggering.value = true
  try {
    const run = await performanceApi.triggerRun(runTarget.value.id, {
      environment_id: runForm.value.environment_id ?? null,
      performance_node_ids: dispatch === 'kubernetes' ? [] : performance_node_ids,
      ha_shards: dispatch === 'ha' ? shards : undefined,
      kubernetes_shards: dispatch === 'kubernetes' ? shards : undefined,
      circuit_breaker,
      idempotency_key: runForm.value.idempotency_key,
      options,
    })
    runOpen.value = false
    message.success(t('performance.msg.run_started', { id: run.id }))
    await loadRuns()
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.run_failed')))
  } finally {
    triggering.value = false
  }
}

async function analyzeCapacity() {
  if (!projectId.value || selectedRunIds.value.length === 0) {
    message.warning(t('performance.msg.capacity_select_runs'))
    return
  }
  capacityLoading.value = true
  try {
    capacityResult.value = await performanceApi.analyzeCapacity(projectId.value, {
      run_ids: selectedRunIds.value,
      max_error_rate: capacityForm.value.max_error_rate_percent / 100,
      max_p95_ms: capacityForm.value.max_p95_ms ?? null,
      min_stable_runs: capacityForm.value.min_stable_runs,
    })
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.capacity_failed')))
  } finally {
    capacityLoading.value = false
  }
}

async function stopRun(record: PerformanceRunItem) {
  if (!canModify.value || !isActivePerformanceStatus(record.status)) return
  stoppingRunId.value = record.id
  try {
    await performanceApi.stopRun(record.id)
    message.success(t('performance.msg.stop_success'))
    await loadRuns({ silent: true })
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.stop_failed')))
  } finally {
    stoppingRunId.value = null
  }
}

async function setBaseline(record: PerformanceRunItem) {
  if (!canModify.value) return
  const test = tests.value.find((item) => item.id === record.performance_test_id)
  if (!test) return
  try {
    await performanceApi.setBaseline(test.id, record.id)
    message.success(t('performance.msg.baseline_saved'))
    await loadTests()
    if (selectedRun.value?.id === record.id) await loadBaselineComparison(record)
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.baseline_failed')))
  }
}

async function clearBaseline(record: PerformanceTestItem) {
  if (!canModify.value) return
  try {
    await performanceApi.clearBaseline(record.id)
    message.success(t('performance.msg.baseline_cleared'))
    await loadTests()
    baselineComparison.value = null
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.baseline_failed')))
  }
}

async function loadBaselineComparison(record: PerformanceRunItem) {
  baselineComparison.value = null
  const test = tests.value.find((item) => item.id === record.performance_test_id)
  if (!test?.baseline_run_id || test.baseline_run_id === record.id) return
  try {
    const comparison = await performanceApi.getBaselineComparison(record.id)
    if (selectedRun.value?.id !== record.id) return
    baselineComparison.value = comparison
  } catch {
    if (selectedRun.value?.id === record.id) baselineComparison.value = null
  }
}

async function loadResourceMetrics(record: PerformanceRunItem, silent = false) {
  if (!silent) metricSamples.value = []
  try {
    const samples = await performanceApi.getMetrics(record.id)
    if (selectedRun.value?.id !== record.id) return
    metricSamples.value = samples
    const sources = [...new Set(samples.map((sample) => sample.source).filter(Boolean))]
    if (!sources.includes(metricSource.value)) metricSource.value = sources[0] || 'performance-worker'
    const keys = [
      ...new Set(
        samples
          .filter((sample) => sample.source === metricSource.value)
          .flatMap((sample) => Object.keys(sample.metrics)),
      ),
    ]
    if (keys.length && !keys.includes(resourceMetric.value)) {
      resourceMetric.value = keys[0]
    }
  } catch {
    if (selectedRun.value?.id !== record.id) return
    if (!silent) message.error(t('performance.msg.load_resource_metrics_failed'))
  }
}

async function openRunDetail(record: PerformanceRunItem) {
  selectedRun.value = record
  internalDefects.value = []
  await Promise.all([loadBaselineComparison(record), loadResourceMetrics(record), loadInternalDefects(record)])
  if (projectId.value !== record.project_id || selectedRun.value?.id !== record.id) return
  detailOpen.value = true
}

function canCreateInternalDefect(record: PerformanceRunItem | null) {
  return canModify.value && !!record && ['failed', 'error', 'cancelled', 'stopped'].includes(record.status)
}

async function loadInternalDefects(record: PerformanceRunItem) {
  try {
    const result = await defectApi.list({ run_type: 'performance', run_id: record.id, page: 1, page_size: 20 })
    if (selectedRun.value?.id !== record.id) return
    internalDefects.value = result.items
  } catch {
    if (selectedRun.value?.id === record.id) internalDefects.value = []
  }
}

async function createInternalDefect() {
  const record = selectedRun.value
  if (!record || !canCreateInternalDefect(record) || creatingInternalDefect.value) return
  creatingInternalDefect.value = true
  try {
    const result = await defectApi.createFromRun('performance', record.id)
    await loadInternalDefects(record)
    if (!result.created && result.duplicate_of) {
      message.warning(t('performance.msg.defect_duplicate', { id: result.duplicate_of }))
    } else {
      message.success(t('performance.msg.defect_created'))
    }
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.defect_create_failed')))
  } finally {
    creatingInternalDefect.value = false
  }
}

function openInternalDefects() {
  if (!selectedRun.value) return
  void router.push({
    name: 'bugs',
    query: {
      project_id: String(selectedRun.value.project_id),
      run_type: 'performance',
      run_id: String(selectedRun.value.id),
      view: 'linked',
    },
  })
}

async function openRawResult(record: PerformanceRunItem) {
  try {
    const result = await performanceApi.getRawResult(record.id)
    window.open(result.url, '_blank', 'noopener,noreferrer')
  } catch {
    message.error(t('performance.msg.raw_result_failed'))
  }
}

async function exportRun(record: PerformanceRunItem, format: 'json' | 'csv') {
  exportingFormat.value = format
  try {
    const blob = format === 'json'
      ? await performanceApi.exportRunJson(record.id)
      : await performanceApi.exportRunCsv(record.id)
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = `performance-run-${record.id}-report.${format}`
      link.click()
    } finally {
      URL.revokeObjectURL(url)
    }
    message.success(t('performance.msg.export_success'))
  } catch {
    message.error(t('performance.msg.export_failed'))
  } finally {
    exportingFormat.value = null
  }
}

function progressStatus(record: PerformanceRunItem) {
  return record.status === 'cancelling' ? 'exception' : 'active'
}

function progressLabel(record: PerformanceRunItem) {
  if (record.status === 'cancelling') return t('performance.status.cancelling')
  return `${performanceProgressPercent(record)}%`
}

function syncRunPolling() {
  const shouldPoll = !!projectId.value && runs.value.some((run) => isActivePerformanceStatus(run.status))
  if (shouldPoll) {
    runPolling.start()
  } else {
    stopRunPolling()
  }
}

function stopRunPolling() {
  runPolling.stop()
}

function statusLabel(status: string) {
  return t(`performance.status.${status}`, status)
}

function nodeStatusLabel(status: string) {
  return t(`performance.node_status.${status}`, status)
}

function nodeName(id: number) {
  return nodes.value.find((node) => node.id === id)?.name || ''
}

function datasetName(id: number) {
  return datasets.value.find((dataset) => dataset.id === id)?.name || ''
}

async function loadScriptsList() {
  const currentProjectId = projectId.value
  const sequence = ++scriptsSequence
  if (!currentProjectId) {
    scripts.value = []
    scriptsLoading.value = false
    return
  }
  scriptsLoading.value = true
  try {
    const items = await performanceApi.listScripts(currentProjectId)
    if (sequence !== scriptsSequence || projectId.value !== currentProjectId) return
    scripts.value = items
  } catch (error) {
    if (sequence === scriptsSequence && projectId.value === currentProjectId) {
      scripts.value = []
      message.error(extractPerformanceErrorMessage(error, t('performance.msg.load_scripts_failed')))
    }
  } finally {
    if (sequence === scriptsSequence) scriptsLoading.value = false
  }
}

async function openScriptManager() {
  scriptDrawerOpen.value = true
  await loadScriptsList()
}

async function deleteUploadedScript(objectName: string) {
  if (!projectId.value || !canModify.value) return
  deletingScriptName.value = objectName
  try {
    await performanceApi.deleteScript(projectId.value, objectName)
    message.success(t('performance.msg.delete_script_success'))
    await loadScriptsList()
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.delete_script_failed')))
  } finally {
    deletingScriptName.value = null
  }
}

async function deleteTest(record: PerformanceTestItem) {
  if (!canModify.value) return
  deletingTestId.value = record.id
  try {
    await performanceApi.deleteTest(record.id)
    message.success(t('performance.msg.delete_test_success'))
    await Promise.all([loadTests(), loadRuns({ silent: true }), loadTrend()])
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.delete_test_failed')))
  } finally {
    deletingTestId.value = null
  }
}

async function deleteRun(record: PerformanceRunItem) {
  if (!canModify.value || isActivePerformanceStatus(record.status)) return
  deletingRunId.value = record.id
  try {
    await performanceApi.deleteRun(record.id)
    if (selectedRun.value?.id === record.id) {
      detailOpen.value = false
      selectedRun.value = null
    }
    message.success(t('performance.msg.delete_run_success'))
    await Promise.all([loadRuns({ silent: true }), loadTrend()])
  } catch (error) {
    message.error(extractPerformanceErrorMessage(error, t('performance.msg.delete_run_failed')))
  } finally {
    deletingRunId.value = null
  }
}

onMounted(loadProjects)
onBeforeUnmount(stopRunPolling)
</script>

<style scoped>
.performance-center {
  min-width: 0;
}

.project-empty {
  padding: var(--space-8) 0;
}

.muted {
  color: var(--c-text-tertiary);
}

.compare-hint {
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
}

.run-progress {
  min-width: 150px;
}

.run-progress :deep(.ant-progress) {
  margin-bottom: 0;
}

.section-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin: var(--space-5) 0 var(--space-3);
}

.section-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--c-text);
}
</style>
