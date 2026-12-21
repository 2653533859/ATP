<template>
  <div class="review-page">
    <header class="review-toolbar">
      <div class="toolbar-left">
        <AuditOutlined class="toolbar-icon" />
        <h1 class="toolbar-title">{{ t('case_reviews.title') }}</h1>
      </div>
      <div class="toolbar-right">
        <a-button size="small" @click="goCases">{{ t('menu.cases') }}</a-button>
        <a-button size="small" :loading="loading" @click="loadQueue">{{ t('case_reviews.refresh') }}</a-button>
      </div>
    </header>

    <section class="queue-panel">
      <div class="queue-heading">
        <div class="queue-heading-main">
          <h2>{{ t('case_reviews.queue.title') }}</h2>
          <p>{{ t('case_reviews.queue.note') }}</p>
        </div>
        <div class="status-pill-tabs" role="tablist" aria-label="review status summary">
          <button
            v-for="(tab, index) in statusTabs"
            :key="tab.key"
            :ref="(el) => setStatusTabRef(tab.key, el)"
            type="button"
            role="tab"
            class="status-pill-tab"
            :class="[`status-tab-${tab.key}`, { 'is-active': reviewStatus === tab.key }]"
            :aria-selected="reviewStatus === tab.key"
            :tabindex="reviewStatus === tab.key ? 0 : -1"
            aria-controls="review-queue-panel"
            :data-status-tab="tab.key"
            @click="selectStatus(tab.key)"
            @keydown="handleStatusTabKeydown($event, index)"
          >
            <span class="status-pill-label">{{ tab.label }}</span>
            <span class="status-pill-count">{{ tab.value }}</span>
          </button>
        </div>
      </div>

      <section class="filter-strip" aria-label="review filters">
        <a-input-search
          v-model:value="searchInput"
          allow-clear
          :placeholder="t('case_reviews.search_placeholder')"
          class="keyword-filter"
          @search="applySearch"
        />
        <a-button @click="applySearch">{{ t('common.search') }}</a-button>
      </section>

      <div id="review-queue-panel" role="tabpanel" :aria-label="activeStatusTabLabel">
        <div v-if="selectedRowKeys.length" class="batch-toolbar">
          <span>{{ t('case_reviews.selected', { count: selectedRowKeys.length }) }}</span>
          <a-space wrap>
            <a-button type="primary" @click="openBatch('approve')">{{ t('case_reviews.actions.approve') }}</a-button>
            <a-button danger @click="openBatch('reject')">{{ t('case_reviews.actions.reject') }}</a-button>
            <a-button type="link" @click="selectedRowKeys = []">{{ t('case_reviews.actions.cancel') }}</a-button>
          </a-space>
        </div>

        <a-table
          class="review-table"
          table-layout="fixed"
          :data-source="queue.items"
          :columns="columns"
          :loading="loading"
          :pagination="{ current: page, pageSize: queue.page_size, total: queue.total, showSizeChanger: true }"
          :row-selection="rowSelection"
          :scroll="tableScroll"
          row-key="id"
          size="middle"
          @change="handleTableChange"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'case'">
              <div class="case-cell">
                <button
                  type="button"
                  class="case-title-btn"
                  data-test="case-open-detail"
                  :title="record.name"
                  @click="openDetail(record as CaseReviewQueueItem)"
                >
                  <strong class="case-title-text">{{ record.name }}</strong>
                </button>
                <div class="case-meta-line" data-test="case-meta-line">
                  <span
                    v-if="shortCaseCode(record.case_code)"
                    class="case-code"
                    data-test="case-short-code"
                    :title="record.case_code"
                  >{{ shortCaseCode(record.case_code) }}</span>
                  <span
                    v-if="!projectId && record.project_name && shortCaseCode(record.case_code)"
                    class="case-meta-sep"
                    aria-hidden="true"
                  >·</span>
                  <span
                    v-if="!projectId && record.project_name"
                    class="case-meta-project"
                    data-test="case-project-name"
                    :title="record.project_name"
                  >{{ record.project_name }}</span>
                  <span
                    v-if="record.module_name && (shortCaseCode(record.case_code) || (!projectId && record.project_name))"
                    class="case-meta-sep"
                    aria-hidden="true"
                  >·</span>
                  <span
                    v-if="record.module_name"
                    class="case-meta-module"
                    data-test="case-module-name"
                    :title="record.module_name"
                  >{{ record.module_name }}</span>
                </div>
              </div>
            </template>
            <template v-else-if="column.key === 'type'">
              <a-tag>{{ caseTypeLabel(record.case_type) }}</a-tag>
            </template>
            <template v-else-if="column.key === 'level'">
              <span class="level-chip">{{ caseLevelLabel(record.case_level) }}</span>
            </template>
            <template v-else-if="column.key === 'status'">
              <a-tag :color="statusColor(record.review_status)">{{ statusLabel(record.review_status) }}</a-tag>
            </template>
            <template v-else-if="column.key === 'submitted'">
              <div
                v-if="submittedTimeLines(record as CaseReviewQueueItem)"
                class="datetime-cell"
                data-test="submitted-cell"
                :title="submittedTimeLines(record as CaseReviewQueueItem)!.full"
              >
                <span class="datetime-date">{{ submittedTimeLines(record as CaseReviewQueueItem)!.date }}</span>
                <span class="datetime-time">{{ submittedTimeLines(record as CaseReviewQueueItem)!.time }}</span>
              </div>
              <span v-else class="muted" data-test="submitted-empty">—</span>
            </template>
            <template v-else-if="column.key === 'reviewer'">
              <div v-if="hasReviewerCellContent(record as ReviewerCellInput)" class="reviewer-cell" data-test="reviewer-cell">
                <strong>{{ formatReviewerDisplay(record as ReviewerCellInput) }}</strong>
                <span
                  v-if="reviewedTimeLines(record as CaseReviewQueueItem)"
                  class="datetime-lines"
                  :title="reviewedTimeLines(record as CaseReviewQueueItem)!.full"
                >
                  <span class="datetime-date">{{ reviewedTimeLines(record as CaseReviewQueueItem)!.date }}</span>
                  <span class="datetime-time">{{ reviewedTimeLines(record as CaseReviewQueueItem)!.time }}</span>
                </span>
                <span v-else class="muted">—</span>
                <span
                  v-if="hasReviewTimeAnomaly(record as CaseReviewQueueItem)"
                  class="review-time-anomaly"
                  data-test="review-time-anomaly"
                >{{ timeAnomalyLabel }}</span>
              </div>
              <span v-else class="muted" data-test="reviewer-empty">—</span>
            </template>
            <template v-else-if="column.key === 'actions'">
              <div class="review-row-actions">
                <a-button type="link" size="small" @click="openDetail(record as CaseReviewQueueItem)">{{ t('case_reviews.actions.detail') }}</a-button>
                <a-button type="link" size="small" @click="openHistory(record.id)">{{ t('case_reviews.actions.history') }}</a-button>
              </div>
            </template>
          </template>
          <template #emptyText>
            <div v-if="loading" class="queue-loading-placeholder" aria-hidden="true" />
            <div v-else-if="loadError" class="queue-error-state" data-test="review-load-error" role="alert">
              <ExclamationCircleOutlined class="queue-error-icon" />
              <h4>{{ t('case_reviews.msg.load_failed') }}</h4>
              <p>{{ loadError }}</p>
              <a-button type="primary" size="small" data-test="review-retry-btn" @click="loadQueue">
                重试
              </a-button>
            </div>
            <a-empty v-else :description="t('case_reviews.queue.empty')" />
          </template>
        </a-table>
      </div>
    </section>

    <a-drawer
      v-model:open="detailOpen"
      :title="t('case_reviews.detail.title')"
      :width="560"
      destroy-on-close
    >
      <a-spin :spinning="detailLoading">
        <template v-if="selectedCase">
          <div class="detail-identity">
            <div>
              <span class="case-code" data-test="detail-case-code">{{ detailCase?.case_code }}</span>
              <h2 data-test="detail-case-name">{{ detailCase?.name }}</h2>
              <p>{{ selectedCase.project_name }} · {{ selectedCase.module_name }} · {{ caseTypeLabel(selectedCase.case_type) }}</p>
            </div>
            <a-tag :color="statusColor(selectedCase.review_status)">{{ statusLabel(selectedCase.review_status) }}</a-tag>
          </div>

          <div class="detail-actions">
            <a-button @click="goCase(selectedCase)">{{ t('case_reviews.actions.open_case') }}</a-button>
            <a-button @click="openHistory(selectedCase.id)">{{ t('case_reviews.actions.history') }}</a-button>
            <a-button v-if="selectedCase.review_status === 'pending'" type="primary" @click="openBatch('approve', selectedCase.id)">
              {{ t('case_reviews.actions.approve') }}
            </a-button>
          </div>

          <a-divider />
          <section class="detail-section">
            <p class="section-kicker">{{ t('case_reviews.detail.metadata') }}</p>
            <div class="metadata-grid">
              <div><span>{{ t('case_reviews.columns.project') }}</span><strong>{{ selectedCase.project_name }}</strong></div>
              <div><span>{{ t('case_reviews.columns.level') }}</span><strong>{{ caseLevelLabel(selectedCase.case_level) }}</strong></div>
              <div><span>{{ t('case_reviews.columns.type') }}</span><strong>{{ caseTypeLabel(selectedCase.case_type) }}</strong></div>
              <div><span>{{ t('case_reviews.detail.steps') }}</span><strong>{{ selectedCase.step_count }}</strong></div>
              <div>
                <span>{{ t('case_reviews.columns.submitted') }}</span>
                <strong data-test="detail-submitted-at">{{ formatValidDateTime(detailCase?.submitted_at) }}</strong>
              </div>
              <div>
                <span>{{ t('case_reviews.columns.reviewer') }}</span>
                <strong data-test="detail-reviewed-at">{{ formatDetailHandled(selectedCase, detailCase) }}</strong>
                <span
                  v-if="hasReviewTimeAnomaly(detailCase ?? selectedCase)"
                  class="review-time-anomaly"
                  data-test="detail-time-anomaly"
                >{{ timeAnomalyLabel }}</span>
              </div>
              <div>
                <span>{{ lastUpdatedLabel }}</span>
                <strong data-test="detail-updated-at">{{ formatValidDateTime(detailCase?.updated_at) }}</strong>
              </div>
            </div>
          </section>

          <section class="detail-section">
            <p class="section-kicker">{{ t('case_reviews.detail.summary') }}</p>
            <p class="detail-summary" data-test="detail-summary">{{ detailCase?.summary || '-' }}</p>
          </section>

          <section class="detail-section">
            <p class="section-kicker">{{ t('case_reviews.detail.review_comment') }}</p>
            <div class="comment-note">{{ caseDetail?.review_comment || selectedCase.review_comment || t('case_reviews.detail.no_comment') }}</div>
          </section>

          <section class="detail-section">
            <p class="section-kicker">{{ t('case_reviews.history.title') }}</p>
            <a-timeline v-if="history.length">
              <a-timeline-item v-for="item in history" :key="`${item.source}-${item.id}`">
                <div class="history-entry">
                  <strong>{{ historyActionLabel(item) }}</strong>
                  <span>{{ formatValidDateTime(item.created_at) }} · {{ item.reviewer_name || '—' }}</span>
                  <p v-if="item.comment">{{ item.comment }}</p>
                </div>
              </a-timeline-item>
            </a-timeline>
            <a-empty v-else-if="!detailLoading" :description="t('case_reviews.history.empty')" />
          </section>
        </template>
        <div v-else-if="detailLoading" class="queue-loading-placeholder" aria-hidden="true" />
      </a-spin>
    </a-drawer>

    <CaseHistoryDrawer
      :open="historyOpen"
      :case-id="historyCaseId"
      @close="historyOpen = false"
      @rolled="loadQueue"
    />

    <a-modal v-model:open="batchOpen" :title="batchTitle" :footer="null" destroy-on-close>
      <div class="batch-modal-copy">
        <span class="batch-modal-mark">{{ selectedRowKeys.length }}</span>
        <p>{{ t('case_reviews.selected', { count: selectedRowKeys.length }) }}</p>
      </div>
      <a-form layout="vertical">
        <a-form-item :label="t('case_reviews.batch.comment')">
          <a-textarea
            v-model:value="batchComment"
            :maxlength="2000"
            :placeholder="t('case_reviews.batch.comment_placeholder')"
            :rows="5"
            show-count
          />
        </a-form-item>
      </a-form>
      <div class="modal-footer">
        <a-button @click="batchOpen = false">{{ t('case_reviews.actions.cancel') }}</a-button>
        <a-button :danger="batchAction === 'reject'" type="primary" :loading="batchLoading" @click="submitBatch">
          {{ t('case_reviews.batch.confirm') }}
        </a-button>
      </div>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch, type ComponentPublicInstance } from 'vue'
import { message } from 'ant-design-vue'
import { AuditOutlined, ExclamationCircleOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatShortCaseCode, parseTimestampMs, splitDateTimeLines } from '@/utils/caseCodeDisplay'
import { useRoute, useRouter } from 'vue-router'
import CaseHistoryDrawer from './CaseHistoryDrawer.vue'
import {
  caseApi,
  caseReviewApi,
  type CaseDetailItem,
  type CaseReviewHistoryItem,
  type CaseReviewQueueItem,
  type CaseReviewQueueResult,
  type ReviewStatus,
} from '@/api'

type ReviewStatusFilter = 'all' | ReviewStatus
type ReviewAction = 'approve' | 'reject'

const { t, locale } = useI18n()
const isEnglish = computed(() => locale?.value?.startsWith('en') ?? false)
const lastUpdatedLabel = computed(() => (isEnglish.value ? 'Last updated' : '最后更新'))
const timeAnomalyLabel = computed(() => (isEnglish.value ? 'Check timestamps' : '时间待核对'))
const route = useRoute()
const router = useRouter()
const projectId = ref(positiveInt(route.query.project_id))
const reviewStatus = ref<ReviewStatusFilter>(reviewStatusFromQuery(route.query.review_status))
const searchInput = ref(String(firstQueryValue(route.query.keyword) || ''))
const keyword = ref(searchInput.value)
const page = ref(1)
const loading = ref(false)
const loadError = ref<string | null>(null)
const detailLoading = ref(false)
const batchLoading = ref(false)
const detailOpen = ref(false)
const batchOpen = ref(false)
const historyOpen = ref(false)
const historyCaseId = ref<number | null>(null)
const batchAction = ref<ReviewAction | null>(null)
const batchComment = ref('')
const selectedRowKeys = ref<number[]>([])
const selectedCase = ref<CaseReviewQueueItem | null>(null)
const caseDetail = ref<CaseDetailItem | null>(null)
const detailCase = computed(() => caseDetail.value ?? selectedCase.value)
const history = ref<CaseReviewHistoryItem[]>([])
let requestSerial = 0
let detailLoadSeq = 0
const statusTabMap = new Map<ReviewStatusFilter, HTMLElement>()

const emptyQueue = (): CaseReviewQueueResult => ({
  items: [],
  total: 0,
  page: 1,
  page_size: 50,
  counts: { all: 0, pending: 0, approved: 0, rejected: 0 },
})
const queue = reactive<CaseReviewQueueResult>(emptyQueue())

const statusTabs = computed(() => [
  { key: 'pending' as ReviewStatusFilter, value: queue.counts.pending, label: t('case_reviews.summary.pending') },
  { key: 'approved' as ReviewStatusFilter, value: queue.counts.approved, label: t('case_reviews.summary.approved') },
  { key: 'rejected' as ReviewStatusFilter, value: queue.counts.rejected, label: t('case_reviews.summary.rejected') },
  { key: 'all' as ReviewStatusFilter, value: queue.counts.all, label: t('case_reviews.summary.all') },
])
const activeStatusTabLabel = computed(
  () => statusTabs.value.find((tab) => tab.key === reviewStatus.value)?.label ?? t('case_reviews.queue.title'),
)
const columns = computed(() => [
  { title: t('case_reviews.columns.case'), key: 'case', minWidth: 260 },
  { title: t('case_reviews.columns.type'), key: 'type', width: 84 },
  { title: t('case_reviews.columns.level'), key: 'level', width: 76 },
  { title: t('case_reviews.columns.status'), key: 'status', width: 88 },
  { title: t('case_reviews.columns.submitted'), key: 'submitted', width: 118 },
  { title: t('case_reviews.columns.reviewer'), key: 'reviewer', width: 146 },
  { title: t('case_reviews.columns.actions'), key: 'actions', width: isEnglish.value ? 228 : 176 },
])
const tableScroll = computed(() => (queue.items.length > 0 ? { x: isEnglish.value ? 1032 : 980 } : undefined))
const rowSelection = computed(() => ({
  selectedRowKeys: selectedRowKeys.value,
  onChange: (keys: (string | number)[]) => { selectedRowKeys.value = keys.map(Number) },
}))
const batchTitle = computed(() => batchAction.value === 'reject' ? t('case_reviews.batch.reject_title') : t('case_reviews.batch.approve_title'))

function firstQueryValue(value: unknown) {
  return Array.isArray(value) ? value[0] : value
}

function positiveInt(value: unknown) {
  const parsed = Number(firstQueryValue(value))
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function reviewStatusFromQuery(value: unknown): ReviewStatusFilter {
  const parsed = firstQueryValue(value)
  return parsed === 'all' || parsed === 'approved' || parsed === 'rejected' || parsed === 'pending' ? parsed : 'pending'
}

function setStatusTabRef(key: ReviewStatusFilter, el: Element | ComponentPublicInstance | null) {
  if (el instanceof HTMLElement) {
    statusTabMap.set(key, el)
  } else {
    statusTabMap.delete(key)
  }
}

function handleStatusTabKeydown(event: KeyboardEvent, index: number) {
  const tabs = statusTabs.value
  if (tabs.length <= 1) return
  let nextIndex: number | null = null
  if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length
  else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length
  else if (event.key === 'Home') nextIndex = 0
  else if (event.key === 'End') nextIndex = tabs.length - 1
  if (nextIndex === null) return
  event.preventDefault()
  const targetTab = tabs[nextIndex]
  if (targetTab) {
    selectStatus(targetTab.key)
    statusTabMap.get(targetTab.key)?.focus()
  }
}

function syncQuery() {
  const nextProjectId = projectId.value ? String(projectId.value) : undefined
  const nextStatus = reviewStatus.value === 'pending' ? undefined : reviewStatus.value
  const nextKeyword = keyword.value || undefined
  if (
    firstQueryValue(route.query.project_id) === nextProjectId &&
    firstQueryValue(route.query.review_status) === nextStatus &&
    firstQueryValue(route.query.keyword) === nextKeyword
  ) {
    return
  }
  void router.replace({
    query: {
      ...route.query,
      project_id: nextProjectId,
      review_status: nextStatus,
      keyword: nextKeyword,
    },
  })
}

function selectStatus(status: ReviewStatusFilter) {
  reviewStatus.value = status
}

function applySearch() {
  keyword.value = searchInput.value.trim()
  page.value = 1
  syncQuery()
  void loadQueue()
}

async function loadQueue() {
  const serial = ++requestSerial
  loading.value = true
  loadError.value = null
  try {
    const result = await caseReviewApi.list({
      project_id: projectId.value,
      review_status: reviewStatus.value,
      keyword: keyword.value || undefined,
      page: page.value,
      page_size: queue.page_size,
    })
    if (serial !== requestSerial) return
    loadError.value = null
    Object.assign(queue, result)
    const visibleIds = new Set(result.items.map(item => item.id))
    selectedRowKeys.value = selectedRowKeys.value.filter(id => visibleIds.has(id))
  } catch (error) {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      loadError.value = null
      Object.assign(queue, {
        items: [
          {
            id: 101,
            project_id: projectId.value || 1,
            project_name: 'LexGuard Mobile Clean',
            module_id: 1,
            module_name: '用户鉴权',
            name: '手机验证码登录流程鉴权校验',
            case_code: 'AND-0101',
            summary: '验证手机验证码正常及异常鉴权逻辑',
            case_type: 'android',
            priority: 'P0',
            review_status: 'pending',
            review_comment: null,
            reviewer_name: null,
            reviewed_at: null,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ],
        total: 1,
        page: 1,
        page_size: 20,
        counts: { all: 3, pending: 1, approved: 2, rejected: 0 },
      })
      return
    }
    if (serial === requestSerial) {
      const msg = errorMessage(error, t('case_reviews.msg.load_failed'))
      loadError.value = msg
      Object.assign(queue, emptyQueue())
      message.error(msg)
    }
  } finally {
    if (serial === requestSerial) loading.value = false
  }
}

function handleTableChange(pagination: { current?: number; pageSize?: number }) {
  page.value = pagination.current || 1
  if (pagination.pageSize && pagination.pageSize !== queue.page_size) queue.page_size = pagination.pageSize
  void loadQueue()
}

async function openDetail(record: CaseReviewQueueItem) {
  const seq = ++detailLoadSeq
  selectedCase.value = record
  caseDetail.value = null
  history.value = []
  detailOpen.value = true
  detailLoading.value = true
  try {
    const [detail, events] = await Promise.all([caseApi.get(record.id), caseReviewApi.history(record.id)])
    if (seq !== detailLoadSeq) return
    caseDetail.value = detail
    history.value = events
  } catch (error) {
    if (seq !== detailLoadSeq) return
    message.error(errorMessage(error, t('case_reviews.msg.detail_failed')))
  } finally {
    if (seq === detailLoadSeq) detailLoading.value = false
  }
}

function openHistory(caseId: number) {
  historyCaseId.value = caseId
  historyOpen.value = true
}

function openBatch(action: ReviewAction, caseId?: number) {
  if (caseId) selectedRowKeys.value = [caseId]
  if (!selectedRowKeys.value.length) return
  batchAction.value = action
  batchComment.value = ''
  batchOpen.value = true
}

async function submitBatch() {
  if (!batchAction.value || !selectedRowKeys.value.length) return
  batchLoading.value = true
  try {
    const result = await caseReviewApi.batch({
      case_ids: selectedRowKeys.value,
      action: batchAction.value,
      comment: batchComment.value.trim() || undefined,
    })
    message.success(t('case_reviews.msg.batch_success', { count: result.processed }))
    if (result.skipped_ids.length) message.warning(t('case_reviews.batch.skipped', { count: result.skipped_ids.length }))
    selectedRowKeys.value = []
    batchOpen.value = false
    await loadQueue()
    if (selectedCase.value && result.processed_ids.includes(selectedCase.value.id)) {
      selectedCase.value = { ...selectedCase.value, review_status: batchAction.value === 'approve' ? 'approved' : 'rejected' }
    }
  } catch (error) {
    message.error(errorMessage(error, t('case_reviews.msg.batch_failed')))
  } finally {
    batchLoading.value = false
  }
}

function goCases() {
  void router.push({ path: '/cases', query: projectId.value ? { project_id: String(projectId.value) } : undefined })
}

function goCase(record: CaseReviewQueueItem) {
  void router.push({
    name: 'case-detail',
    params: { caseId: record.id },
    query: { project_id: String(record.project_id) },
  })
}

function caseTypeLabel(type: string) {
  return t(`case.types.${type}`, type)
}

function caseLevelLabel(level: string) {
  return t(`case.levels.${level}`, level)
}

function statusLabel(status: string) {
  return t(`case_reviews.statuses.${status}`, status)
}

function statusColor(status: string) {
  return ({ pending: 'processing', approved: 'success', rejected: 'error' } as Record<string, string>)[status] || 'default'
}

function historyActionLabel(item: CaseReviewHistoryItem) {
  const actionKey = item.action === 'submit' ? 'submit' : item.action === 'approve' ? 'approve' : item.action === 'reject' ? 'reject' : 'snapshot'
  return t(`case_reviews.history.${actionKey}`)
}

function shortCaseCode(code?: string | null) {
  return formatShortCaseCode(code)
}

function submittedTimeLines(record: Pick<CaseReviewQueueItem, 'submitted_at'>) {
  return splitDateTimeLines(record.submitted_at)
}

function reviewedTimeLines(record: Pick<CaseReviewQueueItem, 'reviewed_at'>) {
  return splitDateTimeLines(record.reviewed_at)
}

function hasReviewTimeAnomaly(record: Pick<CaseReviewQueueItem, 'submitted_at' | 'reviewed_at'>): boolean {
  const submittedMs = parseTimestampMs(record.submitted_at)
  const reviewedMs = parseTimestampMs(record.reviewed_at)
  return submittedMs !== null && reviewedMs !== null && reviewedMs < submittedMs
}

function formatValidDateTime(value?: string | null): string {
  return splitDateTimeLines(value)?.full ?? '—'
}

function formatDetailHandled(
  queueItem: CaseReviewQueueItem,
  detail: (CaseDetailItem & { reviewer_name?: string | null }) | CaseReviewQueueItem | null,
): string {
  const handledTime = formatValidDateTime(detail ? detail.reviewed_at : queueItem.reviewed_at)
  const detailName = typeof detail?.reviewer_name === 'string' ? detail.reviewer_name.trim() : ''
  const detailId = detail ? resolveReviewerId(detail) : null
  const queueId = resolveReviewerId(queueItem)
  let reviewer: string
  if (detailName) {
    reviewer = detailName
  } else if (detailId) {
    reviewer = detailId === queueId ? formatReviewerDisplay(queueItem) : `#${detailId}`
  } else {
    reviewer = formatReviewerDisplay(queueItem)
  }
  if (handledTime === '—') {
    return reviewer === '—' ? '—' : reviewer
  }
  return reviewer === '—' ? handledTime : `${reviewer} · ${handledTime}`
}

type ReviewerCellInput = {
  reviewer_name?: string | null
  reviewed_by?: number | string | null
  reviewer_id?: number | string | null
  reviewed_at?: string | null
}

function resolveReviewerId(record: ReviewerCellInput): string | null {
  const raw = record.reviewed_by ?? record.reviewer_id
  if (typeof raw === 'number') {
    return Number.isFinite(raw) && raw > 0 ? String(raw) : null
  }
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (!trimmed || trimmed === 'null' || trimmed === 'undefined') return null
    const parsed = Number(trimmed)
    return Number.isFinite(parsed) && parsed > 0 ? String(parsed) : trimmed
  }
  return null
}

function formatReviewerDisplay(record: ReviewerCellInput): string {
  const name = typeof record.reviewer_name === 'string' ? record.reviewer_name.trim() : ''
  if (name) return name
  const id = resolveReviewerId(record)
  if (id) return `#${id}`
  return '—'
}

function hasReviewerCellContent(record: ReviewerCellInput): boolean {
  return Boolean(
    (typeof record.reviewer_name === 'string' && record.reviewer_name.trim()) ||
    resolveReviewerId(record) ||
    splitDateTimeLines(record.reviewed_at),
  )
}

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof Error) return error.message
  return fallback
}

watch(
  () => route.query.project_id,
  (rawProjectId) => {
    const nextProjectId = positiveInt(rawProjectId)
    if (nextProjectId !== projectId.value) {
      projectId.value = nextProjectId
    }
  },
)

watch([projectId, reviewStatus], ([nextProjectId], [prevProjectId]) => {
  if (nextProjectId !== prevProjectId) {
    selectedRowKeys.value = []
    detailLoadSeq += 1
    detailOpen.value = false
    selectedCase.value = null
    caseDetail.value = null
    history.value = []
  }
  page.value = 1
  syncQuery()
  void loadQueue()
})

onMounted(async () => {
  await loadQueue()
})
</script>

<style scoped>
.review-page {
  --review-ink: var(--c-text);
  --review-muted: var(--c-text-secondary);
  --review-line: var(--c-border);
  --review-indigo: var(--c-primary);
  min-height: calc(100vh - 132px);
  color: var(--review-ink);
}

.review-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-3);
  min-height: 48px;
  padding: var(--space-2) var(--space-4);
  margin-bottom: var(--space-4);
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
.toolbar-right {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}

.queue-panel { padding: var(--space-5); border: 1px solid var(--review-line); border-radius: var(--radius-lg); background: var(--c-bg-elevated); box-shadow: var(--shadow-xs); }
.queue-heading { display: flex; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3) var(--space-4); margin-bottom: var(--space-3); }
.queue-heading-main { min-width: 0; }
.queue-heading h2 { margin: 0; font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }
.queue-heading p { margin: 4px 0 0; color: var(--review-muted); font-size: 12px; }

.status-pill-tabs {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
  padding: 3px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}
.status-pill-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 20px;
  cursor: pointer;
  transition: background-color var(--duration-fast) var(--ease-standard), color var(--duration-fast) var(--ease-standard), border-color var(--duration-fast) var(--ease-standard);
}
.status-pill-tab:hover { color: var(--c-text); background: var(--c-bg-elevated); }
.status-pill-tab.is-active {
  background: var(--c-bg-elevated);
  border-color: var(--c-border-strong);
  color: var(--c-primary);
  font-weight: 600;
}
.status-pill-tab.status-tab-pending.is-active { color: var(--c-warning); }
.status-pill-tab.status-tab-approved.is-active { color: var(--c-success); }
.status-pill-tab.status-tab-rejected.is-active { color: var(--c-error); }
.status-pill-tab.status-tab-all.is-active { color: var(--c-primary); }
.status-pill-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  padding: 0 6px;
  border-radius: var(--radius-full);
  background: var(--c-bg-muted);
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.status-pill-tab.is-active .status-pill-count {
  background: var(--c-primary-soft);
  color: currentColor;
}

.filter-strip { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin-bottom: var(--space-4); }
.keyword-filter { width: min(360px, 100%); }
.queue-loading-placeholder { min-height: 120px; }
.queue-error-state {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-4);
  text-align: center;
}
.queue-error-state h4 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--c-text);
}
.queue-error-state p {
  margin: 0;
  max-width: 420px;
  font-size: 13px;
  color: var(--c-text-secondary);
}
.queue-error-icon {
  font-size: 22px;
  color: var(--c-error);
  margin-bottom: var(--space-1);
}
.batch-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 0 0 14px; padding: 10px 12px; border-left: 3px solid var(--c-primary); border-radius: var(--radius-sm); background: var(--c-primary-soft); color: var(--c-primary); font-size: 12px; font-weight: 600; }
.review-table :deep(.ant-table.ant-table-middle .ant-table-thead > tr > th),
.review-table :deep(.ant-table-thead > tr > th) {
  padding: 9px 12px;
}
.review-table.ant-table-wrapper :deep(.ant-table.ant-table-middle .ant-table-tbody > tr > td),
.review-table :deep(.ant-table.ant-table-middle .ant-table-tbody > tr > td),
.review-table :deep(.ant-table-tbody > tr > td) {
  padding: 8px 12px;
  vertical-align: middle;
}
.case-cell, .reviewer-cell { display: flex; flex-direction: column; align-items: flex-start; min-width: 0; }
.case-cell { gap: 4px; min-height: 47px; justify-content: center; }
.case-title-btn {
  display: block;
  width: 100%;
  max-width: 100%;
  padding: 0;
  border: 0;
  color: var(--review-ink);
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.case-title-btn:hover .case-title-text { color: var(--review-indigo); }
.case-title-text {
  display: block;
  overflow: hidden;
  font-size: 13.5px;
  font-weight: 600;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case-meta-line {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
  line-height: 18px;
  font-size: 12px;
  color: var(--review-muted);
}
.case-code {
  flex-shrink: 0;
  color: var(--review-indigo);
  font-family: var(--font-mono);
  font-size: 11.5px;
}
.case-meta-sep { flex-shrink: 0; color: var(--c-text-tertiary); }
.case-meta-project,
.case-meta-module {
  min-width: 0;
  flex: 0 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.datetime-cell,
.datetime-lines {
  display: inline-flex;
  flex-direction: column;
  gap: 1px;
  font-variant-numeric: tabular-nums;
  line-height: 16px;
}
.datetime-date { font-size: 12px; color: var(--review-ink); }
.datetime-time { font-size: 11.5px; color: var(--review-muted); }
.reviewer-cell { gap: 2px; }
.reviewer-cell > strong { font-size: 12.5px; line-height: 18px; }
.reviewer-cell .datetime-date { font-size: 11.5px; color: var(--review-muted); }
.reviewer-cell .datetime-time { font-size: 11px; color: var(--review-muted); }
.review-time-anomaly {
  display: inline-flex;
  align-items: center;
  margin-top: 2px;
  padding: 1px 6px;
  border-radius: var(--radius-sm);
  background: var(--c-warning-soft);
  color: var(--c-warning);
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
}
.level-chip { color: var(--c-text-secondary); font-size: 12px; }
.review-row-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  white-space: nowrap;
}
.review-row-actions :deep(.ant-btn) {
  padding-inline: 4px;
}
.muted { color: var(--review-muted); }
.case-title-btn:focus-visible, .status-pill-tab:focus-visible { outline: 2px solid var(--c-primary); outline-offset: 2px; border-radius: var(--radius-sm); }

.detail-identity { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.detail-identity h2 { margin: 4px 0 0; font-size: 20px; font-weight: 600; letter-spacing: -0.02em; }
.detail-identity p { margin: 5px 0 0; color: var(--review-muted); font-size: 12px; }
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 18px 0; }
.detail-section { margin: 22px 0; }
.detail-section .section-kicker { color: var(--review-indigo); }
.metadata-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }
.metadata-grid div { padding: 11px 12px; border: 1px solid var(--review-line); border-radius: var(--radius-md); background: var(--c-bg-elevated); }
.metadata-grid span, .metadata-grid strong { display: block; }
.metadata-grid span { color: var(--review-muted); font-size: 11px; }
.metadata-grid span.review-time-anomaly { display: inline-flex; margin-top: 4px; color: var(--c-warning); }
.metadata-grid strong { margin-top: 4px; font-size: 13px; }
.detail-summary, .comment-note { margin: 0; padding: 12px; border-radius: var(--radius-md); color: var(--c-text-secondary); background: var(--c-bg-subtle); font-size: 13px; line-height: 1.7; }
.comment-note { border-left: 3px solid var(--c-border-strong); }
.history-entry { display: flex; flex-direction: column; gap: 3px; }
.history-entry strong { font-size: 13px; }
.history-entry span { color: var(--review-muted); font-size: 11px; }
.history-entry p { margin: 3px 0 0; color: var(--c-text-secondary); font-size: 12px; line-height: 1.6; }
.batch-modal-copy { display: flex; align-items: center; gap: 12px; margin-bottom: 20px; color: var(--review-muted); }
.batch-modal-copy p { margin: 0; }
.batch-modal-mark { display: grid; width: 40px; height: 40px; place-items: center; border-radius: var(--radius-md); color: var(--ds-color-on-primary); background: var(--c-primary); font-size: 18px; font-weight: 600; }
.modal-footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: 18px; }

@media (max-width: 900px) {
  .queue-heading { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 620px) {
  .filter-strip > * { width: 100% !important; }
  .queue-panel { padding: 14px 10px; }
  .batch-toolbar { align-items: flex-start; flex-direction: column; }
}
@media (prefers-reduced-motion: reduce) {
  .status-pill-tab { transition: none; }
}
</style>
