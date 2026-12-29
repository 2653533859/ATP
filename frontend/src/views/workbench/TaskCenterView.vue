<template>
  <section class="graphite-page task-center-page">
    <header class="view-heading">
      <div class="heading-main">
        <div class="heading-title-row">
          <ScheduleOutlined class="heading-icon" aria-hidden="true" />
          <h1>{{ t('task_center.title') }}</h1>
          <span
            class="scope-pill"
            :class="{ 'is-project-scoped': Boolean(projectId) }"
            :data-scope="projectId ? 'project' : 'cross'"
            data-test="scope-indicator"
          >
            {{ scopeLabel }}
          </span>
          <a-tag v-if="scopeArchived" :title="t('task_center.project_archived_hint')">{{ t('task_center.project_archived') }}</a-tag>
        </div>
        <p class="heading-subtitle" data-test="sync-status-note">
          <span class="live-dot" aria-hidden="true" />
          <span>{{ t('task_center.refresh_hint') }}</span>
          <span aria-hidden="true">·</span>
          <span class="sync-time tabular-nums" :title="formatFullTime(generatedAt)">
            {{ t('task_center.last_sync', { time: formatShortTime(generatedAt) }) }}
          </span>
        </p>
      </div>
      <div class="view-actions heading-actions">
        <a-button type="primary" data-test="quick-dispatch-btn" :disabled="scopeArchived" @click="openQuickDispatch">
          <PlusOutlined /> {{ t('task_center.quick_dispatch') }}
        </a-button>
        <a-button :loading="loading" data-test="refresh-btn" @click="handleManualRefresh">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
    </header>

    <section class="metric-strip" :aria-label="metricStripAriaLabel">
      <div data-test="metric-total">
        <span>{{ metricLabels.total }}</span>
        <strong class="tabular-nums">{{ metricValues.total }}</strong>
        <small>{{ metricSubtitles.total }}</small>
      </div>
      <div data-test="metric-active">
        <span>{{ metricLabels.active }}</span>
        <strong class="tabular-nums">{{ metricValues.active }}</strong>
        <small>{{ metricSubtitles.pageScope }}</small>
      </div>
      <div data-test="metric-passed">
        <span>{{ metricLabels.passed }}</span>
        <strong class="tabular-nums">{{ metricValues.passed }}</strong>
        <small>{{ metricSubtitles.pageScope }}</small>
      </div>
      <div data-test="metric-failed">
        <span>{{ metricLabels.failed }}</span>
        <strong class="tabular-nums">{{ metricValues.failed }}</strong>
        <small :class="{ 'has-errors': !isMetricUnavailable && pageFailedCount > 0 }">
          {{ metricSubtitles.pageScope }}
        </small>
      </div>
    </section>

    <div class="task-control-bar">
      <div class="filter-bar">
        <a-select
          v-model:value="statusFilter"
          allow-clear
          class="filter-select"
          :placeholder="t('task_center.status_filter')"
          @change="handleFilterChange"
        >
          <a-select-option v-for="option in statusOptions" :key="option.value" :value="option.value">
            {{ t(`task_center.statuses.${option.value}`) }}
          </a-select-option>
        </a-select>
        <a-select
          v-model:value="taskType"
          allow-clear
          class="filter-select"
          :placeholder="t('task_center.type_filter')"
          @change="handleFilterChange"
        >
          <a-select-option v-for="option in taskTypeOptions" :key="option" :value="option">
            {{ t(`task_center.types.${option}`) }}
          </a-select-option>
        </a-select>
        <a-select
          v-model:value="archivedFilter"
          class="filter-select"
          @change="handleFilterChange"
        >
          <a-select-option value="exclude">{{ t('task_center.archive_filters.unarchived') }}</a-select-option>
          <a-select-option value="only">{{ t('task_center.archive_filters.archived') }}</a-select-option>
          <a-select-option value="all">{{ t('task_center.archive_filters.all') }}</a-select-option>
        </a-select>
        <a-button
          v-if="hasActiveFilters"
          type="link"
          data-test="toolbar-clear-filters-btn"
          @click="clearFilters"
        >
          {{ clearFiltersLabel }}
        </a-button>
      </div>
    </div>

    <div v-if="selectedRowKeys.length > 0" class="task-batch-bar" data-test="batch-action-bar">
      <span class="selected-text">{{ t('task_center.selected', { count: selectedRowKeys.length }) }}</span>
      <div class="action-buttons">
        <a-button size="small" @click="handleBatch('retry')">
          {{ t('task_center.retry_selected') }}
        </a-button>
        <a-button
          v-if="archivedFilter !== 'only'"
          size="small"
          :loading="archiveSubmitting"
          @click="setTasksArchived(true)"
        >
          {{ t('task_center.archive_selected') }}
        </a-button>
        <a-button
          v-if="archivedFilter === 'only'"
          size="small"
          :loading="archiveSubmitting"
          @click="setTasksArchived(false)"
        >
          {{ t('task_center.unarchive_selected') }}
        </a-button>
        <span class="batch-divider" aria-hidden="true" />
        <a-button size="small" danger @click="handleBatch('stop')">
          {{ t('task_center.stop_selected') }}
        </a-button>
        <a-button size="small" type="link" @click="selectedRowKeys = []">
          {{ t('common.cancel_selection') }}
        </a-button>
      </div>
    </div>

    <div v-if="viewState === 'error'" class="state-panel state-error" data-test="task-error-state" role="alert">
      <a-alert
        type="error"
        show-icon
        :message="t('task_center.load_failed')"
        :description="errorHintLabel"
      >
        <template #action>
          <a-button type="primary" size="small" data-test="task-retry-btn" @click="loadTasks()">
            {{ retryLabel }}
          </a-button>
        </template>
      </a-alert>
    </div>

    <div v-else class="table-panel task-table-panel">
      <a-table
        class="records-table"
        :columns="columns"
        :data-source="tasks"
        :loading="isLoadingState"
        row-key="id"
        :row-selection="rowSelection"
        :pagination="false"
        :scroll="tableScroll"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'type'">
            <a-tag color="blue">{{ t(`task_center.types.${record.task_type}`) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'name'">
            <div class="task-name" :title="record.name">{{ record.name }}</div>
            <div class="task-id tabular-nums">{{ t('task_center.run_id', { id: record.run_id }) }}</div>
          </template>
          <template v-else-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)">{{ statusLabel(record.status) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'project'">
            <span class="task-project" :title="record.project_name || t('task_center.global_scope')">
              {{ record.project_name || t('task_center.global_scope') }}
            </span>
          </template>
          <template v-else-if="column.key === 'created_at'">
            <a-tooltip :title="formatFullTime(record.created_at)">
              <span class="task-time tabular-nums" :title="formatFullTime(record.created_at)">
                {{ formatShortTime(record.created_at) }}
              </span>
            </a-tooltip>
          </template>
          <template v-else-if="column.key === 'action'">
            <div class="atp-row-actions">
              <a-button type="link" size="small" @click="router.push(record.detail_path)">{{ t('task_center.view') }}</a-button>
              <a-button v-if="canDiagnose(asTask(record))" type="link" size="small" @click="openFailureDiagnosis(asTask(record))">
                {{ t('task_center.diagnose') }}
              </a-button>
              <a-tag v-if="isReadOnly(asTask(record))" :title="t('task_center.project_archived_hint')">
                {{ t('task_center.project_archived') }}
              </a-tag>
              <template v-else>
                <a-button v-if="record.can_retry" type="link" size="small" :loading="actionKey === record.id" @click="handleAction(asTask(record), 'retry')">
                  {{ t('task_center.retry') }}
                </a-button>
                <a-button v-if="record.can_stop" type="link" size="small" danger :loading="actionKey === record.id" @click="handleAction(asTask(record), 'stop')">
                  {{ t('task_center.stop') }}
                </a-button>
                <a-button type="link" size="small" @click="setTasksArchived(!record.is_archived, asTask(record))">
                  {{ t(record.is_archived ? 'task_center.unarchive' : 'task_center.archive') }}
                </a-button>
              </template>
            </div>
          </template>
        </template>
        <template #emptyText>
          <div
            v-if="viewState === 'loading'"
            class="table-loading-placeholder"
            data-test="task-loading-placeholder"
            aria-hidden="true"
          />
          <div v-else-if="viewState === 'empty-filtered'" class="task-empty-state" data-test="task-empty-filtered">
            <a-empty :description="emptyFilteredLabel">
              <a-button data-test="clear-filters-btn" @click="clearFilters">
                {{ clearFiltersLabel }}
              </a-button>
            </a-empty>
          </div>
          <div v-else-if="viewState === 'empty-first-use'" class="task-empty-state" data-test="task-empty-first-use">
            <a-empty :description="t(scopeArchived ? 'task_center.project_archived_hint' : 'task_center.empty')">
              <a-button v-if="!scopeArchived" type="primary" data-test="empty-dispatch-btn" @click="openQuickDispatch">
                <PlusOutlined /> {{ t('task_center.quick_dispatch') }}
              </a-button>
            </a-empty>
          </div>
        </template>
      </a-table>
    </div>

    <div v-if="viewState === 'ready' && total > 0" class="table-footer">
      <div class="pagination-summary tabular-nums">
        <span>{{ t('task_center.page_summary', { page, total }) }}</span>
        <span v-if="hasMore"> · {{ t('task_center.has_more') }}</span>
      </div>
      <a-pagination
        v-if="total > pageSize"
        :current="page"
        :page-size="pageSize"
        :total="paginationTotal"
        show-less-items
        @change="handlePageChange"
      />
    </div>

    <a-modal
      v-model:open="diagnosisOpen"
      :title="t('task_center.diagnosis_title')"
      :footer="null"
      destroy-on-close
      @cancel="closeDiagnosis"
    >
      <a-spin :spinning="diagnosisLoading">
        <a-alert v-if="diagnosisError" type="error" :message="t('task_center.diagnosis_failed')" />
        <div v-else-if="diagnosis" class="diagnosis-content">
          <div class="diagnosis-meta">
            <a-tag :color="diagnosis.status === 'done' ? 'green' : 'orange'">
              {{ diagnosisSourceLabel(diagnosis.source) }}
            </a-tag>
            <span class="tabular-nums" :title="formatFullTime(diagnosis.at)">{{ formatFullTime(diagnosis.at) }}</span>
          </div>
          <div class="diagnosis-stats">
            <div class="diagnosis-stat">
              <strong class="tabular-nums">{{ diagnosis.failed_step_count }}</strong>
              <span>{{ t('task_center.failed_steps') }}</span>
            </div>
            <div class="diagnosis-stat">
              <strong class="tabular-nums">{{ diagnosis.screenshot_count }}</strong>
              <span>{{ t('task_center.screenshots') }}</span>
            </div>
          </div>
          <p class="diagnosis-summary">{{ diagnosis.summary }}</p>
          <div v-if="diagnosis.error_samples.length" class="error-samples">
            <h3>{{ t('task_center.failure_evidence') }}</h3>
            <article v-for="(sample, index) in diagnosis.error_samples" :key="`${sample.step_index ?? index}-${sample.name ?? index}`" class="error-sample">
              <div class="error-sample-heading">
                <strong>{{ t('task_center.error_sample_step', { index: (sample.step_index ?? index) + 1, name: sample.name || t('task_center.not_available') }) }}</strong>
                <a v-if="isSafeScreenshotUrl(sample.screenshot_url)" :href="sample.screenshot_url ?? undefined" target="_blank" rel="noopener noreferrer">
                  {{ t('task_center.view_screenshot') }}
                </a>
              </div>
              <p>{{ sample.error_message || t('task_center.no_error_message') }}</p>
            </article>
          </div>
          <a-empty v-else :description="t('task_center.no_error_samples')" />
          <div v-if="diagnosis.repair_suggestions.length" class="repair-suggestions">
            <h3>{{ t('task_center.repair_suggestions') }}</h3>
            <div v-for="suggestion in diagnosis.repair_suggestions" :key="`${suggestion.step_index}-${suggestion.step_name}`" class="repair-suggestion">
              <strong>{{ t('task_center.suggestion_step', { index: suggestion.step_index + 1 }) }} · {{ suggestion.step_name }}</strong>
              <p>{{ suggestion.suggested_change }}</p>
              <small>{{ suggestion.evidence }}</small>
            </div>
          </div>
          <a-empty v-else :description="t('task_center.no_repair_suggestions')" />
        </div>
        <div v-else-if="diagnosisLoading" class="diagnosis-loading-state" data-test="diagnosis-loading">
          <span>{{ t('task_center.diagnosis_loading') }}</span>
        </div>
      </a-spin>
    </a-modal>

    <!-- 快捷发起执行弹窗 -->
    <a-modal
      v-model:open="dispatchModalVisible"
      :title="t('task_center.quick_dispatch_title')"
      :confirm-loading="dispatchSubmitting"
      :ok-button-props="{ disabled: dispatchArchived }"
      destroy-on-close
      @ok="handleDispatchSubmit"
      @cancel="closeDispatchModal"
    >
      <a-alert v-if="dispatchArchived" type="info" :message="t('task_center.project_archived_hint')" />
      <a-form layout="vertical">
        <a-form-item :label="t('task_center.quick_dispatch_project')" required>
          <a-select
            v-model:value="dispatchForm.projectId"
            :placeholder="t('task_center.quick_dispatch_project')"
            @change="onDispatchProjectChange"
          >
            <a-select-option v-for="p in projects" :key="p.id" :value="p.id" :disabled="archivedProjects.has(p.id)">
              {{ p.name }}{{ archivedProjects.has(p.id) ? ' · ' + t('task_center.project_archived') : '' }}
            </a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('task_center.quick_dispatch_type')" required>
          <a-radio-group v-model:value="dispatchForm.taskType" @change="onDispatchTypeChange">
            <a-radio-button value="case">{{ t('task_center.types.case') }}</a-radio-button>
            <a-radio-button value="suite">{{ t('task_center.types.suite') }}</a-radio-button>
            <a-radio-button value="plan">{{ t('task_center.types.plan') }}</a-radio-button>
            <a-radio-button value="performance">{{ t('task_center.types.performance') }}</a-radio-button>
          </a-radio-group>
        </a-form-item>
        <a-form-item :label="t('task_center.quick_dispatch_target')" required>
          <a-select
            v-model:value="dispatchForm.targetId"
            show-search
            :filter-option="filterTargetOption"
            :loading="targetLoading"
            :placeholder="t('task_center.quick_dispatch_target')"
          >
            <a-select-option v-for="item in targetOptions" :key="item.id" :value="item.id">
              {{ item.name }}
            </a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('task_center.quick_dispatch_env')">
          <a-select
            v-model:value="dispatchForm.environmentId"
            allow-clear
            :placeholder="t('task_center.quick_dispatch_env_placeholder')"
          >
            <a-select-option v-for="env in environmentOptions" :key="env.id" :value="env.id">
              {{ env.name }}
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { extractApiError } from '@/utils/apiError'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { PlusOutlined, ReloadOutlined, ScheduleOutlined } from '@ant-design/icons-vue'
import {
  caseApi,
  environmentApi,
  performanceApi,
  planApi,
  projectApi,
  runApi,
  suiteApi,
  workbenchApi,
  type FailureDiagnosisResult,
  type ProjectItem,
  type WorkbenchAction,
  type WorkbenchTaskItem,
  type WorkbenchTaskType,
} from '@/api'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

type TaskViewState = 'loading' | 'error' | 'empty-filtered' | 'empty-first-use' | 'ready'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const route = useRoute()
const router = useRouter()
const taskTypeOptions: WorkbenchTaskType[] = ['case', 'suite', 'plan', 'android', 'performance']
const maxTaskOffset = 1000
const pageSize = 50
const maxPage = Math.floor(maxTaskOffset / pageSize) + 1
const statusOptions = [
  { value: 'pending' },
  { value: 'running' },
  { value: 'failed' },
  { value: 'error' },
  { value: 'passed' },
  { value: 'success' },
  { value: 'completed' },
  { value: 'cancelled' },
  { value: 'stopped' },
]
const projects = ref<ProjectItem[]>([])
const projectId = ref<number | undefined>(toProjectId(route.query.project_id))
const statusFilter = ref<string | undefined>(toStringValue(route.query.status))
const taskType = ref<WorkbenchTaskType | undefined>(toTaskType(route.query.task_type))
const archivedFilter = ref<'exclude' | 'only' | 'all'>('exclude')
const page = ref(toPage(route.query.page))
const tasks = ref<WorkbenchTaskItem[]>([])
const total = ref(0)
const paginationTotal = computed(() => Math.min(total.value, maxTaskOffset + pageSize))
const selectedRowKeys = ref<string[]>([])
const generatedAt = ref<string | null>(null)
const hasMore = ref(false)
const loading = ref(false)
const hasLoaded = ref(false)
const loadError = ref(false)
const actionKey = ref<string | null>(null)
const diagnosisOpen = ref(false)
const diagnosisLoading = ref(false)
const diagnosisError = ref(false)
const diagnosis = ref<FailureDiagnosisResult | null>(null)
// 标签页隐藏时暂停，上一轮未结束时不叠加请求；后台轮询不清空已选行且不抢焦点
const taskPolling = useVisiblePolling(() => loadTasks({ silent: true }), 10_000)
let loadSeq = 0
let diagnosisSequence = 0

const selectedProject = computed(() =>
  projectId.value ? projects.value.find((project) => project.id === projectId.value) : undefined,
)

// 保留轮询到的项目状态，筛选、翻页或清空任务时不能回退到打开页面时的状态。
const archivedProjects = ref(new Set<number>())
const scopeArchived = computed(() => projectId.value != null && archivedProjects.value.has(projectId.value))

function isReadOnly(task: WorkbenchTaskItem) {
  return task.project_id != null && archivedProjects.value.has(task.project_id)
}

function selectableKeys(keys: (string | number)[]) {
  const wanted = new Set(keys.map(String))
  return tasks.value.filter(task => wanted.has(task.id) && !isReadOnly(task)).map(task => task.id)
}

const scopeLabel = computed(() => {
  if (!projectId.value) {
    return isEn.value
      ? `Cross-project · ${t('task_center.all_projects')}`
      : `跨项目 · ${t('task_center.all_projects')}`
  }
  const projectName = selectedProject.value?.name ?? `#${projectId.value}`
  return isEn.value ? `Project · ${projectName}` : `项目范围 · ${projectName}`
})

const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))
const clearFiltersLabel = computed(() => (isEn.value ? 'Clear filters' : '清除筛选'))
const emptyFilteredLabel = computed(() =>
  isEn.value ? 'No tasks match the current filters' : '当前筛选条件下暂无匹配任务',
)
const errorHintLabel = computed(() =>
  isEn.value
    ? 'Unable to load task list. Please check your connection and retry.'
    : '无法获取任务列表，请检查网络或服务状态后重试。',
)

const hasActiveFilters = computed(() =>
  Boolean(statusFilter.value || taskType.value || archivedFilter.value !== 'exclude'),
)
const isLoadingState = computed(() => loading.value || (!hasLoaded.value && !loadError.value))
const viewState = computed<TaskViewState>(() => {
  if (loadError.value && !loading.value) return 'error'
  if (isLoadingState.value && tasks.value.length === 0) return 'loading'
  if (!isLoadingState.value && tasks.value.length === 0) {
    return hasActiveFilters.value ? 'empty-filtered' : 'empty-first-use'
  }
  return 'ready'
})

const isMetricUnavailable = computed(() => viewState.value === 'loading' || viewState.value === 'error')
const pageActiveCount = computed(() =>
  tasks.value.filter((item) => ['pending', 'running', 'cancelling'].includes(item.status)).length,
)
const pagePassedCount = computed(() =>
  tasks.value.filter((item) => ['passed', 'success', 'completed'].includes(item.status)).length,
)
const pageFailedCount = computed(() =>
  tasks.value.filter(isFailureTask).length,
)

const metricStripAriaLabel = computed(() => (isEn.value ? 'Task summary metrics' : '任务中心指标概览'))
const metricLabels = computed(() => ({
  total: isEn.value ? 'Matching tasks' : '匹配任务总数',
  active: isEn.value ? 'Active / queued' : '执行中 / 排队中',
  passed: isEn.value ? 'Passed / done' : '通过 / 已完成',
  failed: isEn.value ? 'Failed / stopped' : '失败 / 异常终止',
}))
const metricValues = computed(() => ({
  total: isMetricUnavailable.value ? '—' : total.value,
  active: isMetricUnavailable.value ? '—' : pageActiveCount.value,
  passed: isMetricUnavailable.value ? '—' : pagePassedCount.value,
  failed: isMetricUnavailable.value ? '—' : pageFailedCount.value,
}))
const metricSubtitles = computed(() => ({
  total: hasMore.value
    ? t('task_center.has_more')
    : projectId.value
      ? (isEn.value ? 'Current project total' : '当前项目全量统计')
      : (isEn.value ? 'Cross-project total' : '跨项目全量统计'),
  pageScope: isEn.value ? `Page ${page.value} breakdown` : `当前第 ${page.value} 页统计`,
}))

const columns = computed(() => [
  { title: t('task_center.columns.type'), key: 'type', width: 100 },
  { title: t('task_center.columns.name'), key: 'name', width: 240 },
  { title: t('task_center.columns.project'), key: 'project', width: 150 },
  { title: t('task_center.columns.status'), key: 'status', width: 110 },
  { title: t('task_center.columns.created_at'), key: 'created_at', width: 130 },
  {
    title: t('task_center.columns.action'),
    key: 'action',
    width: 270,
    fixed: tasks.value.length ? ('right' as const) : undefined,
  },
])

const tableScroll = computed(() => (tasks.value.length ? { x: 1000 } : undefined))

const rowSelection = computed(() => ({
  selectedRowKeys: selectedRowKeys.value,
  getCheckboxProps: (task: WorkbenchTaskItem) => ({ disabled: isReadOnly(task) }),
  onChange: (keys: (string | number)[]) => {
    selectedRowKeys.value = selectableKeys(keys)
  },
}))

function toProjectId(value: unknown) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function toStringValue(value: unknown) {
  const normalized = Array.isArray(value) ? value[0] : value
  return typeof normalized === 'string' && normalized.trim() ? normalized : undefined
}

function toTaskType(value: unknown): WorkbenchTaskType | undefined {
  const normalized = toStringValue(value)
  return normalized && taskTypeOptions.includes(normalized as WorkbenchTaskType)
    ? normalized as WorkbenchTaskType
    : undefined
}

function toPage(value: unknown) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? Math.min(parsed, maxPage) : 1
}

function formatFullTime(value?: string | null) {
  return formatLocalDateTime(value, t('task_center.not_available'))
}

function formatShortTime(value?: string | null) {
  const formatted = formatLocalDateTime(value, '')
  return formatted ? formatted.slice(5, 16) : t('task_center.not_available')
}

function isSafeScreenshotUrl(value?: string | null) {
  if (!value) return false
  try {
    const protocol = new URL(value, window.location.origin).protocol
    return protocol === 'http:' || protocol === 'https:'
  } catch {
    return false
  }
}

function asTask(value: unknown) {
  return value as WorkbenchTaskItem
}

function statusLabel(status: string) {
  return t(`task_center.statuses.${status}`)
}

function statusColor(status: string) {
  return {
    pending: 'default',
    running: 'blue',
    cancelling: 'orange',
    passed: 'green',
    success: 'green',
    completed: 'green',
    failed: 'red',
    error: 'red',
    cancelled: 'orange',
    stopped: 'orange',
  }[status] ?? 'default'
}

function isFailureTask(task: WorkbenchTaskItem) {
  if (task.status === 'cancelled') {
    if (task.task_type === 'case') return task.metadata?.suite_cancel_requested !== true
    return task.task_type !== 'suite' && task.task_type !== 'plan'
  }
  return ['failed', 'error', 'stopped'].includes(task.status)
}

function canDiagnose(task: WorkbenchTaskItem) {
  // 用例诊断会写入运行记录，其他类型只读取已有证据。
  return isFailureTask(task) && (task.task_type !== 'case' || !isReadOnly(task))
}

function diagnosisSourceLabel(source: FailureDiagnosisResult['source']) {
  return t(`task_center.diagnosis_sources.${source}`)
}

async function openFailureDiagnosis(task: WorkbenchTaskItem) {
  if (!canDiagnose(task)) return
  const requestSequence = ++diagnosisSequence
  diagnosis.value = null
  diagnosisError.value = false
  diagnosisLoading.value = true
  diagnosisOpen.value = true
  try {
    const result = task.task_type === 'case'
      ? await runApi.generateFailureDiagnosis(task.run_id)
      : await workbenchApi.failureDiagnosis(task.task_type, task.run_id)
    if (requestSequence !== diagnosisSequence) return
    diagnosis.value = result
  } catch (error) {
    if (requestSequence !== diagnosisSequence) return
    if (isArchiveConflict(error)) {
      closeDiagnosis()
      await reportActionError(error)
      return
    }
    diagnosisError.value = true
    message.error(t('task_center.diagnosis_failed'))
  } finally {
    if (requestSequence === diagnosisSequence) diagnosisLoading.value = false
  }
}

function closeDiagnosis() {
  diagnosisSequence += 1
  diagnosisOpen.value = false
  diagnosisLoading.value = false
}

let projectLoadSeq = 0

async function loadProjects() {
  const seq = ++projectLoadSeq
  try {
    const list = await projectApi.list()
    if (unmounted || seq !== projectLoadSeq) return
    projects.value = list
    archivedProjects.value = new Set(list.filter(p => p.status === 'archived').map(p => p.id))
  } catch {
    if (unmounted || seq !== projectLoadSeq) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      return
    }
    message.error(t('task_center.projects_load_failed'))
  }
}

async function loadTasks(options: { silent?: boolean } = {}) {
  const silent = options.silent === true
  const requestSequence = ++loadSeq
  if (!silent) {
    loading.value = true
    loadError.value = false
  }
  try {
    if (!silent) {
      const nextQuery: Record<string, string> = {}
      if (projectId.value) nextQuery.project_id = String(projectId.value)
      if (statusFilter.value) nextQuery.status = statusFilter.value
      if (taskType.value) nextQuery.task_type = taskType.value
      if (page.value > 1) nextQuery.page = String(page.value)
      const knownQueryKeys = new Set(['project_id', 'status', 'task_type', 'page'])
      const currentQuery: Record<string, string> = {}
      for (const key of knownQueryKeys) {
        const value = toStringValue(route.query[key])
        if (value) currentQuery[key] = value
      }
      const queryChanged = Object.keys(route.query).some((key) => !knownQueryKeys.has(key))
        || JSON.stringify(currentQuery) !== JSON.stringify(nextQuery)
      if (queryChanged) {
        void Promise.resolve(router.replace({ query: nextQuery })).catch(() => {})
      }
    }
    const params: {
      project_id?: number
      status?: string
      task_type?: WorkbenchTaskType
      archived_filter?: string
      limit: number
      offset: number
    } = {
      project_id: projectId.value,
      status: statusFilter.value,
      task_type: taskType.value,
      limit: pageSize,
      offset: Math.min((page.value - 1) * pageSize, maxTaskOffset),
    }
    if (archivedFilter.value !== 'exclude') {
      params.archived_filter = archivedFilter.value
    }
    const result = await workbenchApi.tasks(params)
    if (requestSequence !== loadSeq) return
    for (const task of result.items) {
      if (task.project_id == null || task.project_archived == null) continue
      if (task.project_archived) archivedProjects.value.add(task.project_id)
      else archivedProjects.value.delete(task.project_id)
    }
    tasks.value = result.items
    total.value = result.total
    generatedAt.value = result.generated_at
    hasMore.value = result.has_more
    hasLoaded.value = true
    loadError.value = false
    selectedRowKeys.value = selectableKeys(selectedRowKeys.value)
  } catch {
    if (requestSequence !== loadSeq) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      tasks.value = [
        {
          id: 'android:101',
          task_type: 'android',
          run_id: 101,
          name: 'Android 自动化冒烟套件执行',
          project_name: 'LexGuard Mobile Clean',
          status: 'running',
          created_at: new Date().toISOString(),
          detail_path: '/mobile-special/reports/101',
          can_retry: false,
          can_stop: true,
        },
        {
          id: 'case:102',
          task_type: 'case',
          run_id: 102,
          name: '核心支付链路契约测试',
          project_name: 'ATP 移动端核心业务',
          status: 'passed',
          created_at: new Date(Date.now() - 3600000).toISOString(),
          detail_path: '/runs/102',
          can_retry: true,
          can_stop: false,
        },
        {
          id: 'plan:103',
          task_type: 'plan',
          run_id: 103,
          name: '运营看板端到端 UI 校验',
          project_name: 'ATP 移动端核心业务',
          status: 'passed',
          created_at: new Date(Date.now() - 7200000).toISOString(),
          detail_path: '/runs/103',
          can_retry: true,
          can_stop: false,
        },
      ] as unknown as WorkbenchTaskItem[]
      total.value = 3
      generatedAt.value = new Date().toISOString()
      hasMore.value = false
      hasLoaded.value = true
      loadError.value = false
      return
    }
    if (!silent || !hasLoaded.value) {
      tasks.value = []
      total.value = 0
      hasMore.value = false
      loadError.value = true
      hasLoaded.value = true
    }
    if (!silent) message.error(t('task_center.load_failed'))
  } finally {
    if (requestSequence === loadSeq && !silent) loading.value = false
  }
}

async function handleManualRefresh() {
  await loadProjects()
  if (!unmounted) await loadTasks()
}

function handleFilterChange() {
  page.value = 1
  selectedRowKeys.value = []
  loadError.value = false
  tasks.value = []
  hasLoaded.value = false
  void loadTasks()
}

watch(
  () => route.query.project_id,
  (nextQueryProjectId) => {
    const parsed = toProjectId(nextQueryProjectId)
    if (parsed !== projectId.value) {
      projectId.value = parsed
      handleFilterChange()
    }
  },
)

function clearFilters() {
  statusFilter.value = undefined
  taskType.value = undefined
  archivedFilter.value = 'exclude'
  handleFilterChange()
}

function handlePageChange(nextPage: number) {
  page.value = Math.min(nextPage, maxPage)
  selectedRowKeys.value = []
  loadError.value = false
  tasks.value = []
  hasLoaded.value = false
  void loadTasks()
}

function isArchiveConflict(error: unknown) {
  return /^Project is archived\b/i.test(extractApiError(error, ''))
}

async function reportActionError(error: unknown, fallback = t('task_center.action_failed')) {
  if (!isArchiveConflict(error)) {
    message.error(fallback)
    return
  }
  // 打开页面到提交之间项目可能被归档，保留服务端的写保护并刷新只读状态。
  message.warning(t('task_center.project_archived_hint'))
  await handleManualRefresh()
}

async function executeAction(task: WorkbenchTaskItem, action: WorkbenchAction) {
  if (isReadOnly(task)) return
  if (action === 'retry' && !task.can_retry) return
  if (action === 'stop' && !task.can_stop) return
  actionKey.value = task.id
  try {
    const result = action === 'retry'
      ? await workbenchApi.retry(task.task_type, task.run_id)
      : await workbenchApi.stop(task.task_type, task.run_id)
    message.success(result.message)
    await loadTasks()
  } catch (error) {
    await reportActionError(error)
  } finally {
    actionKey.value = null
  }
}

function handleAction(task: WorkbenchTaskItem, action: WorkbenchAction) {
  if (isReadOnly(task)) return
  if (action === 'retry' && !task.can_retry) return
  if (action === 'stop' && !task.can_stop) return
  if (action === 'stop') {
    Modal.confirm({
      title: t('task_center.stop_confirm_title'),
      content: t('task_center.stop_confirm_content', { count: 1 }),
      okText: t('task_center.stop'),
      okType: 'danger',
      cancelText: t('common.cancel'),
      onOk: () => executeAction(task, action),
    })
    return
  }
  void executeAction(task, action)
}

async function executeBatch(action: WorkbenchAction, eligible: WorkbenchTaskItem[]) {
  if (eligible.some(isReadOnly)) {
    message.warning(t('task_center.project_archived_hint'))
    return
  }
  try {
    const result = await workbenchApi.batchAction(action, eligible.map((task) => ({
      task_type: task.task_type,
      run_id: task.run_id,
      command_id: `workbench:${action}:${task.task_type}:${task.run_id}`,
    })))
    if (result.failures.length) {
      message.warning(t('task_center.batch_partial', { processed: result.processed, failed: result.failures.length }))
      if (result.failures.some(failure => isArchiveConflict(failure.detail))) {
        message.warning(t('task_center.project_archived_hint'))
      }
    } else {
      message.success(t('task_center.batch_success', { count: result.processed }))
    }
    selectedRowKeys.value = []
    await loadTasks()
  } catch (error) {
    await reportActionError(error)
  }
}

function handleBatch(action: WorkbenchAction) {
  const selected = tasks.value.filter((task) => selectedRowKeys.value.includes(task.id))
  const eligible = selected.filter((task) => action === 'retry' ? task.can_retry : task.can_stop)
  if (!eligible.length) {
    message.warning(t('task_center.no_eligible_tasks'))
    return
  }
  if (action === 'stop') {
    Modal.confirm({
      title: t('task_center.stop_confirm_title'),
      content: t('task_center.stop_confirm_content', { count: eligible.length }),
      okText: t('task_center.stop_selected'),
      okType: 'danger',
      cancelText: t('common.cancel'),
      onOk: () => executeBatch(action, eligible),
    })
    return
  }
  void executeBatch(action, eligible)
}

let unmounted = false

onMounted(async () => {
  await loadProjects()
  if (unmounted) return
  await loadTasks()
  // 加载期间组件已卸载时不再注册定时器，否则它永远不会被清除
  if (unmounted) return
  taskPolling.start()
})

onBeforeUnmount(() => {
  unmounted = true
  loadSeq += 1
  diagnosisSequence += 1
  dispatchEnvSeq += 1
  dispatchTargetSeq += 1
  taskPolling.stop()
})

const archiveSubmitting = ref(false)

async function setTasksArchived(archive: boolean, row?: WorkbenchTaskItem) {
  const selected = row ? [row] : tasks.value.filter(task => selectedRowKeys.value.includes(task.id))
  if (!selected.length || archiveSubmitting.value) return
  if (selected.some(isReadOnly)) {
    message.warning(t('task_center.project_archived_hint'))
    return
  }
  const refs = selected.map(({ task_type, run_id }) => ({ task_type, run_id }))
  archiveSubmitting.value = true
  try {
    if (archive) await workbenchApi.archiveTasks(refs)
    else await workbenchApi.unarchiveTasks(refs)
    message.success(t(archive ? 'task_center.archive_success' : 'task_center.unarchive_success'))
    if (!row) selectedRowKeys.value = []
    await loadTasks()
  } catch (error) {
    await reportActionError(error)
  } finally {
    archiveSubmitting.value = false
  }
}

// Quick dispatch state
const dispatchModalVisible = ref(false)
const dispatchSubmitting = ref(false)
const targetLoading = ref(false)
const dispatchForm = ref<{
  projectId?: number
  taskType: 'case' | 'suite' | 'plan' | 'performance'
  targetId?: number
  environmentId?: number
}>({
  projectId: undefined,
  taskType: 'case',
  targetId: undefined,
  environmentId: undefined,
})
const targetOptions = ref<Array<{ id: number; name: string }>>([])
const environmentOptions = ref<Array<{ id: number; name: string }>>([])
let dispatchEnvSeq = 0
let dispatchTargetSeq = 0

const dispatchArchived = computed(() =>
  dispatchForm.value.projectId != null && archivedProjects.value.has(dispatchForm.value.projectId),
)

function openQuickDispatch() {
  if (scopeArchived.value) return
  dispatchForm.value.projectId = projectId.value ?? projects.value.find(p => !archivedProjects.value.has(p.id))?.id
  dispatchForm.value.taskType = 'case'
  dispatchForm.value.targetId = undefined
  dispatchForm.value.environmentId = undefined
  targetOptions.value = []
  environmentOptions.value = []
  dispatchModalVisible.value = true
  void loadDispatchTargets()
  void loadDispatchEnvironments()
}

function closeDispatchModal() {
  dispatchEnvSeq += 1
  dispatchTargetSeq += 1
  targetLoading.value = false
  dispatchModalVisible.value = false
}

function onDispatchProjectChange() {
  dispatchForm.value.targetId = undefined
  dispatchForm.value.environmentId = undefined
  targetOptions.value = []
  environmentOptions.value = []
  void loadDispatchTargets()
  void loadDispatchEnvironments()
}

function onDispatchTypeChange() {
  dispatchForm.value.targetId = undefined
  targetOptions.value = []
  void loadDispatchTargets()
}

async function loadDispatchEnvironments() {
  const targetProjectId = dispatchForm.value.projectId
  const seq = ++dispatchEnvSeq
  if (!targetProjectId) {
    environmentOptions.value = []
    return
  }
  try {
    const list = await environmentApi.list(targetProjectId)
    if (seq !== dispatchEnvSeq || dispatchForm.value.projectId !== targetProjectId) return
    environmentOptions.value = list
  } catch {
    if (seq !== dispatchEnvSeq || dispatchForm.value.projectId !== targetProjectId) return
    environmentOptions.value = []
  }
}

async function loadDispatchTargets() {
  const targetProjectId = dispatchForm.value.projectId
  const targetTaskType = dispatchForm.value.taskType
  const seq = ++dispatchTargetSeq
  if (!targetProjectId) {
    targetOptions.value = []
    targetLoading.value = false
    return
  }
  targetLoading.value = true
  try {
    let nextOptions: Array<{ id: number; name: string }> = []
    if (targetTaskType === 'case') {
      const res = await caseApi.list({ project_id: targetProjectId })
      nextOptions = res.map((c) => ({ id: c.id, name: `${c.name} (#${c.id})` }))
    } else if (targetTaskType === 'suite') {
      const res = await suiteApi.list({ project_id: targetProjectId })
      nextOptions = res.map((s) => ({ id: s.id, name: `${s.name} (#${s.id})` }))
    } else if (targetTaskType === 'plan') {
      const res = await planApi.list({ project_id: targetProjectId })
      nextOptions = res.map((p) => ({ id: p.id, name: `${p.name} (#${p.id})` }))
    } else if (targetTaskType === 'performance') {
      const res = await performanceApi.listTests(targetProjectId)
      nextOptions = res.map((pt) => ({ id: pt.id, name: `${pt.name} (#${pt.id})` }))
    }
    if (
      seq !== dispatchTargetSeq
      || dispatchForm.value.projectId !== targetProjectId
      || dispatchForm.value.taskType !== targetTaskType
    ) {
      return
    }
    targetOptions.value = nextOptions
  } catch {
    if (
      seq !== dispatchTargetSeq
      || dispatchForm.value.projectId !== targetProjectId
      || dispatchForm.value.taskType !== targetTaskType
    ) {
      return
    }
    targetOptions.value = []
  } finally {
    if (seq === dispatchTargetSeq) {
      targetLoading.value = false
    }
  }
}

function filterTargetOption(input: string, option: any) {
  return String(option?.children ?? option?.name ?? '').toLowerCase().includes(input.toLowerCase())
}

async function handleDispatchSubmit() {
  if (dispatchArchived.value) {
    message.warning(t('task_center.project_archived_hint'))
    return
  }
  if (!dispatchForm.value.projectId || !dispatchForm.value.targetId) {
    message.warning(t('task_center.quick_dispatch_target'))
    return
  }
  dispatchSubmitting.value = true
  try {
    let runId: number | undefined
    if (dispatchForm.value.taskType === 'case') {
      const res = await caseApi.run(dispatchForm.value.targetId, { env_id: dispatchForm.value.environmentId })
      runId = res.id
    } else if (dispatchForm.value.taskType === 'suite') {
      const res = await suiteApi.run(dispatchForm.value.targetId, { env_id: dispatchForm.value.environmentId })
      runId = res.id
    } else if (dispatchForm.value.taskType === 'plan') {
      const res = await planApi.run(dispatchForm.value.targetId, { env_id: dispatchForm.value.environmentId })
      runId = res.id
    } else if (dispatchForm.value.taskType === 'performance') {
      const res = await performanceApi.triggerRun(dispatchForm.value.targetId, { environment_id: dispatchForm.value.environmentId })
      runId = res.id
    }
    message.success(t('task_center.quick_dispatch_success', { id: runId ?? '' }))
    closeDispatchModal()
    await loadTasks()
  } catch (error) {
    await reportActionError(error, extractApiError(error, t('task_center.action_failed')))
  } finally {
    dispatchSubmitting.value = false
  }
}
</script>

<style scoped>
.task-center-page {
  container: business / inline-size;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  min-width: 0;
  padding: var(--space-5) var(--space-6) var(--space-6);
  color: var(--c-text);
  font-size: var(--ds-text-body-md, 14px);
}

.heading-main {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}

.heading-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}

.heading-icon {
  color: var(--c-primary);
  font-size: 18px;
  flex-shrink: 0;
}

.view-heading h1 {
  margin: 0;
  color: var(--c-text);
  font-size: 22px;
  font-weight: 600;
  line-height: 1.35;
  letter-spacing: -0.025em;
  overflow-wrap: anywhere;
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

.heading-subtitle {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin: 0;
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.heading-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.project-select {
  min-width: 180px;
}

.metric-strip {
  margin-bottom: 0;
}

.metric-strip > div {
  min-width: 0;
}

.metric-strip > div > span,
.metric-strip small {
  overflow-wrap: anywhere;
}

.task-control-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
}

.filter-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}

.filter-select {
  width: 148px;
}

.task-batch-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-4);
  background: var(--c-primary-soft);
  border: 1px solid var(--c-primary-border-hover);
  border-radius: var(--radius-md);
}

.selected-text {
  font-size: var(--ds-text-body-sm, 12px);
  font-weight: 600;
  color: var(--c-primary);
}

.action-buttons {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.batch-divider {
  width: 1px;
  height: 16px;
  background: var(--c-border-strong);
}

.state-panel {
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  padding: var(--space-4);
}

.task-table-panel {
  min-width: 0;
  overflow: hidden;
}

.task-table-panel :deep(.ant-table-content) {
  overflow-x: auto;
}

.task-table-panel :deep(.records-table .ant-table-tbody > tr > td) {
  min-height: 46px;
  padding: var(--space-3) var(--space-3);
  vertical-align: middle;
}

.task-name {
  color: var(--c-text);
  font-weight: 600;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.task-id {
  margin-top: var(--space-1);
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
}

.task-project {
  color: var(--c-text-secondary);
  overflow-wrap: anywhere;
}

.task-time {
  color: var(--c-text-secondary);
  white-space: nowrap;
}

.table-loading-placeholder {
  min-height: 160px;
}

.task-empty-state {
  padding: var(--space-5) var(--space-4);
}

.table-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.pagination-summary {
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
}

.task-center-page :deep(:is(button, a, [tabindex], .ant-select-selector)):focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

.diagnosis-content {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.diagnosis-loading-state {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 120px;
  padding: var(--space-4);
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
}

.diagnosis-meta {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
}

.diagnosis-summary {
  margin: 0;
  color: var(--c-text);
  line-height: 1.7;
  white-space: pre-wrap;
}

.diagnosis-stats {
  display: flex;
  gap: var(--space-2);
}

.diagnosis-stat {
  min-width: 92px;
  padding: var(--space-2) var(--space-3);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
}

.diagnosis-stat strong,
.diagnosis-stat span {
  display: block;
}

.diagnosis-stat strong {
  color: var(--c-text);
  font-size: 18px;
}

.diagnosis-stat span {
  margin-top: 2px;
  color: var(--c-text-secondary);
  font-size: var(--ds-text-body-sm, 12px);
}

.error-samples,
.repair-suggestions {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.error-samples h3,
.repair-suggestions h3 {
  margin: 0;
  color: var(--c-text);
  font-size: var(--ds-text-body-md, 14px);
}

.error-sample,
.repair-suggestion {
  padding: var(--space-3);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
}

.error-sample-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.error-sample-heading strong {
  color: var(--c-text);
}

.error-sample-heading a {
  flex: none;
  color: var(--c-primary);
  font-size: var(--ds-text-body-sm, 12px);
}

.error-sample p {
  margin: var(--space-1) 0 0;
  color: var(--c-text-secondary);
  line-height: 1.5;
  white-space: pre-wrap;
}

.repair-suggestion strong,
.repair-suggestion p,
.repair-suggestion small {
  display: block;
}

.repair-suggestion p {
  margin: var(--space-1) 0;
  color: var(--c-text);
  line-height: 1.5;
}

.repair-suggestion small {
  color: var(--c-text-secondary);
}

@container business (max-width: 680px) {
  .view-heading {
    flex-direction: column;
    align-items: stretch;
  }

  .heading-actions {
    width: 100%;
  }

  .metric-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric-strip > div:nth-child(odd) {
    border-left: none;
    padding-left: 0;
  }

  .project-select,
  .filter-select {
    width: 100%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .live-dot {
    animation: none;
  }
}
</style>
