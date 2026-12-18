<template>
  <div class="page-shell system-page global-variable-page">
    <div class="page-hero gv-hero">
      <div class="gv-heading-main">
        <div class="gv-title-row">
          <h2 class="page-title">{{ t('system_pages.global_variable.title') }}</h2>
          <a-tag
            :color="selectedScope === 'global' ? 'blue' : 'purple'"
            class="gv-scope-badge"
            data-test="scope-badge"
          >
            {{ scopeBadgeText }}
          </a-tag>
        </div>
        <p class="page-subtitle gv-scope-subtitle" data-test="scope-subtitle">
          {{ scopeSubtitleText }}
        </p>
      </div>
      <div class="gv-actions">
        <div class="gv-scope-switch" role="tablist" :aria-label="scopeSwitchAria">
          <button
            type="button"
            role="tab"
            class="gv-scope-tab"
            :class="{ active: selectedScope === 'global' }"
            :aria-selected="selectedScope === 'global'"
            data-test="scope-global"
            @click="switchScope('global')"
          >
            {{ platformScopeLabel }}
          </button>
          <button
            type="button"
            role="tab"
            class="gv-scope-tab"
            :class="{ active: selectedScope === 'project' }"
            :aria-selected="selectedScope === 'project'"
            data-test="scope-project"
            @click="switchScope('project')"
          >
            {{ projectScopeLabel }}
          </button>
        </div>
        <a-select
          v-if="selectedScope === 'project'"
          v-model:value="(selectedProjectId as number | undefined)"
          :placeholder="t('mobile_special.select_project')"
          class="gv-project-select"
          allow-clear
          :loading="projectsLoading"
          :options="projectOptions"
          data-test="project-select"
          @change="onProjectChange"
        />
        <a-button type="primary" :disabled="!canCreate" data-test="create-variable-btn" @click="openCreate">
          {{ t('system_pages.global_variable.new') }}
        </a-button>
      </div>
    </div>

    <div v-if="loadError" class="gv-state-panel is-error" role="alert" data-test="gv-error-state">
      <strong class="gv-state-title">{{ t('system_pages.global_variable.msg.load_failed') }}</strong>
      <p class="gv-state-desc">{{ loadError }}</p>
      <a-button type="primary" data-test="gv-retry-btn" @click="loadVariables">{{ retryLabel }}</a-button>
    </div>

    <div
      v-else-if="selectedScope === 'project' && !selectedProjectId"
      class="gv-state-panel"
      data-test="gv-select-project-state"
    >
      <a-empty :description="selectProjectPrompt">
        <p class="gv-state-desc">{{ selectProjectHint }}</p>
      </a-empty>
    </div>

    <a-spin v-else :spinning="loading">
      <a-card class="table-panel" :bordered="false">
        <a-table
          :data-source="variables"
          :columns="columns"
          :locale="{ emptyText: t('common.no_data') }"
          :pagination="{ pageSize: 20 }"
          :scroll="{ x: 780 }"
          row-key="id"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'key'">
              <code class="gv-key-code">{{ record.key }}</code>
            </template>
            <template v-else-if="column.key === 'value'">
              <span v-if="record.is_secret" class="gv-secret-cell">
                <span>{{ revealedValues[record.id] ?? record.value }}</span>
                <a-button
                  v-if="canMutateVariable(asVariable(record))"
                  type="link"
                  size="small"
                  @click="toggleReveal(asVariable(record))"
                >
                  {{ revealedValues[record.id] ? t('system_pages.global_variable.hide') : t('system_pages.global_variable.show') }}
                </a-button>
              </span>
              <span v-else>{{ record.value }}</span>
            </template>
            <template v-else-if="column.key === 'is_secret'">
              <a-tag :color="record.is_secret ? 'red' : 'default'">
                {{ record.is_secret ? t('common.yes') : t('common.no') }}
              </a-tag>
            </template>
            <template v-else-if="column.key === 'scope_type'">
              <a-tag :color="record.scope_type === 'global' ? 'blue' : 'purple'">
                {{ record.scope_type === 'global' ? platformScopeTag : projectScopeTag(record.project_id) }}
              </a-tag>
            </template>
            <template v-else-if="column.key === 'description'">
              <a-tooltip v-if="record.description" :title="record.description">
                <span class="gv-desc-cell" data-test="gv-desc-cell">{{ record.description }}</span>
              </a-tooltip>
              <span v-else class="gv-desc-muted">—</span>
            </template>
            <template v-else-if="column.key === 'action'">
              <a-button v-if="canMutateVariable(asVariable(record))" type="link" size="small" @click="openEdit(asVariable(record))">
                {{ t('common.edit') }}
              </a-button>
              <a-popconfirm v-if="canMutateVariable(asVariable(record))" :title="t('system_pages.global_variable.confirm_delete')" @confirm="handleDelete(record.id)">
                <a-button type="link" size="small" danger>{{ t('common.delete') }}</a-button>
              </a-popconfirm>
            </template>
          </template>
        </a-table>
      </a-card>
    </a-spin>

    <!-- Create/Edit Modal -->
    <a-modal
      v-model:open="showModal"
      :title="editingVar ? t('system_pages.global_variable.edit') : t('system_pages.global_variable.new')"
      :confirm-loading="saving"
      width="540px"
      centered
      @ok="handleSave"
      @cancel="resetForm"
    >
      <a-form layout="vertical">
        <a-form-item :label="scopeFieldLabel">
          <a-tag :color="form.scope_type === 'global' ? 'blue' : 'purple'">
            {{ form.scope_type === 'global' ? platformScopeLabel : projectScopeLabel }}
          </a-tag>
        </a-form-item>
        <a-form-item :label="t('common.name')" required>
          <a-input v-model:value="form.key" :placeholder="t('system_pages.global_variable.key_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('system_pages.global_variable.value')" :required="!editingVar || !editingVar.is_secret">
          <a-input-password v-model:value="form.value" :placeholder="t('system_pages.global_variable.value_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('system_pages.global_variable.secret_storage')">
          <a-switch v-model:checked="form.is_secret" />
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-textarea v-model:value="form.description" :rows="2" :placeholder="t('system_pages.global_variable.desc_placeholder')" />
        </a-form-item>
        <a-form-item v-if="form.scope_type === 'project'" :label="t('common.project')" required style="margin-bottom: 0">
          <a-select
            v-model:value="(form.project_id as number | undefined)"
            :placeholder="t('system_pages.global_variable.select_project')"
            :options="editableProjectOptions"
            :disabled="Boolean(editingVar)"
          />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { globalVariableApi, projectApi, type GlobalVariableItem, type ProjectItem, type ScopeType } from '@/api'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { useAuthStore } from '@/stores/auth'
import { canEditProjectByRole, canManageSystem } from '@/utils/permissions'
// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asVariable = (record: unknown) => record as GlobalVariableItem

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const projectsLoading = ref(false)
const saving = ref(false)
const loadError = ref<string | null>(null)
const variables = ref<GlobalVariableItem[]>([])
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])
const editableProjectOptions = computed(() =>
  projects.value
    .filter((project) => canEditProjectByRole(auth.user?.role, project.current_user_role))
    .map((project) => ({ label: project.name, value: project.id })),
)

const selectedScope = ref<'global' | 'project'>('global')
const selectedProjectId = ref<number | null>(null)
const revealedValues = ref<Record<number, string>>({})

let loadRequestSeq = 0
const revealRequestSeq = new Map<number, number>()

const platformScopeLabel = computed(() => (isEn.value ? 'Platform-level' : '平台级变量'))
const projectScopeLabel = computed(() => (isEn.value ? 'Project-level' : '项目级变量'))
const platformScopeTag = computed(() => (isEn.value ? 'Platform' : '平台级'))
const scopeSwitchAria = computed(() => (isEn.value ? 'Variable scope' : '变量作用域'))
const scopeFieldLabel = computed(() => (isEn.value ? 'Scope' : '作用域'))
const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))
const selectProjectPrompt = computed(() => (isEn.value ? 'Select a project first' : '请先选择所属项目'))
const selectProjectHint = computed(() =>
  isEn.value
    ? 'Project-level variables are isolated per project. Choose a project above to view or create variables.'
    : '项目级变量按项目隔离存储；请在上方选择项目后查看或新建变量。',
)

const currentProject = computed(() =>
  projects.value.find((item) => item.id === selectedProjectId.value) ?? null,
)

const scopeBadgeText = computed(() => {
  if (selectedScope.value === 'global') {
    return isEn.value ? 'Platform · Global' : '平台级 · 全局生效'
  }
  if (currentProject.value) {
    return isEn.value ? `Project · ${currentProject.value.name}` : `项目级 · ${currentProject.value.name}`
  }
  return isEn.value ? 'Project · Unselected' : '项目级 · 未选项目'
})

const scopeSubtitleText = computed(() => {
  if (selectedScope.value === 'global') {
    return isEn.value
      ? 'Platform-level variables apply across all projects (admin-managed).'
      : '平台级变量对所有项目全局生效（由管理员统一维护）。'
  }
  if (currentProject.value) {
    return isEn.value
      ? 'Scoped exclusively to the selected project; switching projects clears prior values and revealed secrets.'
      : '仅在当前所选项目内生效；切换项目或作用域时自动清空旧视图与明文状态。'
  }
  return isEn.value
    ? 'Choose a project to manage variables scoped exclusively to that project.'
    : '请选择一个项目，以管理仅在该项目范围内生效的变量。'
})

function projectScopeTag(projectId?: number | null) {
  if (!projectId) return t('system_pages.global_variable.project')
  if (selectedScope.value === 'project' && selectedProjectId.value === projectId) {
    return t('system_pages.global_variable.project')
  }
  const name = projects.value.find((item) => item.id === projectId)?.name
  return name ? `${t('system_pages.global_variable.project')} · ${name}` : `${t('system_pages.global_variable.project')} #${projectId}`
}

const canCreate = computed(() => {
  if (selectedScope.value === 'global') return canManageSystem(auth.user?.role)
  const project = currentProject.value
  return Boolean(project && canEditProjectByRole(auth.user?.role, project.current_user_role))
})

function canMutateVariable(variable: GlobalVariableItem) {
  if (variable.scope_type === 'global') return canManageSystem(auth.user?.role)
  const project = projects.value.find((item) => item.id === variable.project_id)
  return Boolean(project && canEditProjectByRole(auth.user?.role, project.current_user_role))
}

const columns = computed(() => [
  { title: t('system_pages.global_variable.columns.key'), key: 'key', dataIndex: 'key', width: '18%' },
  { title: t('system_pages.global_variable.columns.value'), key: 'value', dataIndex: 'value', width: '24%' },
  { title: t('system_pages.global_variable.columns.secret'), key: 'is_secret', dataIndex: 'is_secret', width: '8%' },
  { title: t('system_pages.global_variable.columns.type'), key: 'scope_type', dataIndex: 'scope_type', width: '11%' },
  {
    title: t('system_pages.global_variable.columns.description'),
    key: 'description',
    dataIndex: 'description',
    width: '28%',
    ellipsis: { showTitle: false },
  },
  { title: t('system_pages.global_variable.columns.action'), key: 'action', width: '11%' },
])

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  return fallback
}

// Form state
const showModal = ref(false)
const editingVar = ref<GlobalVariableItem | null>(null)
const form = ref({
  key: '',
  value: '',
  is_secret: false,
  description: '',
  project_id: null as number | null,
  scope_type: 'global' as ScopeType,
})

function resetScopedState() {
  loadRequestSeq += 1
  revealRequestSeq.clear()
  variables.value = []
  revealedValues.value = {}
  loadError.value = null
  loading.value = false
  showModal.value = false
  resetForm()
}

function syncRouteProjectId(nextProjectId: number | null) {
  if (!router || typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const currentQueryId = projectIdFromQuery(currentQuery.project_id)
  if (currentQueryId === (nextProjectId ?? undefined)) return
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
  projectsLoading.value = true
  try {
    const list = await projectApi.list()
    projects.value = list
    projectOptions.value = list.map((p) => ({ label: p.name, value: p.id }))
    const requestedProjectId = projectIdFromQuery(route?.query?.project_id)
    if (requestedProjectId !== undefined) {
      selectedScope.value = 'project'
      selectedProjectId.value = selectAvailableProjectId(requestedProjectId, list) ?? null
      syncRouteProjectId(selectedProjectId.value)
    } else {
      selectedScope.value = 'global'
      selectedProjectId.value = null
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.global_variable.msg.load_projects_failed')))
  } finally {
    projectsLoading.value = false
  }
  await loadVariables()
})

watch(
  () => route?.query?.project_id,
  (rawQuery) => {
    if (!projects.value.length) return
    const queryPid = projectIdFromQuery(rawQuery)
    if (queryPid === undefined) {
      if (selectedScope.value === 'project' && selectedProjectId.value !== null) {
        resetScopedState()
        selectedProjectId.value = null
      }
      return
    }
    const matched = projects.value.find((p) => p.id === queryPid)
    if (matched && (selectedScope.value !== 'project' || selectedProjectId.value !== matched.id)) {
      resetScopedState()
      selectedScope.value = 'project'
      selectedProjectId.value = matched.id
      void loadVariables()
    }
  },
)

async function loadVariables() {
  const scope = selectedScope.value
  const projectId = scope === 'project' ? selectedProjectId.value : null
  if (scope === 'project' && !projectId) {
    resetScopedState()
    return
  }

  const seq = ++loadRequestSeq
  revealRequestSeq.clear()
  variables.value = []
  revealedValues.value = {}
  loadError.value = null
  loading.value = true

  try {
    const params: { scope_type: ScopeType; project_id?: number } = { scope_type: scope }
    if (scope === 'project' && projectId) {
      params.project_id = projectId
    }
    const list = await globalVariableApi.list(params)
    if (seq !== loadRequestSeq) return
    variables.value = list.filter((item) => {
      if (scope === 'global') return item.scope_type === 'global'
      return item.scope_type === 'project' && item.project_id === projectId
    })
  } catch (e: unknown) {
    if (seq !== loadRequestSeq) return
    const errText = errorMessage(e, t('system_pages.global_variable.msg.load_failed'))
    loadError.value = errText
    message.error(errText)
  } finally {
    if (seq === loadRequestSeq) {
      loading.value = false
    }
  }
}

function switchScope(nextScope: 'global' | 'project') {
  if (selectedScope.value === nextScope) return
  resetScopedState()
  selectedScope.value = nextScope
  if (nextScope === 'global') {
    selectedProjectId.value = null
    syncRouteProjectId(null)
    void loadVariables()
    return
  }
  const candidate = selectAvailableProjectId(projectIdFromQuery(route?.query?.project_id), projects.value) ?? null
  selectedProjectId.value = candidate
  syncRouteProjectId(candidate)
  void loadVariables()
}

function onProjectChange(value: unknown) {
  const nextId = typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null
  resetScopedState()
  selectedProjectId.value = nextId
  syncRouteProjectId(nextId)
  void loadVariables()
}

async function toggleReveal(record: GlobalVariableItem) {
  if (revealedValues.value[record.id]) {
    revealRequestSeq.set(record.id, (revealRequestSeq.get(record.id) ?? 0) + 1)
    const nextValues = { ...revealedValues.value }
    delete nextValues[record.id]
    revealedValues.value = nextValues
    return
  }
  const expectedLoadSeq = loadRequestSeq
  const revealSeq = (revealRequestSeq.get(record.id) ?? 0) + 1
  revealRequestSeq.set(record.id, revealSeq)
  try {
    const detail = await globalVariableApi.get(record.id, { reveal_secret: true })
    if (expectedLoadSeq !== loadRequestSeq || revealSeq !== revealRequestSeq.get(record.id)) return
    if (!variables.value.some((item) => item.id === record.id)) return
    revealedValues.value = { ...revealedValues.value, [record.id]: detail.value }
  } catch (e: unknown) {
    if (expectedLoadSeq !== loadRequestSeq || revealSeq !== revealRequestSeq.get(record.id)) return
    message.error(errorMessage(e, t('system_pages.global_variable.msg.reveal_failed')))
  }
}

function openCreate() {
  editingVar.value = null
  form.value = {
    key: '',
    value: '',
    is_secret: false,
    description: '',
    project_id: selectedScope.value === 'project' ? selectedProjectId.value : null,
    scope_type: selectedScope.value,
  }
  showModal.value = true
}

function openEdit(record: GlobalVariableItem) {
  editingVar.value = record
  form.value = {
    key: record.key,
    value: record.is_secret ? '' : record.value,
    is_secret: record.is_secret,
    description: record.description || '',
    project_id: record.scope_type === 'project' ? (record.project_id ?? null) : null,
    scope_type: record.scope_type,
  }
  showModal.value = true
}

function resetForm() {
  editingVar.value = null
  form.value = {
    key: '',
    value: '',
    is_secret: false,
    description: '',
    project_id: selectedScope.value === 'project' ? selectedProjectId.value : null,
    scope_type: selectedScope.value,
  }
}

async function handleSave() {
  if (form.value.scope_type === 'global' && !canManageSystem(auth.user?.role)) {
    message.warning(isEn.value ? 'Administrator permission required for global variables.' : '仅管理员可维护平台级全局变量')
    return
  }
  if (!form.value.key.trim()) {
    message.warning(t('system_pages.global_variable.msg.key_required'))
    return
  }
  const isEditingSecret = Boolean(editingVar.value?.is_secret)
  if (!isEditingSecret && !form.value.value.trim()) {
    message.warning(t('system_pages.global_variable.msg.value_required'))
    return
  }
  if (form.value.scope_type === 'project') {
    if (!form.value.project_id) {
      message.warning(t('system_pages.global_variable.select_project'))
      return
    }
    const targetProject = projects.value.find((item) => item.id === form.value.project_id)
    if (!targetProject || !canEditProjectByRole(auth.user?.role, targetProject.current_user_role)) {
      message.warning(isEn.value ? 'Edit permission required for the selected project.' : '当前账号无权维护所选项目的变量')
      return
    }
  }
  saving.value = true
  try {
    const data: Record<string, unknown> = {
      key: form.value.key.trim(),
      is_secret: form.value.is_secret,
      description: form.value.description.trim() || undefined,
      scope_type: form.value.scope_type,
      project_id: form.value.scope_type === 'project' ? form.value.project_id : null,
    }
    if (!isEditingSecret || form.value.value.trim()) {
      data.value_encrypted = form.value.value
    }
    if (editingVar.value) {
      await globalVariableApi.update(editingVar.value.id, data)
      message.success(t('system_pages.global_variable.msg.update_success'))
    } else {
      await globalVariableApi.create(data)
      message.success(t('system_pages.global_variable.msg.create_success'))
    }
    showModal.value = false
    resetForm()
    await loadVariables()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.global_variable.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function handleDelete(id: number) {
  try {
    await globalVariableApi.delete(id)
    message.success(t('system_pages.global_variable.msg.delete_success'))
    await loadVariables()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.global_variable.msg.delete_failed')))
  }
}
</script>

<style scoped>
.gv-hero {
  flex-wrap: wrap;
}

.gv-heading-main {
  flex: 1 1 320px;
  min-width: 0;
}

.gv-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.gv-scope-badge {
  margin-inline-end: 0;
}

.gv-scope-subtitle {
  margin-bottom: 0;
  max-width: none;
}

.gv-desc-cell {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gv-desc-muted {
  color: var(--c-text-tertiary);
}

.gv-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.gv-scope-switch {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.gv-scope-tab {
  min-height: 28px;
  padding: 0 var(--space-3);
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-fast) var(--ease-standard), color var(--duration-fast) var(--ease-standard);
}

.gv-scope-tab.active {
  background: var(--c-bg-elevated);
  color: var(--c-text);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}

.gv-scope-tab:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 1px;
}

.gv-project-select {
  width: 220px;
}

.gv-state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  text-align: center;
}

.gv-state-panel.is-error {
  border-color: var(--c-error);
  background: var(--c-error-soft);
}

.gv-state-title {
  color: var(--c-text);
  font-size: 14px;
}

.gv-state-desc {
  margin: 0;
  max-width: 52ch;
  color: var(--c-text-secondary);
  font-size: 13px;
}

.gv-key-code {
  font-family: var(--font-mono);
  font-size: 13px;
}

.gv-secret-cell {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}

@media (max-width: 820px) {
  .gv-actions {
    width: 100%;
  }

  .gv-project-select {
    flex: 1 1 200px;
    width: auto;
  }
}
</style>
