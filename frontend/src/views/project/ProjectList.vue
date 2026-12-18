<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('project.title') }}</h2>
      </div>
      <a-space>
        <a-upload v-if="canCreateProjects" :show-upload-list="false" accept=".json" :before-upload="handleImportFile">
          <a-button>{{ t('project.import') }}</a-button>
        </a-upload>
        <a-button v-if="canCreateProjects" type="primary" @click="openCreate">{{ t('project.new') }}</a-button>
      </a-space>
    </div>

    <div class="project-bento-grid">
      <div class="kpi-card">
        <div class="kpi-label">{{ t('project.summary.total') }}</div>
        <div class="kpi-num">{{ projects.length }}</div>
        <div class="kpi-sub">工程空间总数</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('project.summary.ai_bound') }}</div>
        <div class="kpi-num" style="color: var(--c-primary)">{{ aiBoundCount }}</div>
        <div class="kpi-sub">已绑定 AI 推理模型</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">{{ t('project.summary.unbound') }}</div>
        <div class="kpi-num" style="color: var(--c-text-tertiary)">{{ projects.length - aiBoundCount }}</div>
        <div class="kpi-sub">未关联智能体</div>
      </div>
    </div>
    <div class="page-toolbar">
      <a-input-search
        v-model:value="keyword"
        :placeholder="t('project.search_placeholder')"
        allow-clear
        style="width: 320px"
      />
      <span class="muted-text">{{ t('project.card_hint') }}</span>
    </div>

    <a-spin :spinning="loading">
      <a-row :gutter="[16, 16]">
        <a-col v-for="p in filteredProjects" :key="p.id" :xs="24" :sm="12" :md="8">
          <a-card hoverable class="project-bento-card" @click="openProjectOverview(p)">
            <template #title>
              <div class="project-card-head">
                <span class="project-card-name" :title="p.name">{{ p.name }}</span>
                <a-tag class="project-status-tag" :color="p.status === 'active' ? 'green' : 'default'">
                  {{ p.status === 'active' ? t('project.status.active') : t('project.status.archived') }}
                </a-tag>
              </div>
            </template>
            <p class="project-card-desc" :title="p.description || t('project.no_description')">
              {{ p.description || t('project.no_description') }}
            </p>
            <p class="project-card-meta">
              {{ t('project.ai_model_label', { model: llmConfigLabel(p.ai_llm_config_id) }) }}
            </p>
            <div class="project-card-actions" @click.stop>
              <a-button
                type="primary"
                size="small"
                class="project-enter-btn"
                data-test="project-enter-btn"
                @click.stop="openProjectOverview(p)"
              >
                {{ t('project.overview.title') }} <ArrowRightOutlined />
              </a-button>
              <div class="project-card-secondary" @click.stop>
                <a-button
                  v-if="canManage(p)"
                  size="small"
                  data-test="project-members-btn"
                  @click.stop="openMembers(p)"
                >
                  {{ t('project.members') }}
                </a-button>
                <a-button
                  v-if="canManage(p)"
                  size="small"
                  :disabled="p.status === 'archived'"
                  :title="p.status === 'archived' ? t('project.archived_action_hint') : undefined"
                  @click.stop="openEdit(p)"
                >
                  {{ t('common.edit') }}
                </a-button>
                <span class="project-more-wrap" @click.stop>
                  <a-dropdown :trigger="['click']" overlay-class-name="atp-compact-dropdown">
                    <a-button size="small" data-test="project-more-btn" @click.stop>
                      {{ t('common.more') }} <DownOutlined />
                    </a-button>
                    <template #overlay>
                      <a-menu @click.stop>
                        <a-menu-item
                          v-if="canManage(p)"
                          key="copy"
                          :disabled="p.status === 'archived'"
                          data-test="project-copy-btn"
                          @click="openCopy(p)"
                        >
                          {{ t('project.copy') }}
                        </a-menu-item>
                        <a-menu-item
                          key="export"
                          data-test="project-export-btn"
                          @click="handleExport(p)"
                        >
                          {{ t('project.export') }}
                        </a-menu-item>
                        <a-menu-item
                          v-if="canManage(p) && p.status === 'active'"
                          key="archive"
                          data-test="project-archive-btn"
                          @click="confirmArchive(p)"
                        >
                          {{ t('project.archive') }}
                        </a-menu-item>
                        <a-menu-item
                          v-else-if="canManage(p)"
                          key="restore"
                          data-test="project-restore-btn"
                          @click="handleRestore(p.id)"
                        >
                          {{ t('project.restore') }}
                        </a-menu-item>
                        <a-menu-divider v-if="canManage(p)" />
                        <a-menu-item
                          v-if="canManage(p)"
                          key="delete"
                          danger
                          data-test="project-delete-btn"
                          @click="openDeleteConfirm(p)"
                        >
                          {{ t('common.delete') }}
                        </a-menu-item>
                      </a-menu>
                    </template>
                  </a-dropdown>
                </span>
              </div>
            </div>
          </a-card>
        </a-col>
      </a-row>
      <a-empty v-if="!loading && filteredProjects.length === 0" :description="t('project.empty')" />
    </a-spin>

    <a-modal
      v-model:open="showModal"
      :title="editingId ? t('project.edit') : t('project.new')"
      :confirm-loading="saving"
      :mask-closable="!saving"
      :keyboard="!saving"
      @ok="handleSave"
      @cancel="handleCancel"
    >
      <a-form :model="form" layout="vertical">
        <a-form-item :label="t('project.name')" required>
          <a-input v-model:value="form.name" />
        </a-form-item>
        <a-form-item v-if="!editingId" :label="t('project.template')">
          <a-select v-model:value="form.template" :options="templateOptions" />
          <span style="color: var(--c-text-tertiary); font-size: 12px">
            {{ t('project.template_hint') }}
          </span>
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-textarea v-model:value="form.description" :rows="3" />
        </a-form-item>
        <a-form-item :label="t('project.ai_model_config')">
          <a-select
            v-model:value="(form.ai_llm_config_id as number | undefined)"
            :placeholder="t('project.no_ai_model')"
            allow-clear
            :options="llmOptions"
          />
          <span style="color: var(--c-text-tertiary); font-size: 12px">
            {{ t('project.ai_model_hint') }}
          </span>
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="copyModalOpen"
      :title="t('project.copy_title')"
      :confirm-loading="copying"
      @ok="handleCopy"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('project.copy_name')" required>
          <a-input v-model:value="copyName" />
        </a-form-item>
      </a-form>
      <span style="color: var(--c-text-tertiary); font-size: 12px">
        {{ t('project.copy_hint') }}
      </span>
    </a-modal>

    <a-modal
      v-model:open="importModalOpen"
      :title="t('project.import_title')"
      :confirm-loading="importing"
      :ok-button-props="{ disabled: previewLoading || !importPreview?.valid }"
      @ok="handleImport"
      @cancel="resetImport"
    >
      <p>{{ t('project.import_file', { name: importFileName }) }}</p>
      <a-form layout="vertical">
        <a-form-item :label="t('project.import_policy')">
          <a-select v-model:value="importPolicy" @change="refreshImportPreview">
            <a-select-option value="fail">{{ t('project.import_policy_fail') }}</a-select-option>
            <a-select-option value="rename">{{ t('project.import_policy_rename') }}</a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
      <a-alert
        v-if="importPreview"
        :type="importPreview.valid ? 'success' : 'warning'"
        :message="t('project.import_preview')"
        :description="importPreview.conflicts.length ? importPreview.conflicts.join('；') : t('project.import_no_conflict')"
        show-icon
      />
      <a-alert
        v-if="importPreview?.warnings.length"
        style="margin-top: 12px"
        type="info"
        :message="importPreview.warnings.join('；')"
        show-icon
      />
    </a-modal>

    <a-modal
      v-model:open="deleteModalOpen"
      :title="t('project.delete_title')"
      :confirm-loading="deleting"
      :mask-closable="!deleting"
      :keyboard="!deleting"
      :ok-text="t('common.delete')"
      :cancel-text="t('common.cancel')"
      ok-type="danger"
      data-test="project-delete-modal"
      @ok="confirmDelete"
      @cancel="closeDeleteConfirm"
    >
      <a-alert
        type="error"
        show-icon
        :message="t('project.delete_warning', { name: deleteTarget?.name || '' })"
      />
    </a-modal>

    <MemberManageDrawer
      :open="memberDrawerOpen"
      :project-id="memberProjectId"
      :project-name="memberProjectName"
      :project-status="memberProjectStatus"
      @close="memberDrawerOpen = false"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, reactive, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import { ArrowRightOutlined, DownOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import {
  aiLLMConfigApi,
  projectApi,
  type AILLMConfigItem,
  type ProjectExportPayload,
  type ProjectImportPreview,
  type ProjectItem,
  type ProjectTemplate,
} from '@/api'
import MemberManageDrawer from './MemberManageDrawer.vue'
import { getProjectErrorMessage } from './project-errors'
import { useAuthStore } from '@/stores/auth'
import { downloadBlob } from '@/utils/download'
import { canEditProjectAssets, canManageProject } from '@/utils/permissions'
import { notifyProjectsChanged } from '@/utils/projectContext'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const auth = useAuthStore()
const canCreateProjects = computed(() => canEditProjectAssets(auth.user?.role))
const canManage = (project: ProjectItem) => canManageProject(auth.user?.role, project.current_user_role)

const memberDrawerOpen = ref(false)
const memberProjectId = ref<number | null>(null)
const memberProjectName = ref<string | null>(null)
const memberProjectStatus = ref<ProjectItem['status'] | null>(null)

function openMembers(p: ProjectItem) {
  memberProjectId.value = p.id
  memberProjectName.value = p.name
  memberProjectStatus.value = p.status
  memberDrawerOpen.value = true
}
const projects = ref<ProjectItem[]>([])
const llmConfigs = ref<AILLMConfigItem[]>([])
const loading = ref(false)
const saving = ref(false)
const showModal = ref(false)
const copyModalOpen = ref(false)
const copying = ref(false)
const copySource = ref<ProjectItem | null>(null)
const copyName = ref('')
const importModalOpen = ref(false)
const importing = ref(false)
const previewLoading = ref(false)
let previewSeq = 0
const importPayload = ref<ProjectExportPayload | null>(null)
const importPreview = ref<ProjectImportPreview | null>(null)
const importPolicy = ref<'fail' | 'rename'>('fail')
const importFileName = ref('')
const deleteModalOpen = ref(false)
const deleting = ref(false)
const deleteTarget = ref<ProjectItem | null>(null)
function initialKeyword(): string {
  const raw = route?.query?.keyword ?? route?.query?.q
  const first = Array.isArray(raw) ? raw[0] : raw
  return typeof first === 'string' ? first : ''
}

const editingId = ref<number | null>(null)
const keyword = ref(initialKeyword())

function syncKeywordToRoute(value: string) {
  if (typeof router.replace !== 'function') return
  const currentQuery = route?.query ?? {}
  const nextQuery: Record<string, string | string[]> = {}
  for (const [key, val] of Object.entries(currentQuery)) {
    if (key !== 'keyword' && key !== 'q' && val != null) {
      nextQuery[key] = val as string | string[]
    }
  }
  const trimmed = value.trim()
  if (trimmed) nextQuery.keyword = trimmed
  if (JSON.stringify(currentQuery) !== JSON.stringify(nextQuery)) {
    void router.replace({ query: nextQuery })
  }
}

watch(keyword, (value) => {
  syncKeywordToRoute(value)
})

function openProjectOverview(project: ProjectItem) {
  const needle = keyword.value.trim()
  void router.push({
    name: 'project-overview',
    params: { projectId: project.id },
    ...(needle ? { query: { keyword: needle } } : {}),
  })
}
const form = reactive<{
  name: string
  description: string
  ai_llm_config_id: number | null
  template: ProjectTemplate
}>({ name: '', description: '', ai_llm_config_id: null, template: 'blank' })

const templateOptions = computed(() => [
  { label: t('project.templates.blank'), value: 'blank' },
  { label: t('project.templates.api'), value: 'api' },
  { label: t('project.templates.web'), value: 'web' },
  { label: t('project.templates.android'), value: 'android' },
  { label: t('project.templates.full'), value: 'full' },
])

const llmOptions = computed(() =>
  llmConfigs.value
    .filter((c) => c.enabled)
    .map((c) => ({ label: `${c.name} (${c.provider}/${c.model_name})`, value: c.id })),
)

const llmNameMap = computed(() => {
  const map = new Map<number, string>()
  llmConfigs.value.forEach((c) => map.set(c.id, c.name))
  return map
})

const filteredProjects = computed(() => {
  const needle = keyword.value.trim().toLowerCase()
  if (!needle) return projects.value
  return projects.value.filter((project) =>
    [project.name, project.description ?? '', llmConfigLabel(project.ai_llm_config_id)]
      .some((value) => value.toLowerCase().includes(needle)),
  )
})

const aiBoundCount = computed(() => projects.value.filter((project) => project.ai_llm_config_id != null).length)

function llmConfigLabel(id?: number | null): string {
  if (id == null) return t('project.unbound')
  return llmNameMap.value.get(id) ?? `#${id}`
}

async function loadProjects() {
  loading.value = true
  try {
    projects.value = await projectApi.list()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.load_failed')))
  } finally {
    loading.value = false
  }
}

async function loadLLMConfigs() {
  try {
    llmConfigs.value = await aiLLMConfigApi.list()
  } catch (error: unknown) {
    // Non-admin users may receive 403; keep the form usable without the dropdown.
    const status = typeof error === 'object' && error !== null
      ? (error as { response?: { status?: number } }).response?.status
      : undefined
    if (status !== 403) {
      message.error(t('project.msg.load_ai_failed'))
    }
  }
}

function resetForm() {
  editingId.value = null
  form.name = ''
  form.description = ''
  form.ai_llm_config_id = null
  form.template = 'blank'
}

function openCreate() {
  resetForm()
  showModal.value = true
}

function openEdit(project: ProjectItem) {
  if (project.status === 'archived') return
  editingId.value = project.id
  form.name = project.name
  form.description = project.description ?? ''
  form.ai_llm_config_id = project.ai_llm_config_id ?? null
  showModal.value = true
}

function openCopy(project: ProjectItem) {
  if (project.status === 'archived') return
  copySource.value = project
  copyName.value = `${project.name} ${t('project.copy_suffix')}`
  copyModalOpen.value = true
}

function handleCancel() {
  if (saving.value) return
  showModal.value = false
  resetForm()
}

async function handleSave() {
  if (saving.value) return
  if (!form.name.trim()) {
    message.warning(t('project.msg.name_required'))
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await projectApi.update(editingId.value, {
        name: form.name.trim(),
        description: form.description.trim() || undefined,
        ai_llm_config_id: form.ai_llm_config_id ?? null,
      })
      message.success(t('project.msg.update_success'))
    } else {
      await projectApi.create({
        name: form.name.trim(),
        description: form.description.trim() || undefined,
        ai_llm_config_id: form.ai_llm_config_id ?? null,
        template: form.template,
      })
      message.success(t('project.msg.create_success'))
    }
    showModal.value = false
    resetForm()
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function handleCopy() {
  if (copying.value || !copySource.value) return
  if (!copyName.value.trim()) {
    message.warning(t('project.msg.copy_name_required'))
    return
  }
  copying.value = true
  try {
    await projectApi.copy(copySource.value.id, { name: copyName.value.trim() })
    message.success(t('project.msg.copy_success'))
    copyModalOpen.value = false
    copySource.value = null
    copyName.value = ''
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.copy_failed')))
  } finally {
    copying.value = false
  }
}

async function handleExport(project: ProjectItem) {
  try {
    const payload = await projectApi.export(project.id)
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' })
    downloadBlob(blob, `${project.name}-project.json`)
    message.success(t('project.msg.export_success'))
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.export_failed')))
  }
}

async function handleImportFile(file: File) {
  try {
    importPayload.value = JSON.parse(await file.text()) as ProjectExportPayload
    importFileName.value = file.name
    importPolicy.value = 'fail'
    importModalOpen.value = true
    await refreshImportPreview()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.import_invalid')))
  }
  return false
}

async function refreshImportPreview() {
  if (!importPayload.value) return
  const seq = ++previewSeq
  const payload = importPayload.value
  const policy = importPolicy.value
  previewLoading.value = true
  try {
    const preview = await projectApi.previewImport({
      payload,
      conflict_policy: policy,
    })
    if (seq !== previewSeq || importPayload.value !== payload || importPolicy.value !== policy) return
    importPreview.value = preview
  } catch (error) {
    if (seq !== previewSeq) return
    importPreview.value = null
    message.error(getProjectErrorMessage(error, t('project.msg.import_failed')))
  } finally {
    if (seq === previewSeq) previewLoading.value = false
  }
}

function resetImport() {
  if (importing.value) return
  previewSeq += 1
  previewLoading.value = false
  importModalOpen.value = false
  importPayload.value = null
  importPreview.value = null
  importFileName.value = ''
  importPolicy.value = 'fail'
}

async function handleImport() {
  if (importing.value || previewLoading.value || !importPayload.value || !importPreview.value?.valid) return
  importing.value = true
  try {
    await projectApi.importProject({
      payload: importPayload.value,
      conflict_policy: importPolicy.value,
    })
    message.success(t('project.msg.import_success'))
    // resetImport 会在导入中保护用户取消；请求成功后先释放保护，确保弹窗真正关闭并清空状态。
    importing.value = false
    resetImport()
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.import_failed')))
  } finally {
    importing.value = false
  }
}

function openDeleteConfirm(project: ProjectItem) {
  deleteTarget.value = project
  deleteModalOpen.value = true
}

function closeDeleteConfirm() {
  if (deleting.value) return
  deleteModalOpen.value = false
  deleteTarget.value = null
}

async function confirmDelete() {
  if (deleting.value || !deleteTarget.value) return
  deleting.value = true
  try {
    await projectApi.delete(deleteTarget.value.id)
    message.success(t('project.msg.delete_success'))
    deleting.value = false
    closeDeleteConfirm()
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.delete_failed')))
  } finally {
    deleting.value = false
  }
}

function confirmArchive(project: ProjectItem) {
  Modal.confirm({
    title: t('project.archive_confirm'),
    okText: t('project.archive'),
    cancelText: t('common.cancel'),
    onOk: () => handleArchive(project.id),
  })
}

async function handleArchive(id: number) {
  try {
    await projectApi.archive(id)
    message.success(t('project.msg.archive_success'))
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.archive_failed')))
  }
}

async function handleRestore(id: number) {
  try {
    await projectApi.restore(id)
    message.success(t('project.msg.restore_success'))
    await loadProjects()
    notifyProjectsChanged()
  } catch (error) {
    message.error(getProjectErrorMessage(error, t('project.msg.restore_failed')))
  }
}

onMounted(() => {
  loadProjects()
  loadLLMConfigs()
})
</script>

<style scoped>
.project-bento-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
  margin-bottom: 16px;
}
.project-bento-card {
  display: flex;
  flex-direction: column;
  border-radius: var(--radius-lg);
  border: 1px solid var(--c-border);
  box-shadow: var(--shadow-sm);
  transition: transform var(--duration-base) var(--ease-spring), box-shadow var(--duration-base) var(--ease-spring), border-color var(--duration-fast) var(--ease-standard);
  height: 100%;
}
.project-bento-card :deep(.ant-card-body) {
  flex: 1;
  display: flex;
  flex-direction: column;
}
.project-bento-card :deep(.ant-card-head-title) {
  white-space: normal;
  overflow-wrap: anywhere;
}
.project-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.project-card-name {
  font-size: 16px;
  font-weight: 600;
  color: var(--c-text);
  overflow-wrap: anywhere;
}
.project-status-tag {
  flex-shrink: 0;
  margin-inline-end: 0;
}
.project-card-desc {
  margin: 0 0 var(--space-2);
  color: var(--c-text-secondary);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.project-card-meta {
  margin: 0;
  color: var(--c-text-tertiary);
  font-size: 12px;
}
.project-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: auto;
  padding-top: var(--space-3);
  border-top: 1px solid var(--c-border);
}
.project-card-secondary {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.project-more-wrap {
  display: inline-flex;
}
.project-bento-card:hover {
  border-color: var(--c-border-strong);
}
@media (max-width: 768px) {
  .project-bento-grid {
    grid-template-columns: 1fr;
  }
}
</style>
