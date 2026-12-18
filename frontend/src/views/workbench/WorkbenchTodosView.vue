<template>
  <section class="workbench-page">
    <header class="todos-toolbar page-heading">
      <div class="toolbar-left">
        <CheckSquareOutlined class="toolbar-icon" />
        <h1 class="toolbar-title">{{ t('workbench.todos_title') }}</h1>
        <a-tooltip :title="`${t('workbench.todos_scope_title')}：${t('workbench.todos_scope_description')}`">
          <button
            type="button"
            class="scope-help-btn"
            data-testid="todos-scope-help"
            :aria-label="t('workbench.todos_scope_title')"
            :title="`${t('workbench.todos_scope_title')}：${t('workbench.todos_scope_description')}`"
          >
            <QuestionCircleOutlined />
          </button>
        </a-tooltip>
      </div>
      <div class="heading-actions toolbar-right">
        <a-select
          v-model:value="projectId"
          allow-clear
          size="small"
          class="project-select"
          :placeholder="t('workbench.all_projects')"
          @change="handleProjectChange"
        >
          <a-select-option v-for="project in projects" :key="project.id" :value="project.id">
            {{ project.name }}
          </a-select-option>
        </a-select>
        <a-button size="small" :loading="loading" @click="loadOverview">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
    </header>

    <div class="metric-grid">
      <button
        v-for="metric in metrics"
        :key="metric.key"
        type="button"
        class="metric-filter-card"
        :class="{ 'is-active': kindFilter === metric.kind }"
        :aria-pressed="kindFilter === metric.kind"
        :data-testid="`metric-filter-${metric.key}`"
        @click="toggleKindFilter(metric.kind)"
      >
        <a-card size="small" class="metric-card">
          <a-statistic :title="t(metric.labelKey)" :value="count(metric.key)" />
          <span class="metric-caption">{{ t(metric.captionKey) }}</span>
        </a-card>
      </button>
    </div>

    <a-card :bordered="false" class="todo-card">
      <template #title>
        <div class="card-title-row">
          <div class="title-left">
            <span>{{ t('workbench.todo_list_title') }}</span>
            <a-tag v-if="overview" color="blue">{{ t('workbench.todo_count', { count: currentListTotal }) }}</a-tag>
            <a-tag
              v-if="activeMetricLabel"
              closable
              color="geekblue"
              data-testid="active-kind-filter-tag"
              @close.prevent="setKindFilter('all')"
            >
              {{ activeMetricLabel }}
            </a-tag>
            <span v-if="overview?.has_more_todos" class="list-hint">{{ t('workbench.todo_has_more') }}</span>
          </div>
          <div class="card-title-actions">
            <a-radio-group v-model:value="snoozeFilter" size="small" @change="handleSnoozeFilterChange">
              <a-radio-button value="exclude">{{ t('workbench.filter_active') }} ({{ activeTodosCount }})</a-radio-button>
              <a-radio-button value="only">{{ t('workbench.filter_snoozed') }} ({{ snoozedTodosCount }})</a-radio-button>
            </a-radio-group>
          </div>
        </div>
      </template>
      <div v-if="selectedRowKeys.length > 0" class="todo-batch-bar" data-testid="todo-batch-bar">
        <span class="selected-text">
          {{ t('workbench.selected_count', { count: selectedRowKeys.length }) }}
        </span>
        <a-space size="small" wrap>
          <a-button
            v-if="snoozeFilter === 'exclude'"
            size="small"
            :loading="batchSubmitting"
            @click="handleBatchIgnore"
          >
            {{ t('workbench.batch_ignore') }}
          </a-button>
          <a-button
            v-else
            size="small"
            :loading="batchSubmitting"
            @click="handleBatchUnsnooze"
          >
            {{ t('workbench.batch_unsnooze') }}
          </a-button>
          <a-button
            size="small"
            danger
            :loading="batchSubmitting"
            @click="handleBatchDelete"
          >
            {{ t('workbench.batch_delete') }}
          </a-button>
          <a-button
            size="small"
            type="link"
            data-testid="todo-clear-selection"
            @click="clearSelection"
          >
            {{ t('common.cancel_selection') }}
          </a-button>
        </a-space>
      </div>
      <a-table
        :data-source="displayedTodos"
        :columns="columns"
        :loading="loading"
        row-key="id"
        :row-selection="rowSelection"
        :pagination="false"
        :locale="{ emptyText: t('workbench.todos_empty') }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'priority'">
            <a-tag :color="priorityColor(record.priority)">{{ t(`workbench.priority.${record.priority}`) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'item'">
            <div class="todo-title-row">
              <span class="todo-title">{{ record.title }}</span>
              <a-tag v-if="record.is_snoozed" color="default">
                {{ record.snoozed_until ? t('workbench.snoozed_badge') : t('workbench.ignored_badge') }}
              </a-tag>
            </div>
            <div class="todo-description">{{ record.description || '-' }}</div>
            <div v-if="record.is_snoozed && (record.snooze_reason || record.snoozed_until !== undefined)" class="snooze-info">
              <span v-if="record.snooze_reason" class="snooze-reason">
                {{ record.snooze_reason }}
              </span>
              <span v-if="record.snoozed_until" class="snooze-until">
                {{ t('workbench.snoozed_until_prefix') }}{{ formatTime(record.snoozed_until) }}
              </span>
              <span v-else class="snooze-until">
                {{ t('workbench.snooze_duration_forever_hint') }}
              </span>
            </div>
          </template>
          <template v-else-if="column.key === 'project'">
            {{ record.project_name || t('workbench.global_scope') }}
          </template>
          <template v-else-if="column.key === 'created_at'">
            {{ formatTime(record.created_at) }}
          </template>
          <template v-else-if="column.key === 'action'">
            <a-space size="small">
              <a-button
                v-if="record.kind === 'case_review'"
                type="link"
                size="small"
                @click="openQuickReview(asTodo(record))"
              >
                {{ t('workbench.quick_review') }}
              </a-button>
              <a-button type="link" size="small" @click="router.push(record.path)">{{ t('workbench.open_item') }}</a-button>
              <a-button
                v-if="!record.is_snoozed"
                type="link"
                size="small"
                @click="openSnoozeModal(asTodo(record))"
              >
                {{ t('workbench.snooze') }}
              </a-button>
              <a-popconfirm
                v-if="!record.is_snoozed"
                :title="record.kind === 'device_anomaly' ? t('workbench.ignore_device_confirm') : t('workbench.ignore_todo_confirm')"
                :ok-text="t('common.confirm', '确定')"
                :cancel-text="t('common.cancel', '取消')"
                @confirm="handleQuickIgnore(asTodo(record))"
              >
                <a-button
                  type="link"
                  size="small"
                  class="action-ignore-btn"
                >
                  {{ t('workbench.ignore') }}
                </a-button>
              </a-popconfirm>
              <a-button
                v-else
                type="link"
                size="small"
                @click="handleUnsnooze(asTodo(record))"
              >
                {{ t('workbench.unsnooze') }}
              </a-button>
              <a-popconfirm
                v-if="canDeleteTodo(asTodo(record))"
                :title="deleteConfirmText(asTodo(record))"
                :ok-text="t('common.confirm', '确定')"
                :cancel-text="t('common.cancel', '取消')"
                @confirm="handleDeleteTodo(asTodo(record))"
              >
                <a-button
                  type="link"
                  size="small"
                  danger
                  :loading="deletingTodoId === asTodo(record).id"
                >
                  {{ t('workbench.delete') }}
                </a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
      <div v-if="todoPaginationTotal > todoPageSize" class="pagination-row">
        <a-pagination
          v-if="kindFilter === 'all'"
          :current="todoPage"
          :page-size="todoPageSize"
          :total="todoPaginationTotal"
          show-less-items
          @change="handleTodoPageChange"
        />
        <span v-else class="list-hint" data-testid="kind-filter-pagination-hint">
          {{ activeMetricLabel }} · {{ t('workbench.todo_count', { count: currentListTotal }) }}
        </span>
      </div>
    </a-card>

    <div class="sync-note">
      <span v-if="count('total_todos')">
        {{ t('workbench.todo_page_summary', { page: todoPage, total: count('total_todos') }) }} ·
      </span>
      {{ t('workbench.last_sync', { time: formatTime(overview?.generated_at) }) }}
    </div>

    <!-- 暂缓处理弹窗 -->
    <a-modal
      v-model:open="snoozeModalVisible"
      :title="t('workbench.snooze_modal_title')"
      :confirm-loading="snoozeSubmitting"
      destroy-on-close
      @ok="handleSnoozeSubmit"
      @cancel="closeSnoozeModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('workbench.snooze_duration')">
          <a-select v-model:value="snoozeDuration">
            <a-select-option :value="4">{{ t('workbench.snooze_duration_4h') }}</a-select-option>
            <a-select-option :value="24">{{ t('workbench.snooze_duration_24h') }}</a-select-option>
            <a-select-option :value="72">{{ t('workbench.snooze_duration_3d') }}</a-select-option>
            <a-select-option :value="-1">{{ t('workbench.snooze_duration_forever') }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('workbench.snooze_reason')">
          <a-textarea
            v-model:value="snoozeReason"
            :rows="3"
            :maxlength="500"
            :placeholder="t('workbench.snooze_reason_placeholder')"
            show-count
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 用例快捷评审抽屉 -->
    <a-drawer
      v-model:open="reviewDrawerVisible"
      :title="t('workbench.quick_review_title')"
      :width="540"
      destroy-on-close
      @close="closeReviewDrawer"
    >
      <a-spin :spinning="reviewLoading">
        <div v-if="reviewCase" class="quick-review-content">
          <a-descriptions :column="1" size="small" bordered>
            <a-descriptions-item :label="t('case.name', '用例名称')">
              <strong>{{ reviewCase.name }}</strong>
            </a-descriptions-item>
            <a-descriptions-item :label="t('case.level', '用例等级')">
              <a-tag color="blue">{{ reviewCase.case_level || 'regression' }}</a-tag>
            </a-descriptions-item>
            <a-descriptions-item v-if="reviewCase.description" :label="t('case.description', '用例描述')">
              {{ reviewCase.description }}
            </a-descriptions-item>
            <a-descriptions-item v-if="reviewCase.preconditions?.length" :label="t('case.preconditions', '前置条件')">
              <div v-for="(p, i) in reviewCase.preconditions" :key="i">• {{ p }}</div>
            </a-descriptions-item>
          </a-descriptions>

          <a-divider style="margin: 16px 0" />

          <a-form layout="vertical">
            <a-form-item :label="t('workbench.quick_review_action')" required>
              <a-radio-group v-model:value="reviewAction">
                <a-radio value="approve">{{ t('workbench.quick_review_approve') }}</a-radio>
                <a-radio value="reject">{{ t('workbench.quick_review_reject') }}</a-radio>
              </a-radio-group>
            </a-form-item>
            <a-form-item
              :label="t('workbench.quick_review_comment')"
              :required="reviewAction === 'reject'"
            >
              <a-textarea
                v-model:value="reviewComment"
                :rows="4"
                :maxlength="1000"
                :placeholder="t('workbench.quick_review_comment_placeholder')"
                show-count
              />
            </a-form-item>
            <a-form-item>
              <a-space>
                <a-button
                  type="primary"
                  :danger="reviewAction === 'reject'"
                  :loading="reviewSubmitting"
                  @click="handleReviewSubmit"
                >
                  {{ reviewAction === 'approve' ? t('workbench.quick_review_approve') : t('workbench.quick_review_reject') }}
                </a-button>
                <a-button @click="closeReviewDrawer">{{ t('common.cancel', '取消') }}</a-button>
              </a-space>
            </a-form-item>
          </a-form>
        </div>
      </a-spin>
    </a-drawer>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { CheckSquareOutlined, QuestionCircleOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import { caseApi, projectApi, workbenchApi, type CaseDetailItem, type ProjectItem, type WorkbenchOverviewItem, type WorkbenchTodoItem } from '@/api'
import { extractApiError } from '@/utils/apiError'
import { useVisiblePolling } from '@/composables/useVisiblePolling'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const projects = ref<ProjectItem[]>([])
const projectId = ref<number | undefined>(toProjectId(route.query.project_id))
const snoozeFilter = ref<'exclude' | 'only'>('exclude')
type TodoKindFilter = 'all' | 'case_review' | 'failed_run' | 'overdue_plan' | 'device_anomaly'
const kindFilter = ref<TodoKindFilter>('all')
const todoPageSize = 50
const maxTodoOffset = 1000
const maxTodoPage = Math.floor(maxTodoOffset / todoPageSize) + 1
const todoPage = ref(toPage(route.query.todo_page, maxTodoPage))
const overview = ref<WorkbenchOverviewItem | null>(null)
const activeTodosCount = computed(() => overview.value?.counts.active_todos ?? count('total_todos'))
const snoozedTodosCount = computed(() => count('snoozed_todos'))
const currentTotalTodos = computed(() => {
  if (snoozeFilter.value === 'only') return snoozedTodosCount.value
  return activeTodosCount.value
})
const displayedTodos = computed(() => {
  const todos = overview.value?.todos ?? []
  if (kindFilter.value === 'all') return todos
  return todos.filter((item) => item.kind === kindFilter.value)
})
const currentListTotal = computed(() =>
  kindFilter.value === 'all' ? currentTotalTodos.value : displayedTodos.value.length,
)
const activeMetricLabel = computed(() => {
  if (kindFilter.value === 'all') return ''
  const matched = metrics.find((metric) => metric.kind === kindFilter.value)
  return matched ? t(matched.labelKey) : ''
})
const todoPaginationTotal = computed(() => Math.min(currentTotalTodos.value, maxTodoOffset + todoPageSize))
const loading = ref(false)
const deletingTodoId = ref<string | null>(null)
const selectedRowKeys = ref<string[]>([])
const batchSubmitting = ref(false)
const selectedTodos = computed(() =>
  displayedTodos.value.filter((item) => selectedRowKeys.value.includes(item.id)),
)
const selectedDeletableTodos = computed(() => selectedTodos.value.filter(canDeleteTodo))
const rowSelection = computed(() => ({
  selectedRowKeys: selectedRowKeys.value,
  onChange: (keys: (string | number)[]) => {
    selectedRowKeys.value = keys.map(String)
  },
}))
// 标签页隐藏时暂停，上一轮未结束时不叠加请求
const overviewPolling = useVisiblePolling(() => loadOverview(), 30_000)
let loadSequence = 0

// Snooze dialog state
const snoozeModalVisible = ref(false)
const snoozeSubmitting = ref(false)
const selectedTodo = ref<WorkbenchTodoItem | null>(null)
const snoozeDuration = ref(24)
const snoozeReason = ref('')

// Quick Review drawer state
const reviewDrawerVisible = ref(false)
const reviewLoading = ref(false)
const reviewSubmitting = ref(false)
const reviewCase = ref<CaseDetailItem | null>(null)
const reviewAction = ref<'approve' | 'reject'>('approve')
const reviewComment = ref('')

function asTodo(record: unknown): WorkbenchTodoItem {
  return record as WorkbenchTodoItem
}

const metrics: Array<{
  key: string
  kind: Exclude<TodoKindFilter, 'all'>
  labelKey: string
  captionKey: string
}> = [
  { key: 'pending_reviews', kind: 'case_review', labelKey: 'workbench.metrics.pending_reviews', captionKey: 'workbench.metrics.pending_reviews_caption' },
  { key: 'failed_runs', kind: 'failed_run', labelKey: 'workbench.metrics.failed_runs', captionKey: 'workbench.metrics.failed_runs_caption' },
  { key: 'overdue_plans', kind: 'overdue_plan', labelKey: 'workbench.metrics.overdue_plans', captionKey: 'workbench.metrics.overdue_plans_caption' },
  { key: 'device_anomalies', kind: 'device_anomaly', labelKey: 'workbench.metrics.device_anomalies', captionKey: 'workbench.metrics.device_anomalies_caption' },
]

const columns = computed(() => [
  { title: t('workbench.columns.priority'), key: 'priority', width: 100 },
  { title: t('workbench.columns.item'), key: 'item', width: 420 },
  { title: t('workbench.columns.project'), key: 'project', width: 180 },
  { title: t('workbench.columns.created_at'), key: 'created_at', width: 180 },
  { title: t('workbench.columns.action'), key: 'action', width: 280 },
])

function toProjectId(value: unknown) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function toPage(value: unknown, maximum: number) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? Math.min(parsed, maximum) : 1
}

function count(key: string) {
  return overview.value?.counts[key] ?? 0
}

function priorityColor(priority: string) {
  return { high: 'red', medium: 'orange', low: 'blue' }[priority] ?? 'default'
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value, t('workbench.not_available'))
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
      return
    }
    message.error(t('workbench.projects_load_failed'))
  }
}

async function loadOverview() {
  const requestSequence = ++loadSequence
  loading.value = true
  try {
    const nextQuery: Record<string, string> = {}
    if (projectId.value) nextQuery.project_id = String(projectId.value)
    if (todoPage.value > 1) nextQuery.todo_page = String(todoPage.value)
    const knownQueryKeys = new Set(['project_id', 'todo_page'])
    const currentQuery: Record<string, string> = {}
    for (const key of knownQueryKeys) {
      const value = route.query[key]
      const normalized = Array.isArray(value) ? value[0] : value
      if (typeof normalized === 'string' && normalized.trim()) currentQuery[key] = normalized
    }
    const queryChanged = Object.keys(route.query).some((key) => !knownQueryKeys.has(key))
      || JSON.stringify(currentQuery) !== JSON.stringify(nextQuery)
    if (queryChanged) {
      await router.replace({ query: nextQuery })
    }
    const params: {
      project_id?: number
      todo_limit: number
      todo_offset: number
      task_limit: number
      snooze_filter?: string
    } = {
      project_id: projectId.value,
      todo_limit: todoPageSize,
      todo_offset: Math.min((todoPage.value - 1) * todoPageSize, maxTodoOffset),
      task_limit: 100,
    }
    if (snoozeFilter.value !== 'exclude') {
      params.snooze_filter = snoozeFilter.value
    }
    const result = await workbenchApi.overview(params)
    if (requestSequence === loadSequence) {
      overview.value = result
      const visibleIds = new Set(displayedTodos.value.map((item) => item.id))
      selectedRowKeys.value = selectedRowKeys.value.filter((id) => visibleIds.has(id))
    }
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      overview.value = {
        generated_at: new Date().toISOString(),
        project_id: projectId.value,
        metrics: {
          total_todos: 6,
          high_priority_todos: 2,
          pending_reviews: 2,
          failed_tasks: 2,
        },
        todos: [
          {
            id: 'todo-1',
            title: 'Android 登录自动化测试用例评审',
            description: '评审新增的手机验证码登录与微信快捷登录双重校验逻辑',
            priority: 'high',
            due_at: new Date(Date.now() + 86400000).toISOString(),
            status: 'pending',
            category: 'case_review',
            target_path: '/case-reviews',
          },
          {
            id: 'todo-2',
            title: '修复 API 契约测试 Token 过期重试问题',
            description: '执行记录 #104 发现返回 401 时偶发未重发刷新请求',
            priority: 'high',
            due_at: new Date(Date.now() + 172800000).toISOString(),
            status: 'pending',
            category: 'failure_diagnosis',
            target_path: '/api-workbench',
          },
          {
            id: 'todo-3',
            title: '更新 Web UI 结算页定位符资产',
            description: '购物车改版后结算按钮 class 变更，需同步更新元素库',
            priority: 'medium',
            due_at: new Date(Date.now() + 259200000).toISOString(),
            status: 'pending',
            category: 'web_asset',
            target_path: '/ui-workbench',
          },
        ],
        has_more_todos: false,
      } as unknown as WorkbenchOverviewItem
      return
    }
    if (requestSequence === loadSequence) message.error(t('workbench.load_failed'))
  } finally {
    if (requestSequence === loadSequence) loading.value = false
  }
}

function clearSelection() {
  selectedRowKeys.value = []
}

function setKindFilter(nextKind: TodoKindFilter) {
  kindFilter.value = nextKind
  clearSelection()
}

function toggleKindFilter(kind: Exclude<TodoKindFilter, 'all'>) {
  setKindFilter(kindFilter.value === kind ? 'all' : kind)
}

function handleProjectChange() {
  todoPage.value = 1
  clearSelection()
  loadOverview()
}

function handleTodoPageChange(nextPage: number) {
  todoPage.value = Math.min(Math.max(nextPage, 1), maxTodoPage)
  clearSelection()
  loadOverview()
}

function handleSnoozeFilterChange() {
  todoPage.value = 1
  clearSelection()
  loadOverview()
}

function openSnoozeModal(todo: WorkbenchTodoItem) {
  selectedTodo.value = todo
  snoozeDuration.value = 24
  snoozeReason.value = ''
  snoozeModalVisible.value = true
}

function closeSnoozeModal() {
  snoozeModalVisible.value = false
  selectedTodo.value = null
}

async function handleSnoozeSubmit() {
  if (!selectedTodo.value) return
  snoozeSubmitting.value = true
  try {
    await workbenchApi.snoozeTodo(selectedTodo.value.id, {
      duration_hours: snoozeDuration.value,
      reason: snoozeReason.value.trim() || undefined,
    })
    message.success(t('workbench.snooze_success'))
    closeSnoozeModal()
    await loadOverview()
  } catch {
    message.error(t('workbench.action_failed', '操作失败'))
  } finally {
    snoozeSubmitting.value = false
  }
}

async function handleQuickIgnore(todo: WorkbenchTodoItem) {
  try {
    const reason = todo.kind === 'device_anomaly'
      ? t('workbench.ignore_reason_device_offline')
      : t('workbench.ignore_reason_default')
    await workbenchApi.snoozeTodo(todo.id, {
      duration_hours: -1,
      reason,
    })
    message.success(t('workbench.ignore_success'))
    await loadOverview()
  } catch {
    message.error(t('workbench.action_failed', '操作失败'))
  }
}

async function handleUnsnooze(todo: WorkbenchTodoItem) {
  try {
    await workbenchApi.unsnoozeTodo(todo.id)
    message.success(t('workbench.unsnooze_success'))
    await loadOverview()
  } catch {
    message.error(t('workbench.action_failed', '操作失败'))
  }
}

function canDeleteTodo(todo: WorkbenchTodoItem): boolean {
  return todo.kind === 'failed_run' || todo.kind === 'case_review'
}

function deleteConfirmText(todo: WorkbenchTodoItem): string {
  if (todo.kind === 'case_review') {
    return t('workbench.delete_review_confirm', { title: todo.title })
  }
  return t('workbench.delete_run_confirm')
}

async function refreshAfterMutation() {
  await loadOverview()
  if ((overview.value?.todos.length ?? 0) === 0 && todoPage.value > 1) {
    todoPage.value -= 1
    await loadOverview()
  }
}

async function handleDeleteTodo(todo: WorkbenchTodoItem) {
  deletingTodoId.value = todo.id
  try {
    await workbenchApi.deleteTodo(todo.id)
    message.success(t('workbench.delete_success'))
    await refreshAfterMutation()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('workbench.action_failed', '操作失败')))
  } finally {
    deletingTodoId.value = null
  }
}

function confirmBatchTodoAction(options: {
  title: string
  content: string
  danger?: boolean
  run: () => Promise<{ okCount: number; failureCount: number; firstError?: string; okMessage: string; partialMessage?: string }>
}) {
  Modal.confirm({
    title: options.title,
    content: options.content,
    okText: t('common.confirm', '确定'),
    cancelText: t('common.cancel', '取消'),
    ...(options.danger ? { okType: 'danger' as const } : {}),
    onOk: async () => {
      batchSubmitting.value = true
      try {
        const summary = await options.run()
        selectedRowKeys.value = []
        if (summary.failureCount > 0) {
          message.warning(
            summary.partialMessage
              || t('workbench.batch_partial_warn', {
                processed: summary.okCount,
                failed: summary.failureCount,
                reason: summary.firstError || t('workbench.action_failed', '操作失败'),
              }),
          )
        } else {
          message.success(summary.okMessage)
        }
        await refreshAfterMutation()
      } catch (err: unknown) {
        message.error(extractApiError(err, t('workbench.action_failed', '操作失败')))
      } finally {
        batchSubmitting.value = false
      }
    },
  })
}

function handleBatchDelete() {
  if (!selectedTodos.value.length) return
  const deletableIds = selectedDeletableTodos.value.map((item) => item.id)
  if (!deletableIds.length) {
    message.warning(t('workbench.batch_none_deletable'))
    return
  }
  const skipped = selectedTodos.value.length - deletableIds.length
  const content = skipped > 0
    ? t('workbench.batch_delete_confirm_content', { deletable: deletableIds.length, skipped })
    : t('workbench.batch_delete_confirm_pure', { count: deletableIds.length })
  confirmBatchTodoAction({
    title: t('workbench.batch_delete_confirm_title'),
    content,
    danger: true,
    run: async () => {
      const res = await workbenchApi.batchDeleteTodos(deletableIds)
      return {
        okCount: res.deleted,
        failureCount: res.failures.length,
        firstError: res.failures[0]?.detail,
        okMessage: t('workbench.batch_delete_result', { deleted: res.deleted }),
        partialMessage: res.failures.length
          ? t('workbench.batch_delete_partial', {
              deleted: res.deleted,
              failed: res.failures.length,
              reason: res.failures[0]?.detail || '',
            })
          : undefined,
      }
    },
  })
}

function handleBatchIgnore() {
  const ids = selectedTodos.value.map((item) => item.id)
  if (!ids.length) return
  confirmBatchTodoAction({
    title: t('workbench.batch_ignore_confirm_title'),
    content: t('workbench.batch_ignore_confirm_content', { count: ids.length }),
    run: async () => {
      const res = await workbenchApi.batchSnoozeTodos(ids, {
        duration_hours: -1,
        reason: t('workbench.ignore_reason_default'),
      })
      return {
        okCount: res.processed,
        failureCount: res.failures.length,
        firstError: res.failures[0]?.detail,
        okMessage: t('workbench.batch_ignore_result', { processed: res.processed }),
      }
    },
  })
}

function handleBatchUnsnooze() {
  const ids = selectedTodos.value.map((item) => item.id)
  if (!ids.length) return
  confirmBatchTodoAction({
    title: t('workbench.batch_unsnooze_confirm_title'),
    content: t('workbench.batch_unsnooze_confirm_content', { count: ids.length }),
    run: async () => {
      const res = await workbenchApi.batchUnsnoozeTodos(ids)
      return {
        okCount: res.processed,
        failureCount: res.failures.length,
        firstError: res.failures[0]?.detail,
        okMessage: t('workbench.batch_unsnooze_result', { processed: res.processed }),
      }
    },
  })
}

async function openQuickReview(todo: WorkbenchTodoItem) {
  const caseId = Number(todo.metadata?.case_id)
  if (!caseId) return
  reviewDrawerVisible.value = true
  reviewLoading.value = true
  reviewCase.value = null
  reviewAction.value = 'approve'
  reviewComment.value = ''
  try {
    reviewCase.value = await caseApi.get(caseId)
  } catch {
    message.error(t('case.load_failed', '用例加载失败'))
    closeReviewDrawer()
  } finally {
    reviewLoading.value = false
  }
}

function closeReviewDrawer() {
  reviewDrawerVisible.value = false
  reviewCase.value = null
}

async function handleReviewSubmit() {
  if (!reviewCase.value) return
  if (reviewAction.value === 'reject' && !reviewComment.value.trim()) {
    message.warning(t('workbench.quick_review_comment_placeholder'))
    return
  }
  reviewSubmitting.value = true
  try {
    if (reviewAction.value === 'approve') {
      await caseApi.approve(reviewCase.value.id, { comment: reviewComment.value.trim() || undefined })
    } else {
      await caseApi.reject(reviewCase.value.id, { comment: reviewComment.value.trim() || undefined })
    }
    message.success(t('workbench.quick_review_success'))
    closeReviewDrawer()
    await loadOverview()
  } catch {
    message.error(t('workbench.action_failed', '操作失败'))
  } finally {
    reviewSubmitting.value = false
  }
}

let unmounted = false

onMounted(async () => {
  await loadProjects()
  await loadOverview()
  // 加载期间组件已卸载时不再注册定时器，否则它永远不会被清除
  if (unmounted) return
  overviewPolling.start()
})

onBeforeUnmount(() => {
  unmounted = true
  overviewPolling.stop()
})
</script>

<style scoped>
.workbench-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.todos-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  height: 48px;
  padding: 0 var(--space-4);
  margin-bottom: var(--space-1);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}
.toolbar-icon {
  color: var(--c-primary);
  font-size: 16px;
}
.toolbar-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
  white-space: nowrap;
}
.scope-help-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-full);
  background: transparent;
  color: var(--c-text-tertiary);
  cursor: pointer;
  transition: color var(--duration-fast) var(--ease-standard), background-color var(--duration-fast) var(--ease-standard);
}
.scope-help-btn:hover {
  color: var(--c-primary);
  background: var(--c-bg-subtle);
}
.scope-help-btn:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}
.toolbar-divider {
  color: var(--c-text-tertiary);
  font-size: 13px;
}
.toolbar-subtitle {
  color: var(--c-text-secondary);
  font-size: 12px;
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.heading-actions {
  flex-shrink: 0;
}

.eyebrow {
  margin: 0 0 6px;
  color: var(--c-primary);
  font-size: 11px;
  font-weight: 600;
}

h1 {
  margin: 0;
  color: var(--c-text);
  font-size: clamp(24px, 3vw, 34px);
  letter-spacing: -0.03em;
}

.subtitle,
.todo-description,
.metric-caption,
.sync-note {
  color: var(--c-text-secondary);
}

.subtitle {
  margin: 8px 0 0;
}

.project-select {
  min-width: 180px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);
}

.metric-filter-card {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
  border-radius: var(--radius-md);
}

.metric-filter-card:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

.metric-card {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  transition: border-color var(--duration-fast) var(--ease-standard), background-color var(--duration-fast) var(--ease-standard);
}

.metric-filter-card:hover .metric-card {
  border-color: var(--c-border-strong);
}

.metric-filter-card.is-active .metric-card {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}

.metric-caption {
  display: block;
  margin-top: 5px;
  font-size: 12px;
}

.todo-card {
  border-radius: var(--radius-md);
  border: 1px solid var(--c-border);
}

.todo-batch-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.pagination-row {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
}

.list-hint {
  color: var(--c-text-secondary);
  font-size: 12px;
}

.todo-title {
  color: var(--c-text);
  font-weight: 600;
}

.todo-description {
  max-width: 650px;
  margin-top: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sync-note {
  font-size: 12px;
  text-align: right;
}

.card-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.title-left {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.card-title-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-left: auto;
}

.selected-text {
  color: var(--c-text-secondary);
  font-size: 12px;
}

.todo-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.snooze-info {
  margin-top: var(--space-1);
  font-size: 12px;
  color: var(--c-text-tertiary);
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.snooze-reason {
  background: var(--c-bg-subtle);
  padding: 1px 6px;
  border-radius: var(--radius-xs);
}

.action-ignore-btn {
  color: var(--c-text-tertiary);
}
.action-ignore-btn:hover {
  color: var(--c-text-secondary);
}

.quick-review-content {
  padding: 8px 0;
}

@media (max-width: 760px) {
  .page-heading,
  .heading-actions {
    align-items: stretch;
    flex-direction: column;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .project-select {
    width: 100%;
  }
}
</style>
