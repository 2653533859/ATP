<template>
  <div class="page-shell special-task-page">
    <!-- 顶部紧凑工具栏 -->
    <header class="page-header special-task-toolbar">
      <div class="toolbar-left">
        <h2 class="toolbar-title">{{ t('mobile_special.tasks_title') }}</h2>
      </div>
      <div class="toolbar-right">
        <a-select
          v-model:value="(selectedTaskType as TaskType | undefined)"
          :placeholder="t('mobile_special.task_type')"
          style="width: 140px"
          :options="taskTypeOptions"
          allow-clear
          size="small"
          @change="loadTasks"
        />
        <a-button type="primary" size="small" :disabled="!selectedProjectId || !canModify" @click="openCreate">
          + {{ t('mobile_special.new_task') }}
        </a-button>
      </div>
    </header>

    <a-spin :spinning="loading">
      <a-empty v-if="!loading && !selectedProjectId" class="project-empty" :description="t('mobile_special.select_project')" />
      <div v-else-if="!loading && selectedProjectId && !tasks.length && canModify" class="empty-template-bar" data-testid="empty-template-bar">
        <div class="empty-template-head">
          <strong>快速从模板创建专项任务</strong>
          <span>选择常用压测或性能模板，直接进入创建抽屉并保留设备与应用包配置。</span>
        </div>
        <div class="quick-template-grid">
          <button
            v-for="tpl in taskTemplates"
            :key="tpl.key"
            type="button"
            class="template-card"
            :data-testid="`empty-template-${tpl.key}`"
            @click="openCreateWithTemplate(tpl)"
          >
            <span class="template-card-title">{{ tpl.label }}</span>
            <span class="template-card-desc">{{ tpl.description }}</span>
          </button>
        </div>
      </div>

      <div v-if="selectedProjectId && (tasks.length > 0 || loading || !canModify)" class="table-panel" data-testid="special-task-table-panel">
        <a-table
          :data-source="tasks"
          :columns="columns"
          :pagination="{ pageSize: 20 }"
          row-key="id"
          size="middle"
        >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'name'">
            <a v-if="canModify" class="task-name-link" @click="openEdit(asTask(record))">{{ record.name }}</a>
            <span v-else class="task-name-text">{{ record.name }}</span>
          </template>
          <template v-else-if="column.key === 'task_type'">
            <a-tag :color="taskTypeColor(record.task_type)">{{ taskTypeLabel(record.task_type) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'app_package'">
            <span class="task-package-label" :title="record.app_package || undefined">
              {{ record.app_package || '—' }}
            </span>
          </template>
          <template v-else-if="column.key === 'schedule_enabled'">
            <a-tag :color="record.schedule_enabled ? 'green' : 'default'">
              {{ record.schedule_enabled ? t('mobile_special.enabled') : t('mobile_special.not_enabled') }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'last_run_at'">
            {{ record.last_run_at ? formatDate(record.last_run_at) : '-' }}
          </template>
          <template v-else-if="column.key === 'action'">
            <a-button
              type="primary"
              size="small"
              :disabled="!canModify || triggeringTaskId === record.id"
              :loading="triggeringTaskId === record.id"
              @click="triggerRun(asTask(record))"
            >
              {{ t('mobile_special.execute') }}
            </a-button>
            <a-button type="link" size="small" :disabled="!canModify" @click="openEdit(asTask(record))">{{ t('common.edit') }}</a-button>
            <a-popconfirm :disabled="!canModify" :title="t('mobile_special.confirm_delete_task')" @confirm="handleDelete(record.id)">
              <a-button type="link" size="small" danger :disabled="!canModify">{{ t('common.delete') }}</a-button>
            </a-popconfirm>
          </template>
        </template>
        </a-table>
      </div>
    </a-spin>
    <!-- Create/Edit Drawer -->
    <a-drawer
      v-model:open="drawerVisible"
      :title="editingTask ? t('mobile_special.edit_task') : t('mobile_special.new_task_full')"
      width="600"
      @close="resetForm"
    >
      <a-form layout="vertical">
        <div v-if="!editingTask" class="quick-templates-section" data-testid="special-task-templates">
          <div class="quick-templates-head">
            <strong>快速模板</strong>
            <span>一键填充任务类型与采样配置，可继续微调</span>
          </div>
          <div class="quick-template-grid">
            <button
              v-for="tpl in taskTemplates"
              :key="tpl.key"
              type="button"
              class="template-card"
              :class="{ active: activeTemplateKey === tpl.key }"
              :data-testid="`template-card-${tpl.key}`"
              @click="applyTemplate(tpl)"
            >
              <span class="template-card-title">{{ tpl.label }}</span>
              <span class="template-card-desc">{{ tpl.description }}</span>
            </button>
          </div>
        </div>

        <a-form-item :label="t('mobile_special.form.name')" required>
          <a-input v-model:value="form.name" :placeholder="t('mobile_special.form.name_placeholder')" />
        </a-form-item>

        <a-form-item :label="t('mobile_special.form.task_type')" required>
          <a-select v-model:value="form.task_type" :placeholder="t('mobile_special.form.select_task_type')" :options="taskTypeOptions" />
        </a-form-item>

        <a-form-item :label="t('mobile_special.form.source_type')">
          <a-select v-model:value="form.source_type" :options="sourceTypeOptions" @change="legacySourceType = null" />
        </a-form-item>

        <a-divider>{{ t('mobile_special.form.device_config') }}</a-divider>

        <a-form-item :label="t('mobile_special.form.device_scope')">
          <a-select v-model:value="form.device_scope_type" :options="deviceScopeOptions" @change="legacyDeviceScopeType = null" />
        </a-form-item>

        <a-form-item v-if="form.device_scope_type === 'single_device'" :label="t('mobile_special.form.select_device')">
          <a-select
            v-model:value="(form.device_id as number | undefined)"
            :placeholder="t('mobile_special.form.select_device')"
            :options="deviceOptions"
            allow-clear
            @change="loadDevicePackages"
          />
        </a-form-item>

        <a-form-item v-if="form.device_scope_type === 'device_group'" :label="t('mobile_special.form.device_tag')">
          <a-input v-model:value="form.device_group_tag" :placeholder="t('mobile_special.form.device_tag_placeholder')" />
        </a-form-item>

        <a-divider>{{ t('mobile_special.form.app_config') }}</a-divider>

        <a-form-item :label="t('mobile_special.form.apk')">
          <a-select
            v-model:value="(form.apk_id as number | undefined)"
            :placeholder="t('mobile_special.form.select_apk')"
            :options="apkOptions"
            allow-clear
            @change="handleApkChange"
          />
        </a-form-item>

        <a-form-item :label="t('mobile_special.form.app_package')">
          <a-auto-complete
            v-model:value="form.app_package"
            :options="packageOptions"
            :placeholder="t('mobile_special.form.app_package_placeholder')"
            :disabled="Boolean(form.apk_id && selectedApkPackage)"
          />
          <span v-if="packageHint" class="form-hint">{{ packageHint }}</span>
        </a-form-item>

        <div class="advanced-options-section">
          <button
            type="button"
            class="advanced-options-toggle"
            data-testid="toggle-advanced-options"
            :aria-expanded="advancedOptionsExpanded"
            @click="advancedOptionsExpanded = !advancedOptionsExpanded"
          >
            <span class="advanced-toggle-main">
              <strong>高级执行与调度选项</strong>
              <span class="advanced-summary">{{ advancedOptionsSummary }}</span>
            </span>
            <span class="advanced-toggle-action">{{ advancedOptionsExpanded ? '收起' : '展开' }}</span>
          </button>

          <div v-show="advancedOptionsExpanded" class="advanced-options-body" data-testid="advanced-options-body">
            <a-divider>{{ t('mobile_special.form.standard_setup') }}</a-divider>

            <a-form-item :label="t('mobile_special.form.install_apk')">
              <a-switch v-model:checked="form.config_install_apk" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.uninstall_before')">
              <a-switch v-model:checked="form.config_uninstall_before" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.clear_data_before')">
              <a-switch v-model:checked="form.config_clear_data_before" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.uninstall_after')">
              <a-switch v-model:checked="form.config_uninstall_after" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.launch_before')">
              <a-switch v-model:checked="form.config_launch_before" />
            </a-form-item>

            <a-form-item v-if="form.config_launch_before" :label="t('mobile_special.form.launch_activity')">
              <a-input v-model:value="form.config_launch_activity" :placeholder="t('mobile_special.form.launch_activity_placeholder')" />
            </a-form-item>

            <a-divider>{{ t('mobile_special.form.execution_config') }}</a-divider>

            <a-form-item :label="t('mobile_special.form.sample_interval')">
              <a-input-number v-model:value="form.config_interval" :min="1" :max="300" style="width: 100%" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.duration')">
              <a-input-number v-model:value="form.config_duration" :min="10" :max="86400" style="width: 100%" />
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.auto_start')">
              <a-switch v-model:checked="form.config_auto_start" />
            </a-form-item>

            <a-divider>{{ t('mobile_special.form.monitoring_config') }}</a-divider>

            <a-form-item :label="t('mobile_special.form.performance_monitoring')">
              <a-switch v-model:checked="form.config_collect_performance" />
              <span class="form-hint">{{ t('mobile_special.form.performance_monitoring_hint') }}</span>
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.jank_monitoring')">
              <a-switch v-model:checked="form.config_collect_jank" />
              <span class="form-hint">{{ t('mobile_special.form.jank_monitoring_hint') }}</span>
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.incident_monitoring')">
              <a-switch v-model:checked="form.config_collect_incidents" />
              <span class="form-hint">{{ t('mobile_special.form.incident_monitoring_hint') }}</span>
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.incident_replay')">
              <a-switch v-model:checked="form.config_capture_replay" />
              <span class="form-hint">{{ t('mobile_special.form.incident_replay_hint') }}</span>
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.device_log_artifact')">
              <a-switch v-model:checked="form.config_capture_device_logs" />
              <span class="form-hint">{{ t('mobile_special.form.device_log_artifact_hint') }}</span>
            </a-form-item>

            <a-form-item :label="t('mobile_special.form.screenshot_artifact')">
              <a-switch v-model:checked="form.config_capture_screenshot" />
              <span class="form-hint">{{ t('mobile_special.form.screenshot_artifact_hint') }}</span>
            </a-form-item>

            <a-form-item v-if="form.config_capture_replay" :label="t('mobile_special.form.replay_seconds')">
              <a-input-number v-model:value="form.config_replay_seconds" :min="5" :max="1800" style="width: 100%" />
            </a-form-item>

            <template v-if="form.task_type === 'stability'">
              <a-form-item :label="t('mobile_special.form.operation_interval')">
                <a-input-number v-model:value="form.config_operation_interval" :min="100" :max="5000" style="width: 100%" />
              </a-form-item>
            </template>

            <template v-if="form.task_type === 'fluency'">
              <a-form-item :label="t('mobile_special.form.stages')">
                <FluencyStagesEditor
                  v-model:value="form.config_stages"
                  :rows="4"
                  :placeholder="t('mobile_special.form.stages_placeholder')"
                />
              </a-form-item>
            </template>

            <a-divider>{{ t('mobile_special.form.schedule_config') }}</a-divider>

            <a-form-item :label="t('mobile_special.form.schedule_enabled')">
              <a-switch v-model:checked="form.schedule_enabled" />
            </a-form-item>

            <a-form-item v-if="form.schedule_enabled" :label="t('mobile_special.form.cron')">
              <a-input v-model:value="form.cron_expression" :placeholder="t('mobile_special.form.cron_placeholder')" />
            </a-form-item>
          </div>
        </div>
      </a-form>

      <template #footer>
        <a-space>
          <a-button @click="drawerVisible = false">{{ t('common.cancel') }}</a-button>
          <a-button type="primary" :loading="saving" :disabled="!canModify" @click="handleSave">{{ editingTask ? t('common.save') : t('common.create') }}</a-button>
        </a-space>
      </template>
    </a-drawer>
  </div>
</template>

<style scoped>
.special-task-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 16px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  margin-bottom: 10px;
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
</style>

<script setup lang="ts">
import { computed, ref, onMounted, watch } from 'vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  projectApi,
  mobileSpecialApi,
  deviceApi,
  apkApi,
  type MobileSpecialTaskItem,
  type ProjectItem,
  type TaskType,
  type SourceType,
  type DeviceScopeType,
} from '@/api'
import { buildMobileApkOptions, findMobileApkPackage, type MobileApkOption } from '@/utils/mobileSpecialForm'
import { loadDevicePackagesAsync } from '@/utils/devicePackages'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { canEditProjectByRole } from '@/utils/permissions'
import FluencyStagesEditor from '@/components/common/FluencyStagesEditor.vue'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asTask = (record: unknown) => record as MobileSpecialTaskItem

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

type SelectOption<T extends string | number> = {
  label: string
  value: T
}

type ApkOption = SelectOption<number> & MobileApkOption

type TaskForm = {
  name: string
  task_type: TaskType
  source_type: SourceType
  device_scope_type: DeviceScopeType
  device_id: number | null
  device_group_tag: string
  apk_id: number | null
  app_package: string
  schedule_enabled: boolean
  cron_expression: string
  config_interval: number
  config_duration: number
  config_auto_start: boolean
  config_collect_performance: boolean
  config_collect_jank: boolean
  config_collect_incidents: boolean
  config_capture_replay: boolean
  config_capture_device_logs: boolean
  config_capture_screenshot: boolean
  config_replay_seconds: number
  config_install_apk: boolean
  config_uninstall_before: boolean
  config_clear_data_before: boolean
  config_uninstall_after: boolean
  config_launch_before: boolean
  config_launch_activity: string
  config_operation_interval: number
  config_stages: string
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

const loading = ref(false)
const saving = ref(false)
const triggeringTaskId = ref<number | null>(null)
const tasks = ref<MobileSpecialTaskItem[]>([])
const projects = ref<ProjectItem[]>([])
const deviceOptions = ref<SelectOption<number>[]>([])
const apkOptions = ref<ApkOption[]>([])

const selectedProjectId = ref<number | null>(null)
const selectedTaskType = ref<TaskType | null>(null)
const selectedProject = computed(() => projects.value.find((p) => p.id === selectedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))

const taskTypeOptions = computed(() => [
  { label: t('mobile_special.task_types.performance'), value: 'performance' },
  { label: t('mobile_special.task_types.stability'), value: 'stability' },
  { label: t('mobile_special.task_types.fluency'), value: 'fluency' },
])

const sourceTypeOptions = computed(() => [
  { label: t('mobile_special.source_types.apk_only'), value: 'apk_only' },
  { label: t('mobile_special.source_types.monkey'), value: 'monkey' },
])

const deviceScopeOptions = computed(() => [
  { label: t('mobile_special.device_scopes.single_device'), value: 'single_device' },
])

const columns = computed(() => [
  { title: t('mobile_special.columns.name'), key: 'name', dataIndex: 'name' },
  { title: t('mobile_special.columns.task_type'), key: 'task_type', dataIndex: 'task_type', width: 120 },
  { title: t('mobile_special.columns.app_package'), key: 'app_package', dataIndex: 'app_package', width: 220 },
  { title: t('mobile_special.columns.schedule'), key: 'schedule_enabled', dataIndex: 'schedule_enabled', width: 104 },
  { title: t('mobile_special.columns.last_run_at'), key: 'last_run_at', dataIndex: 'last_run_at', width: 168 },
  { title: t('mobile_special.columns.action'), key: 'action', width: 180 },
])

// Drawer state
const drawerVisible = ref(false)
const editingTask = ref<MobileSpecialTaskItem | null>(null)
const advancedOptionsExpanded = ref(false)
const activeTemplateKey = ref<string | null>(null)

type SpecialTaskTemplate = {
  key: string
  label: string
  description: string
  defaultName: string
  task_type: TaskType
  source_type: SourceType
  config_interval: number
  config_duration: number
  config_operation_interval: number
  config_replay_seconds: number
  config_collect_performance: boolean
  config_collect_jank: boolean
  config_collect_incidents: boolean
  config_capture_replay: boolean
  config_capture_device_logs: boolean
  config_capture_screenshot: boolean
}

const taskTemplates: SpecialTaskTemplate[] = [
  {
    key: 'perf_baseline',
    label: '性能摸底基线',
    description: '3s 采样 CPU / 内存 / FPS 与异常',
    defaultName: '性能摸底基线测试',
    task_type: 'performance',
    source_type: 'apk_only',
    config_interval: 3,
    config_duration: 180,
    config_operation_interval: 500,
    config_replay_seconds: 30,
    config_collect_performance: true,
    config_collect_jank: true,
    config_collect_incidents: true,
    config_capture_replay: true,
    config_capture_device_logs: true,
    config_capture_screenshot: true,
  },
  {
    key: 'monkey_stability',
    label: 'Monkey 稳定性压测',
    description: '10 分钟随机探索与 Crash/ANR 捕获',
    defaultName: 'Monkey 稳定性压测',
    task_type: 'stability',
    source_type: 'monkey',
    config_interval: 5,
    config_duration: 600,
    config_operation_interval: 300,
    config_replay_seconds: 30,
    config_collect_performance: true,
    config_collect_jank: true,
    config_collect_incidents: true,
    config_capture_replay: true,
    config_capture_device_logs: true,
    config_capture_screenshot: true,
  },
  {
    key: 'fluency_launch',
    label: '流畅度与卡顿分析',
    description: '2s 高频采集 FPS 与慢帧定位',
    defaultName: '流畅度与卡顿分析',
    task_type: 'fluency',
    source_type: 'apk_only',
    config_interval: 2,
    config_duration: 120,
    config_operation_interval: 500,
    config_replay_seconds: 30,
    config_collect_performance: true,
    config_collect_jank: true,
    config_collect_incidents: true,
    config_capture_replay: true,
    config_capture_device_logs: false,
    config_capture_screenshot: true,
  },
  {
    key: 'long_monkey_explore',
    label: '长稳 Monkey 探索',
    description: '30 分钟受控时长与日志产物留存',
    defaultName: '长稳 Monkey 探索',
    task_type: 'stability',
    source_type: 'monkey',
    config_interval: 5,
    config_duration: 1800,
    config_operation_interval: 500,
    config_replay_seconds: 45,
    config_collect_performance: true,
    config_collect_jank: true,
    config_collect_incidents: true,
    config_capture_replay: true,
    config_capture_device_logs: true,
    config_capture_screenshot: true,
  },
]

const templateDefaultNames = new Set(taskTemplates.map((item) => item.defaultName))
const form = ref<TaskForm>({
  name: '',
  task_type: 'performance' as TaskType,
  source_type: 'apk_only',
  device_scope_type: 'single_device',
  device_id: null as number | null,
  device_group_tag: '',
  apk_id: null as number | null,
  app_package: '',
  schedule_enabled: false,
  cron_expression: '',
  // config fields flattened
  config_interval: 5,
  config_duration: 300,
  config_auto_start: true,
  config_collect_performance: true,
  config_collect_jank: true,
  config_collect_incidents: true,
  config_capture_replay: true,
  config_capture_device_logs: true,
  config_capture_screenshot: true,
  config_replay_seconds: 30,
  config_install_apk: false,
  config_uninstall_before: false,
  config_clear_data_before: false,
  config_uninstall_after: false,
  config_launch_before: false,
  config_launch_activity: '',
  config_operation_interval: 500,
  config_stages: '',
})
const selectedApkPackage = computed(() => findMobileApkPackage(apkOptions.value, form.value.apk_id))

const devicePackages = ref<string[]>([])
const deviceForeground = ref<string | null>(null)
const packageOptions = computed(() => {
  const options: SelectOption<string>[] = []
  const seen = new Set<string>()
  if (selectedApkPackage.value && !seen.has(selectedApkPackage.value)) {
    seen.add(selectedApkPackage.value)
    options.push({ label: selectedApkPackage.value, value: selectedApkPackage.value })
  }
  for (const packageName of devicePackages.value) {
    if (seen.has(packageName)) continue
    seen.add(packageName)
    options.push({
      label: packageName === deviceForeground.value
        ? `${packageName} · ${t('mobile_special.form.device_foreground_tag')}`
        : packageName,
      value: packageName,
    })
  }
  return options
})
const packageHint = computed(() => {
  if (!devicePackages.value.length) return ''
  if (deviceForeground.value) {
    return t('mobile_special.form.device_foreground_hint', { package: deviceForeground.value })
  }
  return t('mobile_special.form.device_packages_loaded', { count: devicePackages.value.length })
})

async function loadDevicePackages(deviceIdArg?: unknown) {
  const deviceId = typeof deviceIdArg === 'number' ? deviceIdArg : form.value.device_id
  if (!deviceId) {
    devicePackages.value = []
    deviceForeground.value = null
    return
  }
  try {
    const result = await loadDevicePackagesAsync(deviceId)
    if (form.value.device_id !== deviceId) return
    devicePackages.value = result.packages
    deviceForeground.value = result.current_package
    if (!form.value.app_package.trim() && result.current_package) {
      form.value.app_package = result.current_package
    }
  } catch {
    devicePackages.value = []
    deviceForeground.value = null
  }
}

function parseProjectId(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

watch(
  () => parseProjectId(route.query.project_id),
  (nextProjectId) => {
    if (nextProjectId === selectedProjectId.value) return
    selectedProjectId.value = nextProjectId
    onProjectChange()
  },
)

onMounted(async () => {
  try {
    const list = await projectApi.list()
    projects.value = list
    const queryPid = parseProjectId(route.query.project_id)
    const initialPid = queryPid && list.some((p) => p.id === queryPid)
      ? queryPid
      : list[0]?.id ?? null
    if (initialPid) {
      selectedProjectId.value = initialPid
      await Promise.all([loadDevices(), loadApks(), loadTasks()])
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.load_failed')))
  }
})

async function loadDevices() {
  if (!selectedProjectId.value) {
    deviceOptions.value = []
    return
  }
  try {
    deviceOptions.value = []
    const devs = await deviceApi.list({})
    deviceOptions.value = devs.map((d) => ({ label: `${d.name || d.serial} (${d.status})`, value: d.id }))
  } catch {}
}

let apkLoadSeq = 0

async function loadApks() {
  const projectId = selectedProjectId.value
  const seq = ++apkLoadSeq
  if (!projectId) {
    apkOptions.value = []
    return
  }
  try {
    apkOptions.value = []
    const apks = await apkApi.list({ project_id: projectId })
    if (seq !== apkLoadSeq || selectedProjectId.value !== projectId) return
    apkOptions.value = buildMobileApkOptions(apks)
  } catch {}
}

function handleApkChange(apkId: unknown) {
  form.value.app_package = typeof apkId === 'number'
    ? findMobileApkPackage(apkOptions.value, apkId)
    : ''
}

let loadTasksSeq = 0
const legacySourceType = ref<SourceType | null>(null)
const legacyDeviceScopeType = ref<DeviceScopeType | null>(null)

async function loadTasks() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    loadTasksSeq += 1
    tasks.value = []
    return
  }
  const seq = ++loadTasksSeq
  loading.value = true
  try {
    const params: { project_id: number; task_type?: TaskType } = { project_id: projectId }
    if (selectedTaskType.value) {
      params.task_type = selectedTaskType.value
    }
    const items = await mobileSpecialApi.listTasks(params)
    if (seq !== loadTasksSeq || selectedProjectId.value !== projectId) return
    tasks.value = items
  } catch (e: unknown) {
    if (seq !== loadTasksSeq || selectedProjectId.value !== projectId) return
    message.error(errorMessage(e, t('mobile_special.msg.load_failed')))
  } finally {
    if (seq === loadTasksSeq) {
      loading.value = false
    }
  }
}

function onProjectChange() {
  loadTasksSeq += 1
  apkLoadSeq += 1
  form.value.apk_id = null
  form.value.app_package = ''
  if (!selectedProjectId.value) {
    tasks.value = []
    apkOptions.value = []
    return
  }
  void Promise.all([loadDevices(), loadApks(), loadTasks()])
}

function formatDate(dateStr: string) {
  return new Date(dateStr).toLocaleString()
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

const advancedOptionsSummary = computed(() => {
  const parts = [`采样 ${form.value.config_interval}s`, `时长 ${form.value.config_duration}s`]
  if (form.value.task_type === 'stability') {
    parts.push(`操作间隔 ${form.value.config_operation_interval}ms`)
  }
  parts.push(form.value.schedule_enabled ? '已启用调度' : '手动触发')
  return parts.join(' · ')
})

function applyTemplate(tpl: SpecialTaskTemplate) {
  activeTemplateKey.value = tpl.key
  legacySourceType.value = null
  const currentName = form.value.name.trim()
  if (!currentName || templateDefaultNames.has(currentName)) {
    form.value.name = tpl.defaultName
  }
  form.value.task_type = tpl.task_type
  form.value.source_type = tpl.source_type
  form.value.config_interval = tpl.config_interval
  form.value.config_duration = tpl.config_duration
  form.value.config_operation_interval = tpl.config_operation_interval
  form.value.config_replay_seconds = tpl.config_replay_seconds
  form.value.config_collect_performance = tpl.config_collect_performance
  form.value.config_collect_jank = tpl.config_collect_jank
  form.value.config_collect_incidents = tpl.config_collect_incidents
  form.value.config_capture_replay = tpl.config_capture_replay
  form.value.config_capture_device_logs = tpl.config_capture_device_logs
  form.value.config_capture_screenshot = tpl.config_capture_screenshot
}

function openCreateWithTemplate(tpl: SpecialTaskTemplate) {
  openCreate()
  applyTemplate(tpl)
}

function openCreate() {
  if (!canModify.value) return
  editingTask.value = null
  activeTemplateKey.value = null
  advancedOptionsExpanded.value = false
  legacySourceType.value = null
  legacyDeviceScopeType.value = null
  form.value = {
    name: '',
    task_type: 'performance',
    source_type: 'apk_only',
    device_scope_type: 'single_device',
    device_id: null,
    device_group_tag: '',
    apk_id: null,
    app_package: '',
    schedule_enabled: false,
    cron_expression: '',
    config_interval: 5,
    config_duration: 300,
    config_auto_start: true,
    config_collect_performance: true,
    config_collect_jank: true,
    config_collect_incidents: true,
    config_capture_replay: true,
    config_capture_device_logs: true,
    config_capture_screenshot: true,
    config_replay_seconds: 30,
    config_install_apk: false,
    config_uninstall_before: false,
    config_clear_data_before: false,
    config_uninstall_after: false,
    config_launch_before: false,
    config_launch_activity: '',
    config_operation_interval: 500,
    config_stages: '',
  }
  drawerVisible.value = true
}

function openEdit(task: MobileSpecialTaskItem) {
  if (!canModify.value) return
  editingTask.value = task
  activeTemplateKey.value = null
  advancedOptionsExpanded.value = false
  const config = task.config_json || {}
  const isKnownSource = task.source_type === 'monkey' || task.source_type === 'apk_only'
  legacySourceType.value = isKnownSource ? null : task.source_type
  legacyDeviceScopeType.value = task.device_scope_type === 'device_group' ? task.device_scope_type : null
  const normalizedSource: SourceType = task.source_type === 'monkey' ? 'monkey' : 'apk_only'
  form.value = {
    name: task.name,
    task_type: task.task_type,
    source_type: normalizedSource,
    device_scope_type: 'single_device',
    device_id: task.device_id ?? null,
    device_group_tag: task.device_group_tag || '',
    apk_id: task.apk_id ?? null,
    app_package: task.app_package || '',
    schedule_enabled: task.schedule_enabled,
    cron_expression: task.cron_expression || '',
    config_interval: (config.interval_seconds as number) || 5,
    config_duration: (config.duration_seconds as number) || 300,
    config_auto_start: config.auto_start !== false,
    config_collect_performance: config.collect_performance !== false,
    config_collect_jank: config.collect_jank !== false,
    config_collect_incidents: config.collect_incidents !== false,
    config_capture_replay: config.capture_replay !== false,
    config_capture_device_logs: config.capture_device_logs !== false,
    config_capture_screenshot: config.capture_screenshot !== false,
    config_replay_seconds: (config.replay_seconds as number) || 30,
    config_install_apk: config.install_apk === true || config.install_before === true,
    config_uninstall_before: config.uninstall_before === true,
    config_clear_data_before: config.clear_data_before === true,
    config_uninstall_after: config.uninstall_after === true,
    config_launch_before: config.launch_before === true,
    config_launch_activity: (config.launch_activity as string) || '',
    config_operation_interval: (config.operation_interval_ms as number) || 500,
    config_stages: config.stages ? JSON.stringify(config.stages, null, 2) : '',
  }
  if (!form.value.app_package) {
    handleApkChange(form.value.apk_id)
  }
  if (form.value.device_scope_type === 'single_device') {
    void loadDevicePackages()
  }
  drawerVisible.value = true
}

function resetForm() {
  editingTask.value = null
  activeTemplateKey.value = null
  advancedOptionsExpanded.value = false
  legacySourceType.value = null
  legacyDeviceScopeType.value = null
  drawerVisible.value = false
}

async function handleSave() {
  if (!canModify.value) return
  if (!form.value.name.trim()) {
    message.warning(t('mobile_special.form.name'))
    return
  }
  if (!selectedProjectId.value) {
    message.warning(t('mobile_special.select_project'))
    return
  }

  saving.value = true
  try {
    let stages: unknown = undefined
    if (form.value.config_stages) {
      try {
        stages = JSON.parse(form.value.config_stages)
      } catch {
        message.warning(t('mobile_special.msg.save_failed'))
        saving.value = false
        return
      }
    }

    const data = {
      name: form.value.name.trim(),
      project_id: selectedProjectId.value!,
      task_type: form.value.task_type,
      source_type: legacySourceType.value ?? form.value.source_type,
      device_scope_type: legacyDeviceScopeType.value ?? form.value.device_scope_type,
      device_id: form.value.device_id,
      device_group_tag: form.value.device_group_tag || undefined,
      apk_id: form.value.apk_id,
      app_package: form.value.app_package || undefined,
      schedule_enabled: form.value.schedule_enabled,
      cron_expression: form.value.cron_expression || undefined,
      config_json: {
        interval_seconds: form.value.config_interval,
        duration_seconds: form.value.config_duration,
        auto_start: form.value.config_auto_start,
        collect_performance: form.value.config_collect_performance,
        collect_jank: form.value.config_collect_jank,
        collect_incidents: form.value.config_collect_incidents,
        capture_replay: form.value.config_capture_replay,
        capture_device_logs: form.value.config_capture_device_logs,
        capture_screenshot: form.value.config_capture_screenshot,
        capture_on_incident: true,
        replay_seconds: form.value.config_replay_seconds,
        install_apk: form.value.config_install_apk,
        uninstall_before: form.value.config_uninstall_before,
        clear_data_before: form.value.config_clear_data_before,
        uninstall_after: form.value.config_uninstall_after,
        launch_before: form.value.config_launch_before,
        launch_activity: form.value.config_launch_activity.trim() || undefined,
        operation_interval_ms: form.value.config_operation_interval,
        stages,
      },
    }

    if (editingTask.value) {
      await mobileSpecialApi.updateTask(editingTask.value.id, data)
      message.success(t('mobile_special.msg.save_success'))
    } else {
      await mobileSpecialApi.createTask(data)
      message.success(t('mobile_special.msg.create_success'))
    }
    drawerVisible.value = false
    await loadTasks()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function triggerRun(task: MobileSpecialTaskItem) {
  if (triggeringTaskId.value !== null) return
  triggeringTaskId.value = task.id
  try {
    const run = await mobileSpecialApi.triggerTask(task.id, {})
    message.success(`${t('mobile_special.msg.run_started')} (Run #${run.id})`)
    await router.push(`/mobile-special/reports/${run.id}`)
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.run_failed')))
  } finally {
    if (triggeringTaskId.value === task.id) {
      triggeringTaskId.value = null
    }
  }
}

async function handleDelete(id: number) {
  try {
    await mobileSpecialApi.deleteTask(id)
    message.success(t('mobile_special.msg.delete_success'))
    await loadTasks()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('mobile_special.msg.delete_failed')))
  }
}
</script>

<style scoped>
.empty-template-bar,
.quick-templates-section {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  margin-bottom: var(--space-2);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.empty-template-head,
.quick-templates-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.empty-template-head strong,
.quick-templates-head strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
}
.empty-template-head span,
.quick-templates-head span {
  font-size: 12px;
  color: var(--c-text-secondary);
}
.quick-template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: var(--space-2);
}
.template-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-elevated);
  color: var(--c-text);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--duration-fast) var(--ease-standard), background-color var(--duration-fast) var(--ease-standard);
}
.template-card:hover {
  border-color: var(--c-primary-border-hover);
  background: var(--c-primary-soft);
}
.template-card.active {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}
.template-card-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--c-text);
  word-break: normal;
  overflow-wrap: break-word;
}
.template-card-desc {
  font-size: 11.5px;
  color: var(--c-text-secondary);
  line-height: 1.4;
  word-break: normal;
  overflow-wrap: break-word;
}
.task-name-link,
.task-name-text,
.task-package-label {
  display: inline-block;
  font-weight: 500;
  word-break: normal;
  overflow-wrap: break-word;
  white-space: normal;
}
.task-package-label {
  font-weight: 400;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text-secondary);
}
.advanced-options-section {
  margin: var(--space-3) 0;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  overflow: hidden;
}
.advanced-options-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  width: 100%;
  padding: var(--space-3);
  border: 0;
  background: transparent;
  color: var(--c-text);
  text-align: left;
  cursor: pointer;
}
.advanced-options-toggle:hover {
  background: var(--c-bg-muted);
}
.advanced-toggle-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.advanced-toggle-main strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
}
.advanced-summary {
  font-size: 12px;
  color: var(--c-text-secondary);
}
.advanced-toggle-action {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-primary);
  flex-shrink: 0;
}
.advanced-options-body {
  padding: 0 var(--space-3) var(--space-3);
  border-top: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
}
.form-hint {
  margin-left: 10px;
  color: var(--c-text-tertiary);
  font-size: 12px;
}
</style>
