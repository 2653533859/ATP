<template>
  <div class="contract-page">
    <header class="contract-toolbar page-header">
      <div class="toolbar-left">
        <FileProtectOutlined class="toolbar-icon" />
        <h2 class="toolbar-title page-title">{{ t('api_contract_assets.title') }}</h2>
      </div>
      <div class="toolbar-right">
        <a-select
          v-model:value="projectId"
          :options="projectOptions"
          :placeholder="t('api_contract_assets.select_project')"
          class="project-select"
          size="small"
          style="width: 200px"
          allow-clear
          @change="loadAssets"
        />
        <a-button size="small" :loading="loading" :disabled="!projectId" @click="loadAssets">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button type="primary" size="small" :disabled="!projectId || !canModify" @click="openCreate">
          + {{ t('api_contract_assets.new_asset') }}
        </a-button>
      </div>
    </header>

    <a-alert
      v-if="!projectId"
      type="info"
      show-icon
      :message="t('api_contract_assets.select_project_hint')"
      class="page-notice"
    />

    <template v-else>
      <a-row :gutter="[16, 16]" class="summary-row">
        <a-col :xs="24" :sm="8">
          <div class="summary-card provider-summary">
            <span class="summary-label">{{ t('api_contract_assets.provider_assets') }}</span>
            <strong>{{ providerCount }}</strong>
            <span class="summary-foot">{{ t('api_contract_assets.provider_hint') }}</span>
          </div>
        </a-col>
        <a-col :xs="24" :sm="8">
          <div class="summary-card consumer-summary">
            <span class="summary-label">{{ t('api_contract_assets.consumer_assets') }}</span>
            <strong>{{ consumerCount }}</strong>
            <span class="summary-foot">{{ t('api_contract_assets.consumer_hint') }}</span>
          </div>
        </a-col>
        <a-col :xs="24" :sm="8">
          <div class="summary-card neutral-summary">
            <span class="summary-label">{{ t('api_contract_assets.latest_version') }}</span>
            <strong>v{{ latestVersion }}</strong>
            <span class="summary-foot">{{ t('api_contract_assets.version_hint') }}</span>
          </div>
        </a-col>
      </a-row>

      <div class="contract-workspace-grid" data-test="contract-workspace-grid">
        <div class="registry-pane">
          <a-card class="registry-card" :bordered="false">
            <template #title>
              <div class="card-heading">
                <div class="card-heading-title">
                  <span class="card-kicker">{{ t('api_contract_assets.registry_kicker') }}</span>
                  <strong>{{ t('api_contract_assets.registry_title') }}</strong>
                </div>
                <a-radio-group
                  v-model:value="roleFilter"
                  button-style="solid"
                  size="small"
                  class="role-filter-group"
                  data-test="contract-role-filter"
                >
                  <a-radio-button value="all">{{ t('api_contract_assets.all_roles') }}</a-radio-button>
                  <a-radio-button value="provider">{{ t('api_contract_assets.provider') }}</a-radio-button>
                  <a-radio-button value="consumer">{{ t('api_contract_assets.consumer') }}</a-radio-button>
                </a-radio-group>
              </div>
            </template>
            <a-table
              :data-source="filteredAssets"
              :columns="assetColumns"
              :loading="loading"
              row-key="id"
              :pagination="{ pageSize: 8, showSizeChanger: false }"
              :locale="{ emptyText: t('api_contract_assets.empty') }"
              :scroll="filteredAssets.length ? { x: 620 } : undefined"
            >
              <template #bodyCell="{ column, record }">
                <template v-if="column.key === 'name'">
                  <div class="asset-name-cell">
                    <strong>{{ asAsset(record).name }}</strong>
                    <span>{{ asAsset(record).description || t('api_contract_assets.no_description') }}</span>
                  </div>
                </template>
                <template v-else-if="column.key === 'role'">
                  <a-tag :color="asAsset(record).role === 'provider' ? 'cyan' : 'purple'">
                    {{ roleLabel(asAsset(record).role) }}
                  </a-tag>
                </template>
                <template v-else-if="column.key === 'format'">
                  <span class="format-mark">{{ formatLabel(asAsset(record).format) }}</span>
                </template>
                <template v-else-if="column.key === 'actions'">
                  <a-space>
                    <a-button type="link" size="small" :disabled="!canModify" @click="openEdit(asAsset(record))">
                      {{ t('common.edit') }}
                    </a-button>
                    <a-popconfirm :disabled="!canModify" :title="t('api_contract_assets.delete_confirm')" @confirm="deleteAsset(asAsset(record).id)">
                      <a-button type="link" danger size="small" :disabled="!canModify">{{ t('common.delete') }}</a-button>
                    </a-popconfirm>
                  </a-space>
                </template>
              </template>
            </a-table>
          </a-card>
        </div>

        <div class="compare-pane" data-test="contract-compare-pane">
          <a-card class="compare-card" :bordered="false">
            <template #title>
              <div class="compare-heading">
                <span class="delta-mark">Δ</span>
                <div class="compare-heading-title">
                  <span class="card-kicker">{{ t('api_contract_assets.compare_kicker') }}</span>
                  <strong>{{ t('api_contract_assets.compare_title') }}</strong>
                </div>
              </div>
            </template>
            <div class="compare-flow">
              <div class="compare-side baseline-side">
                <span class="compare-step">01 · {{ t('api_contract_assets.baseline') }}</span>
                <a-select
                  v-model:value="baselineAssetId"
                  :options="assetOptions"
                  allow-clear
                  :placeholder="t('api_contract_assets.choose_baseline')"
                  style="width: 100%"
                />
              </div>
              <div class="compare-connector"><span>→</span></div>
              <div class="compare-side current-side">
                <span class="compare-step">02 · {{ t('api_contract_assets.current') }}</span>
                <a-select
                  v-model:value="currentAssetId"
                  :options="assetOptions"
                  allow-clear
                  :placeholder="t('api_contract_assets.choose_current')"
                  style="width: 100%"
                />
              </div>
            </div>
            <a-button
              type="primary"
              block
              :loading="comparing"
              :disabled="!baselineAssetId || !currentAssetId"
              class="compare-button"
              @click="compareAssets"
            >
              {{ t('api_contract_assets.compare_action') }}
            </a-button>
            <a-button
              block
              :loading="impactLoading"
              :disabled="!currentAssetId"
              @click="previewImpact"
            >
              {{ t('api_contract_assets.impact_action') }}
            </a-button>

            <div v-if="impactPreview" class="comparison-result">
              <strong>{{ t('api_contract_assets.impact_title') }}</strong>
              <p>{{ t('api_contract_assets.impact_summary', { cases: impactPreview.diffs.length, steps: impactPreview.scenario_impacts.length }) }}</p>
              <p>{{ t('api_contract_assets.impact_review_hint') }}</p>
              <ul v-if="impactPreview.diffs.length" class="change-list">
                <li v-for="diff in impactPreview.diffs" :key="`${diff.endpoint}:${diff.case_id ?? 'new'}`">
                  <code>{{ diff.endpoint }}</code>
                  <span>{{ diff.details.join('；') }}</span>
                  <a-button v-if="diff.case_id" type="link" size="small" @click="openCase(diff.case_id)">
                    {{ t('api_contract_assets.open_case') }}
                  </a-button>
                </li>
              </ul>
              <ul v-if="impactPreview.scenario_impacts.length" class="change-list">
                <li v-for="item in impactPreview.scenario_impacts" :key="`${item.scenario_id}:${item.step_index}`">
                  <span>{{ item.scenario_name }} · {{ item.step_name }} · {{ item.review_reason }}</span>
                  <a-button type="link" size="small" @click="openScenario(item.scenario_id, item.step_index)">
                    {{ t('api_contract_assets.open_scenario') }}
                  </a-button>
                </li>
              </ul>
            </div>

            <div v-if="comparison" class="comparison-result">
              <div class="compatibility-banner" :class="comparison.compatible ? 'compatible' : 'breaking'">
                <span class="compatibility-dot" />
                <div>
                  <strong>{{ comparison.compatible ? t('api_contract_assets.compatible') : t('api_contract_assets.breaking') }}</strong>
                  <span>{{ comparison.summary }}</span>
                </div>
              </div>
              <a-collapse v-if="comparison.breaking_changes.length || comparison.warnings.length" ghost>
                <a-collapse-panel v-if="comparison.breaking_changes.length" key="breaking" :header="t('api_contract_assets.breaking_changes', { count: comparison.breaking_changes.length })">
                  <ul class="change-list breaking-list">
                    <li v-for="change in comparison.breaking_changes" :key="`${change.location}:${change.message}`">
                      <code>{{ change.location }}</code>
                      <span>{{ change.message }}</span>
                    </li>
                  </ul>
                </a-collapse-panel>
                <a-collapse-panel v-if="comparison.warnings.length" key="warnings" :header="t('api_contract_assets.warnings', { count: comparison.warnings.length })">
                  <ul class="change-list warning-list">
                    <li v-for="change in comparison.warnings" :key="`${change.location}:${change.message}`">
                      <code>{{ change.location }}</code>
                      <span>{{ change.message }}</span>
                    </li>
                  </ul>
                </a-collapse-panel>
              </a-collapse>
              <div v-else class="no-diff">{{ t('api_contract_assets.no_changes') }}</div>
            </div>
            <div v-else class="compare-empty">
              <span class="empty-glyph">⌁</span>
              <strong>{{ t('api_contract_assets.compare_empty_title') }}</strong>
              <span>{{ t('api_contract_assets.compare_empty_hint') }}</span>
            </div>
          </a-card>
        </div>
      </div>
    </template>

    <a-drawer v-model:open="editorOpen" :mask-closable="false" :title="editing ? t('api_contract_assets.edit_title') : t('api_contract_assets.create_title')" :width="720">
      <a-alert
        type="info"
        show-icon
        :message="t('api_contract_assets.editor_hint')"
        :description="t('api_contract_assets.editor_description')"
        class="editor-notice"
      />
      <a-form layout="vertical">
        <a-form-item :label="t('api_contract_assets.name')" required>
          <a-input v-model:value="form.name" :placeholder="t('api_contract_assets.name_placeholder')" />
        </a-form-item>
        <a-row :gutter="12">
          <a-col :span="12">
            <a-form-item :label="t('api_contract_assets.role')" required>
              <a-radio-group v-model:value="form.role" button-style="solid">
                <a-radio-button value="provider">{{ t('api_contract_assets.provider') }}</a-radio-button>
                <a-radio-button value="consumer">{{ t('api_contract_assets.consumer') }}</a-radio-button>
              </a-radio-group>
            </a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item :label="t('api_contract_assets.format')" required>
              <a-select v-model:value="form.format" :options="formatOptions" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('api_contract_assets.description')">
          <a-textarea v-model:value="form.description" :rows="2" />
        </a-form-item>
        <a-form-item :label="t('api_contract_assets.definition')" required>
          <template #extra>
            <div style="display: flex; justify-content: flex-end; margin-top: 4px">
              <a-button size="small" type="link" style="padding: 0" @click="form.definitionText = tryFormatJson(form.definitionText)">
                <FormatPainterOutlined /> 格式化 JSON / 契约
              </a-button>
            </div>
          </template>
          <a-textarea v-model:value="form.definitionText" class="json-editor" :rows="18" :placeholder="t('api_contract_assets.definition_placeholder')" />
          <div v-if="definitionError" class="input-error">{{ definitionError }}</div>
          <div v-else class="form-hint">{{ t('api_contract_assets.definition_hint') }}</div>
        </a-form-item>
      </a-form>
      <template #footer>
        <div class="drawer-footer">
          <a-button @click="editorOpen = false">{{ t('common.cancel') }}</a-button>
          <a-button type="primary" :loading="saving" @click="saveAsset">{{ t('common.save') }}</a-button>
        </div>
      </template>
    </a-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { FileProtectOutlined, ReloadOutlined, FormatPainterOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { tryFormatJson } from '@/utils/jsonFormat'
import { useRoute, useRouter } from 'vue-router'
import {
  apiContractApi,
  apiContractAssetApi,
  projectApi,
  type ApiContractAssetItem,
  type ApiContractCompareResult,
  type SpecCaseImpactPreview,
  type ProjectItem,
} from '@/api'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { extractApiError } from '@/utils/apiError'
import { canEditProjectByRole } from '@/utils/permissions'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const projects = ref<ProjectItem[]>([])
const projectId = ref<number | undefined>()
const currentProject = computed(() => projects.value.find((p) => p.id === projectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role))
const assets = ref<ApiContractAssetItem[]>([])
const loading = ref(false)
const saving = ref(false)
const comparing = ref(false)
const impactLoading = ref(false)
const impactPreview = ref<SpecCaseImpactPreview | null>(null)
const editorOpen = ref(false)
const editing = ref<ApiContractAssetItem | null>(null)
const roleFilter = ref<'all' | 'provider' | 'consumer'>('all')
const baselineAssetId = ref<number | undefined>()
const currentAssetId = ref<number | undefined>()
const comparison = ref<ApiContractCompareResult | null>(null)
let loadAssetsSeq = 0
let compareAssetsSeq = 0
let previewImpactSeq = 0
watch([baselineAssetId, currentAssetId], () => {
  compareAssetsSeq += 1
  previewImpactSeq += 1
  comparing.value = false
  impactLoading.value = false
  comparison.value = null
  impactPreview.value = null
})
const definitionError = ref('')

type AssetRole = 'provider' | 'consumer'
type AssetFormat = 'openapi' | 'swagger' | 'json_schema'

const form = ref<{
  name: string
  role: AssetRole
  format: AssetFormat
  description: string
  definitionText: string
}>({ name: '', role: 'provider', format: 'openapi', description: '', definitionText: '{\n  "openapi": "3.0.0",\n  "paths": {}\n}' })

const projectOptions = computed(() => projects.value.map((project) => ({ label: project.name, value: project.id })))
const providerCount = computed(() => assets.value.filter((asset) => asset.role === 'provider').length)
const consumerCount = computed(() => assets.value.filter((asset) => asset.role === 'consumer').length)
const latestVersion = computed(() => assets.value.reduce((max, asset) => Math.max(max, asset.version), 0))
const filteredAssets = computed(() => roleFilter.value === 'all' ? assets.value : assets.value.filter((asset) => asset.role === roleFilter.value))
const assetOptions = computed(() => assets.value.map((asset) => ({
  label: `${asset.name} · v${asset.version} · ${roleLabel(asset.role)}`,
  value: asset.id,
})) )
const formatOptions = computed(() => (['openapi', 'swagger', 'json_schema'] as AssetFormat[]).map((format) => ({
  label: formatLabel(format),
  value: format,
})))
const assetColumns = computed(() => [
  { title: t('api_contract_assets.name'), key: 'name', dataIndex: 'name' },
  { title: t('api_contract_assets.role'), key: 'role', width: 110 },
  { title: t('api_contract_assets.format'), key: 'format', width: 110 },
  { title: t('api_contract_assets.version'), key: 'version', dataIndex: 'version', width: 90 },
  { title: t('common.actions'), key: 'actions', width: 130 },
])

const asAsset = (record: unknown) => record as ApiContractAssetItem

function roleLabel(role: AssetRole) {
  return t(`api_contract_assets.${role}`)
}

function formatLabel(format: AssetFormat) {
  return t(`api_contract_assets.formats.${format}`)
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

function syncCompareSelection() {
  const ids = assets.value.map((asset) => asset.id)
  if (!baselineAssetId.value || !ids.includes(baselineAssetId.value)) baselineAssetId.value = ids[0]
  if (!currentAssetId.value || !ids.includes(currentAssetId.value)) currentAssetId.value = ids[1] ?? ids[0]
  if (baselineAssetId.value === currentAssetId.value && ids.length > 1) currentAssetId.value = ids[1]
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
    projectId.value = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), projects.value)
    await loadAssets()
  } catch (error) {
    message.error(errorMessage(error, t('api_contract_assets.load_failed')))
  }
}

async function loadAssets() {
  const currentProjectId = projectId.value
  const seq = ++loadAssetsSeq
  compareAssetsSeq += 1
  previewImpactSeq += 1
  comparing.value = false
  impactLoading.value = false
  comparison.value = null
  impactPreview.value = null
  if (!currentProjectId) {
    assets.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const result = await apiContractAssetApi.list(currentProjectId)
    if (seq !== loadAssetsSeq || projectId.value !== currentProjectId) return
    assets.value = result
    syncCompareSelection()
  } catch (error) {
    if (seq !== loadAssetsSeq || projectId.value !== currentProjectId) return
    assets.value = []
    message.error(errorMessage(error, t('api_contract_assets.load_failed')))
  } finally {
    if (seq === loadAssetsSeq) loading.value = false
  }
}

function openCreate() {
  editing.value = null
  form.value = { name: '', role: 'provider', format: 'openapi', description: '', definitionText: '{\n  "openapi": "3.0.0",\n  "paths": {}\n}' }
  definitionError.value = ''
  editorOpen.value = true
}

function openEdit(asset: ApiContractAssetItem) {
  editing.value = asset
  form.value = {
    name: asset.name,
    role: asset.role,
    format: asset.format,
    description: asset.description || '',
    definitionText: JSON.stringify(asset.definition, null, 2),
  }
  definitionError.value = ''
  editorOpen.value = true
}

function parseDefinition(): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(form.value.definitionText)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed) || !Object.keys(parsed).length) {
      definitionError.value = t('api_contract_assets.definition_object_required')
      return null
    }
    definitionError.value = ''
    return parsed as Record<string, unknown>
  } catch {
    definitionError.value = t('api_contract_assets.definition_invalid')
    return null
  }
}

async function saveAsset() {
  if (!projectId.value) return
  if (!form.value.name.trim()) {
    message.warning(t('api_contract_assets.name_required'))
    return
  }
  const definition = parseDefinition()
  if (!definition) return
  saving.value = true
  try {
    if (editing.value) {
      await apiContractAssetApi.update(editing.value.id, {
        name: form.value.name.trim(),
        role: form.value.role,
        format: form.value.format,
        description: form.value.description.trim() || null,
        definition,
      })
    } else {
      await apiContractAssetApi.create(projectId.value, {
        name: form.value.name.trim(),
        role: form.value.role,
        format: form.value.format,
        description: form.value.description.trim() || undefined,
        definition,
      })
    }
    editorOpen.value = false
    await loadAssets()
    message.success(t('api_contract_assets.saved'))
  } catch (error) {
    message.error(errorMessage(error, t('api_contract_assets.save_failed')))
  } finally {
    saving.value = false
  }
}

async function deleteAsset(id: number) {
  try {
    await apiContractAssetApi.delete(id)
    await loadAssets()
    message.success(t('api_contract_assets.deleted'))
  } catch (error) {
    message.error(errorMessage(error, t('api_contract_assets.delete_failed')))
  }
}

async function compareAssets() {
  const currentProjectId = projectId.value
  const baselineId = baselineAssetId.value
  const currentId = currentAssetId.value
  if (!currentProjectId || !baselineId || !currentId) return
  const seq = ++compareAssetsSeq
  comparing.value = true
  try {
    const result = await apiContractApi.compareAssets(currentProjectId, baselineId, currentId)
    if (
      seq !== compareAssetsSeq
      || projectId.value !== currentProjectId
      || baselineAssetId.value !== baselineId
      || currentAssetId.value !== currentId
    ) return
    comparison.value = result
  } catch (error) {
    if (
      seq !== compareAssetsSeq
      || projectId.value !== currentProjectId
      || baselineAssetId.value !== baselineId
      || currentAssetId.value !== currentId
    ) return
    message.error(errorMessage(error, t('api_contract_assets.compare_failed')))
  } finally {
    if (seq === compareAssetsSeq) comparing.value = false
  }
}

async function previewImpact() {
  const currentProjectId = projectId.value
  const baselineId = baselineAssetId.value
  const currentId = currentAssetId.value
  if (!currentProjectId || !currentId) return
  const current = assets.value.find((asset) => asset.id === currentId)
  if (!current) return
  const baseline = assets.value.find((asset) => asset.id === baselineId)
  const seq = ++previewImpactSeq
  impactLoading.value = true
  impactPreview.value = null
  try {
    const result = await apiContractApi.previewImpact(currentProjectId, current.definition, baseline?.definition)
    if (
      seq !== previewImpactSeq
      || projectId.value !== currentProjectId
      || baselineAssetId.value !== baselineId
      || currentAssetId.value !== currentId
    ) return
    impactPreview.value = result
  } catch (error) {
    if (
      seq !== previewImpactSeq
      || projectId.value !== currentProjectId
      || baselineAssetId.value !== baselineId
      || currentAssetId.value !== currentId
    ) return
    message.error(errorMessage(error, t('api_contract_assets.impact_failed')))
  } finally {
    if (seq === previewImpactSeq) impactLoading.value = false
  }
}

function openCase(caseId: number) {
  void router.push({ name: 'case-detail', params: { caseId: String(caseId) } })
}

function openScenario(scenarioId: number, stepIndex: number) {
  void router.push({ name: 'api-workbench', query: {
    project_id: String(projectId.value), scenario_id: String(scenarioId), step_index: String(stepIndex),
  } })
}

onMounted(loadProjects)
</script>

<style scoped>
.contract-page {
  container: contract / inline-size;
  padding: 0;
  min-width: 0;
}
.contract-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-4);
  min-height: 48px;
  padding: var(--space-2) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  margin-bottom: var(--space-4);
}
.toolbar-left { display: flex; align-items: center; gap: var(--space-2); }
.toolbar-icon { color: var(--c-primary); font-size: 16px; }
.toolbar-title { margin: 0; font-size: 16px; font-weight: 600; color: var(--c-text); }
.toolbar-right { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.card-kicker { font-size: 11px; font-weight: 600; color: var(--c-text-tertiary); }
.page-notice { margin: var(--space-4) 0; }
.summary-row { margin: var(--space-4) 0; }
.summary-card { min-height: 100px; padding: var(--space-4) 18px; border: 1px solid var(--c-border); border-radius: var(--radius-md); background: var(--c-bg-elevated); box-shadow: var(--shadow-xs); display: flex; flex-direction: column; }
.summary-card strong { margin: var(--space-1) 0; color: var(--c-text); font-size: 26px; line-height: 1; font-variant-numeric: tabular-nums; }
.summary-label { color: var(--c-text-secondary); font-size: 12px; font-weight: 500; }
.summary-foot { color: var(--c-text-tertiary); font-size: 11px; }
.provider-summary { border-top: 2px solid var(--c-primary); }
.consumer-summary { border-top: 2px solid var(--c-border-strong); }
.neutral-summary { border-top: 2px solid var(--c-text-tertiary); }
.contract-workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(360px, 1fr);
  gap: var(--space-4);
  align-items: start;
}
.registry-pane, .compare-pane { min-width: 0; }
.registry-card, .compare-card { border-radius: var(--radius-lg); box-shadow: var(--shadow-xs); }
.card-heading, .compare-heading { display: flex; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3); align-items: center; }
.card-heading-title, .compare-heading-title { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.role-filter-group {
  display: inline-flex;
  flex-direction: row;
  flex-wrap: nowrap;
  align-items: center;
  flex-shrink: 0;
  white-space: nowrap;
}
.compare-heading { justify-content: flex-start; flex-wrap: nowrap; }
.delta-mark { width: 40px; height: 40px; flex-shrink: 0; display: grid; place-items: center; color: var(--c-primary); background: var(--c-primary-soft); border-radius: var(--radius-md); font-size: 22px; font-weight: 600; }
.asset-name-cell { display: flex; flex-direction: column; gap: 2px; }
.asset-name-cell span { color: var(--c-text-secondary); font-size: 12px; max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.format-mark { color: var(--c-text-secondary); font-family: var(--font-mono); font-size: 12px; }
.compare-flow { display: grid; grid-template-columns: minmax(0, 1fr) 26px minmax(0, 1fr); gap: var(--space-2); align-items: end; margin-bottom: 14px; }
.compare-side { min-width: 0; padding: var(--space-3); border-radius: var(--radius-md); border: 1px solid var(--c-border); }
.baseline-side { background: var(--c-bg-subtle); }
.current-side { background: var(--c-primary-soft); }
.compare-step { display: block; margin-bottom: 6px; color: var(--c-text-secondary); font-size: 11px; font-weight: 600; }
.compare-connector { display: grid; place-items: center; height: 38px; color: var(--c-text-tertiary); font-size: 20px; }
.compare-button { height: 40px; margin-bottom: var(--space-3); }
.comparison-result { border-top: 1px solid var(--c-border-subtle); padding-top: var(--space-4); margin-top: var(--space-3); }
.compatibility-banner { display: flex; gap: 10px; align-items: flex-start; padding: var(--space-3); border-radius: var(--radius-md); }
.compatibility-banner.compatible { color: var(--c-success); background: var(--c-success-soft); }
.compatibility-banner.breaking { color: var(--c-error); background: var(--c-error-soft); }
.compatibility-banner strong, .compatibility-banner span { display: block; }
.compatibility-banner span { margin-top: 3px; font-size: 12px; opacity: 0.88; }
.compatibility-dot { width: 9px; height: 9px; flex-shrink: 0; margin-top: 5px; border-radius: 50%; background: currentColor; }
.change-list { margin: 0; padding-left: 18px; font-size: 12px; }
.change-list li { margin-bottom: var(--space-2); }
.change-list code { display: block; color: var(--c-primary); font-family: var(--font-mono); overflow-wrap: anywhere; }
.change-list span { display: block; margin-top: 2px; color: var(--c-text-secondary); }
.no-diff, .compare-empty { color: var(--c-text-tertiary); font-size: 12px; text-align: center; }
.compare-empty { display: flex; flex-direction: column; align-items: center; gap: 7px; padding: 34px 16px 22px; }
.empty-glyph { color: var(--c-primary); font-size: 34px; line-height: 1; }
.editor-notice { margin-bottom: 18px; }
.json-editor { font-family: var(--font-mono); font-size: 12px; line-height: 1.55; }
.form-hint { color: var(--c-text-tertiary); font-size: 12px; margin-top: 5px; }
.input-error { color: var(--c-error); font-size: 12px; margin-top: 5px; }
.drawer-footer { display: flex; justify-content: flex-end; gap: var(--space-2); }
@container contract (max-width: 960px) {
  .contract-workspace-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 1120px) {
  .contract-workspace-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 900px) {
  .toolbar-right { justify-content: flex-start; }
  .project-select { flex: 1; }
}
@media (max-width: 600px) {
  .compare-flow {
    grid-template-columns: minmax(0, 1fr);
  }
  .compare-connector {
    height: 22px;
    transform: rotate(90deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .contract-page * { transition: none !important; animation: none !important; }
}
</style>
