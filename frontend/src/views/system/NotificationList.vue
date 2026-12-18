<template>
  <div class="page-shell system-page notification-page">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.notification.title') }}</h2>
        <p class="page-subtitle">{{ t('system_pages.notification.subtitle') }}</p>
      </div>
      <a-button type="primary" :disabled="!projectId" @click="openCreate">
        <PlusOutlined /> {{ t('system_pages.notification.add') }}
      </a-button>
    </div>

    <div class="page-toolbar notification-filter-row" data-test="channel-filter-row">
      <div class="filter-controls-group">
        <a-select
          v-model:value="projectId"
          :placeholder="t('mobile_special.select_project')"
          class="filter-project-select"
          allow-clear
          :options="projectOptions"
          data-test="project-select"
          @change="handleProjectChange"
        />
        <div class="channel-filter-pills" role="group" :aria-label="channelFilterAria">
          <button
            v-for="option in channelFilterOptions"
            :key="option.value"
            type="button"
            class="channel-pill"
            :class="{ active: channelFilter === option.value }"
            :data-test="`channel-filter-${option.value}`"
            @click="channelFilter = option.value"
          >
            {{ option.label }}
          </button>
        </div>
        <a-input
          v-model:value="searchKeyword"
          :placeholder="searchPlaceholder"
          class="filter-search-input"
          allow-clear
          data-test="channel-search"
        />
        <a-button
          v-if="hasActiveFilters"
          size="small"
          data-test="reset-filters-btn"
          @click="resetFilters"
        >
          {{ resetFilterLabel }}
        </a-button>
      </div>
      <div class="filter-meta-actions">
        <span class="filter-count-text">
          {{ channelCountText }}
        </span>
        <a-button
          size="small"
          :disabled="!projectId"
          :loading="loading || deliveryLoading"
          data-test="refresh-all-btn"
          @click="handleProjectChange"
        >
          {{ t('common.refresh') }}
        </a-button>
      </div>
    </div>

    <section class="notification-section" data-test="channels-section">
      <div class="section-header-row">
        <div class="section-header-copy">
          <h3 class="section-title">{{ channelSectionTitle }}</h3>
          <span class="section-meta-badge">{{ filteredConfigs.length }} / {{ configs.length }}</span>
        </div>
      </div>

      <a-card class="table-panel" :bordered="false">
        <a-table
          :columns="columns"
          :data-source="filteredConfigs"
          :loading="loading"
          :locale="{ emptyText: projectId ? t('common.no_data') : t('system_pages.notification.msg.select_project') }"
          row-key="id"
          size="middle"
          :pagination="{ pageSize: 20 }"
          :scroll="{ x: 720 }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'channel'">
              <a-tag :color="channelColor(record.channel)">{{ channelLabel(record.channel) }}</a-tag>
            </template>
            <template v-if="column.key === 'is_enabled'">
              <a-tag :color="record.is_enabled ? 'green' : 'default'">{{ record.is_enabled ? t('common.enabled') : t('common.disabled') }}</a-tag>
            </template>
            <template v-if="column.key === 'action'">
              <a-space>
                <a-button type="link" size="small" @click="openEdit(asNotification(record))">{{ t('common.edit') }}</a-button>
                <a-button type="link" size="small" :loading="testingId === record.id" @click="handleTest(asNotification(record))">{{ t('system_pages.notification.test') }}</a-button>
                <a-popconfirm :title="t('common.confirm_delete')" @confirm="handleDelete(record.id)">
                  <a-button type="link" size="small" danger>{{ t('common.delete') }}</a-button>
                </a-popconfirm>
              </a-space>
            </template>
          </template>
        </a-table>
      </a-card>
    </section>

    <section v-if="projectId" class="delivery-section" data-test="delivery-section">
      <div class="section-header-row delivery-header-row">
        <div class="section-header-copy">
          <h3 class="section-title">{{ t('system_pages.notification.delivery_history') }}</h3>
          <a-tag v-if="channelFilter !== 'all'" :color="channelColor(channelFilter)" data-test="delivery-channel-sync-tag">
            {{ channelLabel(channelFilter) }}
          </a-tag>
          <span class="section-meta-badge">{{ deliverySummaryText }}</span>
        </div>
        <div class="delivery-header-controls">
          <a-select
            v-model:value="deliveryStatusFilter"
            size="small"
            class="delivery-status-select"
            :options="deliveryStatusFilterOptions"
            data-test="delivery-status-filter"
          />
          <a-button type="link" size="small" :loading="deliveryLoading" data-test="refresh-deliveries-btn" @click="() => loadDeliveries()">
            {{ t('common.refresh') }}
          </a-button>
        </div>
      </div>

      <a-card class="table-panel delivery-panel" :bordered="false">
        <a-table
          :columns="deliveryColumns"
          :data-source="filteredDeliveries"
          :loading="deliveryLoading"
          :locale="{ emptyText: t('common.no_data') }"
          row-key="id"
          size="small"
          :pagination="{ pageSize: 10 }"
          :scroll="{ x: 720 }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'deliveryChannel'">
              <a-tag :color="channelColor(record.channel)">{{ channelLabel(record.channel) }}</a-tag>
            </template>
            <template v-else-if="column.key === 'deliveryStatus'">
              <a-tag :color="record.status === 'sent' ? 'green' : 'red'">
                {{ deliveryStatusLabel(record.status) }}
              </a-tag>
            </template>
            <template v-else-if="column.key === 'deliveryCreatedAt'">
              {{ formatDate(record.created_at) }}
            </template>
            <template v-else-if="column.key === 'deliveryError'">
              <span class="delivery-error">{{ record.error_message || '-' }}</span>
            </template>
          </template>
        </a-table>
      </a-card>
    </section>

    <a-modal
      v-model:open="formOpen"
      :title="isEdit ? t('system_pages.notification.edit') : t('system_pages.notification.add')"
      :confirm-loading="saving"
      width="560px"
      @ok="handleSave"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')">
          <a-input v-model:value="form.name" :placeholder="t('system_pages.notification.name_placeholder')" />
        </a-form-item>

        <a-form-item :label="t('system_pages.notification.channel')">
          <a-select v-model:value="form.channel" :disabled="isEdit" style="width: 100%">
            <a-select-option value="email">{{ t('system_pages.notification.channels.email_full') }}</a-select-option>
            <a-select-option value="wechat">{{ t('system_pages.notification.channels.wechat_full') }}</a-select-option>
            <a-select-option value="dingtalk">{{ t('system_pages.notification.channels.dingtalk_full') }}</a-select-option>
          </a-select>
        </a-form-item>

        <a-form-item :label="t('system_pages.notification.language')">
          <a-select v-model:value="notificationLanguage" style="width: 100%">
            <a-select-option value="zh-CN">{{ t('lang.zh') }}</a-select-option>
            <a-select-option value="en-US">{{ t('lang.en') }}</a-select-option>
          </a-select>
        </a-form-item>

        <a-divider orientation="left">{{ t('system_pages.notification.strategy') }}</a-divider>

        <a-form-item :label="t('system_pages.notification.scope')">
          <a-select v-model:value="notificationScope" style="width: 100%">
            <a-select-option value="all">{{ t('system_pages.notification.scopes.all') }}</a-select-option>
            <a-select-option value="suites">{{ t('system_pages.notification.scopes.suites') }}</a-select-option>
            <a-select-option value="plans">{{ t('system_pages.notification.scopes.plans') }}</a-select-option>
          </a-select>
        </a-form-item>

        <a-form-item v-if="notificationScope === 'suites'" :label="t('system_pages.notification.target_suites')">
          <a-select
            v-model:value="selectedSuiteIds"
            mode="multiple"
            style="width: 100%"
            :options="suiteOptions"
            :placeholder="t('system_pages.notification.target_suites_placeholder')"
            option-filter-prop="label"
          />
        </a-form-item>

        <a-form-item v-if="notificationScope === 'plans'" :label="t('system_pages.notification.target_plans')">
          <a-select
            v-model:value="selectedPlanIds"
            mode="multiple"
            style="width: 100%"
            :options="planOptions"
            :placeholder="t('system_pages.notification.target_plans_placeholder')"
            option-filter-prop="label"
          />
        </a-form-item>

        <a-form-item :label="t('system_pages.notification.status_filters')">
          <a-checkbox-group v-model:value="statusFilters" :options="statusFilterOptions" />
          <div class="form-hint">{{ t('system_pages.notification.status_filters_hint') }}</div>
        </a-form-item>

        <a-divider orientation="left">{{ t('system_pages.notification.delivery') }}</a-divider>

        <a-form-item :label="t('system_pages.notification.retry_attempts')">
          <a-input-number v-model:value="retryAttempts" :min="0" :max="3" :step="1" style="width: 100%" />
          <div class="form-hint">{{ t('system_pages.notification.retry_attempts_hint') }}</div>
        </a-form-item>

        <a-form-item :label="t('system_pages.notification.retry_backoff_seconds')">
          <a-input-number v-model:value="retryBackoffSeconds" :min="0" :max="30" :step="0.5" style="width: 100%" />
          <div class="form-hint">{{ t('system_pages.notification.retry_backoff_hint') }}</div>
        </a-form-item>

        <template v-if="form.channel === 'email'">
          <a-form-item :label="t('system_pages.notification.recipients')">
            <a-textarea
              v-model:value="emailRecipients"
              :rows="3"
              placeholder="user1@example.com&#10;user2@example.com"
            />
          </a-form-item>
          <a-form-item :label="t('system_pages.notification.subject_prefix')">
            <a-input v-model:value="emailSubjectPrefix" placeholder="[ATP]" />
          </a-form-item>
        </template>

        <template v-if="form.channel === 'wechat'">
          <a-form-item label="Webhook URL">
            <a-input v-model:value="wechatUrl" placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..." />
          </a-form-item>
        </template>

        <template v-if="form.channel === 'dingtalk'">
          <a-form-item label="Webhook URL">
            <a-input v-model:value="dingtalkUrl" placeholder="https://oapi.dingtalk.com/robot/send?access_token=..." />
          </a-form-item>
          <a-form-item :label="t('system_pages.notification.dingtalk_secret')">
            <a-input-password v-model:value="dingtalkSecret" autocomplete="new-password" placeholder="SEC..." />
          </a-form-item>
        </template>

        <a-form-item :label="t('common.enabled')">
          <a-switch v-model:checked="form.is_enabled" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { formatLocalDateTime } from '@/utils/dateTime'
import { message } from 'ant-design-vue'
import { PlusOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import type { AxiosError } from 'axios'
import {
  notificationApi,
  planApi,
  projectApi,
  suiteApi,
  type NotificationDeliveryItem,
  type PlanItem,
  type ProjectItem,
  type SuiteItem,
} from '@/api'
// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asNotification = (record: unknown) => record as NotificationRecord

type NotificationChannel = 'email' | 'wechat' | 'dingtalk'
type ChannelFilterValue = 'all' | NotificationChannel
type DeliveryStatusFilterValue = 'all' | 'sent' | 'failed'
type NotificationScope = 'all' | 'suites' | 'plans'
type NotificationStatusFilter = 'passed' | 'failed' | 'error'

type NotificationRecord = {
  id: number
  name: string
  channel: NotificationChannel
  config: Record<string, unknown>
  is_enabled: boolean
  updated_at?: string
}

type NotificationForm = {
  name: string
  channel: NotificationChannel
  is_enabled: boolean
}

const configs = ref<NotificationRecord[]>([])
const deliveries = ref<NotificationDeliveryItem[]>([])
const loading = ref(false)
const deliveryLoading = ref(false)
const projectId = ref<number | undefined>(undefined)
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])

const channelFilter = ref<ChannelFilterValue>('all')
const searchKeyword = ref('')
const deliveryStatusFilter = ref<DeliveryStatusFilterValue>('all')

let projectRequestSeq = 0

const formOpen = ref(false)
const isEdit = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const testingId = ref<number | null>(null)

const form = ref<NotificationForm>({ name: '', channel: 'email', is_enabled: true })
const suites = ref<SuiteItem[]>([])
const plans = ref<PlanItem[]>([])

const emailRecipients = ref('')
const emailSubjectPrefix = ref('[ATP]')
const wechatUrl = ref('')
const dingtalkUrl = ref('')
const dingtalkSecret = ref('')
const notificationLanguage = ref<'zh-CN' | 'en-US'>('zh-CN')
const notificationScope = ref<NotificationScope>('all')
const selectedSuiteIds = ref<number[]>([])
const selectedPlanIds = ref<number[]>([])
const statusFilters = ref<NotificationStatusFilter[]>(['failed', 'error'])
const retryAttempts = ref(0)
const retryBackoffSeconds = ref(1)
const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')

const channelFilterAria = computed(() => (isEn.value ? 'Filter by channel' : '按渠道筛选'))
const searchPlaceholder = computed(() => (isEn.value ? 'Search channel name' : '搜索通知名称'))
const resetFilterLabel = computed(() => (isEn.value ? 'Reset' : '重置'))
const channelSectionTitle = computed(() => (isEn.value ? 'Configured channels' : '渠道配置列表'))

const channelFilterOptions = computed<Array<{ label: string; value: ChannelFilterValue }>>(() => [
  { label: isEn.value ? 'All' : '全部渠道', value: 'all' },
  { label: t('system_pages.notification.channels.email'), value: 'email' },
  { label: t('system_pages.notification.channels.wechat'), value: 'wechat' },
  { label: t('system_pages.notification.channels.dingtalk'), value: 'dingtalk' },
])

const deliveryStatusFilterOptions = computed(() => [
  { label: isEn.value ? 'All statuses' : '全部状态', value: 'all' },
  { label: t('system_pages.notification.delivery_status.sent'), value: 'sent' },
  { label: t('system_pages.notification.delivery_status.failed'), value: 'failed' },
])

const hasActiveFilters = computed(() =>
  channelFilter.value !== 'all' || searchKeyword.value.trim().length > 0 || deliveryStatusFilter.value !== 'all',
)

const filteredConfigs = computed(() => {
  const keyword = searchKeyword.value.trim().toLowerCase()
  return configs.value.filter((item) => {
    if (channelFilter.value !== 'all' && item.channel !== channelFilter.value) return false
    if (keyword && !item.name.toLowerCase().includes(keyword)) return false
    return true
  })
})

const filteredDeliveries = computed(() => {
  const keyword = searchKeyword.value.trim().toLowerCase()
  return deliveries.value.filter((item) => {
    if (channelFilter.value !== 'all' && item.channel !== channelFilter.value) return false
    if (deliveryStatusFilter.value !== 'all' && item.status !== deliveryStatusFilter.value) return false
    if (keyword && !(item.notification_name || '').toLowerCase().includes(keyword)) return false
    return true
  })
})

const channelCountText = computed(() =>
  isEn.value
    ? `${filteredConfigs.value.length} channel(s)`
    : `${filteredConfigs.value.length} 条渠道`,
)

const deliverySummaryText = computed(() => {
  const total = filteredDeliveries.value.length
  const failed = filteredDeliveries.value.filter((item) => item.status !== 'sent').length
  return isEn.value ? `${total} records (${failed} failed)` : `共 ${total} 条 · 失败 ${failed} 条`
})

function resetFilters() {
  channelFilter.value = 'all'
  searchKeyword.value = ''
  deliveryStatusFilter.value = 'all'
}

function getErrorMessage(error: unknown, fallback: string) {
  const axiosError = error as AxiosError<{ detail?: string; message?: string }>
  const detail = axiosError?.response?.data?.detail || axiosError?.response?.data?.message
  if (typeof detail === 'string' && detail) return detail
  if (typeof error === 'string' && error) return error
  if (error instanceof Error && error.message) return error.message
  return fallback
}

const columns = computed(() => [
  { title: t('system_pages.notification.columns.name'), dataIndex: 'name', key: 'name', ellipsis: true },
  { title: t('system_pages.notification.columns.channel'), key: 'channel', width: 130 },
  { title: t('system_pages.notification.columns.status'), key: 'is_enabled', width: 80 },
  { title: t('system_pages.notification.columns.updated_at'), dataIndex: 'updated_at', width: 170,
    customRender: ({ text }: { text?: string | null }) => formatLocalDateTime(text) },
  { title: t('system_pages.notification.columns.action'), key: 'action', width: 180, fixed: 'right' as const },
])

const deliveryColumns = computed(() => [
  {
    title: t('system_pages.notification.delivery_columns.channel_name'),
    dataIndex: 'notification_name',
    key: 'notificationName',
    ellipsis: true,
  },
  {
    title: t('system_pages.notification.columns.channel'),
    dataIndex: 'channel',
    key: 'deliveryChannel',
    width: 100,
  },
  { title: t('system_pages.notification.delivery_columns.status'), key: 'deliveryStatus', width: 90 },
  { title: t('system_pages.notification.delivery_columns.attempts'), dataIndex: 'attempts', key: 'attempts', width: 80 },
  { title: t('system_pages.notification.delivery_columns.created_at'), key: 'deliveryCreatedAt', width: 170 },
  { title: t('system_pages.notification.delivery_columns.error'), key: 'deliveryError', ellipsis: true },
])

const suiteOptions = computed(() =>
  suites.value.map(item => ({ label: `${item.name} (#${item.id})`, value: item.id })),
)

const planOptions = computed(() =>
  plans.value.map(item => ({ label: `${item.name} (#${item.id})`, value: item.id })),
)

const statusFilterOptions = computed(() => [
  { label: t('system_pages.notification.statuses.passed'), value: 'passed' },
  { label: t('system_pages.notification.statuses.failed'), value: 'failed' },
  { label: t('system_pages.notification.statuses.error'), value: 'error' },
])

function channelLabel(c: string) {
  return {
    email: t('system_pages.notification.channels.email'),
    wechat: t('system_pages.notification.channels.wechat'),
    dingtalk: t('system_pages.notification.channels.dingtalk'),
  }[c] ?? c
}
function channelColor(c: string) {
  return { email: 'blue', wechat: 'green', dingtalk: 'geekblue' }[c] ?? 'default'
}

function deliveryStatusLabel(status: string) {
  return status === 'sent'
    ? t('system_pages.notification.delivery_status.sent')
    : t('system_pages.notification.delivery_status.failed')
}

function formatDate(value?: string | null) {
  return formatLocalDateTime(value)
}

const route = useRoute()
const router = useRouter()

function syncRouteProjectId(nextProjectId?: number) {
  if (!router || typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const currentQueryId = projectIdFromQuery(currentQuery.project_id)
  if (currentQueryId === nextProjectId) return
  const nextQuery = { ...currentQuery }
  if (nextProjectId) {
    nextQuery.project_id = String(nextProjectId)
  } else {
    delete nextQuery.project_id
  }
  void Promise.resolve(
    router.replace({ ...(route?.path ? { path: route.path } : {}), query: nextQuery }),
  ).catch(() => {})
}

onMounted(async () => {
  try {
    const projectList = await projectApi.list()
    projects.value = projectList
    projectOptions.value = projectList.map((p: ProjectItem) => ({ label: p.name, value: p.id }))
    const initialProjectId = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), projectList)
    if (initialProjectId !== undefined) {
      projectId.value = initialProjectId
      await handleProjectChange()
    }
  } catch { /* ignore */ }
})

watch(
  () => route?.query?.project_id,
  (rawQuery) => {
    if (!projects.value.length) return
    const queryPid = projectIdFromQuery(rawQuery)
    if (queryPid === undefined) {
      if (projectId.value !== undefined) {
        projectId.value = undefined
        void handleProjectChange()
      }
      return
    }
    if (projects.value.some((item) => item.id === queryPid) && queryPid !== projectId.value) {
      projectId.value = queryPid
      void handleProjectChange()
    }
  },
)

async function loadConfigs(seq = projectRequestSeq) {
  const targetProjectId = projectId.value
  if (!targetProjectId) { configs.value = []; deliveries.value = []; return }
  loading.value = true
  try {
    const list = await notificationApi.list({ project_id: targetProjectId })
    if (seq !== projectRequestSeq || projectId.value !== targetProjectId) return
    configs.value = list
  } catch (error) {
    if (seq !== projectRequestSeq) return
    configs.value = []
    message.error(getErrorMessage(error, t('system_pages.notification.msg.load_failed')))
  }
  finally {
    if (seq === projectRequestSeq) loading.value = false
  }
}

async function loadDeliveries(seq = projectRequestSeq) {
  const targetProjectId = projectId.value
  if (!targetProjectId) { deliveries.value = []; return }
  deliveryLoading.value = true
  try {
    const list = await notificationApi.deliveries({ project_id: targetProjectId, limit: 20 })
    if (seq !== projectRequestSeq || projectId.value !== targetProjectId) return
    deliveries.value = list
  } catch (error) {
    if (seq !== projectRequestSeq) return
    deliveries.value = []
    message.error(getErrorMessage(error, t('system_pages.notification.msg.delivery_load_failed')))
  }
  finally {
    if (seq === projectRequestSeq) deliveryLoading.value = false
  }
}

async function loadTargets(seq = projectRequestSeq) {
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    suites.value = []
    plans.value = []
    return
  }
  try {
    const [suiteList, planList] = await Promise.all([
      suiteApi.list({ project_id: targetProjectId }),
      planApi.list({ project_id: targetProjectId }),
    ])
    if (seq !== projectRequestSeq || projectId.value !== targetProjectId) return
    suites.value = suiteList
    plans.value = planList
  } catch {
    if (seq !== projectRequestSeq) return
    suites.value = []
    plans.value = []
  }
}

async function handleProjectChange() {
  const seq = ++projectRequestSeq
  formOpen.value = false
  configs.value = []
  deliveries.value = []
  suites.value = []
  plans.value = []
  syncRouteProjectId(projectId.value)
  if (!projectId.value) {
    loading.value = false
    deliveryLoading.value = false
    return
  }
  await Promise.all([loadConfigs(seq), loadTargets(seq), loadDeliveries(seq)])
}

function resetChannelFields() {
  emailRecipients.value = ''
  emailSubjectPrefix.value = '[ATP]'
  wechatUrl.value = ''
  dingtalkUrl.value = ''
  dingtalkSecret.value = ''
  notificationLanguage.value = 'zh-CN'
  notificationScope.value = 'all'
  selectedSuiteIds.value = []
  selectedPlanIds.value = []
  statusFilters.value = ['failed', 'error']
  retryAttempts.value = 0
  retryBackoffSeconds.value = 1
}

function openCreate() {
  isEdit.value = false
  editingId.value = null
  form.value = { name: '', channel: 'email', is_enabled: true }
  resetChannelFields()
  formOpen.value = true
}

function openEdit(record: NotificationRecord) {
  isEdit.value = true
  editingId.value = record.id
  form.value = { name: record.name, channel: record.channel, is_enabled: record.is_enabled }
  resetChannelFields()
  const cfg = (record.config || {}) as {
    recipients?: string[]
    subject_prefix?: string
    webhook_url?: string
    secret?: string
    language?: 'zh-CN' | 'en-US'
    scope?: NotificationScope
    suite_ids?: number[]
    plan_ids?: number[]
    status_filters?: NotificationStatusFilter[]
    retry_attempts?: number
    retry_backoff_seconds?: number
  }
  notificationLanguage.value = cfg.language === 'en-US' ? 'en-US' : 'zh-CN'
  notificationScope.value = ['all', 'suites', 'plans'].includes(String(cfg.scope))
    ? cfg.scope as NotificationScope
    : 'all'
  selectedSuiteIds.value = Array.isArray(cfg.suite_ids) ? cfg.suite_ids.map(Number).filter(Number.isFinite) : []
  selectedPlanIds.value = Array.isArray(cfg.plan_ids) ? cfg.plan_ids.map(Number).filter(Number.isFinite) : []
  statusFilters.value = Array.isArray(cfg.status_filters)
    ? cfg.status_filters.filter((item): item is NotificationStatusFilter => ['passed', 'failed', 'error'].includes(item))
    : ['failed', 'error']
  retryAttempts.value = typeof cfg.retry_attempts === 'number' && Number.isInteger(cfg.retry_attempts)
    ? Math.max(0, Math.min(3, cfg.retry_attempts))
    : 0
  retryBackoffSeconds.value = typeof cfg.retry_backoff_seconds === 'number' && Number.isFinite(cfg.retry_backoff_seconds)
    ? Math.max(0, Math.min(30, cfg.retry_backoff_seconds))
    : 1
  if (record.channel === 'email') {
    emailRecipients.value = (cfg.recipients || []).join('\n')
    emailSubjectPrefix.value = cfg.subject_prefix || '[ATP]'
  } else if (record.channel === 'wechat') {
    wechatUrl.value = cfg.webhook_url || ''
  } else if (record.channel === 'dingtalk') {
    dingtalkUrl.value = cfg.webhook_url || ''
    dingtalkSecret.value = cfg.secret || ''
  }
  formOpen.value = true
}

function buildConfig(): Record<string, unknown> {
  const strategyConfig = {
    scope: notificationScope.value,
    suite_ids: notificationScope.value === 'suites' ? selectedSuiteIds.value : [],
    plan_ids: notificationScope.value === 'plans' ? selectedPlanIds.value : [],
    status_filters: statusFilters.value,
    retry_attempts: retryAttempts.value,
    retry_backoff_seconds: retryBackoffSeconds.value,
  }
  if (form.value.channel === 'email') {
    return {
      recipients: emailRecipients.value.split('\n').map(s => s.trim()).filter(Boolean),
      subject_prefix: emailSubjectPrefix.value || '[ATP]',
      language: notificationLanguage.value,
      ...strategyConfig,
    }
  } else if (form.value.channel === 'wechat') {
    return { webhook_url: wechatUrl.value, language: notificationLanguage.value, ...strategyConfig }
  } else if (form.value.channel === 'dingtalk') {
    const cfg: Record<string, unknown> = { webhook_url: dingtalkUrl.value, language: notificationLanguage.value, ...strategyConfig }
    if (dingtalkSecret.value) cfg.secret = dingtalkSecret.value
    return cfg
  }
  return {}
}

async function handleSave() {
  if (!projectId.value && !isEdit.value) { message.warning(t('system_pages.notification.msg.select_project')); return }
  if (!form.value.name.trim()) { message.warning(t('system_pages.notification.msg.name_required')); return }
  if (form.value.channel === 'email' && !emailRecipients.value.trim()) {
    message.warning(t('system_pages.notification.msg.recipients_required'))
    return
  }
  if (form.value.channel === 'wechat' && !wechatUrl.value.trim()) {
    message.warning(t('system_pages.notification.msg.wechat_url_required'))
    return
  }
  if (form.value.channel === 'dingtalk' && !dingtalkUrl.value.trim()) {
    message.warning(t('system_pages.notification.msg.dingtalk_url_required'))
    return
  }
  if (notificationScope.value === 'suites' && selectedSuiteIds.value.length === 0) {
    message.warning(t('system_pages.notification.msg.select_suite'))
    return
  }
  if (notificationScope.value === 'plans' && selectedPlanIds.value.length === 0) {
    message.warning(t('system_pages.notification.msg.select_plan'))
    return
  }
  if (statusFilters.value.length === 0) {
    message.warning(t('system_pages.notification.msg.select_status'))
    return
  }
  if (!Number.isInteger(retryAttempts.value) || retryAttempts.value < 0 || retryAttempts.value > 3) {
    message.warning(t('system_pages.notification.msg.retry_attempts_invalid'))
    return
  }
  if (!Number.isFinite(retryBackoffSeconds.value) || retryBackoffSeconds.value < 0 || retryBackoffSeconds.value > 30) {
    message.warning(t('system_pages.notification.msg.retry_backoff_invalid'))
    return
  }
  saving.value = true
  try {
    const payload = {
      name: form.value.name.trim(),
      channel: form.value.channel,
      config: buildConfig(),
      is_enabled: form.value.is_enabled,
    }
    if (isEdit.value) {
      await notificationApi.update(editingId.value!, payload)
    } else {
      await notificationApi.create({ ...payload, project_id: projectId.value })
    }
    message.success(isEdit.value ? t('system_pages.notification.msg.update_success') : t('system_pages.notification.msg.create_success'))
    formOpen.value = false
    await Promise.all([loadConfigs(), loadDeliveries()])
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.notification.msg.save_failed')))
  }
  finally { saving.value = false }
}

async function handleTest(record: NotificationRecord) {
  testingId.value = record.id
  try {
    await notificationApi.test(record.id)
    message.success(t('system_pages.notification.msg.test_success'))
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.notification.msg.test_failed')))
  }
  finally {
    // 测试发送接口会记录成功/失败投递，立即刷新让用户能看到本次结果。
    await loadDeliveries()
    testingId.value = null
  }
}

async function handleDelete(id: number) {
  try {
    await notificationApi.delete(id)
    message.success(t('system_pages.notification.msg.delete_success'))
    await Promise.all([loadConfigs(), loadDeliveries()])
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.notification.msg.delete_failed')))
  }
}
</script>

<style scoped>
.notification-filter-row {
  flex-wrap: wrap;
  gap: var(--space-2);
}

.filter-controls-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  flex: 1 1 auto;
  min-width: 0;
}

.filter-project-select {
  width: 200px;
}

.channel-filter-pills {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.channel-pill {
  min-height: 26px;
  padding: 0 var(--space-2);
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-fast) var(--ease-standard), color var(--duration-fast) var(--ease-standard);
}

.channel-pill.active {
  background: var(--c-bg-elevated);
  color: var(--c-text);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

.channel-pill:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 1px;
}

.filter-search-input {
  width: 180px;
}

.filter-meta-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}

.filter-count-text {
  color: var(--c-text-tertiary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.notification-section,
.delivery-section {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.delivery-section {
  padding-top: var(--space-3);
  border-top: 1px solid var(--c-border);
}

.section-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.section-header-copy {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.section-title {
  margin: 0;
  color: var(--c-text);
  font-size: 15px;
  font-weight: 600;
}

.section-meta-badge {
  padding: 2px var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.delivery-header-controls {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.delivery-status-select {
  width: 120px;
}

.form-hint {
  margin-top: var(--space-1);
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.delivery-error {
  color: var(--c-error);
}

@media (max-width: 720px) {
  .filter-project-select,
  .filter-search-input {
    width: 100%;
  }
}
</style>
