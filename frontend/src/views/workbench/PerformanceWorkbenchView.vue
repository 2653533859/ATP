<template>
  <div class="graphite-page performance-workbench">
    <header class="view-heading">
      <div class="heading-title-group">
        <h1>{{ t('performance_workbench.title') }}</h1>
        <div class="heading-status">
          <span class="live-dot" :class="{ muted: !onlineNodeCount }" />
          <span>{{ onlineNodeCount ? t('performance_workbench.worker_ready', { count: onlineNodeCount }) : t('performance_workbench.worker_waiting') }}</span>
          <span v-if="selectedProjectName" class="project-pill-tag tabular-nums">{{ selectedProjectName }} · {{ readyExecutorCount }}</span>
        </div>
      </div>

      <div class="view-actions">
        <label class="sr-only">{{ t('performance_workbench.project_label') }}</label>
        <a-select
          v-model:value="projectSelectId"
          :options="projectOptions"
          allow-clear
          class="project-select-dropdown"
          :placeholder="t('performance_workbench.project_placeholder')"
          @change="handleProjectChange"
        />
        <a-button :loading="loading" @click="refreshWorkbench">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button @click="openFullConsole">
          <SettingOutlined /> {{ t('performance_workbench.full_console') }}
        </a-button>
        <a-button v-if="selectedProjectId" type="primary" :disabled="!canModify" @click="openQuickCreate">
          <PlusOutlined /> {{ t('performance_workbench.quick_create') }}
        </a-button>
      </div>
    </header>

    <a-alert
      v-if="selectedProjectId && !canModify"
      class="readonly-alert"
      type="info"
      show-icon
      :message="t('performance_workbench.readonly_title')"
      :description="t('performance_workbench.readonly_description')"
    />
    <a-alert
      v-if="loadError"
      class="load-alert"
      type="warning"
      show-icon
      :message="t('performance_workbench.load_warning')"
      :description="loadError"
    />
    <a-empty v-if="!selectedProjectId" class="project-empty" :description="t('performance_workbench.select_project_hint')" />

    <template v-else>
      <section class="metric-strip" aria-label="Performance workspace summary">
        <div>
          <span>{{ t('performance_workbench.signals.scenarios') }}</span>
          <strong class="tabular-nums">{{ tests.length }}</strong>
          <small>{{ t('performance_workbench.signals.scenarios_note') }}</small>
        </div>
        <div>
          <span>{{ t('performance_workbench.signals.active_runs') }}</span>
          <strong class="tabular-nums">{{ activeRunCount }}</strong>
          <small>{{ t('performance_workbench.signals.active_note') }}</small>
        </div>
        <div>
          <span>{{ t('performance_workbench.signals.online_nodes') }}</span>
          <strong class="tabular-nums">{{ onlineNodeCount }}<small>/{{ nodes.length }}</small></strong>
          <small>{{ t('performance_workbench.signals.nodes_note') }}</small>
        </div>
        <div data-test="perf-pass-rate-signal">
          <span>{{ t('performance_workbench.signals.pass_rate') }}</span>
          <strong class="tabular-nums">{{ passRateDisplay }}</strong>
          <small>{{ t('performance_workbench.signals.pass_note', { count: completedRunCount }) }}</small>
        </div>
      </section>

      <section v-if="!tests.length" class="empty-scenarios-guide">
        <div class="empty-guide-body">
          <div class="panel-kicker">{{ t('performance_workbench.library_kicker') }}</div>
          <h2>{{ t('performance.empty_tests') }}</h2>
          <p>{{ t('performance_workbench.quick_create_hint') }}</p>
          <div class="empty-guide-actions">
            <a-button type="primary" :disabled="!canModify" @click="openQuickCreate">
              <PlusOutlined /> {{ t('performance_workbench.quick_create') }}
            </a-button>
            <a-button @click="openFullConsole">
              <SettingOutlined /> {{ t('performance_workbench.open_full_library') }}
            </a-button>
          </div>
        </div>
      </section>

      <section v-else class="perf-studio-grid">
        <PerformanceScenarioRail
          :tests="tests"
          :selected-test-id="selectedTestId"
          :can-modify="canModify"
          @select="selectTest"
          @create="openQuickCreate"
          @open-console="openFullConsole"
        />

        <main class="perf-console">
          <PerformanceLaunchPanel
            v-if="selectedTest"
            v-model:environment-id="launchEnvironmentId"
            v-model:node-ids="launchNodeIds"
            v-model:options-text="launchOptionsText"
            :selected-test="selectedTest"
            :environment-options="environmentOptions"
            :node-options="launchNodeOptions"
            :can-modify="canModify"
            :can-launch="canLaunch"
            :launching="launching"
            @launch="launchRun"
            @open-console="openFullConsole"
          />
          <a-empty v-else :description="t('performance_workbench.select_scenario')" />

          <div class="console-divider" />

          <PerformanceEvidencePanel
            :selected-run="selectedRun"
            :selected-test-name="selectedRun ? testName(selectedRun.performance_test_id) : ''"
            :gate="gate"
            :metric-samples="metricSamples"
            :evidence-loading="evidenceLoading"
            :stopping="Boolean(selectedRun && stoppingRunId === selectedRun.id)"
            :exporting="exporting"
            :can-modify="canModify"
            :chart-theme="chartTheme"
            @stop="stopSelectedRun"
            @refresh="refreshEvidence"
            @export="exportReport"
            @open-console="openFullConsole"
          />
        </main>

        <PerformanceRunHistoryRail
          :runs="recentRuns"
          :tests="tests"
          :nodes="nodes"
          :selected-test="selectedTest"
          :selected-run="selectedRun"
          :selected-run-id="selectedRunId"
          :active-run-count="activeRunCount"
          :online-node-count="onlineNodeCount"
          :baseline-comparison="baselineComparison"
          :can-modify="canModify"
          @select-run="selectRun"
          @set-baseline="setSelectedBaseline"
          @open-runs="openFullConsole"
          @open-console="openFullConsole"
        />
      </section>

      <PerformanceTrendPanel
        v-model:trend-days="trendDays"
        :trend="trend"
        :trend-loading="trendLoading"
        :chart-theme="chartTheme"
        @change="loadTrend"
      />
    </template>

    <PerformanceQuickCreateModal
      v-model:open="quickCreateOpen"
      v-model:form="quickForm"
      :loading="quickCreating"
      :executor-options="executorOptions"
      @save="saveQuickCreate"
      @open-console="openFullConsole"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined, ReloadOutlined, SettingOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  environmentApi,
  performanceApi,
  projectApi,
  type EnvironmentItem,
  type PerformanceBaselineComparisonItem,
  type PerformanceExecutorItem,
  type PerformanceMetricSampleItem,
  type PerformanceNodeItem,
  type PerformanceRunItem,
  type PerformanceTestItem,
  type PerformanceTrendItem,
  type ProjectItem,
} from '@/api'
import { useChartTheme } from '@/utils/chartTheme'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { canEditProjectByRole } from '@/utils/permissions'
import { useAuthStore } from '@/stores/auth'
import {
  createPerformanceIdempotencyKey,
  extractPerformanceErrorMessage,
  isActivePerformanceStatus,
  nodeExecutorNames,
} from '@/utils/performanceFormat'
import PerformanceScenarioRail from './components/PerformanceScenarioRail.vue'
import PerformanceLaunchPanel from './components/PerformanceLaunchPanel.vue'
import PerformanceEvidencePanel from './components/PerformanceEvidencePanel.vue'
import PerformanceRunHistoryRail from './components/PerformanceRunHistoryRail.vue'
import PerformanceTrendPanel from './components/PerformanceTrendPanel.vue'
import PerformanceQuickCreateModal, { type QuickCreateFormState } from './components/PerformanceQuickCreateModal.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { chartTheme } = useChartTheme()

const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(positiveInt(route.query.project_id))
const projectSelectId = computed<number | undefined>({
  get: () => selectedProjectId.value ?? undefined,
  set: (value) => { selectedProjectId.value = positiveInt(value) },
})
const projectOptions = computed(() => projects.value.map((item) => ({ label: item.name, value: item.id })))
const selectedProject = computed(() => projects.value.find((item) => item.id === selectedProjectId.value))
const selectedProjectName = computed(() => selectedProject.value?.name || '')

const tests = ref<PerformanceTestItem[]>([])
const runs = ref<PerformanceRunItem[]>([])
const nodes = ref<PerformanceNodeItem[]>([])
const executors = ref<PerformanceExecutorItem[]>([])
const environments = ref<EnvironmentItem[]>([])
const loading = ref(false)
const loadError = ref('')
const launching = ref(false)
const quickCreating = ref(false)
const quickCreateOpen = ref(false)
const evidenceLoading = ref(false)
const stoppingRunId = ref<number | null>(null)
const exporting = ref<'json' | 'csv' | null>(null)
const selectedTestId = ref<number | null>(null)
const selectedRunId = ref<number | null>(null)
const launchEnvironmentId = ref<number | undefined>()
const launchNodeIds = ref<number[]>([])
const launchOptionsText = ref('{}')
const metricSamples = ref<PerformanceMetricSampleItem[]>([])
const trend = ref<PerformanceTrendItem | null>(null)
const trendDays = ref(30)
const trendLoading = ref(false)
const gate = ref<{ status: string; passed: number; total: number } | null>(null)
const baselineComparison = ref<PerformanceBaselineComparisonItem | null>(null)
const quickForm = ref<QuickCreateFormState>({
  name: '',
  executor: 'k6',
  script_object_name: '',
  optionsText: '{\n  "env": {\n    "TARGET_URL": "https://example.test"\n  }\n}',
})

let loadSequence = 0
let evidenceSequence = 0
let trendSequence = 0
// 仅在存在进行中的运行时轮询；标签页隐藏时暂停，上一轮未结束时不叠加请求
const runPolling = useVisiblePolling(() => loadRuns(), 2500)

const selectedTest = computed(() => tests.value.find((item) => item.id === selectedTestId.value) || null)
const selectedRun = computed(() => runs.value.find((item) => item.id === selectedRunId.value) || null)
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))
const readyExecutorCount = computed(() => executors.value.filter((item) => item.ready).length)
const onlineNodeCount = computed(() => nodes.value.filter((item) => item.status === 'online' && item.enabled).length)
const activeRunCount = computed(() => runs.value.filter((item) => isActivePerformanceStatus(item.status)).length)
const completedRuns = computed(() =>
  runs.value.filter((item) => ['success', 'failed', 'cancelled', 'error', 'stopped'].includes(item.status)),
)
const completedRunCount = computed(() => completedRuns.value.length)
const passRate = computed<number | null>(() =>
  completedRunCount.value
    ? Math.round((completedRuns.value.filter((item) => item.status === 'success').length / completedRunCount.value) * 100)
    : null,
)
const passRateDisplay = computed(() => (passRate.value === null ? '—' : `${passRate.value}%`))
const environmentOptions = computed(() => environments.value.map((item) => ({ label: item.name, value: item.id })))
const executorOptions = computed(() => executors.value.map((item) => ({ label: item.label, value: item.name, disabled: !item.ready })))
const launchNodeOptions = computed(() => {
  const executor = selectedTest.value?.executor
  return nodes.value.map((node) => {
    const supportsExecutor = nodeExecutorNames(node).includes(executor || '')
    const disabled = node.status !== 'online' || !node.enabled || !supportsExecutor
    return {
      label: `${node.name} · ${node.queue_name} · ${nodeStatusLabel(node.status)}`,
      value: node.id,
      disabled,
    }
  })
})
const canLaunch = computed(() =>
  Boolean(canModify.value && selectedTest.value && !launching.value && isExecutorReady(selectedTest.value.executor)),
)
const recentRuns = computed(() => [...runs.value].sort((a, b) => b.created_at.localeCompare(a.created_at)))

function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function testName(id: number) {
  return tests.value.find((item) => item.id === id)?.name || `#${id}`
}

function isExecutorReady(name: string) {
  return executors.value.find((item) => item.name === name)?.ready === true
}

function nodeStatusLabel(status: string) {
  return t(`performance.node_status.${status}`, status)
}

function clearProjectData() {
  loadSequence += 1
  evidenceSequence += 1
  tests.value = []
  runs.value = []
  nodes.value = []
  executors.value = []
  environments.value = []
  selectedTestId.value = null
  selectedRunId.value = null
  metricSamples.value = []
  trendSequence += 1
  trend.value = null
  trendLoading.value = false
  gate.value = null
  baselineComparison.value = null
  evidenceLoading.value = false
  stopPolling()
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
    if (!selectedProjectId.value || !projects.value.some((item) => item.id === selectedProjectId.value)) {
      selectedProjectId.value = projects.value[0]?.id ?? null
    }
    await loadProjectData()
    syncRoute()
  } catch (error: unknown) {
    loadError.value = extractPerformanceErrorMessage(error, t('performance_workbench.load_failed'))
  }
}

async function loadProjectData() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    clearProjectData()
    return
  }
  const sequence = ++loadSequence
  loading.value = true
  loadError.value = ''
  try {
    const [testResult, runResult, environmentResult, nodeResult, executorResult] = await Promise.allSettled([
      performanceApi.listTests(projectId),
      performanceApi.listRuns(projectId),
      environmentApi.list(projectId),
      performanceApi.listNodes(),
      performanceApi.listExecutors(),
    ])
    if (sequence !== loadSequence || selectedProjectId.value !== projectId) return
    tests.value = testResult.status === 'fulfilled' ? testResult.value : []
    runs.value = runResult.status === 'fulfilled' ? runResult.value : []
    environments.value = environmentResult.status === 'fulfilled' ? environmentResult.value : []
    nodes.value = nodeResult.status === 'fulfilled' ? nodeResult.value : []
    executors.value = executorResult.status === 'fulfilled' ? executorResult.value : []
    if ([testResult, runResult, environmentResult, nodeResult, executorResult].some((result) => result.status === 'rejected')) {
      loadError.value = t('performance_workbench.load_warning')
    }
    const requestedTestId = positiveInt(route.query.test_id)
    if (requestedTestId && tests.value.some((item) => item.id === requestedTestId)) {
      selectedTestId.value = requestedTestId
    } else if (!selectedTestId.value || !tests.value.some((item) => item.id === selectedTestId.value)) {
      selectedTestId.value = tests.value[0]?.id ?? null
    }
    const requestedRunId = positiveInt(route.query.run_id)
    if (requestedRunId && runs.value.some((item) => item.id === requestedRunId)) {
      selectedRunId.value = requestedRunId
    } else if (!selectedRunId.value || !runs.value.some((item) => item.id === selectedRunId.value)) {
      selectedRunId.value = recentRuns.value[0]?.id ?? null
    }
    syncLaunchFromTest()
    syncPolling()
    void loadTrend()
    if (selectedRunId.value) await loadEvidence(selectedRunId.value)
    else clearEvidence()
  } catch (error: unknown) {
    if (sequence === loadSequence) loadError.value = extractPerformanceErrorMessage(error, t('performance_workbench.load_failed'))
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

async function loadTrend() {
  const projectId = selectedProjectId.value
  const sequence = ++trendSequence
  if (!projectId) {
    trend.value = null
    trendLoading.value = false
    return
  }
  trendLoading.value = true
  try {
    const result = await performanceApi.getTrend(projectId, trendDays.value)
    if (sequence !== trendSequence || selectedProjectId.value !== projectId) return
    trend.value = result
  } catch (error: unknown) {
    if (sequence !== trendSequence || selectedProjectId.value !== projectId) return
    trend.value = null
    loadError.value = extractPerformanceErrorMessage(error, t('performance_workbench.load_warning'))
  } finally {
    if (sequence === trendSequence) trendLoading.value = false
  }
}

async function refreshWorkbench() {
  await loadProjectData()
}

async function handleProjectChange(value: unknown) {
  selectedProjectId.value = positiveInt(value)
  clearProjectData()
  await loadProjectData()
  syncRoute()
}

function syncRoute() {
  void router.replace({ query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}

async function loadRuns() {
  const projectId = selectedProjectId.value
  if (!projectId) return
  const sequence = loadSequence
  try {
    const items = await performanceApi.listRuns(projectId)
    if (sequence !== loadSequence || selectedProjectId.value !== projectId) return
    runs.value = items
    if (!selectedRunId.value || !runs.value.some((item) => item.id === selectedRunId.value)) {
      selectedRunId.value = recentRuns.value[0]?.id ?? null
    }
    syncPolling()
  } catch {
    // 后台轮询失败不覆盖当前证据，下一轮继续尝试。
  }
}

function syncPolling() {
  if (activeRunCount.value) runPolling.start()
  else stopPolling()
}

function stopPolling() {
  runPolling.stop()
}

function selectTest(id: number) {
  selectedTestId.value = id
  syncLaunchFromTest()
}

function syncLaunchFromTest() {
  const test = selectedTest.value
  if (!test) {
    launchOptionsText.value = '{}'
    launchNodeIds.value = []
    return
  }
  launchOptionsText.value = JSON.stringify(test.default_options || {}, null, 2)
  launchNodeIds.value = launchNodeIds.value.filter((id) =>
    launchNodeOptions.value.some((option) => option.value === id && !option.disabled),
  )
}

watch(selectedTestId, () => syncLaunchFromTest())

function clearEvidence() {
  evidenceSequence += 1
  metricSamples.value = []
  gate.value = null
  baselineComparison.value = null
}

async function selectRun(id: number) {
  selectedRunId.value = id
  await loadEvidence(id)
}

async function loadEvidence(runId: number) {
  const sequence = ++evidenceSequence
  evidenceLoading.value = true
  try {
    const [gateResult, baselineResult, metricsResult] = await Promise.allSettled([
      performanceApi.getGate(runId),
      performanceApi.getBaselineComparison(runId),
      performanceApi.getMetrics(runId),
    ])
    if (sequence !== evidenceSequence || selectedRunId.value !== runId) return
    gate.value = gateResult.status === 'fulfilled' ? gateResult.value : null
    baselineComparison.value = baselineResult.status === 'fulfilled' ? baselineResult.value : null
    metricSamples.value = metricsResult.status === 'fulfilled' ? metricsResult.value : []
  } finally {
    if (sequence === evidenceSequence) evidenceLoading.value = false
  }
}

function refreshEvidence() {
  if (selectedRunId.value) void loadEvidence(selectedRunId.value)
}

function openQuickCreate() {
  if (!canModify.value) return
  quickForm.value = {
    name: '',
    executor: executors.value.find((item) => item.ready)?.name || 'k6',
    script_object_name: '',
    optionsText: '{\n  "env": {\n    "TARGET_URL": "https://example.test"\n  }\n}',
  }
  quickCreateOpen.value = true
}

function parseOptions(text: string): Record<string, unknown> | null {
  try {
    const value = JSON.parse(text || '{}')
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('object expected')
    return value as Record<string, unknown>
  } catch {
    message.warning(t('performance_workbench.options_invalid'))
    return null
  }
}

async function saveQuickCreate() {
  const projectId = selectedProjectId.value
  if (!projectId || !canModify.value) return
  const name = quickForm.value.name.trim()
  const scriptObjectName = quickForm.value.script_object_name.trim()
  if (!name || !scriptObjectName) {
    message.warning(t('performance_workbench.quick_required'))
    return
  }
  const options = parseOptions(quickForm.value.optionsText)
  if (!options) return
  quickCreating.value = true
  try {
    const created = await performanceApi.createTest({
      project_id: projectId,
      name,
      executor: quickForm.value.executor as 'k6' | 'locust' | 'grpc' | 'jmeter',
      script_object_name: scriptObjectName,
      default_options: options,
    })
    if (selectedProjectId.value !== projectId) return
    quickCreateOpen.value = false
    selectedTestId.value = created.id
    message.success(t('performance_workbench.quick_created'))
    await loadProjectData()
  } catch (error: unknown) {
    message.error(extractPerformanceErrorMessage(error, t('performance_workbench.save_failed')))
  } finally {
    quickCreating.value = false
  }
}

async function launchRun() {
  const test = selectedTest.value
  if (!test || !canLaunch.value) return
  const options = parseOptions(launchOptionsText.value)
  if (!options) return
  const projectId = test.project_id
  launching.value = true
  try {
    const run = await performanceApi.triggerRun(test.id, {
      environment_id: launchEnvironmentId.value ?? null,
      performance_node_ids: launchNodeIds.value,
      idempotency_key: createPerformanceIdempotencyKey('performance-workbench'),
      options,
    })
    if (selectedProjectId.value !== projectId) return
    message.success(t('performance_workbench.run_started', { id: run.id }))
    await loadProjectData()
    if (selectedProjectId.value !== projectId) return
    selectedRunId.value = run.id
    if (!runs.value.some((item) => item.id === run.id)) runs.value = [run, ...runs.value]
    await loadEvidence(run.id)
  } catch (error: unknown) {
    message.error(extractPerformanceErrorMessage(error, t('performance_workbench.run_failed')))
  } finally {
    launching.value = false
  }
}

async function stopSelectedRun() {
  const run = selectedRun.value
  if (!run || !isActivePerformanceStatus(run.status) || !canModify.value) return
  const projectId = run.project_id
  stoppingRunId.value = run.id
  try {
    await performanceApi.stopRun(run.id)
    if (selectedProjectId.value !== projectId) return
    message.success(t('performance_workbench.stop_started'))
    await loadRuns()
    if (selectedRunId.value === run.id) await loadEvidence(run.id)
  } catch (error: unknown) {
    message.error(extractPerformanceErrorMessage(error, t('performance_workbench.stop_failed')))
  } finally {
    stoppingRunId.value = null
  }
}

async function setSelectedBaseline() {
  const run = selectedRun.value
  if (!run || run.status !== 'success' || !canModify.value) return
  const projectId = run.project_id
  try {
    await performanceApi.setBaseline(run.performance_test_id, run.id)
    if (selectedProjectId.value !== projectId) return
    message.success(t('performance_workbench.baseline_saved'))
    await loadProjectData()
    if (selectedRunId.value === run.id) await loadEvidence(run.id)
  } catch (error: unknown) {
    message.error(extractPerformanceErrorMessage(error, t('performance_workbench.baseline_failed')))
  }
}

async function exportReport(format: 'json' | 'csv') {
  if (!selectedRun.value) return
  const runId = selectedRun.value.id
  exporting.value = format
  try {
    const blob = format === 'json'
      ? await performanceApi.exportRunJson(runId)
      : await performanceApi.exportRunCsv(runId)
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = `performance-run-${runId}-report.${format}`
      link.click()
    } finally {
      URL.revokeObjectURL(url)
    }
    message.success(t('performance_workbench.exported'))
  } catch (error: unknown) {
    message.error(extractPerformanceErrorMessage(error, t('performance_workbench.export_failed')))
  } finally {
    exporting.value = null
  }
}

function openFullConsole() {
  void router.push({ path: '/system/performance', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} })
}

onMounted(() => { void loadProjects() })
onBeforeUnmount(stopPolling)
</script>

<style scoped>
.performance-workbench {
  min-width: 0;
  color: var(--c-text);
}

.performance-workbench *,
.performance-workbench *::before,
.performance-workbench *::after {
  box-sizing: border-box;
}

.heading-title-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.heading-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--c-text-secondary);
}

.project-pill-tag {
  font-family: var(--font-mono);
  font-size: 12px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  color: var(--c-text-secondary);
}

.project-select-dropdown {
  width: 204px;
}

.metric-strip strong small {
  margin-left: 4px;
  font-size: 14px;
  font-weight: 500;
  color: var(--c-text-secondary);
}

.perf-studio-grid {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr) 264px;
  gap: 20px;
  align-items: start;
}

.empty-scenarios-guide {
  padding: var(--space-6) var(--space-5);
  border: 1px dashed var(--c-border-strong);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
}

.empty-guide-body {
  max-width: 560px;
}

.empty-guide-body .panel-kicker {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-tertiary);
}

.empty-guide-body h2 {
  margin: var(--space-1) 0 var(--space-2);
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
}

.empty-guide-body p {
  margin: 0 0 var(--space-4);
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-text-secondary);
}

.empty-guide-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.perf-studio-grid > * {
  min-width: 0;
}

.perf-console {
  min-width: 0;
}

.console-divider {
  margin: 22px 0;
  border-top: 1px solid var(--c-border);
}

.readonly-alert,
.load-alert {
  margin-bottom: 14px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}

.live-dot.muted {
  background: var(--c-warning);
  animation: none;
}

:deep(.trend-panel .panel-kicker) {
  display: none;
}

:deep(.ant-btn:focus-visible) {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@container business (max-width: 1120px) {
  .perf-studio-grid {
    grid-template-columns: 224px minmax(0, 1fr);
  }
}

@container business (max-width: 800px) {
  .perf-studio-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
