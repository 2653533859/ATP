<template>
  <div class="page-shell system-page dashboard-alert-page">
    <div class="page-hero alert-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.dashboard_alert.title') }}</h2>
        <p class="page-subtitle">{{ t('system_pages.dashboard_alert.subtitle') }}</p>
      </div>
      <a-button
        type="primary"
        :disabled="!projectId || !canManageAlerts"
        data-test="alert-create-btn"
        @click="openCreate"
      >
        <PlusOutlined /> {{ t('system_pages.dashboard_alert.create') }}
      </a-button>
    </div>

    <div class="page-toolbar alert-toolbar">
      <div class="page-toolbar-main alert-toolbar-controls">
        <a-select
          v-model:value="projectId"
          :placeholder="t('system_pages.dashboard_alert.select_project')"
          :loading="projectsLoading"
          class="alert-project-select"
          allow-clear
          data-test="alert-project-select"
          :options="projectOptions"
          @change="handleProjectChange"
        />
        <a-button
          :disabled="!projectId"
          :loading="loading || eventLoading"
          data-test="alert-refresh-btn"
          @click="loadData"
        >
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
      </div>
      <div class="alert-scope-meta">
        <a-tag v-if="projectId" color="blue" data-test="alert-local-scope-tag">
          {{ isEn ? `Local scope: ${currentProject?.name || `#${projectId}`}` : `页内局部生效：${currentProject?.name || `#${projectId}`}` }}
        </a-tag>
        <a-tag v-else color="default" data-test="alert-local-scope-tag">
          {{ isEn ? 'Local page scope' : '页内局部项目选择' }}
        </a-tag>
        <a-tag v-if="projectId && !canManageAlerts" color="default">
          {{ isEn ? 'Read-only' : '只读权限' }}
        </a-tag>
      </div>
    </div>

    <a-card v-if="projectLoadError" class="page-panel alert-state-card" :bordered="false">
      <a-alert
        type="error"
        show-icon
        :message="t('system_pages.dashboard_alert.msg.load_projects_failed')"
      >
        <template #action>
          <a-button size="small" type="primary" @click="loadProjects">
            {{ isEn ? 'Retry' : '重试' }}
          </a-button>
        </template>
      </a-alert>
    </a-card>

    <a-card
      v-else-if="!projectId"
      class="page-panel alert-state-card"
      :bordered="false"
      data-test="alert-no-project-state"
    >
      <a-alert
        :type="invalidQueryProjectId ? 'warning' : 'info'"
        show-icon
        class="alert-state-notice"
        :message="noProjectTitle"
        :description="noProjectDescription"
      />
      <div v-if="projectOptions.length" class="alert-state-selector">
        <a-button
          type="primary"
          @click="selectFirstProject"
        >
          {{ isEn ? `Select ${projectOptions[0].label}` : `进入「${projectOptions[0].label}」` }}
        </a-button>
      </div>
    </a-card>

    <template v-else>
      <a-alert
        v-if="!canManageAlerts"
        type="info"
        show-icon
        data-test="alert-readonly-notice"
        :message="isEn ? 'Read-only access: only administrators or project owners can modify alert rules and events.' : '当前账号对该项目为只读权限：仅平台管理员或项目负责人可新建、编辑、删除告警规则或静音告警事件。'"
      />

      <a-card class="table-panel" :bordered="false">
        <a-table
          :columns="columns"
          :data-source="rules"
          :loading="loading"
          row-key="id"
          size="middle"
          :scroll="{ x: 860 }"
          :pagination="{ pageSize: 20 }"
          :locale="{ emptyText: t('system_pages.dashboard_alert.empty_rules') }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'metric'">
              <a-tag color="blue">{{ metricLabel(record.metric) }}</a-tag>
            </template>
            <template v-if="column.key === 'condition'">
              {{ operatorLabel(record.op) }} {{ record.threshold }}
            </template>
            <template v-if="column.key === 'window'">
              {{ record.window_minutes }} / {{ record.suppress_minutes }}
            </template>
            <template v-if="column.key === 'notification'">
              {{ notificationName(record.notification_config_id) }}
            </template>
            <template v-if="column.key === 'enabled'">
              <a-tag :color="record.enabled ? 'green' : 'default'">
                {{ record.enabled ? t('common.enabled') : t('common.disabled') }}
              </a-tag>
            </template>
            <template v-if="column.key === 'action'">
              <a-space size="small">
                <a-button type="link" size="small" :disabled="!canManageAlerts" @click="openEdit(asRule(record))">
                  {{ t('common.edit') }}
                </a-button>
                <a-popconfirm
                  :title="t('common.confirm_delete')"
                  :disabled="!canManageAlerts"
                  @confirm="handleDelete(record.id)"
                >
                  <a-button type="link" size="small" danger :disabled="!canManageAlerts">
                    {{ t('common.delete') }}
                  </a-button>
                </a-popconfirm>
              </a-space>
            </template>
          </template>
        </a-table>
      </a-card>

      <a-card
        class="page-panel"
        :title="t('system_pages.dashboard_alert.recent_events')"
        :bordered="false"
      >
        <a-table
          :columns="eventColumns"
          :data-source="events"
          :loading="eventLoading"
          row-key="id"
          size="small"
          :scroll="{ x: 640 }"
          :pagination="false"
          :locale="{ emptyText: t('system_pages.dashboard_alert.empty_events') }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'action'">
              <a-space size="small">
                <a-button
                  type="link"
                  size="small"
                  :disabled="!canManageAlerts"
                  @click="toggleEventSnooze(asEvent(record))"
                >
                  {{ isEventSnoozed(asEvent(record)) ? t('system_pages.dashboard_alert.unsnooze_event') : t('system_pages.dashboard_alert.snooze_event_1h') }}
                </a-button>
                <a-popconfirm
                  :title="t('common.confirm_delete')"
                  :disabled="!canManageAlerts"
                  @confirm="handleDeleteEvent(record.id)"
                >
                  <a-button type="link" size="small" danger :disabled="!canManageAlerts">
                    {{ t('common.delete') }}
                  </a-button>
                </a-popconfirm>
              </a-space>
            </template>
          </template>
        </a-table>
      </a-card>
    </template>

    <a-modal
      v-model:open="formOpen"
      :title="isEdit ? t('system_pages.dashboard_alert.edit') : t('system_pages.dashboard_alert.create')"
      :confirm-loading="saving"
      width="620px"
      @ok="handleSave"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')">
          <a-input v-model:value="form.name" :placeholder="t('system_pages.dashboard_alert.name_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dashboard_alert.metric')">
          <a-select v-model:value="form.metric" :options="metricOptions" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dashboard_alert.operator')">
          <a-select v-model:value="form.op" :options="operatorOptions" />
        </a-form-item>
        <a-form-item :label="t('system_pages.dashboard_alert.threshold')">
          <a-input-number v-model:value="form.threshold" style="width: 100%" />
        </a-form-item>
        <a-row :gutter="12">
          <a-col :span="12">
            <a-form-item :label="t('system_pages.dashboard_alert.window_minutes')">
              <a-input-number v-model:value="form.window_minutes" :min="1" :max="10080" style="width: 100%" />
            </a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item :label="t('system_pages.dashboard_alert.suppress_minutes')">
              <a-input-number v-model:value="form.suppress_minutes" :min="1" :max="10080" style="width: 100%" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('system_pages.dashboard_alert.notification')">
          <a-select
            v-model:value="(form.notification_config_id as number | undefined)"
            allow-clear
            :options="notificationOptions"
            :placeholder="t('system_pages.dashboard_alert.no_notification')"
          />
        </a-form-item>
        <a-form-item :label="t('common.enabled')">
          <a-switch v-model:checked="form.enabled" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { formatLocalDateTime } from '@/utils/dateTime'
import { canManageProject } from '@/utils/permissions'
import { projectIdFromQuery } from '@/utils/projectContext'
import {
  dashboardAlertApi,
  notificationApi,
  projectApi,
  type DashboardAlertEventItem,
  type DashboardAlertMetric,
  type DashboardAlertOperator,
  type DashboardAlertRuleItem,
  type DashboardAlertRulePayload,
  type ProjectItem,
} from '@/api'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asRule = (record: unknown) => record as DashboardAlertRuleItem
const asEvent = (record: unknown) => record as DashboardAlertEventItem

type NotificationOption = {
  id: number
  name: string
}

type RuleForm = {
  name: string
  metric: DashboardAlertMetric
  op: DashboardAlertOperator
  threshold: number
  window_minutes: number
  suppress_minutes: number
  notification_config_id?: number | null
  enabled: boolean
}

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const projects = ref<ProjectItem[]>([])
const projectId = ref<number | undefined>(undefined)
const projectsLoading = ref(false)
const projectLoadError = ref(false)
const invalidQueryProjectId = ref<number | undefined>(undefined)
const projectOptions = computed(() => projects.value.map((project) => ({ label: project.name, value: project.id })))
const currentProject = computed(() => projects.value.find((project) => project.id === projectId.value))
const canManageAlerts = computed(() =>
  Boolean(projectId.value) &&
  canManageProject(auth.user?.role, currentProject.value?.current_user_role),
)
const notifications = ref<NotificationOption[]>([])
const rules = ref<DashboardAlertRuleItem[]>([])
const events = ref<DashboardAlertEventItem[]>([])
const loading = ref(false)
const eventLoading = ref(false)
const formOpen = ref(false)
const saving = ref(false)
const isEdit = ref(false)
const editingId = ref<number | null>(null)
let loadSeq = 0

const noProjectTitle = computed(() => {
  if (invalidQueryProjectId.value) {
    return isEn.value
      ? `Project #${invalidQueryProjectId.value} from URL was not found or is inaccessible`
      : `链接中的项目 #${invalidQueryProjectId.value} 不存在或无访问权限`
  }
  return isEn.value ? 'Select a project to manage dashboard alert rules' : '请先选择项目以管理看板告警规则'
})

const noProjectDescription = computed(() => {
  if (!projects.value.length && !projectsLoading.value) {
    return isEn.value
      ? 'No accessible projects were found. Create or join a project first.'
      : '当前账号下暂无可访问的项目，请先在项目中心创建或加入项目。'
  }
  return isEn.value
    ? 'Alert rules, notification channels, and triggered events apply locally to the project chosen in the toolbar above (the top bar remains Platform-scoped).'
    : '看板告警规则、通知渠道与触发事件仅对当前页内所选项目局部生效（顶栏保持「平台范围」）。请在上方下拉框选择目标项目，或点击下方快捷入口进入。'
})

const form = reactive<RuleForm>({
  name: '',
  metric: 'pass_rate',
  op: 'lt',
  threshold: 80,
  window_minutes: 60,
  suppress_minutes: 60,
  notification_config_id: null,
  enabled: true,
})

const metricOptions = computed(() => [
  { label: t('system_pages.dashboard_alert.metrics.pass_rate'), value: 'pass_rate' },
  { label: t('system_pages.dashboard_alert.metrics.avg_duration_ms'), value: 'avg_duration_ms' },
  { label: t('system_pages.dashboard_alert.metrics.failure_count'), value: 'failure_count' },
  { label: t('system_pages.dashboard_alert.metrics.error_count'), value: 'error_count' },
  { label: t('system_pages.dashboard_alert.metrics.total_runs'), value: 'total_runs' },
])

const operatorOptions = computed(() => [
  { label: '>', value: 'gt' },
  { label: '>=', value: 'gte' },
  { label: '<', value: 'lt' },
  { label: '<=', value: 'lte' },
  { label: '=', value: 'eq' },
])

const notificationOptions = computed(() =>
  notifications.value.map(item => ({ label: item.name, value: item.id })),
)

const columns = computed(() => [
  { title: t('system_pages.dashboard_alert.columns.name'), dataIndex: 'name', key: 'name', ellipsis: true },
  { title: t('system_pages.dashboard_alert.columns.metric'), key: 'metric', width: 150 },
  { title: t('system_pages.dashboard_alert.columns.condition'), key: 'condition', width: 110 },
  { title: t('system_pages.dashboard_alert.columns.window'), key: 'window', width: 150 },
  { title: t('system_pages.dashboard_alert.columns.notification'), key: 'notification', width: 180 },
  { title: t('system_pages.dashboard_alert.columns.status'), key: 'enabled', width: 90 },
  { title: t('system_pages.dashboard_alert.columns.action'), key: 'action', width: 130, fixed: 'right' as const },
])

const eventColumns = computed(() => [
  { title: t('system_pages.dashboard_alert.event_columns.rule'), dataIndex: 'rule_id', width: 90 },
  { title: t('system_pages.dashboard_alert.event_columns.actual'), dataIndex: 'actual_value', width: 120 },
  {
    title: t('system_pages.dashboard_alert.event_columns.triggered_at'),
    dataIndex: 'triggered_at',
    customRender: ({ text }: { text?: string }) => formatTime(text),
  },
  {
    title: t('system_pages.dashboard_alert.event_columns.snoozed_until'),
    dataIndex: 'snoozed_until',
    customRender: ({ text }: { text?: string }) => formatTime(text),
  },
  { title: t('system_pages.dashboard_alert.columns.action'), key: 'action', width: 170 },
])

function metricLabel(metric: DashboardAlertMetric): string {
  return t(`system_pages.dashboard_alert.metrics.${metric}`)
}

function operatorLabel(op: DashboardAlertOperator): string {
  return operatorOptions.value.find(item => item.value === op)?.label ?? op
}

function notificationName(id?: number | null): string {
  if (!id) return t('system_pages.dashboard_alert.no_notification')
  return notifications.value.find(item => item.id === id)?.name ?? `#${id}`
}

function formatTime(value?: string | null): string {
  return formatLocalDateTime(value)
}

function resetForm() {
  Object.assign(form, {
    name: '',
    metric: 'pass_rate',
    op: 'lt',
    threshold: 80,
    window_minutes: 60,
    suppress_minutes: 60,
    notification_config_id: null,
    enabled: true,
  })
}

async function loadProjects() {
  projectsLoading.value = true
  projectLoadError.value = false
  try {
    projects.value = await projectApi.list()
    await syncProjectFromRouteQuery()
  } catch {
    projectLoadError.value = true
    message.error(t('system_pages.dashboard_alert.msg.load_projects_failed'))
  } finally {
    projectsLoading.value = false
  }
}

async function syncProjectFromRouteQuery() {
  const requestedId = projectIdFromQuery(route?.query?.project_id)
  if (!requestedId) {
    invalidQueryProjectId.value = undefined
    if (projectId.value !== undefined) {
      projectId.value = undefined
      clearProjectData()
    }
    return
  }
  const matched = projects.value.some((project) => project.id === requestedId)
  if (matched) {
    invalidQueryProjectId.value = undefined
    if (projectId.value !== requestedId) {
      projectId.value = requestedId
      await loadData()
    }
    return
  }
  invalidQueryProjectId.value = requestedId
  projectId.value = undefined
  clearProjectData()
}

function clearProjectData() {
  loadSeq += 1
  formOpen.value = false
  notifications.value = []
  rules.value = []
  events.value = []
  loading.value = false
  eventLoading.value = false
}

async function loadNotifications(targetProjectId: number, seq: number) {
  try {
    const list = await notificationApi.list({ project_id: targetProjectId })
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    notifications.value = list.map((item) => ({ id: item.id, name: item.name }))
  } catch {
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    notifications.value = []
  }
}

async function loadRules(targetProjectId: number, seq: number) {
  loading.value = true
  try {
    const list = await dashboardAlertApi.listRules({ project_id: targetProjectId })
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    rules.value = list
  } catch (error: unknown) {
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    if (isForbiddenError(error)) {
      warnUnauthorized()
    } else {
      message.error(t('system_pages.dashboard_alert.msg.load_rules_failed'))
    }
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

async function loadEvents(targetProjectId: number, seq: number) {
  eventLoading.value = true
  try {
    const list = await dashboardAlertApi.listEvents({ project_id: targetProjectId, limit: 20 })
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    events.value = list
  } catch {
    if (seq !== loadSeq || projectId.value !== targetProjectId) return
    events.value = []
  } finally {
    if (seq === loadSeq) {
      eventLoading.value = false
    }
  }
}

async function loadData() {
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    clearProjectData()
    return
  }
  const seq = ++loadSeq
  await Promise.all([
    loadNotifications(targetProjectId, seq),
    loadRules(targetProjectId, seq),
    loadEvents(targetProjectId, seq),
  ])
}

async function handleProjectChange(nextValue?: unknown) {
  formOpen.value = false
  const parsedId = typeof nextValue === 'number' && Number.isInteger(nextValue) && nextValue > 0 ? nextValue : undefined
  const isAccessible = !parsedId || projects.value.length === 0 || projects.value.some((project) => project.id === parsedId)
  const nextId = isAccessible ? parsedId : undefined
  invalidQueryProjectId.value = !isAccessible ? parsedId : undefined
  if (!isAccessible) {
    projectId.value = undefined
  }
  if (router && route) {
    const nextQuery = { ...route.query }
    if (nextId) {
      nextQuery.project_id = String(nextId)
    } else {
      delete nextQuery.project_id
    }
    await router.replace({ path: route.path, query: nextQuery }).catch(() => undefined)
  }
  await loadData()
}

async function selectFirstProject() {
  const firstId = projectOptions.value[0]?.value
  if (!firstId) return
  projectId.value = firstId
  await handleProjectChange(firstId)
}

function isForbiddenError(error: unknown): boolean {
  return (error as { response?: { status?: number } } | null)?.response?.status === 403
}

function warnUnauthorized(): false {
  message.warning(
    isEn.value
      ? 'Administrator or project owner permission is required for this action.'
      : '仅平台管理员或项目负责人可执行此操作',
  )
  return false
}

function openCreate() {
  if (!projectId.value) {
    message.warning(t('system_pages.dashboard_alert.msg.select_project'))
    return
  }
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  resetForm()
  isEdit.value = false
  editingId.value = null
  formOpen.value = true
}

function openEdit(record: DashboardAlertRuleItem) {
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  Object.assign(form, {
    name: record.name,
    metric: record.metric,
    op: record.op,
    threshold: record.threshold,
    window_minutes: record.window_minutes,
    suppress_minutes: record.suppress_minutes,
    notification_config_id: record.notification_config_id ?? null,
    enabled: record.enabled,
  })
  isEdit.value = true
  editingId.value = record.id
  formOpen.value = true
}

function validateForm(): boolean {
  if (!projectId.value && !isEdit.value) {
    message.warning(t('system_pages.dashboard_alert.msg.select_project'))
    return false
  }
  if (!form.name.trim()) {
    message.warning(t('system_pages.dashboard_alert.msg.name_required'))
    return false
  }
  return true
}

async function handleSave() {
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  if (!validateForm()) return
  saving.value = true
  try {
    const payload: DashboardAlertRulePayload = {
      name: form.name.trim(),
      metric: form.metric,
      op: form.op,
      threshold: form.threshold,
      window_minutes: form.window_minutes,
      suppress_minutes: form.suppress_minutes,
      notification_config_id: form.notification_config_id ?? null,
      enabled: form.enabled,
    }
    if (isEdit.value && editingId.value) {
      await dashboardAlertApi.updateRule(editingId.value, payload)
    } else {
      await dashboardAlertApi.createRule({ ...payload, project_id: projectId.value })
    }
    message.success(isEdit.value ? t('system_pages.dashboard_alert.msg.update_success') : t('system_pages.dashboard_alert.msg.create_success'))
    formOpen.value = false
    await loadData()
  } catch (error: unknown) {
    if (isForbiddenError(error)) {
      warnUnauthorized()
    } else {
      message.error(t('system_pages.dashboard_alert.msg.save_failed'))
    }
  } finally {
    saving.value = false
  }
}

async function handleDelete(id: number) {
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  try {
    await dashboardAlertApi.deleteRule(id)
    message.success(t('system_pages.dashboard_alert.msg.delete_success'))
    await loadData()
  } catch (error: unknown) {
    if (isForbiddenError(error)) {
      warnUnauthorized()
    } else {
      message.error(t('system_pages.dashboard_alert.msg.delete_failed'))
    }
  }
}

function isEventSnoozed(event: DashboardAlertEventItem): boolean {
  if (!event.snoozed_until) return false
  const ms = Date.parse(event.snoozed_until)
  return Number.isFinite(ms) && ms > Date.now()
}

async function toggleEventSnooze(event: DashboardAlertEventItem) {
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  const nextSnooze = isEventSnoozed(event)
    ? null
    : new Date(Date.now() + 60 * 60 * 1000).toISOString()
  try {
    await dashboardAlertApi.updateEvent(event.id, { snoozed_until: nextSnooze })
    message.success(
      nextSnooze
        ? t('system_pages.dashboard_alert.msg.event_snoozed')
        : t('system_pages.dashboard_alert.msg.event_unsnoozed'),
    )
    if (projectId.value) {
      await loadEvents(projectId.value, loadSeq)
    }
  } catch {
    message.error(t('system_pages.dashboard_alert.msg.save_failed'))
  }
}

async function handleDeleteEvent(id: number) {
  if (!canManageAlerts.value) {
    warnUnauthorized()
    return
  }
  try {
    await dashboardAlertApi.deleteEvent(id)
    message.success(t('system_pages.dashboard_alert.msg.event_deleted'))
    if (projectId.value) {
      await loadEvents(projectId.value, loadSeq)
    }
  } catch (error: unknown) {
    if (isForbiddenError(error)) {
      warnUnauthorized()
    } else {
      message.error(t('system_pages.dashboard_alert.msg.delete_failed'))
    }
  }
}

watch(projectId, () => {
  formOpen.value = false
})

watch(
  () => route?.query?.project_id,
  () => {
    if (!projects.value.length && projectsLoading.value) return
    void syncProjectFromRouteQuery()
  },
)

onMounted(async () => {
  await loadProjects()
})
</script>

<style scoped>
.alert-hero {
  flex-wrap: wrap;
}

.alert-toolbar {
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-3);
}

.alert-toolbar-controls {
  flex: 1 1 280px;
}

.alert-project-select {
  width: 240px;
  max-width: 100%;
}

.alert-scope-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.alert-state-card {
  padding: var(--space-2);
}

.alert-state-notice {
  margin-bottom: var(--space-4);
}

.alert-state-selector {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
