<template>
  <div class="page-shell system-page bug-tracker-page">
    <header class="page-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.bug_tracker.title') }}</h2>
        <p class="page-subtitle">{{ t('system_pages.bug_tracker.subtitle') }}</p>
      </div>
      <a-button size="small" data-test="bug-tracker-go-internal" @click="goToInternalDefects">
        {{ t('system_pages.bug_tracker.go_internal_defects') }}
      </a-button>
    </header>

    <section class="scope-boundary-grid" data-test="bug-tracker-scope-boundary">
      <div class="scope-card">
        <div class="scope-card-title">{{ t('system_pages.bug_tracker.scope_internal_label') }}</div>
        <p class="scope-card-desc">{{ t('system_pages.bug_tracker.scope_internal_desc') }}</p>
      </div>
      <div class="scope-card scope-card--active">
        <div class="scope-card-title">{{ t('system_pages.bug_tracker.scope_external_label') }}</div>
        <p class="scope-card-desc">{{ t('system_pages.bug_tracker.scope_external_desc') }}</p>
      </div>
    </section>

    <div class="page-toolbar toolbar">
      <a-space>
        <a-select
          v-model:value="projectId"
          :placeholder="t('mobile_special.select_project')"
          style="width: 200px"
          allow-clear
          :options="projectOptions"
          @change="handleProjectChange"
        />
      </a-space>
      <a-button type="primary" :disabled="!projectId || !canEditCurrentProject" @click="openCreate">
        <PlusOutlined /> {{ t('system_pages.bug_tracker.add') }}
      </a-button>
    </div>

    <a-table
      :columns="columns"
      :data-source="trackers"
      :loading="loading"
      row-key="id"
      size="middle"
      :pagination="{ pageSize: 20 }"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'tracker_type'">
          <a-tag :color="typeColor(record.tracker_type)">{{ typeLabel(record.tracker_type) }}</a-tag>
        </template>
        <template v-if="column.key === 'is_enabled'">
          <a-tag :color="record.is_enabled ? 'green' : 'default'">{{ record.is_enabled ? t('common.enabled') : t('common.disabled') }}</a-tag>
        </template>
        <template v-if="column.key === 'action'">
          <a-space>
            <a-button type="link" size="small" :loading="testingId === record.id" @click="handleTestConnection(asTracker(record))">{{ t('system_pages.bug_tracker.test_connection') }}</a-button>
            <a-button type="link" size="small" :disabled="!canEditProject(record.project_id)" @click="openEdit(asTracker(record))">{{ t('common.edit') }}</a-button>
            <a-popconfirm :title="t('common.confirm_delete')" :disabled="!canEditProject(record.project_id)" @confirm="handleDelete(record.id, record.project_id)">
              <a-button type="link" size="small" danger :disabled="!canEditProject(record.project_id)">{{ t('common.delete') }}</a-button>
            </a-popconfirm>
          </a-space>
        </template>
      </template>
    </a-table>

    <a-modal
      v-model:open="formOpen"
      :title="isEdit ? t('system_pages.bug_tracker.edit') : t('system_pages.bug_tracker.add')"
      :confirm-loading="saving"
      width="560px"
      @ok="handleSave"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')">
          <a-input v-model:value="form.name" :placeholder="t('system_pages.bug_tracker.name_placeholder')" />
        </a-form-item>

        <a-form-item :label="t('system_pages.bug_tracker.platform_type')">
          <a-select v-model:value="form.tracker_type" :disabled="isEdit" style="width: 100%">
            <a-select-option value="jira">Jira</a-select-option>
            <a-select-option value="zentao">{{ t('system_pages.bug_tracker.types.zentao') }}</a-select-option>
            <a-select-option value="github">GitHub Issues</a-select-option>
            <a-select-option value="gitlab">GitLab Issues</a-select-option>
          </a-select>
        </a-form-item>

        <template v-if="form.tracker_type === 'jira'">
          <a-form-item :label="t('system_pages.bug_tracker.jira_url')">
            <a-input v-model:value="jiraBaseUrl" placeholder="https://xxx.atlassian.net" />
          </a-form-item>
          <a-form-item :label="t('system_pages.bug_tracker.email')">
            <a-input v-model:value="jiraEmail" placeholder="user@example.com" />
          </a-form-item>
          <a-form-item label="API Token">
            <a-input-password v-model:value="jiraToken" placeholder="Jira API Token" />
          </a-form-item>
          <a-form-item :label="t('system_pages.bug_tracker.project_key')">
            <a-input v-model:value="jiraProjectKey" placeholder="ATP" />
          </a-form-item>
        </template>

        <template v-if="form.tracker_type === 'zentao'">
          <a-form-item :label="t('system_pages.bug_tracker.zentao_url')">
            <a-input v-model:value="zentaoBaseUrl" placeholder="http://zentao.xxx.com" />
          </a-form-item>
          <a-form-item :label="t('system_pages.bug_tracker.account')">
            <a-input v-model:value="zentaoAccount" placeholder="admin" />
          </a-form-item>
          <a-form-item :label="t('system_pages.bug_tracker.password')">
            <a-input-password v-model:value="zentaoPassword" :placeholder="t('system_pages.bug_tracker.password')" />
          </a-form-item>
          <a-form-item :label="t('system_pages.bug_tracker.product_id')">
            <a-input-number v-model:value="zentaoProductId" :min="1" style="width: 100%" placeholder="1" />
          </a-form-item>
        </template>

        <template v-if="form.tracker_type === 'github'">
          <a-form-item label="Owner">
            <a-input v-model:value="githubOwner" placeholder="octo-org" />
          </a-form-item>
          <a-form-item label="Repo">
            <a-input v-model:value="githubRepo" placeholder="atp" />
          </a-form-item>
          <a-form-item label="Token">
            <a-input-password v-model:value="githubToken" placeholder="GitHub Personal Access Token" />
          </a-form-item>
          <a-form-item label="API Base URL">
            <a-input v-model:value="githubBaseUrl" placeholder="https://api.github.com" />
          </a-form-item>
        </template>

        <template v-if="form.tracker_type === 'gitlab'">
          <a-form-item label="Project ID / Path">
            <a-input v-model:value="gitlabProjectId" placeholder="group/project 或 12345" />
          </a-form-item>
          <a-form-item label="Token">
            <a-input-password v-model:value="gitlabToken" placeholder="GitLab Personal Access Token" />
          </a-form-item>
          <a-form-item label="Base URL">
            <a-input v-model:value="gitlabBaseUrl" placeholder="https://gitlab.com" />
          </a-form-item>
        </template>

        <a-form-item :label="t('system_pages.bug_tracker.field_mapping')">
          <SmartJsonEditor
            v-model:value="fieldMappingText"
            compact
            :templates="BUG_TRACKER_MAPPING_TEMPLATES"
            :rows="5"
            placeholder='{"priority":"High","labels":["automation"],"components":["QA"],"custom_fields":{}}'
          />
        </a-form-item>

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
import { message } from 'ant-design-vue'
import type { AxiosError } from 'axios'
import { PlusOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { bugTrackerApi, projectApi, type BugTrackerItem, type BugTrackerType, type ProjectItem } from '@/api'
import { BUG_TRACKER_MAPPING_TEMPLATES } from '@/utils/smartJson'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { formatLocalDateTime } from '@/utils/dateTime'
import { canEditProjectByRole } from '@/utils/permissions'
import { useAuthStore } from '@/stores/auth'
import SmartJsonEditor from '@/components/common/SmartJsonEditor.vue'
// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asTracker = (record: unknown) => record as BugTrackerItem

const trackers = ref<BugTrackerItem[]>([])
const projects = ref<ProjectItem[]>([])
const { t } = useI18n()
const auth = useAuthStore()
const loading = ref(false)
const projectId = ref<number | undefined>(undefined)
const projectOptions = ref<Array<{ label: string; value: number }>>([])
let trackersLoadSeq = 0

function canEditProject(pid?: number | null): boolean {
  if (auth.user?.role === 'admin') return true
  if (!pid) return false
  const proj = projects.value.find((p) => p.id === pid)
  return canEditProjectByRole(auth.user?.role, proj?.current_user_role)
}

const canEditCurrentProject = computed(() => canEditProject(projectId.value))

const formOpen = ref(false)
const isEdit = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const testingId = ref<number | null>(null)

const form = ref<{ name: string; tracker_type: BugTrackerType; is_enabled: boolean }>({
  name: '', tracker_type: 'jira', is_enabled: true,
})

const jiraBaseUrl = ref('')
const jiraEmail = ref('')
const jiraToken = ref('')
const jiraProjectKey = ref('')
const githubOwner = ref('')
const githubRepo = ref('')
const githubToken = ref('')
const githubBaseUrl = ref('https://api.github.com')
const gitlabProjectId = ref('')
const gitlabToken = ref('')
const gitlabBaseUrl = ref('https://gitlab.com')
const fieldMappingText = ref('{\n  "priority": "High",\n  "labels": ["automation", "atp"],\n  "components": ["QA"],\n  "custom_fields": {}\n}')

const zentaoBaseUrl = ref('')
const zentaoAccount = ref('')
const zentaoPassword = ref('')
const zentaoProductId = ref<number | undefined>(undefined)

const columns = computed(() => [
  { title: t('common.name'), dataIndex: 'name', key: 'name', ellipsis: true },
  { title: t('system_pages.bug_tracker.platform'), key: 'tracker_type', width: 100 },
  { title: t('common.status'), key: 'is_enabled', width: 80 },
  { title: t('common.updated_at'), dataIndex: 'updated_at', width: 170,
    customRender: ({ text }: { text?: string | null }) => formatLocalDateTime(text) },
  { title: t('common.action'), key: 'action', width: 140, fixed: 'right' as const },
])

function getErrorMessage(error: unknown, fallback: string) {
  const axiosError = error as AxiosError<{ detail?: string; message?: string }>
  const detail = axiosError?.response?.data?.detail || axiosError?.response?.data?.message
  if (typeof detail === 'string' && detail) return detail
  if (error instanceof Error && error.message) return error.message
  if (typeof error === 'string' && error) return error
  return fallback
}

function typeLabel(type: string) {
  return { jira: 'Jira', zentao: t('system_pages.bug_tracker.types.zentao'), github: 'GitHub Issues', gitlab: 'GitLab Issues' }[type] ?? type
}
function typeColor(type: string) {
  return { jira: 'blue', zentao: 'green', github: 'black', gitlab: 'orange' }[type] ?? 'default'
}

const route = useRoute()
const router = useRouter()

function goToInternalDefects() {
  void router.push({
    path: '/bugs',
    query: projectId.value ? { project_id: String(projectId.value) } : undefined,
  })
}

function handleProjectChange() {
  if (typeof router?.replace === 'function') {
    const query = { ...route.query }
    if (projectId.value) query.project_id = String(projectId.value)
    else delete query.project_id
    void router.replace({ query })
  }
  void loadTrackers()
}

watch(
  () => route.query?.project_id,
  (raw) => {
    if (!projects.value.length) return
    const nextPid = projectIdFromQuery(raw)
    if (nextPid === undefined) {
      if (projectId.value !== undefined) {
        projectId.value = undefined
        void loadTrackers()
      }
      return
    }
    if (projects.value.some((p) => p.id === nextPid) && nextPid !== projectId.value) {
      projectId.value = nextPid
      void loadTrackers()
    }
  },
)

onMounted(async () => {
  try {
    const list = await projectApi.list()
    projects.value = list
    projectOptions.value = list.map((p: ProjectItem) => ({ label: p.name, value: p.id }))
    const initialProjectId = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), list)
    if (initialProjectId !== undefined) {
      projectId.value = initialProjectId
      await loadTrackers()
    }
  } catch { /* ignore */ }
})

async function loadTrackers() {
  const seq = ++trackersLoadSeq
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    trackers.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const list = await bugTrackerApi.list({ project_id: targetProjectId })
    if (seq !== trackersLoadSeq || projectId.value !== targetProjectId) return
    trackers.value = list
  } catch (error) {
    if (seq !== trackersLoadSeq || projectId.value !== targetProjectId) return
    trackers.value = []
    message.error(getErrorMessage(error, t('system_pages.bug_tracker.msg.load_failed')))
  } finally {
    if (seq === trackersLoadSeq) {
      loading.value = false
    }
  }
}

function resetFields() {
  jiraBaseUrl.value = ''
  jiraEmail.value = ''
  jiraToken.value = ''
  jiraProjectKey.value = ''
  githubOwner.value = ''
  githubRepo.value = ''
  githubToken.value = ''
  githubBaseUrl.value = 'https://api.github.com'
  gitlabProjectId.value = ''
  gitlabToken.value = ''
  gitlabBaseUrl.value = 'https://gitlab.com'
  fieldMappingText.value = '{\n  "priority": "High",\n  "labels": ["automation", "atp"],\n  "components": ["QA"],\n  "custom_fields": {}\n}'
  zentaoBaseUrl.value = ''
  zentaoAccount.value = ''
  zentaoPassword.value = ''
  zentaoProductId.value = undefined
}

function openCreate() {
  if (!canEditProject(projectId.value)) return
  isEdit.value = false
  editingId.value = null
  form.value = { name: '', tracker_type: 'jira', is_enabled: true }
  resetFields()
  formOpen.value = true
}

function openEdit(record: BugTrackerItem) {
  if (!canEditProject(record.project_id)) return
  isEdit.value = true
  editingId.value = record.id
  form.value = { name: record.name, tracker_type: record.tracker_type, is_enabled: record.is_enabled }
  resetFields()
  const cfg = (record.config || {}) as Record<string, unknown>
  const fieldMapping = record.field_mapping || {}
  fieldMappingText.value = JSON.stringify(fieldMapping, null, 2)
  if (record.tracker_type === 'jira') {
    jiraBaseUrl.value = typeof cfg.base_url === 'string' ? cfg.base_url : ''
    jiraEmail.value = typeof cfg.email === 'string' ? cfg.email : ''
    jiraToken.value = typeof cfg.api_token === 'string' ? cfg.api_token : ''
    jiraProjectKey.value = typeof cfg.project_key === 'string' ? cfg.project_key : ''
  } else if (record.tracker_type === 'zentao') {
    zentaoBaseUrl.value = typeof cfg.base_url === 'string' ? cfg.base_url : ''
    zentaoAccount.value = typeof cfg.account === 'string' ? cfg.account : ''
    zentaoPassword.value = typeof cfg.password === 'string' ? cfg.password : ''
    zentaoProductId.value = typeof cfg.product_id === 'number' ? cfg.product_id : undefined
  } else if (record.tracker_type === 'github') {
    githubOwner.value = typeof cfg.owner === 'string' ? cfg.owner : ''
    githubRepo.value = typeof cfg.repo === 'string' ? cfg.repo : ''
    githubToken.value = typeof cfg.token === 'string' ? cfg.token : ''
    githubBaseUrl.value = typeof cfg.base_url === 'string' ? cfg.base_url : 'https://api.github.com'
  } else if (record.tracker_type === 'gitlab') {
    gitlabProjectId.value = typeof cfg.project_id === 'string' ? cfg.project_id : ''
    gitlabToken.value = typeof cfg.token === 'string' ? cfg.token : ''
    gitlabBaseUrl.value = typeof cfg.base_url === 'string' ? cfg.base_url : 'https://gitlab.com'
  }
  formOpen.value = true
}

function buildConfig(): Record<string, unknown> {
  if (form.value.tracker_type === 'jira') {
    return {
      base_url: jiraBaseUrl.value.trim(),
      email: jiraEmail.value.trim(),
      api_token: jiraToken.value.trim(),
      project_key: jiraProjectKey.value.trim(),
    }
  } else if (form.value.tracker_type === 'zentao') {
    return {
      base_url: zentaoBaseUrl.value.trim(),
      account: zentaoAccount.value.trim(),
      password: zentaoPassword.value.trim(),
      product_id: zentaoProductId.value,
    }
  } else if (form.value.tracker_type === 'github') {
    return {
      base_url: githubBaseUrl.value.trim() || 'https://api.github.com',
      owner: githubOwner.value.trim(),
      repo: githubRepo.value.trim(),
      token: githubToken.value.trim(),
    }
  } else if (form.value.tracker_type === 'gitlab') {
    return {
      base_url: gitlabBaseUrl.value.trim() || 'https://gitlab.com',
      project_id: gitlabProjectId.value.trim(),
      token: gitlabToken.value.trim(),
    }
  }
  return {}
}

function buildFieldMapping(): Record<string, unknown> {
  try {
    const parsed = JSON.parse(fieldMappingText.value || '{}')
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
  } catch {
    throw new Error(t('system_pages.bug_tracker.msg.field_mapping_invalid'))
  }
}

function validateConfig() {
  const config = buildConfig()
  if (form.value.tracker_type === 'jira') {
    if (!jiraBaseUrl.value.trim() || !jiraEmail.value.trim() || !jiraProjectKey.value.trim() || !jiraToken.value.trim()) {
      throw new Error(t('system_pages.bug_tracker.msg.jira_required'))
    }
  } else if (form.value.tracker_type === 'zentao') {
    if (!zentaoBaseUrl.value.trim() || !zentaoAccount.value.trim() || !zentaoPassword.value.trim() || !zentaoProductId.value) {
      throw new Error(t('system_pages.bug_tracker.msg.zentao_required'))
    }
  } else if (form.value.tracker_type === 'github') {
    if (!githubOwner.value.trim() || !githubRepo.value.trim() || !githubToken.value.trim()) {
      throw new Error(t('system_pages.bug_tracker.msg.github_required'))
    }
  } else if (form.value.tracker_type === 'gitlab') {
    if (!gitlabProjectId.value.trim() || !gitlabToken.value.trim()) {
      throw new Error(t('system_pages.bug_tracker.msg.gitlab_required'))
    }
  }
  return config
}

async function handleSave() {
  const editingTracker = isEdit.value ? trackers.value.find((item) => item.id === editingId.value) : null
  const targetPid = editingTracker?.project_id ?? projectId.value
  if (!projectId.value && !isEdit.value) { message.warning(t('system_pages.bug_tracker.msg.select_project')); return }
  if (!canEditProject(targetPid)) return
  const trimmedName = form.value.name.trim()
  if (!trimmedName) { message.warning(t('system_pages.bug_tracker.msg.name_required')); return }
  saving.value = true
  try {
    const payload = {
      name: trimmedName,
      tracker_type: form.value.tracker_type,
      config: validateConfig(),
      field_mapping: buildFieldMapping(),
      is_enabled: form.value.is_enabled,
    }
    if (isEdit.value) {
      await bugTrackerApi.update(editingId.value!, payload)
    } else {
      await bugTrackerApi.create({ ...payload, project_id: projectId.value })
    }
    message.success(isEdit.value ? t('system_pages.bug_tracker.msg.update_success') : t('system_pages.bug_tracker.msg.create_success'))
    formOpen.value = false
    void loadTrackers()
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.bug_tracker.msg.save_failed')))
  }
  finally { saving.value = false }
}

async function handleTestConnection(record: BugTrackerItem) {
  testingId.value = record.id
  try {
    const result = await bugTrackerApi.testConnection({
      tracker_id: record.id,
      tracker_type: record.tracker_type,
      config: {},
    })
    if (result.ok) {
      message.success(result.message)
    } else {
      message.error(result.message)
    }
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.bug_tracker.msg.test_failed')))
  } finally {
    testingId.value = null
  }
}

async function handleDelete(id: number, targetProjectId?: number) {
  const pid = targetProjectId ?? trackers.value.find((item) => item.id === id)?.project_id ?? projectId.value
  if (!canEditProject(pid)) return
  try {
    await bugTrackerApi.delete(id)
    message.success(t('system_pages.bug_tracker.msg.delete_success'))
    void loadTrackers()
  } catch (error) {
    message.error(getErrorMessage(error, t('system_pages.bug_tracker.msg.delete_failed')))
  }
}
</script>

<style scoped>
.bug-tracker-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.scope-boundary-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}
.scope-card {
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}
.scope-card--active {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}
.scope-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
  margin-bottom: var(--space-1);
}
.scope-card-desc {
  margin: 0;
  font-size: 12px;
  color: var(--c-text-secondary);
  line-height: 1.5;
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-3);
}
@media (max-width: 720px) {
  .scope-boundary-grid {
    grid-template-columns: 1fr;
  }
}
</style>
