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

    <div ref="tableWrapRef" class="run-table-wrap">
      <a-table
        class="records-table"
        :columns="columns"
        :data-source="filteredRuns"
        :loading="loading"
        :pagination="pagination"
        :locale="{ emptyText: t('run.empty') }"
        :row-selection="runRowSelection"
        row-key="id"
        :scroll="{ x: TABLE_SCROLL_X }"
        @change="handleTableChange"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'case_id'">
            <div class="case-cell">
              <a-tooltip :title="caseDisplayName(record)" :trigger="['hover', 'focus']">
                <span
                  class="case-name"
                  tabindex="0"
                  :aria-label="caseDisplayName(record)"
                  data-test="run-case-name"
                >
                  {{ formattedCaseName(record) }}
                </span>
              </a-tooltip>
              <a-tooltip
                v-if="caseSubMeta(record).parts.length > 0"
                :title="caseSubMeta(record).fullText"
                :trigger="['hover', 'focus']"
              >
                <div
                  class="case-meta-sub"
                  tabindex="0"
                  :aria-label="caseSubMeta(record).fullText"
                  data-test="run-case-sub"
                >
                  <template v-for="(part, idx) in caseSubMeta(record).parts" :key="part.key">
                    <span v-if="idx > 0" class="case-meta-sep" aria-hidden="true">{{ ' · ' }}</span>
                    <span :class="part.className" :data-test="part.dataTest">{{ part.text }}</span>
                  </template>
                </div>
              </a-tooltip>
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
            <span class="duration-cell">{{ formatDuration(record.duration_ms) }}</span>
          </template>
          <template v-else-if="column.key === 'error_message'">
            <a-popover
              v-if="record.error_message"
              trigger="click"
              placement="topLeft"
              overlay-class-name="run-error-popover"
            >
              <template #content>
                <div class="error-popover-body" data-test="run-error-full">{{ record.error_message }}</div>
              </template>
              <button
                type="button"
                class="error-summary-btn"
                :title="record.error_message"
                :aria-label="record.error_message"
                data-test="run-error-trigger"
              >
                <span class="error-summary">{{ record.error_message }}</span>
              </button>
            </a-popover>
            <span v-else class="muted-text">-</span>
          </template>
          <template v-else-if="column.key === 'created_at'">
            <a-tooltip
              v-if="timeLines(record.created_at)"
              :title="timeLines(record.created_at)!.full"
              :trigger="['hover', 'focus']"
            >
              <div
                class="time-cell"
                tabindex="0"
                :aria-label="timeLines(record.created_at)!.full"
                data-test="run-created-at"
              >
                <span class="time-date">{{ timeLines(record.created_at)!.date }}</span>
                <span class="time-clock">{{ timeLines(record.created_at)!.time }}</span>
              </div>
            </a-tooltip>
            <span v-else class="muted-text">-</span>
          </template>
          <template v-else-if="column.key === 'action'">
            <div class="action-cell">
              <a-button
                type="link"
                size="small"
                class="action-detail-btn"
                data-test="run-view-detail"
                @click="router.push(`/runs/${record.id}`)"
              >
                {{ t('common.view_detail') }}
              </a-button>
              <a-dropdown
                v-if="canDeleteRecord(record) || Boolean(rawCaseCode(record))"
                :trigger="['click']"
                placement="bottomRight"
                overlay-class-name="atp-compact-dropdown"
              >
                <a-button
                  type="text"
                  size="small"
                  class="run-more-btn"
                  :aria-label="t('common.more')"
                  :title="t('common.more')"
                  :loading="deletingRunId === record.id"
                  data-test="run-more-btn"
                >
                  <MoreOutlined />
                </a-button>
                <template #overlay>
                  <a-menu>
                    <a-menu-item
                      v-if="rawCaseCode(record)"
                      key="copy-case-code"
                      data-test="run-copy-case-code-menu-item"
                      @click="copyFullCaseCode(record)"
                    >
                      {{ isEnglish ? 'Copy full code' : '复制完整编号' }}
                    </a-menu-item>
                    <a-menu-item
                      v-if="canDeleteRecord(record)"
                      key="delete"
                      danger
                      data-test="run-delete-menu-item"
                      @click="confirmDeleteRun(record as RunListItem)"
                    >
                      {{ t('common.delete') }}
                    </a-menu-item>
                  </a-menu>
                </template>
              </a-dropdown>
            </div>
          </template>
        </template>
      </a-table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, reactive, watch, onMounted, onBeforeUnmount } from 'vue'
import { MoreOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { formatShortCaseCode, splitDateTimeLines } from '@/utils/caseCodeDisplay'
import { message, Modal } from 'ant-design-vue'
import { runApi, type RunListItem } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { projectIdFromQuery } from '@/utils/projectContext'
const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const isEnglish = computed(() => locale.value?.startsWith('en') ?? false)
const auth = useAuthStore()
const runs = ref<RunListItem[]>([])
const routeProjectId = computed(() => projectIdFromQuery(route.query.project_id))
const loading = ref(false)
const deletingRunId = ref<number | null>(null)
const selectedRunIds = ref<number[]>([])
const exportingZip = ref(false)
const tableWrapRef = ref<HTMLElement | null>(null)
const containerWidth = ref<number | null>(null)
let resizeObserver: ResizeObserver | null = null
let requestSerial = 0

const TABLE_SCROLL_X = 940
const FIXED_COLUMNS_WIDTH = 752 // selection(~48) + id(64) + status(92) + env(112) + duration(82) + error(134) + time(108) + action(112)

const shouldFixActionColumn = computed(
  () => containerWidth.value !== null && containerWidth.value > 680 && containerWidth.value < TABLE_SCROLL_X,
)

const caseColumnInnerWidth = computed(() => {
  const effectiveContainer = containerWidth.value ?? 1080
  const caseColWidth = Math.max(156, effectiveContainer - FIXED_COLUMNS_WIDTH)
  return Math.max(136, caseColWidth - 20)
})

const caseNameMaxUnits = computed(() => {
  const charsPerLine = caseColumnInnerWidth.value / 13
  return Math.max(18, Math.floor(charsPerLine * 1.7))
})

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
  ['pending', 'running', 'passed', 'failed', 'error', 'skipped', 'cancelled', 'stopped'].map((value) => ({
    label: statusLabel(value),
    value,
  })),
)

const columns = computed(() => [
  { title: t('run.columns.id'), dataIndex: 'id', key: 'id', width: 64 },
  { title: t('case.columns.case'), key: 'case_id' },
  { title: t('run.columns.status'), key: 'status', width: 92 },
  { title: t('run.columns.environment'), dataIndex: 'environment', key: 'environment', width: 112, ellipsis: true },
  { title: t('run.labels.duration'), dataIndex: 'duration_ms', key: 'duration_ms', width: 82 },
  { title: t('run.columns.error_message'), dataIndex: 'error_message', key: 'error_message', width: 134 },
  { title: t('run.columns.created_at'), dataIndex: 'created_at', key: 'created_at', width: 108 },
  {
    title: t('run.columns.action'),
    key: 'action',
    width: 112,
    ...(shouldFixActionColumn.value ? { fixed: 'right' as const } : {}),
  },
])

const filteredRuns = computed(() => {
  const needle = keyword.value.trim().toLowerCase()
  return runs.value.filter((run) => {
    if (statusFilter.value && normalizedStatusKey(run.status) !== statusFilter.value) return false
    if (!needle) return true
    const caseName = run.case_name ?? run.case?.name ?? ''
    const caseCode = run.case_code ?? run.case?.case_code ?? ''
    return [
      String(run.id),
      String(run.case_id),
      caseName,
      caseCode,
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

function charVisualUnits(ch: string): number {
  const code = ch.codePointAt(0) ?? 0
  return code <= 0x00ff ? 0.58 : 1
}

function truncateMiddle(text: string, maxUnits: number): string {
  const chars = Array.from(text)
  let total = 0
  for (const ch of chars) total += charVisualUnits(ch)
  if (total <= maxUnits || maxUnits < 10) return text

  const ellipsisUnits = 0.8
  const tailBudget = Math.max(6, Math.floor((maxUnits - ellipsisUnits) * 0.38))
  const headBudget = Math.max(6, maxUnits - ellipsisUnits - tailBudget)

  let head = ''
  let headUsed = 0
  let headIdx = 0
  while (headIdx < chars.length) {
    const u = charVisualUnits(chars[headIdx]!)
    if (headUsed + u > headBudget) break
    head += chars[headIdx]
    headUsed += u
    headIdx += 1
  }

  let tail = ''
  let tailUsed = 0
  let tailIdx = chars.length - 1
  while (tailIdx > headIdx) {
    const u = charVisualUnits(chars[tailIdx]!)
    if (tailUsed + u > tailBudget) break
    tail = chars[tailIdx] + tail
    tailUsed += u
    tailIdx -= 1
  }

  if (!tail) return text
  return `${head.trimEnd()}…${tail.trimStart()}`
}

interface CaseSubMetaPart {
  key: 'project' | 'code' | 'caseId'
  text: string
  className: string
  dataTest: string
}

function rawCaseName(record: Partial<RunListItem>): string {
  return record.case_name?.trim() || record.case?.name?.trim() || ''
}

function rawCaseCode(record: Partial<RunListItem>): string {
  return record.case_code?.trim() || record.case?.case_code?.trim() || ''
}

function caseDisplayName(record: Partial<RunListItem>) {
  const name = rawCaseName(record)
  if (name) return name
  const code = rawCaseCode(record)
  if (code) return code
  if (record.case_id != null && String(record.case_id).trim() !== '') {
    return `#${String(record.case_id).trim()}`
  }
  return record.id != null ? `#${record.id}` : '—'
}

function formattedCaseName(record: Partial<RunListItem>) {
  return truncateMiddle(caseDisplayName(record), caseNameMaxUnits.value)
}

function caseSubMeta(record: Partial<RunListItem>): { parts: CaseSubMetaPart[]; fullText: string } {
  const name = rawCaseName(record)
  const code = rawCaseCode(record)
  const shortCode = formatShortCaseCode(code)
  const projectName = routeProjectId.value == null ? (record.project_name?.trim() || '') : ''
  const hasCaseId = record.case_id != null && String(record.case_id).trim() !== ''
  const caseIdLabel = hasCaseId ? `${isEnglish.value ? 'Case' : '用例'} #${record.case_id}` : ''

  const parts: CaseSubMetaPart[] = []
  const fullParts: string[] = []

  if (projectName) {
    parts.push({
      key: 'project',
      text: projectName,
      className: 'case-meta-project',
      dataTest: 'run-case-project',
    })
    fullParts.push(projectName)
  }

  if (name && shortCode) {
    parts.push({
      key: 'code',
      text: shortCode,
      className: 'case-meta-code',
      dataTest: 'run-case-code',
    })
    fullParts.push(code)
  } else if (!name && code) {
    fullParts.push(code)
  }

  if ((name || code) && caseIdLabel) {
    parts.push({
      key: 'caseId',
      text: caseIdLabel,
      className: 'case-meta-id',
      dataTest: 'run-case-id',
    })
    fullParts.push(caseIdLabel)
  }

  return {
    parts,
    fullText: fullParts.join(' · '),
  }
}

function fallbackCopyToClipboard(text: string): boolean {
  if (typeof document === 'undefined' || !document.body) return false
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  textarea.style.left = '-9999px'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  try {
    textarea.focus()
    textarea.select()
    return typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(textarea)
  }
}

async function copyFullCaseCode(record: Partial<RunListItem>) {
  const fullCode = rawCaseCode(record)
  if (!fullCode) return
  const successText = isEnglish.value ? `Copied full code: ${fullCode}` : `已复制完整编号：${fullCode}`
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(fullCode)
      message.success(successText)
      return
    } catch {
      // Fall back to execCommand on non-HTTPS or restricted clipboard contexts
    }
  }
  if (fallbackCopyToClipboard(fullCode)) {
    message.success(successText)
    return
  }
  message.error(t('common.action_failed'))
}

function canDeleteRecord(record: Partial<RunListItem>) {
  return canDeleteRun.value && record.status !== 'running' && record.status !== 'pending'
}

const KNOWN_RUN_STATUSES = new Set(['pending', 'running', 'passed', 'failed', 'error', 'skipped', 'cancelled', 'stopped'])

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
  const fallbackMap: Record<string, string> = isEnglish.value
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

function timeLines(value?: string | null) {
  return splitDateTimeLines(value)
}

async function loadRuns() {
  const serial = ++requestSerial
  loading.value = true
  try {
    const res = await runApi.list({
      case_id: caseId.value ?? undefined,
      project_id: routeProjectId.value,
      page: pagination.current,
      page_size: pagination.pageSize,
    })
    if (serial !== requestSerial) return
    runs.value = res.items
    pagination.total = res.total
  } catch (error) {
    if (serial !== requestSerial) return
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
    if (serial === requestSerial) {
      loading.value = false
    }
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

function confirmDeleteRun(record: RunListItem) {
  Modal.confirm({
    title: t('common.confirm_delete'),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okType: 'danger',
    onOk: () => handleDeleteRun(record.id),
  })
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

watch(routeProjectId, () => {
  pagination.current = 1
  selectedRunIds.value = []
  void loadRuns()
})

onMounted(() => {
  const el = tableWrapRef.value
  if (el) {
    if (el.clientWidth > 0) {
      containerWidth.value = el.clientWidth
    }
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver((entries) => {
        const width = entries[0]?.contentRect.width
        if (typeof width === 'number' && width > 0) {
          containerWidth.value = width
        }
      })
      resizeObserver.observe(el)
    }
  }
  void loadRuns()
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})
</script>

<style scoped>
.run-table-wrap {
  min-width: 0;
}
.case-cell {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.case-name {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  font-weight: 500;
  color: var(--c-text);
  line-height: 1.4;
  overflow-wrap: anywhere;
  word-break: break-word;
  border-radius: var(--radius-xs);
}
.case-name:focus-visible,
.case-meta-sub:focus-visible,
.time-cell:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}
.case-meta-sub {
  display: flex;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.4;
  color: var(--c-text-tertiary);
  overflow: hidden;
  white-space: nowrap;
  border-radius: var(--radius-xs);
}
.case-meta-project {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case-meta-sep {
  flex: 0 0 auto;
  white-space: pre;
}
.case-meta-code,
.case-meta-id {
  flex: 0 0 auto;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.env-cell {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.duration-cell {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.error-summary-btn {
  display: block;
  width: 100%;
  max-width: 100%;
  padding: 0;
  border: none;
  background: transparent;
  text-align: left;
  cursor: pointer;
  font: inherit;
  border-radius: var(--radius-xs);
}
.error-summary {
  display: block;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  color: var(--c-error);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.error-popover-body {
  max-width: 420px;
  max-height: 240px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.5;
  color: var(--c-text);
}
.time-cell {
  display: inline-flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  max-width: 100%;
  font-variant-numeric: tabular-nums;
  line-height: 1.35;
  border-radius: var(--radius-xs);
}
.time-date,
.time-clock {
  display: block;
  max-width: 100%;
  white-space: nowrap;
}
.time-date {
  color: var(--c-text);
  font-size: 13px;
}
.time-clock {
  color: var(--c-text-secondary);
  font-size: 12px;
}
.action-cell {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  white-space: nowrap;
}
.action-detail-btn {
  padding-inline: 2px;
  font-size: 13px;
}
.run-more-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding-inline: 4px;
  color: var(--c-text-secondary);
}
.run-more-btn:hover,
.run-more-btn:focus-visible {
  color: var(--c-text);
}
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
