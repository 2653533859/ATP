<template>
  <div class="graphite-page">
    <header class="view-heading">
      <h1>{{ t('run.list_title') }}</h1>
      <div class="view-actions">
        <a-button
          v-if="selectedRunIds.length > 0"
          type="primary"
          :loading="exportingZip"
          @click="handleExportZip"
        >
          {{ t('run.export_zip_selected', { count: selectedRunIds.length }) }}
        </a-button>
        <a-button :loading="loading" @click="loadRuns">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
    </header>

    <section class="metric-strip">
      <div><span>{{ t('run.overview.total') }}</span><strong>{{ pagination.total }}</strong></div>
      <div><span>{{ t('run.overview.passed') }}</span><strong>{{ pageStatusCount.passed }}</strong></div>
      <div><span>{{ t('run.overview.failed') }}</span><strong :class="{ 'has-errors': pageStatusCount.failed }">{{ pageStatusCount.failed }}</strong></div>
      <div><span>{{ t('run.overview.running') }}</span><strong>{{ pageStatusCount.running }}</strong></div>
    </section>

    <div class="view-actions run-filters">
      <a-input-number
        v-model:value="(caseId as number | undefined)"
        :placeholder="t('run.filters.case_id')"
        :min="1"
        style="width: 150px"
        @press-enter="applyFilters"
      />
      <a-select
        v-model:value="statusFilter"
        :placeholder="t('run.filters.status')"
        :options="statusOptions"
        allow-clear
        style="width: 150px"
      />
      <a-input
        @press-enter="applyFilters"
        v-model:value="keyword"
        :placeholder="t('run.filters.keyword')"
        allow-clear
        class="run-search"
      />
      <a-button type="primary" @click="applyFilters">{{ t('common.search') }}</a-button>
      <a-button @click="resetFilters">{{ t('common.reset') }}</a-button>
      <span class="scope-note">{{ t('run.page_scope_hint') }}</span>
    </div>

    <a-table
      class="records-table"
      :columns="columns"
      :data-source="filteredRuns"
      :loading="loading"
      :pagination="pagination"
      :locale="{ emptyText: t('run.empty') }"
      :row-selection="runRowSelection"
      row-key="id"
      :scroll="{ x: 1120 }"
      @change="handleTableChange"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'case_id'">
          <div class="case-cell">
            <span class="case-name" :title="caseDisplayName(record)">
              {{ caseDisplayName(record) }}
            </span>
            <div v-if="hasCaseSubMeta(record)" class="case-meta-sub">
              <span v-if="record.project_name" class="case-project-tag" :title="record.project_name">
                {{ record.project_name }}
              </span>
              <span v-if="caseSecondaryCode(record)" class="case-id-sub">
                {{ caseSecondaryCode(record) }}
              </span>
            </div>
          </div>
        </template>
        <template v-else-if="column.key === 'status'">
          <span class="record-state" :data-status="normalizedStatusKey(record.status)">{{ statusLabel(record.status) }}</span>
        </template>
        <template v-else-if="column.key === 'environment'">
          <a-tooltip v-if="record.environment" :title="record.environment">
            <span class="env-cell">{{ record.environment }}</span>
          </a-tooltip>
          <span v-else class="muted-text">-</span>
        </template>
        <template v-else-if="column.key === 'duration_ms'">
          {{ formatDuration(record.duration_ms) }}
        </template>
        <template v-else-if="column.key === 'error_message'">
          <span v-if="record.error_message" class="error-summary" :title="record.error_message">
            {{ record.error_message }}
          </span>
          <span v-else class="muted-text">-</span>
        </template>
        <template v-else-if="column.key === 'created_at'">
          {{ formatTime(record.created_at) }}
        </template>
        <template v-else-if="column.key === 'action'">
          <a-space :size="4">
            <a-button type="link" size="small" @click="router.push(`/runs/${record.id}`)">{{ t('common.view_detail') }}</a-button>
            <a-popconfirm
              v-if="canDeleteRun && record.status !== 'running' && record.status !== 'pending'"
              :title="t('common.confirm_delete')"
              @confirm="handleDeleteRun(record.id)"
            >
              <a-button type="link" size="small" class="delete-action" danger :loading="deletingRunId === record.id">{{ t('common.delete') }}</a-button>
            </a-popconfirm>
          </a-space>
        </template>
      </template>
    </a-table>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, reactive, onMounted } from 'vue'
import { ReloadOutlined } from '@ant-design/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { message } from 'ant-design-vue'
import { runApi, type RunListItem } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { projectIdFromQuery } from '@/utils/projectContext'
const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const auth = useAuthStore()
const runs = ref<RunListItem[]>([])
const routeProjectId = computed(() => projectIdFromQuery(route.query.project_id))
const loading = ref(false)
const deletingRunId = ref<number | null>(null)
const selectedRunIds = ref<number[]>([])
const exportingZip = ref(false)
const canDeleteRun = computed(() => auth.user?.role !== 'viewer')
const runRowSelection = computed(() => ({
  selectedRowKeys: selectedRunIds.value,
  onChange: (keys: Array<string | number>) => {
    selectedRunIds.value = keys.map(Number).filter(Number.isFinite).slice(0, 50)
  },
}))
const caseId = ref<number | null>(null)
const statusFilter = ref<string>()
const keyword = ref('')
const pagination = reactive({
  current: 1,
  pageSize: 20,
  total: 0,
  showSizeChanger: true,
  showTotal: (total: number) => t('run.pagination_total', { total }),
})

const statusOptions = computed(() =>
  ['pending', 'running', 'passed', 'failed', 'error', 'cancelled', 'stopped'].map((value) => ({
    label: statusLabel(value),
    value,
  })),
)

const columns = computed(() => [
  { title: t('run.columns.id'), dataIndex: 'id', key: 'id', width: 70 },
  { title: t('case.columns.case'), key: 'case_id', width: 240 },
  { title: t('run.columns.status'), key: 'status', width: 98 },
  { title: t('run.columns.environment'), dataIndex: 'environment', key: 'environment', width: 160, ellipsis: true },
  { title: t('run.labels.duration'), dataIndex: 'duration_ms', key: 'duration_ms', width: 94 },
  { title: t('run.columns.error_message'), dataIndex: 'error_message', key: 'error_message', width: 178 },
  { title: t('run.columns.created_at'), dataIndex: 'created_at', key: 'created_at', width: 170 },
  { title: t('run.columns.action'), key: 'action', width: 142, fixed: 'right' as const },
])

const filteredRuns = computed(() => {
  const needle = keyword.value.trim().toLowerCase()
  return runs.value.filter((run) => {
    if (statusFilter.value && normalizedStatusKey(run.status) !== statusFilter.value) return false
    if (!needle) return true
    const caseName = run.case_name ?? run.case?.name ?? ''
    return [
      String(run.id),
      String(run.case_id),
      caseName,
      run.case_code ?? '',
      run.project_name ?? '',
      run.environment ?? '',
      run.error_message ?? '',
    ]
      .some((value) => value.toLowerCase().includes(needle))
  })
})

const pageStatusCount = computed(() => {
  const result = { passed: 0, failed: 0, running: 0 }
  runs.value.forEach((run) => {
    const normalized = normalizedStatusKey(run.status)
    if (normalized === 'passed') result.passed += 1
    if (normalized === 'failed' || normalized === 'error') result.failed += 1
    if (normalized === 'running' || normalized === 'pending') result.running += 1
  })
  return result
})

function caseDisplayName(record: Partial<RunListItem>) {
  return record.case_name?.trim() || record.case?.name?.trim() || record.case_code?.trim() || `#${record.case_id}`
}

function caseSecondaryCode(record: Partial<RunListItem>) {
  const name = record.case_name?.trim() || record.case?.name?.trim()
  const code = record.case_code?.trim() || record.case?.case_code?.trim()
  if (name && code) return `${code} · #${record.case_id}`
  if (name || code) return `#${record.case_id}`
  return ''
}

function hasCaseSubMeta(record: Partial<RunListItem>) {
  return Boolean(record.project_name?.trim() || caseSecondaryCode(record))
}

const KNOWN_RUN_STATUSES = new Set(['pending', 'running', 'passed', 'failed', 'error', 'cancelled', 'stopped'])

function normalizedStatusKey(status: string) {
  const raw = String(status ?? '').trim().toLowerCase()
  if (raw === 'success' || raw === 'completed') return 'passed'
  return raw
}

function statusLabel(status: string) {
  const key = normalizedStatusKey(status)
  if (KNOWN_RUN_STATUSES.has(key)) {
    const translated = t(`run.statuses.${key}`)
    if (translated !== `run.statuses.${key}`) return translated
  }
  const fallbackMap: Record<string, string> = locale.value === 'en-US'
    ? {
        pending: 'Pending',
        running: 'Running',
        passed: 'Passed',
        failed: 'Failed',
        error: 'Error',
        cancelled: 'Cancelled',
        stopped: 'Stopped',
        skipped: 'Skipped',
      }
    : {
        pending: '等待中',
        running: '执行中',
        passed: '通过',
        failed: '失败',
        error: '异常',
        cancelled: '已取消',
        stopped: '已停止',
        skipped: '已跳过',
      }
  if (fallbackMap[key]) return fallbackMap[key]
  return t(`run.statuses.${key}`, status) || status
}

function formatDuration(duration?: number | null) {
  if (duration == null) return '-'
  if (duration < 1000) return `${duration} ms`
  return `${(duration / 1000).toFixed(2)} s`
}

function formatTime(value: string) {
  return formatLocalDateTime(value)
}

async function loadRuns() {
  loading.value = true
  try {
    const res = await runApi.list({
      case_id: caseId.value ?? undefined,
      project_id: routeProjectId.value,
      page: pagination.current,
      page_size: pagination.pageSize,
    })
    runs.value = res.items
    pagination.total = res.total
  } catch (error) {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      runs.value = [
        {
          id: 104,
          case_id: 101,
          case_name: '手机验证码登录流程鉴权校验',
          case_type: 'android',
          status: 'passed',
          environment: '生产镜像预发环境',
          duration_ms: 1840,
          created_at: new Date().toISOString(),
        },
        {
          id: 103,
          case_id: 102,
          case_name: '电商下单金额计算与促销优惠券抵扣校验',
          case_type: 'api',
          status: 'passed',
          environment: '日常灰度测试环境',
          duration_ms: 3210,
          created_at: new Date(Date.now() - 3600000).toISOString(),
        },
        {
          id: 102,
          case_id: 103,
          case_name: '商品列表页面翻页与条件组合筛选',
          case_type: 'web',
          status: 'failed',
          environment: '日常灰度测试环境',
          duration_ms: 5400,
          created_at: new Date(Date.now() - 7200000).toISOString(),
        },
      ] as unknown as RunListItem[]
      pagination.total = 3
      return
    }
    throw error
  } finally {
    loading.value = false
  }
}

function applyFilters() {
  pagination.current = 1
  loadRuns()
}

function resetFilters() {
  caseId.value = null
  statusFilter.value = undefined
  keyword.value = ''
  pagination.current = 1
  loadRuns()
}

function handleTableChange(pag: { current?: number; pageSize?: number }) {
  pagination.current = pag.current ?? pagination.current
  pagination.pageSize = pag.pageSize ?? pagination.pageSize
  loadRuns()
}

async function handleExportZip() {
  if (!selectedRunIds.value.length) return
  exportingZip.value = true
  try {
    const blob = await runApi.exportRunsZip({ run_ids: selectedRunIds.value, template: 'full' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `runs-export-${selectedRunIds.value.length}.zip`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
    message.success(t('run.msg.export_zip_success'))
  } catch {
    message.error(t('run.msg.export_zip_failed'))
  } finally {
    exportingZip.value = false
  }
}

async function handleDeleteRun(id: number) {
  deletingRunId.value = id
  try {
    await runApi.delete(id)
    message.success(t('run.msg.delete_success'))
    await loadRuns()
  } catch {
    message.error(t('run.msg.delete_failed'))
  } finally {
    deletingRunId.value = null
  }
}

onMounted(loadRuns)
</script>

<style scoped>
.case-cell {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.case-name {
  font-weight: 500;
  color: var(--c-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case-meta-sub {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}
.case-project-tag {
  display: inline-flex;
  align-items: center;
  max-width: 140px;
  padding: 0 5px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 11px;
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case-id-sub {
  font-size: 11px;
  color: var(--c-text-tertiary);
  font-family: var(--font-mono);
}
.env-cell {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.error-summary {
  display: block;
  max-width: 178px;
  overflow: hidden;
  color: var(--c-error);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.delete-action:not(:hover, :focus-visible) { color: var(--c-text-secondary); }
.run-filters { margin-bottom: 16px; }
.run-search { width: 280px; }
.scope-note {
  margin-left: auto;
  color: var(--c-text-secondary);
  font-size: 12px;
}
@container business (max-width: 680px) {
  .run-filters :is(.ant-input-number, .ant-select) { flex: 1; min-width: 0; }
  .run-search { width: 100%; }
}
</style>
