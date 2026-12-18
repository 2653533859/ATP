<template>
  <div class="page-shell system-page run-retention-page">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.run_retention.title') }}</h2>
        <p class="page-subtitle">{{ t('system_pages.run_retention.subtitle') }}</p>
      </div>
    </div>

    <a-card class="filter-card page-panel" :bordered="false">
      <a-form layout="inline" :model="filter" class="retention-filter-form">
        <a-form-item :label="t('system_pages.run_retention.retention_days')">
          <a-input-number
            v-model:value="filter.days"
            :min="1"
            :max="3650"
            class="retention-days-input"
            :placeholder="t('system_pages.run_retention.days_placeholder')"
          />
        </a-form-item>
        <a-form-item :label="isEn ? 'Preview Scope' : '预览范围'">
          <div class="retention-scope-group" role="group" :aria-label="isEn ? 'Preview Scope' : '预览范围'">
            <a-button
              size="small"
              :type="previewScope === 'all' ? 'primary' : 'default'"
              data-test="retention-scope-all"
              @click="previewScope = 'all'"
            >
              {{ isEn ? 'All (Global + Projects)' : '全部范围（全局 + 项目）' }}
            </a-button>
            <a-button
              size="small"
              :type="previewScope === 'global' ? 'primary' : 'default'"
              data-test="retention-scope-global"
              @click="previewScope = 'global'"
            >
              {{ isEn ? 'Global Only' : '仅全局默认' }}
            </a-button>
            <a-button
              size="small"
              :type="previewScope === 'project' ? 'primary' : 'default'"
              data-test="retention-scope-project"
              @click="previewScope = 'project'"
            >
              {{ isEn ? 'Project Overrides' : '仅项目覆盖' }}
            </a-button>
          </div>
        </a-form-item>
        <a-form-item :label="isEn ? 'Active Project' : '关联项目'">
          <a-select
            v-model:value="selectedProjectId"
            allow-clear
            class="retention-project-select"
            data-test="retention-project-select"
            :placeholder="isEn ? 'All projects' : '全部项目（未锁定单项目）'"
            :options="projectFilterOptions"
          />
        </a-form-item>
        <a-form-item>
          <div class="retention-filter-actions">
            <a-button
              type="primary"
              data-test="retention-generate-preview-btn"
              :loading="previewLoading || perProjectLoading"
              @click="loadAllPreviews"
            >
              {{ t('system_pages.run_retention.generate_preview') }}
            </a-button>
            <a-button
              data-test="retention-per-project-preview-btn"
              :loading="perProjectLoading"
              @click="loadPerProjectPreview"
            >
              {{ t('system_pages.run_retention.per_project_preview') }}
            </a-button>
          </div>
        </a-form-item>
      </a-form>
    </a-card>

    <a-alert
      type="info"
      show-icon
      class="retention-scope-banner"
      data-test="retention-scope-summary"
      :message="scopeBannerTitle"
      :description="scopeBannerDescription"
    />

    <a-row :gutter="[16, 16]">
      <a-col v-if="previewScope !== 'project'" :xs="24" :md="previewScope === 'all' ? 12 : 24">
        <a-card class="page-panel" :loading="previewLoading" data-test="global-preview-card">
          <template #title>
            <div class="retention-card-title">
              <span>{{ t('system_pages.run_retention.preview_title') }}</span>
              <a-tag color="blue">{{ isEn ? 'Global Default Scope' : '全局默认范围（排除独立覆盖项目）' }}</a-tag>
            </div>
          </template>
          <a-empty
            v-if="!preview"
            :description="t('system_pages.run_retention.no_preview')"
          />
          <a-descriptions v-else :column="1" size="small">
            <a-descriptions-item :label="t('system_pages.run_retention.retention_days')">
              {{ preview.retention_days }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.cutoff')">
              {{ formatTime(preview.cutoff) }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.plan_runs')">
              {{ preview.plan_runs }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.suite_runs')">
              {{ preview.suite_runs }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.test_runs')">
              {{ preview.test_runs }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.mobile_runs')">
              {{ preview.mobile_runs }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.performance_runs')">
              {{ preview.performance_runs ?? 0 }}
            </a-descriptions-item>
            <a-descriptions-item :label="t('system_pages.run_retention.estimated_objects')">
              {{ preview.estimated_objects }}
              <a-tag v-if="preview.estimated_objects_sampled" color="orange" class="inline-tag">
                {{ t('system_pages.run_retention.estimated_objects_sampled') }}
              </a-tag>
            </a-descriptions-item>
          </a-descriptions>
        </a-card>
      </a-col>

      <a-col v-if="previewScope !== 'global'" :xs="24" :md="previewScope === 'all' ? 12 : 24">
        <a-card class="page-panel" :loading="perProjectLoading" data-test="project-preview-card">
          <template #title>
            <div class="retention-card-title">
              <span>{{ t('system_pages.run_retention.per_project_title') }}</span>
              <a-tag color="purple">
                {{
                  selectedProjectId
                    ? (isEn ? `Project #${selectedProjectId}` : `项目覆盖 · ${selectedProjectLabel}`)
                    : (isEn ? 'Project Override Scope' : '项目覆盖范围')
                }}
              </a-tag>
            </div>
          </template>
          <a-empty
            v-if="!perProject"
            :description="t('system_pages.run_retention.no_per_project')"
          />
          <template v-else>
            <a-alert
              :message="t('system_pages.run_retention.per_project_note')"
              type="info"
              show-icon
              class="retention-inner-alert"
            />
            <a-table
              :columns="projectColumns"
              :data-source="displayedOverrideProjects"
              :pagination="false"
              :scroll="{ x: 720 }"
              row-key="project_id"
              size="small"
              :locale="{ emptyText: projectEmptyText }"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'project_name'">
                  <div class="retention-project-name">
                    <span>{{ record.project_name }}</span>
                    <a-tag v-if="selectedProjectId === record.project_id" color="blue">
                      {{ isEn ? 'Active' : '当前选中' }}
                    </a-tag>
                  </div>
                </template>
                <template v-else-if="column.key === 'estimated_objects'">
                  {{ record.estimated_objects }}
                  <a-tag v-if="record.estimated_objects_sampled" color="orange" class="inline-tag">
                    {{ t('system_pages.run_retention.estimated_objects_sampled') }}
                  </a-tag>
                </template>
                <template v-else-if="column.key === 'performance_runs'">
                  {{ record.performance_runs ?? 0 }}
                </template>
              </template>
            </a-table>
            <a-descriptions :column="1" size="small" class="retention-global-ref">
              <a-descriptions-item :label="t('system_pages.run_retention.global_days')">
                {{ perProject.global.retention_days }}
              </a-descriptions-item>
              <a-descriptions-item :label="t('system_pages.run_retention.global_test_runs')">
                {{ perProject.global.test_runs }}
              </a-descriptions-item>
              <a-descriptions-item :label="t('system_pages.run_retention.global_mobile_runs')">
                {{ perProject.global.mobile_runs }}
              </a-descriptions-item>
              <a-descriptions-item :label="t('system_pages.run_retention.global_performance_runs')">
                {{ perProject.global.performance_runs ?? 0 }}
              </a-descriptions-item>
              <a-descriptions-item :label="t('system_pages.run_retention.estimated_objects')">
                {{ perProject.global.estimated_objects }}
                <a-tag v-if="perProject.global.estimated_objects_sampled" color="orange" class="inline-tag">
                  {{ t('system_pages.run_retention.estimated_objects_sampled') }}
                </a-tag>
              </a-descriptions-item>
            </a-descriptions>
          </template>
        </a-card>
      </a-col>
    </a-row>

    <a-card class="page-panel retention-execute-card" :bordered="false" data-test="retention-execute-panel">
      <div class="retention-execute-bar">
        <div class="retention-execute-summary">
          <div class="retention-execute-tags">
            <a-tag>{{ isEn ? 'Execution Scope: Global + Project Overrides' : '执行范围：全局默认 + 全部项目覆盖' }}</a-tag>
            <span class="retention-scope-stat">
              {{ isEn ? `Global: ${globalToDelete}` : `全局待清理 ${globalToDelete} 条` }}
            </span>
            <span class="retention-scope-stat">
              {{ isEn ? `Project Overrides: ${projectOverridesToDelete}` : `项目覆盖待清理 ${projectOverridesToDelete} 条` }}
            </span>
            <span class="retention-scope-stat is-total">
              {{ isEn ? `Total: ${totalToDelete} runs / ${estimatedObjectsToDelete} objects` : `合计 ${totalToDelete} 条执行记录 · 预估 ${estimatedObjectsToDelete} 个对象` }}
            </span>
          </div>
          <span class="muted-text">
            {{ t('system_pages.run_retention.execute_hint') }}
          </span>
        </div>
        <a-button
          danger
          type="primary"
          data-test="run-retention-execute-btn"
          :loading="executeLoading"
          :disabled="!previewsReady || totalToDelete === 0"
          @click="confirmExecute"
        >
          {{ t('system_pages.run_retention.execute_cleanup') }}
        </a-button>
      </div>
    </a-card>

    <a-card v-if="lastResult" class="page-panel" :title="t('system_pages.run_retention.last_result_title')" :bordered="false">
      <a-descriptions :column="2" size="small">
        <a-descriptions-item :label="t('system_pages.run_retention.retention_days')">
          {{ lastResult.retention_days }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.cutoff')">
          {{ formatTime(lastResult.cutoff) }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.plan_runs')">
          {{ lastResult.plan_runs }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.suite_runs')">
          {{ lastResult.suite_runs }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.test_runs')">
          {{ lastResult.test_runs }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.mobile_runs')">
          {{ lastResult.mobile_runs }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.performance_runs')">
          {{ lastResult.performance_runs ?? 0 }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('system_pages.run_retention.deleted_objects')">
          {{ lastResult.deleted_objects }}
        </a-descriptions-item>
      </a-descriptions>
      <a-table
        v-if="lastResult.projects.length"
        :columns="projectResultColumns"
        :data-source="lastResult.projects"
        :pagination="false"
        :scroll="{ x: 720 }"
        row-key="project_id"
        size="small"
        class="retention-result-table"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'performance_runs'">
            {{ record.performance_runs ?? 0 }}
          </template>
        </template>
      </a-table>
    </a-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { formatLocalDateTime } from '@/utils/dateTime'
import { projectIdFromQuery } from '@/utils/projectContext'
import {
  adminRunRetentionApi,
  projectApi,
  type ProjectItem,
  type RunRetentionExecuteResult,
  type RunRetentionPerProjectPreview,
  type RunRetentionPreview,
} from '@/api'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const route = useRoute()

const filter = reactive<{ days?: number }>({ days: undefined })
const previewScope = ref<'all' | 'global' | 'project'>('all')
const activeRouteProjectId = computed(() => projectIdFromQuery(route?.query?.project_id))
const selectedProjectId = ref<number | undefined>(activeRouteProjectId.value)
const projects = ref<ProjectItem[]>([])
const preview = ref<RunRetentionPreview | null>(null)
const previewedDays = ref<number | undefined>(undefined)
const perProject = ref<RunRetentionPerProjectPreview | null>(null)
const lastResult = ref<RunRetentionExecuteResult | null>(null)

const previewLoading = ref(false)
const perProjectLoading = ref(false)
const executeLoading = ref(false)
let previewSeq = 0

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

const globalToDelete = computed(() => {
  if (!preview.value) return 0
  return (
    preview.value.plan_runs +
    preview.value.suite_runs +
    preview.value.test_runs +
    preview.value.mobile_runs +
    (preview.value.performance_runs ?? 0)
  )
})

const projectOverridesToDelete = computed(() => {
  if (!perProject.value) return 0
  return perProject.value.projects.reduce(
    (total, project) =>
      total + project.plan_runs + project.suite_runs + project.test_runs + project.mobile_runs + (project.performance_runs ?? 0),
    0,
  )
})

const totalToDelete = computed(() => {
  if (!preview.value || !perProject.value) return 0
  return globalToDelete.value + projectOverridesToDelete.value
})

const projectFilterOptions = computed(() => {
  const seen = new Map<number, string>()
  for (const project of projects.value) {
    seen.set(project.id, project.name)
  }
  for (const project of perProject.value?.projects ?? []) {
    if (!seen.has(project.project_id)) {
      seen.set(project.project_id, project.project_name)
    }
  }
  return Array.from(seen.entries()).map(([id, name]) => ({ label: name, value: id }))
})

const selectedProjectLabel = computed(() => {
  if (!selectedProjectId.value) return ''
  return (
    projectFilterOptions.value.find((item) => item.value === selectedProjectId.value)?.label ??
    `#${selectedProjectId.value}`
  )
})

const activeOverrideProject = computed(() => {
  if (!selectedProjectId.value || !perProject.value) return undefined
  return perProject.value.projects.find((item) => item.project_id === selectedProjectId.value)
})

const displayedOverrideProjects = computed(() => {
  const list = perProject.value?.projects ?? []
  if (!selectedProjectId.value) return list
  return list.filter((item) => item.project_id === selectedProjectId.value)
})

const projectEmptyText = computed(() => {
  if (selectedProjectId.value && perProject.value) {
    return isEn.value
      ? `Project "${selectedProjectLabel.value}" has no custom retention override and follows global retention.`
      : `当前项目「${selectedProjectLabel.value}」未设置独立保留天数覆盖，沿用全局默认策略。`
  }
  return t('system_pages.run_retention.no_overrides')
})

const scopeBannerTitle = computed(() => {
  if (selectedProjectId.value) {
    return isEn.value
      ? `Preview Scope: Global Default + Active Project (${selectedProjectLabel.value})`
      : `当前预览范围：全局默认策略 + 关联项目「${selectedProjectLabel.value}」`
  }
  return isEn.value
    ? 'Preview Scope: Global Default + All Project Overrides (Read-Only)'
    : '当前预览范围：全局默认策略 + 全部项目独立覆盖（仅只读预览，不触发清理）'
})

const scopeBannerDescription = computed(() => {
  if (selectedProjectId.value) {
    if (activeOverrideProject.value) {
      const ov = activeOverrideProject.value
      const runsCount = ov.plan_runs + ov.suite_runs + ov.test_runs + ov.mobile_runs + (ov.performance_runs ?? 0)
      return isEn.value
        ? `Project "${ov.project_name}" overrides global retention with ${ov.retention_days} days (${runsCount} runs, ${ov.estimated_objects} estimated objects). Global preview excludes override projects to prevent double counting.`
        : `项目「${ov.project_name}」已配置独立保留天数（${ov.retention_days} 天），待清理 ${runsCount} 条执行记录、预估 ${ov.estimated_objects} 个对象；左侧全局预览已自动排除该项目，避免重复统计。`
    }
    if (perProject.value) {
      return isEn.value
        ? `Project "${selectedProjectLabel.value}" inherits the global default retention policy and is included in the Global Default Preview.`
        : `项目「${selectedProjectLabel.value}」未设置独立覆盖天数，当前沿用全局默认策略并计入左侧“全局清理预览”。`
    }
  }
  const overrideCount = perProject.value?.projects.length ?? 0
  return isEn.value
    ? `Global preview covers projects without custom overrides; per-project preview lists ${overrideCount} override project(s). Generating previews never runs destructive cleanup.`
    : `全局清理预览仅统计未设置覆盖的项目；按项目预览列出 ${overrideCount} 个已配置独立覆盖天数的项目。任何预览操作均不会执行实际删除。`
})

const estimatedObjectsToDelete = computed(() => {
  if (!preview.value || !perProject.value) return 0
  return preview.value.estimated_objects + perProject.value.projects.reduce(
    (total, project) => total + project.estimated_objects,
    0,
  )
})

const estimatedObjectsSampled = computed(() => {
  if (!preview.value || !perProject.value) return false
  return preview.value.estimated_objects_sampled || perProject.value.projects.some(project => project.estimated_objects_sampled)
})

const previewsReady = computed(() => Boolean(preview.value && perProject.value))

const projectColumns = computed(() => [
  { title: t('system_pages.run_retention.col.project_id'), dataIndex: 'project_id', key: 'project_id', width: 80 },
  { title: t('system_pages.run_retention.col.project_name'), dataIndex: 'project_name', key: 'project_name' },
  { title: t('system_pages.run_retention.col.retention_days'), dataIndex: 'retention_days', key: 'retention_days', width: 100 },
  { title: t('system_pages.run_retention.col.plan_runs'), dataIndex: 'plan_runs', key: 'plan_runs', width: 100 },
  { title: t('system_pages.run_retention.col.suite_runs'), dataIndex: 'suite_runs', key: 'suite_runs', width: 100 },
  { title: t('system_pages.run_retention.col.test_runs'), dataIndex: 'test_runs', key: 'test_runs', width: 100 },
  { title: t('system_pages.run_retention.col.mobile_runs'), dataIndex: 'mobile_runs', key: 'mobile_runs', width: 100 },
  { title: t('system_pages.run_retention.col.performance_runs'), dataIndex: 'performance_runs', key: 'performance_runs', width: 110 },
  {
    title: t('system_pages.run_retention.col.estimated_objects'),
    dataIndex: 'estimated_objects',
    key: 'estimated_objects',
    width: 150,
  },
])

const projectResultColumns = computed(() => [
  { title: t('system_pages.run_retention.col.project_id'), dataIndex: 'project_id', key: 'project_id', width: 80 },
  { title: t('system_pages.run_retention.col.project_name'), dataIndex: 'project_name', key: 'project_name' },
  { title: t('system_pages.run_retention.col.retention_days'), dataIndex: 'retention_days', key: 'retention_days', width: 100 },
  { title: t('system_pages.run_retention.col.plan_runs'), dataIndex: 'plan_runs', key: 'plan_runs', width: 100 },
  { title: t('system_pages.run_retention.col.suite_runs'), dataIndex: 'suite_runs', key: 'suite_runs', width: 100 },
  { title: t('system_pages.run_retention.col.test_runs'), dataIndex: 'test_runs', key: 'test_runs', width: 100 },
  { title: t('system_pages.run_retention.col.mobile_runs'), dataIndex: 'mobile_runs', key: 'mobile_runs', width: 100 },
  { title: t('system_pages.run_retention.col.performance_runs'), dataIndex: 'performance_runs', key: 'performance_runs', width: 110 },
  { title: t('system_pages.run_retention.col.deleted_objects'), dataIndex: 'deleted_objects', key: 'deleted_objects', width: 120 },
])

function formatTime(value: string | undefined | null): string {
  return formatLocalDateTime(value)
}

async function loadPreview() {
  const seq = ++previewSeq
  const requestedDays = filter.days
  previewLoading.value = true
  try {
    const nextPreview = await adminRunRetentionApi.preview(requestedDays)
    if (seq !== previewSeq || filter.days !== requestedDays) return
    preview.value = nextPreview
    previewedDays.value = requestedDays
  } catch (e: unknown) {
    if (seq !== previewSeq) return
    message.error(errorMessage(e, t('system_pages.run_retention.preview_failed')))
  } finally {
    if (seq === previewSeq) {
      previewLoading.value = false
    }
  }
}

async function loadPerProjectPreview() {
  perProjectLoading.value = true
  try {
    perProject.value = await adminRunRetentionApi.perProjectPreview()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.run_retention.preview_failed')))
  } finally {
    perProjectLoading.value = false
  }
}

async function loadAllPreviews() {
  await Promise.all([loadPreview(), loadPerProjectPreview()])
}

function confirmExecute() {
  if (!previewsReady.value || totalToDelete.value === 0 || executeLoading.value) return
  Modal.confirm({
    title: t('system_pages.run_retention.execute_cleanup'),
    content: t(estimatedObjectsSampled.value
      ? 'system_pages.run_retention.confirm_execute_sampled'
      : 'system_pages.run_retention.confirm_execute', {
      total: totalToDelete.value,
      objects: estimatedObjectsToDelete.value,
    }),
    okText: t('common.confirm'),
    cancelText: t('common.cancel'),
    okButtonProps: { danger: true },
    onOk: handleExecute,
  })
}

async function handleExecute() {
  const daysToRun = previewedDays.value
  executeLoading.value = true
  try {
    lastResult.value = await adminRunRetentionApi.run(daysToRun)
    message.success(t('system_pages.run_retention.execute_success'))
    // 两类预览都要刷新，避免项目级卡片继续展示清理前的旧数量。
    await loadAllPreviews()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.run_retention.execute_failed')))
  } finally {
    executeLoading.value = false
  }
}

async function loadProjectsCatalog() {
  if (typeof projectApi?.list !== 'function') return
  try {
    projects.value = await projectApi.list()
  } catch {
    projects.value = []
  }
}

watch([() => filter.days, previewScope, selectedProjectId], () => {
  previewSeq += 1
  preview.value = null
  previewedDays.value = undefined
}, { flush: 'sync' })

watch(activeRouteProjectId, (nextId) => {
  selectedProjectId.value = nextId
})

onMounted(() => {
  selectedProjectId.value = activeRouteProjectId.value
  void loadProjectsCatalog()
})
</script>

<style scoped>
.retention-filter-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-3);
}

.retention-filter-form :deep(.ant-form-item) {
  margin-inline-end: 0;
  margin-bottom: 0;
}

.retention-days-input {
  width: 160px;
}

.retention-project-select {
  width: 220px;
  max-width: 100%;
}

.retention-scope-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

.retention-filter-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.retention-card-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.retention-project-name {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.retention-inner-alert {
  margin-bottom: var(--space-3);
}

.retention-global-ref {
  margin-top: var(--space-4);
}

.retention-execute-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.retention-execute-summary {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}

.retention-execute-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.retention-scope-stat {
  font-size: 13px;
  color: var(--c-text-secondary);
  font-variant-numeric: tabular-nums;
}

.retention-scope-stat.is-total {
  color: var(--c-text);
  font-weight: 600;
}

.retention-result-table {
  margin-top: var(--space-4);
}

.inline-tag {
  margin-left: var(--space-2);
}

.filter-card {
  background: var(--c-bg-subtle);
}
</style>
