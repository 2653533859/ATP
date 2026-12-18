<template>
  <div class="page-shell system-page audit-log-page">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('audit_logs.title') }}</h2>
      </div>
    </div>

    <a-card class="filter-card page-panel" :bordered="false">
      <a-form layout="inline" :model="filter" class="audit-filter-form">
        <a-form-item :label="t('audit_logs.filters.project_id')">
          <a-input-number v-model:value="filter.project_id" :min="1" class="audit-filter-number" allow-clear />
        </a-form-item>
        <a-form-item :label="t('audit_logs.filters.user_id')">
          <a-input-number v-model:value="filter.user_id" :min="1" class="audit-filter-number" allow-clear />
        </a-form-item>
        <a-form-item :label="t('audit_logs.filters.action')">
          <a-select
            v-model:value="filter.action"
            class="audit-filter-select"
            allow-clear
            :options="actionOptions"
          />
        </a-form-item>
        <a-form-item>
          <a-range-picker
            v-model:value="(dateRange as [Dayjs, Dayjs] | undefined)"
            :placeholder="[t('audit_logs.filters.start_time'), t('audit_logs.filters.end_time')]"
            show-time
            allow-clear
            class="audit-filter-range"
            @change="() => loadLogs(1)"
          />
        </a-form-item>
        <a-form-item class="audit-filter-actions-item">
          <div class="audit-filter-actions">
            <a-button type="primary" @click="loadLogs(1)">{{ t('common.search') }}</a-button>
            <a-button @click="onReset">{{ t('common.reset') }}</a-button>
            <a-button :loading="exporting" @click="exportLogs">
              {{ t('audit_logs.export') }}
            </a-button>
          </div>
        </a-form-item>
      </a-form>
    </a-card>

    <a-card class="table-panel" :bordered="false">
      <a-table
        :columns="columns"
        :data-source="logs"
        :loading="loading"
        :pagination="false"
        :scroll="{ x: 980 }"
        row-key="id"
        size="small"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.dataIndex === 'action'">
            <a-tag :color="actionColor(record.action)">{{ record.action }}</a-tag>
          </template>
          <template v-else-if="column.dataIndex === 'username'">
            <span class="audit-username" :title="record.username || undefined">
              {{ record.username || (record.user_id ? `#${record.user_id}` : '-') }}
            </span>
          </template>
          <template v-else-if="column.dataIndex === 'created_at'">
            {{ formatLocalDateTime(record.created_at) }}
          </template>
          <template v-else-if="column.dataIndex === 'detail'">
            <span v-if="!record.detail" class="muted-text">-</span>
            <span v-else-if="!isDenseDetail(record.detail)" class="audit-detail-inline">{{ record.detail }}</span>
            <div v-else class="audit-detail-cell">
              <div class="audit-detail-summary">
                <span class="audit-detail-preview">{{ formatDetailPreview(record.detail) }}</span>
                <a-button
                  type="link"
                  size="small"
                  class="audit-detail-toggle"
                  data-test="audit-detail-toggle"
                  :aria-expanded="isDetailExpanded(record.id)"
                  @click="toggleDetail(record.id)"
                >
                  {{ isDetailExpanded(record.id) ? collapseDetailLabel : expandDetailLabel }}
                </a-button>
              </div>
              <pre
                v-if="isDetailExpanded(record.id)"
                class="audit-detail-expanded"
                data-test="audit-detail-expanded"
              >{{ formatDetailFull(record.detail) }}</pre>
            </div>
          </template>
        </template>
      </a-table>
      <div class="audit-pagination-wrap">
        <a-pagination
          v-model:current="page"
          :total="total"
          :page-size="pageSize"
          :show-size-changer="true"
          :page-size-options="['20', '50', '100']"
          @change="(p: number, ps: number) => loadLogs(p, ps)"
        />
      </div>
    </a-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { downloadBlob } from '@/utils/download'
import type { Dayjs } from 'dayjs'
import { auditLogApi, type AuditLogItem } from '@/api'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')

const DETAIL_PREVIEW_LIMIT = 72

const filter = reactive<{ project_id?: number; user_id?: number; action?: string }>({})
const logs = ref<AuditLogItem[]>([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(50)
const total = ref(0)
const dateRange = ref<[Dayjs, Dayjs] | null>(null)
const exporting = ref(false)
const expandedDetailIds = ref<Record<number, boolean>>({})
let logsSeq = 0

const expandDetailLabel = computed(() => (isEn.value ? 'Expand' : '展开详情'))
const collapseDetailLabel = computed(() => (isEn.value ? 'Collapse' : '收起'))

const actionOptions = computed(() => [
  { label: 'access_denied', value: 'access_denied' },
  { label: 'create', value: 'create' },
  { label: 'delete', value: 'delete' },
  { label: 'update', value: 'update' },
  { label: 'login', value: 'login' },
  { label: 'logout', value: 'logout' },
  { label: 'case.rollback', value: 'case.rollback' },
  { label: 'audit_log_cleanup', value: 'audit_log_cleanup' },
  { label: 'audit_log_export', value: 'audit_log_export' },
])

const columns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 70 },
  { title: t('audit_logs.col.action'), dataIndex: 'action', key: 'action', width: 130 },
  { title: t('audit_logs.col.resource'), dataIndex: 'resource_type', key: 'resource_type', width: 100 },
  { title: t('audit_logs.col.resource_id'), dataIndex: 'resource_id', key: 'resource_id', width: 80 },
  { title: t('audit_logs.col.project_id'), dataIndex: 'project_id', key: 'project_id', width: 80 },
  { title: t('audit_logs.col.username'), dataIndex: 'username', key: 'username', width: 210, minWidth: 180 },
  { title: t('audit_logs.col.detail'), dataIndex: 'detail', key: 'detail', minWidth: 240 },
  { title: t('audit_logs.col.created_at'), dataIndex: 'created_at', key: 'created_at', width: 170 },
])

function isDenseDetail(detail?: string | null): boolean {
  if (!detail) return false
  return detail.length > DETAIL_PREVIEW_LIMIT || detail.includes('\n')
}

function formatDetailPreview(detail?: string | null): string {
  if (!detail) return '-'
  const normalized = detail.replace(/\s+/g, ' ').trim()
  if (normalized.length <= DETAIL_PREVIEW_LIMIT) return normalized
  return `${normalized.slice(0, DETAIL_PREVIEW_LIMIT)}…`
}

function formatDetailFull(detail?: string | null): string {
  if (!detail) return '-'
  const trimmed = detail.trim()
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      return JSON.stringify(JSON.parse(trimmed), null, 2)
    } catch {
      return detail
    }
  }
  return detail
}

function isDetailExpanded(id: number): boolean {
  return Boolean(expandedDetailIds.value[id])
}

function toggleDetail(id: number) {
  expandedDetailIds.value = {
    ...expandedDetailIds.value,
    [id]: !expandedDetailIds.value[id],
  }
}

function actionColor(action: string) {
  if (action === 'access_denied') return 'red'
  if (action === 'delete') return 'volcano'
  if (action === 'create') return 'green'
  if (action === 'update') return 'blue'
  return 'default'
}

type ErrorLike = {
  response?: {
    data?: {
      detail?: unknown
    }
  }
}

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'object' && error !== null) {
    const typed = error as ErrorLike
    if (typeof typed.response?.data?.detail === 'string') return typed.response.data.detail
  }
  if (error instanceof Error) return error.message
  if (typeof error === 'string') return error
  return fallback
}

async function loadLogs(targetPage = page.value, targetPageSize = pageSize.value) {
  const seq = ++logsSeq
  loading.value = true
  try {
    const result = await auditLogApi.list({
      project_id: filter.project_id,
      user_id: filter.user_id,
      action: filter.action,
      created_from: dateRange.value?.[0]?.toISOString(),
      created_to: dateRange.value?.[1]?.toISOString(),
      page: targetPage,
      page_size: targetPageSize,
    })
    if (seq !== logsSeq) return
    page.value = targetPage
    pageSize.value = targetPageSize
    expandedDetailIds.value = {}
    logs.value = result.items
    total.value = result.total
  } catch (e: unknown) {
    if (seq !== logsSeq) return
    message.error(errorMessage(e, t('audit_logs.load_failed')))
  } finally {
    if (seq === logsSeq) {
      loading.value = false
    }
  }
}

function onReset() {
  filter.project_id = undefined
  filter.user_id = undefined
  filter.action = undefined
  dateRange.value = null
  loadLogs(1)
}

async function exportLogs() {
  exporting.value = true
  try {
    const blob = await auditLogApi.export({
      project_id: filter.project_id,
      user_id: filter.user_id,
      action: filter.action,
      created_from: dateRange.value?.[0]?.toISOString(),
      created_to: dateRange.value?.[1]?.toISOString(),
      limit: 5000,
    })
    downloadBlob(blob, `audit-logs-${new Date().toISOString().slice(0, 10)}.csv`)
    message.success(t('audit_logs.export_success'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('audit_logs.export_failed')))
  } finally {
    exporting.value = false
  }
}

onMounted(() => loadLogs(1))
</script>

<style scoped>
.audit-log-page {
  padding-bottom: var(--space-3);
}

.audit-filter-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-3);
}

.audit-filter-form :deep(.ant-form-item) {
  margin-inline-end: 0;
  margin-bottom: 0;
}

.audit-filter-number {
  width: 132px;
}

.audit-filter-select {
  width: 192px;
}

.audit-filter-range {
  width: 320px;
  max-width: 100%;
}

.audit-filter-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.audit-username {
  display: inline-block;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
  color: var(--c-text);
  font-weight: 500;
  line-height: 1.45;
}

.audit-detail-inline {
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow-wrap: anywhere;
}

.audit-detail-cell {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
}

.audit-detail-summary {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  min-width: 0;
}

.audit-detail-preview {
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow-wrap: anywhere;
}

.audit-detail-toggle {
  padding-inline: 0;
  height: auto;
  font-size: 12px;
}

.audit-detail-expanded {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  max-height: 220px;
  overflow: auto;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  color: var(--c-text);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.audit-pagination-wrap {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--c-border-subtle);
}
</style>
