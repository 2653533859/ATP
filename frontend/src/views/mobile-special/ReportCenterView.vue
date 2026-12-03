<template>
  <div class="page-shell mobile-report-page">
    <!-- 顶部紧凑工具栏 -->
    <header class="page-header mobile-report-toolbar">
      <div class="toolbar-left">
        <h2 class="toolbar-title">{{ t('mobile_special.reports.title') }}</h2>
      </div>
      <div class="toolbar-right">
        <a-select
          v-model:value="(selectedProjectId as number | undefined)"
          :placeholder="t('mobile_special.select_project')"
          style="width: 180px"
          :options="projectOptions"
          allow-clear
          size="small"
          @change="onProjectChange"
        />
        <a-select
          v-model:value="(selectedTaskType as TaskType | undefined)"
          :placeholder="t('mobile_special.task_type')"
          style="width: 130px"
          :options="taskTypeOptions"
          allow-clear
          size="small"
          @change="loadRuns"
        />
        <a-select
          v-model:value="(selectedStatus as MobileRunStatus | undefined)"
          :placeholder="t('mobile_special.reports.status')"
          style="width: 110px"
          :options="statusOptions"
          allow-clear
          size="small"
          @change="loadRuns"
        />
        <a-range-picker
          v-model:value="(dateRange as [Dayjs, Dayjs] | undefined)"
          :placeholder="[t('mobile_special.reports.start_date'), t('mobile_special.reports.end_date')]"
          style="width: 240px"
          size="small"
          @change="loadRuns"
        />
      </div>
    </header>

    <!-- Overview KPI Cards -->
    <!-- Overview Bento KPI Cards -->
    <div class="mobile-kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.total_runs') }}</div>
        <div class="kpi-num" style="color: var(--c-primary)">{{ overview.total_runs }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.completion_rate') }}</div>
        <div class="kpi-num" style="color: var(--c-success)">{{ overview.pass_rate }}%</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.recent_runs_7d') }}</div>
        <div class="kpi-num" style="color: #a855f7">{{ overview.recent_runs_7d }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.failed_runs') }}</div>
        <div class="kpi-num" style="color: var(--c-error)">{{ overview.failed_runs }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.incidents') }}</div>
        <div class="kpi-num" style="color: var(--c-warning)">{{ overview.total_incidents }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('mobile_special.reports.avg_duration') }}</div>
        <div class="kpi-num" style="color: var(--c-info)">
          {{ overview.avg_duration_ms ? (overview.avg_duration_ms / 1000).toFixed(1) + 's' : '-' }}
        </div>
      </div>
    </div>

    <!-- Trend Chart -->
    <a-card style="margin-bottom: 16px" :body-style="{ padding: '12px 16px' }">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
        <span style="font-size: 14px; font-weight: 500">{{ t('mobile_special.reports.trend_title') }}</span>
        <span style="font-size: 12px; color: var(--c-text-secondary)">
          {{ t('mobile_special.reports.trend_summary', { completed: trendCompleted, failed: trendFailed }) }}
        </span>
      </div>
      <div ref="trendChartRef" style="width: 100%; height: 220px"></div>
    </a-card>

    <!-- Run Table -->
    <a-spin :spinning="loading">
      <div class="table-panel">
        <a-table
          :data-source="runs"
          :columns="columns"
          :pagination="{ pageSize: 15 }"
          row-key="id"
          size="middle"
        >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'task_type'">
            <a-tag :color="taskTypeColor(record.task_type)">{{ taskTypeLabel(record.task_type) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusLabel(record.status) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'duration'">
            {{ record.duration_ms ? `${(record.duration_ms / 1000).toFixed(1)}s` : '-' }}
          </template>
          <template v-else-if="column.key === 'started_at'">
            {{ record.started_at ? formatDate(record.started_at) : '-' }}
          </template>
          <template v-else-if="column.key === 'action'">
            <a-button type="primary" size="small" @click="viewDetail(asRun(record))">{{ t('case.actions.detail') }}</a-button>
            <a-dropdown>
              <a-button type="link" size="small">{{ t('common.export') }}</a-button>
              <template #overlay>
                <a-menu>
                  <a-menu-item key="csv" @click="exportCsv(asRun(record))">{{ t('mobile_special.reports.csv_metrics') }}</a-menu-item>
                  <a-menu-item key="json" @click="exportJson(asRun(record))">{{ t('mobile_special.reports.json_report') }}</a-menu-item>
                </a-menu>
              </template>
            </a-dropdown>
            <a-button
              v-if="record.status === 'running' || record.status === 'pending'"
              type="link"
              size="small"
              danger
              :disabled="!canModify"
              @click="handleStop(asRun(record))"
            >{{ t('mobile_special.reports.stop') }}</a-button>
            <a-popconfirm
              v-else-if="canModify"
              :title="t('common.confirm_delete')"
              @confirm="handleDeleteRun(asRun(record))"
            >
              <a-button type="link" size="small" danger>{{ t('common.delete') }}</a-button>
            </a-popconfirm>
          </template>
        </template>
        </a-table>
      </div>
    </a-spin>
  </div>
</template>

<style scoped>
.mobile-report-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 18px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  margin-bottom: 14px;
}
.toolbar-left .toolbar-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
  letter-spacing: -0.02em;
}
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.mobile-kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
  margin-bottom: 14px;
}
@media (max-width: 1200px) {
  .mobile-kpi-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (max-width: 600px) {
  .mobile-kpi-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { message } from 'ant-design-vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import type { Dayjs } from 'dayjs'
import { init, type ECharts, type EChartsCoreOption } from 'echarts/core'
import { useChartTheme } from '@/utils/chartTheme'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { projectApi, mobileSpecialApi, type MobileSpecialRunItem, type ProjectItem, type TaskType, type MobileRunStatus } from '@/api'
import { extractApiError } from '@/utils/apiError'
import { canEditProjectByRole } from '@/utils/permissions'
import { useAuthStore } from '@/stores/auth'
import {
  addMobileRunTaskFallback,
  buildMobileRunQuery,
  filterMobileRunsByDateRange,
  summarizeMobileTrend,
} from '@/utils/mobileReport'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asRun = (record: unknown) => record as MobileSpecialRunItem

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { t, locale } = useI18n()
const { chartTheme } = useChartTheme()
const loading = ref(false)
const runs = ref<MobileSpecialRunItem[]>([])
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])

const selectedProjectId = ref<number | null>(null)
const selectedTaskType = ref<TaskType | null>(null)
const selectedStatus = ref<MobileRunStatus | null>(null)
const selectedProject = computed(() => projects.value.find((p) => p.id === selectedProjectId.value))
const canModify = computed(() => {
  if (selectedProjectId.value != null) {
    return canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role)
  }
  return projects.value.some((p) => canEditProjectByRole(auth.user?.role, p.current_user_role))
})
// RangePicker 产出 Dayjs 对；filterMobileRunsByDateRange 接受其超集 DateRangeValue
const dateRange = ref<[Dayjs, Dayjs] | null>(null)

const overview = ref({
  total_runs: 0, completed_runs: 0, failed_runs: 0, running_runs: 0,
  pass_rate: 0, avg_duration_ms: null as number | null, total_incidents: 0, recent_runs_7d: 0,
})
const trendCompleted = ref(0)
const trendFailed = ref(0)
const latestTrend = ref<Array<{ date: string; total: number; completed: number; failed: number; pass_rate: number }>>([])

const trendChartRef = ref<HTMLDivElement | null>(null)
let trendChart: ECharts | null = null

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

const taskTypeOptions = computed(() => [
  { label: t('mobile_special.task_types.performance'), value: 'performance' },
  { label: t('mobile_special.task_types.stability'), value: 'stability' },
  { label: t('mobile_special.task_types.fluency'), value: 'fluency' },
])

const statusOptions = computed(() => [
  { label: t('mobile_special.statuses.completed'), value: 'completed' },
  { label: t('mobile_special.statuses.running'), value: 'running' },
  { label: t('mobile_special.statuses.failed'), value: 'failed' },
  { label: t('mobile_special.statuses.stopped'), value: 'stopped' },
])

const columns = computed(() => [
  { title: t('mobile_special.columns.name'), key: 'task_name', dataIndex: 'task_name', width: 180, ellipsis: true },
  { title: t('common.type'), key: 'task_type', dataIndex: 'task_type', width: 100 },
  { title: t('common.status'), key: 'status', dataIndex: 'status', width: 90 },
  { title: t('mobile_special.reports.device'), key: 'device_serial', dataIndex: 'device_serial', width: 140, ellipsis: true },
  { title: t('mobile_special.columns.app_package'), key: 'app_package', dataIndex: 'app_package', width: 160, ellipsis: true },
  { title: t('mobile_special.reports.duration'), key: 'duration', width: 90 },
  { title: t('mobile_special.reports.started_at'), key: 'started_at', width: 160 },
  { title: t('common.action'), key: 'action', width: 200 },
])

let unmounted = false
let loadSeq = 0

// 标签页隐藏时暂停；仅在存在未结束的运行且当前没有加载中时刷新
const reportPolling = useVisiblePolling(() => {
  if (!loading.value && runs.value.some(run => run.status === 'pending' || run.status === 'running')) {
    return Promise.all([loadRuns(), loadOverview()])
  }
}, 5000)

onMounted(async () => {
  try {
    const list = await projectApi.list()
    projects.value = list
    projectOptions.value = list.map((p: ProjectItem) => ({ label: p.name, value: p.id }))
    const queryPid = Number(route.query?.project_id)
    if (Number.isInteger(queryPid) && queryPid > 0 && list.some((p: ProjectItem) => p.id === queryPid)) {
      selectedProjectId.value = queryPid
    } else if (list.length > 0) {
      selectedProjectId.value = list[0].id
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.load_projects_failed')))
  }
  await Promise.all([loadOverview(), loadRuns()])
  // 加载期间组件已卸载时不再注册图表、监听器和定时器，否则它们永远不会被清除
  if (unmounted) return
  initTrendChart()
  window.addEventListener('resize', handleResize)
  reportPolling.start()
})

onUnmounted(() => {
  unmounted = true
  reportPolling.stop()
  trendChart?.dispose()
  window.removeEventListener('resize', handleResize)
})

function handleResize() {
  trendChart?.resize()
}

async function onProjectChange() {
  loadSeq += 1
  await Promise.all([loadOverview(), loadRuns()])
}

async function loadOverview() {
  const seq = loadSeq
  const projectId = selectedProjectId.value
  try {
    const data = await mobileSpecialApi.getOverview({
      project_id: projectId ?? undefined,
      days: 30,
    })
    if (seq !== loadSeq || projectId !== selectedProjectId.value) return
    overview.value = data
  } catch { /* ignore */ }
}

async function loadRuns() {
  const seq = loadSeq
  const projectId = selectedProjectId.value
  loading.value = true
  try {
    const data = await mobileSpecialApi.listRuns(buildMobileRunQuery({
      projectId,
      taskType: selectedTaskType.value,
      status: selectedStatus.value,
    }))
    if (seq !== loadSeq || projectId !== selectedProjectId.value) return
    const filtered = filterMobileRunsByDateRange(data, dateRange.value)
    runs.value = addMobileRunTaskFallback(
      filtered,
      (taskId) => t('mobile_special.reports.task_fallback', { id: taskId }),
    )

    // Load trend data
    await loadTrend(seq, projectId)
  } catch (e: unknown) {
    if (seq === loadSeq) message.error(errorMessage(e, t('mobile_special.reports.msg.load_failed')))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function loadTrend(seq = loadSeq, projectId = selectedProjectId.value) {
  try {
    const trend = await mobileSpecialApi.getTrend({
      project_id: projectId ?? undefined,
      days: 14,
    })
    if (seq !== loadSeq || projectId !== selectedProjectId.value) return
    const summary = summarizeMobileTrend(trend)
    trendCompleted.value = summary.completed
    trendFailed.value = summary.failed
    latestTrend.value = trend
    updateTrendChart(trend)
  } catch { /* ignore */ }
}

function initTrendChart() {
  if (!trendChartRef.value) return
  trendChart = init(trendChartRef.value, chartTheme.value)
}

function updateTrendChart(trend: Array<{ date: string; total: number; completed: number; failed: number; pass_rate: number }>) {
  if (!trendChart) return

  const dates = trend.map(d => d.date.slice(5))
  const completedData = trend.map(d => d.completed)
  const failedData = trend.map(d => d.failed)

  const option: EChartsCoreOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: [t('mobile_special.statuses.completed'), t('mobile_special.statuses.failed')], bottom: 0 },
    grid: { top: 10, right: 20, bottom: 36, left: 40 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { fontSize: 11 },
    },
    yAxis: { type: 'value', minInterval: 1, axisLabel: { fontSize: 11 } },
    series: [
      { name: t('mobile_special.statuses.completed'), type: 'bar', data: completedData, itemStyle: { color: '#52c41a' } },
      { name: t('mobile_special.statuses.failed'), type: 'bar', data: failedData, itemStyle: { color: '#ff4d4f' } },
    ],
  }

  trendChart.setOption(option, true)
}

function taskTypeColor(type: TaskType) {
  return { performance: 'blue', stability: 'orange', fluency: 'purple' }[type] || 'default'
}

function taskTypeLabel(type: TaskType) {
  return {
    performance: t('mobile_special.task_types.performance'),
    stability: t('mobile_special.task_types.stability'),
    fluency: t('mobile_special.task_types.fluency'),
  }[type] || type
}

function statusColor(status: MobileRunStatus) {
  return { pending: 'default', running: 'processing', completed: 'success', failed: 'error', stopped: 'warning' }[status] || 'default'
}

function statusLabel(status: MobileRunStatus) {
  return {
    pending: t('mobile_special.statuses.pending'),
    running: t('mobile_special.statuses.running'),
    completed: t('mobile_special.statuses.completed'),
    failed: t('mobile_special.statuses.failed'),
    stopped: t('mobile_special.statuses.stopped'),
  }[status] || status
}

function formatDate(dateStr: string) {
  return new Date(dateStr).toLocaleString()
}

function viewDetail(record: MobileSpecialRunItem) {
  router.push(`/mobile-special/reports/${record.id}`)
}

async function exportCsv(record: MobileSpecialRunItem) {
  try {
    const blob = await mobileSpecialApi.exportRunCsv(record.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `mobile_run_${record.id}_metrics.csv`
    a.click()
    URL.revokeObjectURL(url)
    message.success(t('mobile_special.reports.msg.csv_downloaded'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.reports.msg.export_failed')))
  }
}

async function exportJson(record: MobileSpecialRunItem) {
  try {
    const blob = await mobileSpecialApi.exportRunJson(record.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `mobile_run_${record.id}_report.json`
    a.click()
    URL.revokeObjectURL(url)
    message.success(t('mobile_special.reports.msg.json_downloaded'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.reports.msg.export_failed')))
  }
}

async function handleStop(record: MobileSpecialRunItem) {
  if (!canModify.value) return
  try {
    await mobileSpecialApi.stopRun(record.id)
    message.success(t('mobile_special.reports.msg.stopped'))
    await loadRuns()
    await loadOverview()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.reports.msg.stop_failed')))
  }
}

async function handleDeleteRun(record: MobileSpecialRunItem) {
  if (!canModify.value) return
  try {
    await mobileSpecialApi.deleteRun(record.id)
    message.success(t('mobile_special.msg.delete_success'))
    await loadRuns()
    await loadOverview()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.delete_failed')))
  }
}

watch(locale, () => updateTrendChart(latestTrend.value))
watch(chartTheme, () => {
  trendChart?.dispose()
  trendChart = null
  initTrendChart()
  updateTrendChart(latestTrend.value)
})
</script>
