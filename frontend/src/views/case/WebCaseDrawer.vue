<template>
  <a-drawer
    :open="open"
    :title="isEdit ? t('case.drawer.web.edit_title') : t('case.drawer.web.new_title')"
    :width="fullScreen ? '100vw' : 'min(1120px, 100vw)'"
    :body-style="{ padding: '0' }"
    root-class-name="case-studio"
    :destroy-on-close="true"
    :mask-closable="false"
    @close="handleClose"
  >
    <template #extra>
      <a-button type="text" data-testid="studio-expand" @click="fullScreen = !fullScreen">
        {{ t(fullScreen ? 'case.studio.normal' : 'case.studio.fullscreen') }}
      </a-button>
    </template>
    <a-spin v-if="initializing" :spinning="true" />
    <a-form v-else :model="form" layout="vertical" ref="formRef" class="case-drawer-form studio-form">
      <section v-if="pendingDraft" class="studio-recovery" role="status">
        <span>{{ t('case.editing.recover') }} {{ t('case.editing.last', { time: new Date(pendingDraft.updated).toLocaleString() }) }}
          <small v-if="pendingDraft.filtered">{{ t('case.editing.filtered') }}</small>
        </span>
        <a-button size="small" type="primary" data-testid="recover-editor" @click="recovery.restore">{{ t('case.editing.restore') }}</a-button>
        <a-button size="small" @click="recovery.discard">{{ t('case.editing.discard') }}</a-button>
      </section>
      <div v-else-if="editMode === 'lowcode'" class="studio-cache-note" role="status">
        <span v-if="draftNote" data-testid="draft-status">{{ draftNote }}</span>
      </div>
      <div class="drawer-core-panel" :inert="!!pendingDraft">
        <a-row :gutter="12" class="case-identity">
          <a-col :span="!isEdit && (moduleTreeSelectData.length > 0 || !props.moduleId) ? 16 : 24">
            <a-form-item
              :label="t('case.drawer.case_name')"
              name="name"
              :rules="[{ required: true, message: t('case.drawer.msg.name_required') }]"
            >
              <a-input v-model:value="form.name" :placeholder="t('case.drawer.case_name')" />
            </a-form-item>
          </a-col>
          <a-col v-if="!isEdit && (moduleTreeSelectData.length > 0 || !props.moduleId)" :span="8">
            <a-form-item
              :label="t('case.detail.module')"
              name="moduleId"
              :rules="[{ required: true, message: t('case.drawer.msg.module_required') }]"
            >
              <a-tree-select
                v-model:value="form.moduleId"
                :tree-data="moduleTreeSelectData"
                tree-default-expand-all
                allow-clear
                :placeholder="t('case.drawer.module_placeholder')"
                data-testid="web-case-module-select"
              />
            </a-form-item>
          </a-col>
        </a-row>

        <a-row :gutter="12" class="case-target">
          <a-col :span="7">
            <a-form-item :label="t('case.drawer.edit_mode')">
              <a-radio-group v-model:value="editMode" button-style="solid" style="width: 100%">
                <a-radio-button value="lowcode">{{ t('case.drawer.lowcode') }}</a-radio-button>
                <a-radio-button value="script">{{ t('case.drawer.script') }}</a-radio-button>
              </a-radio-group>
            </a-form-item>
          </a-col>
          <a-col :span="7">
            <a-form-item>
              <template #label>
                <span>{{ t('case.drawer.browser') }}</span>
                <a-tooltip :title="t('case.drawer.web.browser_hint')">
                  <QuestionCircleOutlined class="label-help-icon" />
                </a-tooltip>
              </template>
              <a-select v-model:value="cfg.browser" style="width: 100%">
                <a-select-option value="chromium">Chromium</a-select-option>
                <a-select-option value="firefox">Firefox</a-select-option>
                <a-select-option value="webkit">WebKit</a-select-option>
              </a-select>
            </a-form-item>
          </a-col>
          <a-col v-if="editMode === 'lowcode'" :span="10">
            <a-form-item :label="t('case.studio.url')">
              <a-input v-model:value="recordingStartUrl" placeholder="https://example.com/login" allow-clear />
            </a-form-item>
          </a-col>
        </a-row>
      </div>

      <a-tabs v-model:activeKey="activeTab" class="drawer-tabs" :inert="!!pendingDraft">
        <template #rightExtra>
          <a-dropdown v-if="editMode === 'lowcode'" :trigger="['click']">
            <a-button type="text" data-testid="studio-tools">{{ t('case.studio.tools') }} ▾</a-button>
            <template #overlay>
              <a-menu>
                  <a-menu-item key="assert" :disabled="!lowcodeSteps.length || suggestingWebAssertions" @click="openWebAssertionSuggest">
                    <BulbOutlined /> {{ t('case.drawer.web.recorder.ai_assert_btn') }}
                  </a-menu-item>
                  <a-menu-item key="script" :disabled="!lowcodeSteps.length || scriptAssetsLoading" @click="openGeneratedScriptPreview">
                    <CodeOutlined /> {{ t('case.drawer.generate_script') }}
                  </a-menu-item>
              </a-menu>
            </template>
          </a-dropdown>
        </template>
        <a-tab-pane key="steps" force-render>
          <template #tab>
            <span>
              {{ t('case.drawer.test_content') }}
              <span v-if="editMode === 'lowcode'" class="step-total">{{ lowcodeSteps.length }}</span>
            </span>
          </template>

          <template v-if="editMode === 'lowcode'">
            <LowcodeStepEditor
              ref="stepEditor"
              v-model="lowcodeSteps"
              studio
              :project-id="projectId"
              :trial-settings="recorderUnavailable ? undefined : {
                start_url: recordingStartUrl || inferFirstTargetUrl() || '',
                browser: cfg.browser === 'firefox' || cfg.browser === 'webkit' ? cfg.browser : 'chromium',
                viewport_width: cfg.viewportWidth,
                viewport_height: cfg.viewportHeight,
                use_storage_state: useStorageStateEnabled ? useStorageStateName.trim() || 'default' : undefined,
              }"
              @debug-change="debugActive = $event"
              @resume-recording="handleResumeRecording"
            >
              <template #actions>
                <a-button :disabled="recorderUnavailable || debugActive" :type="lowcodeSteps.length ? 'default' : 'primary'" @click="openRecorder">
                  {{ t(lowcodeSteps.length ? 'case.studio.resume' : 'case.studio.record') }}
                </a-button>
                <a-button v-if="projectId" @click="historyDrawerOpen = true">
                  <HistoryOutlined /> {{ t('recording_history.import_button') }}
                </a-button>
              </template>
            </LowcodeStepEditor>
            <p v-if="recorderUnavailable" class="studio-note">{{ t('case.studio.recorder_offline') }}</p>
          </template>

          <template v-else>
            <a-alert
              v-if="!localCaseId"
              :message="t('case.drawer.web.save_before_script')"
              type="info"
              show-icon
              style="margin-bottom: 0"
            />

            <template v-else>
              <div class="script-toolbar">
                <a-upload :before-upload="handleUpload" :disabled="saving || scriptFilesSaving" :show-upload-list="false" accept=".py">
                  <a-button :loading="uploading" :disabled="saving || scriptFilesSaving" size="small">
                    <UploadOutlined /> {{ t('case.drawer.upload_script') }}
                  </a-button>
                </a-upload>
                <span v-if="scriptPath" class="script-path-ok">
                  <CheckCircleOutlined /> {{ scriptPath }}
                </span>
                <span v-else class="script-path-empty">{{ t('case.drawer.no_script') }}</span>
                <a-tooltip :title="t('case.drawer.web.script_tooltip')">
                  <a-tag color="blue" style="cursor: default; margin-left: auto">pytest-playwright</a-tag>
                </a-tooltip>
              </div>

              <a-spin :spinning="loadingScript">
                <MonacoEditor
                  v-model="scriptContent"
                  height="420px"
                  language="python"
                />
              </a-spin>

              <a-collapse style="margin-top: 12px">
                <a-collapse-panel key="requirements" :header="t('case.drawer.script_requirements')">
                  <a-alert :message="t('case.drawer.script_requirements_hint')" type="info" show-icon style="margin-bottom: 8px" />
                  <a-textarea v-model:value="requirementsContent" :rows="5" placeholder="requests==2.32.3" />
                  <a-button
                    :loading="savingRequirements"
                    :disabled="saving || scriptFilesSaving"
                    style="margin-top: 8px"
                    @click="handleSaveRequirements"
                  >
                    {{ t('case.drawer.save_requirements') }}
                  </a-button>
                </a-collapse-panel>
              </a-collapse>

              <div style="margin-top: 8px; display: flex; justify-content: flex-end">
                <a-button
                  :loading="savingScript"
                  :disabled="saving || scriptFilesSaving || !scriptContent.trim()"
                  @click="handleSaveScript"
                >
                  {{ t('case.drawer.save_script') }}
                </a-button>
              </div>
            </template>
          </template>
        </a-tab-pane>

        <a-tab-pane key="strategy" :tab="t('case.studio.strategy')" force-render>
          <div class="strategy-card">
            <a-form-item :label="t('case.drawer.headless')">
              <div class="inline-switch-row">
                <a-switch v-model:checked="cfg.headless" :checked-children="t('common.enabled')" :un-checked-children="t('common.disabled')" />
                <span class="inline-switch-hint">{{ t('case.drawer.web.headless_hint') }}</span>
              </div>
            </a-form-item>
            <a-row :gutter="16">
              <a-col :span="6">
                <a-form-item :label="t('case.drawer.viewport_width')">
                  <a-input-number v-model:value="cfg.viewportWidth" :min="320" :max="3840" style="width: 100%" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item :label="t('case.drawer.viewport_height')">
                  <a-input-number v-model:value="cfg.viewportHeight" :min="240" :max="2160" style="width: 100%" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item :label="t('case.drawer.timeout_seconds')">
                  <a-input-number v-model:value="cfg.timeout" :min="10" :max="600" style="width: 100%" />
                </a-form-item>
              </a-col>
              <a-col :span="6">
                <a-form-item label="常用视口预设">
                  <a-space size="small" wrap>
                    <a-tag class="preset-tag" @click="applyViewportPreset(1280, 720)">1280×720</a-tag>
                    <a-tag class="preset-tag" @click="applyViewportPreset(1440, 900)">1440×900</a-tag>
                    <a-tag class="preset-tag" @click="applyViewportPreset(1920, 1080)">1920×1080</a-tag>
                  </a-space>
                </a-form-item>
              </a-col>
            </a-row>
          </div>

          <template v-if="editMode === 'lowcode'">
            <div class="switch-card-grid two-cols">
              <div class="switch-card">
                <div class="switch-card-head">
                  <span class="switch-card-title">{{ t('case.drawer.web.save_storage_state') }}</span>
                  <a-switch v-model:checked="saveStorageStateEnabled" size="small" />
                </div>
                <div class="switch-card-desc">{{ t('case.drawer.web.save_storage_state_hint') }}</div>
                <a-auto-complete
                  v-if="saveStorageStateEnabled"
                  v-model:value="saveStorageStateName"
                  :options="storageStateOptions"
                  size="small"
                  style="width: 100%; margin-top: 8px"
                  :placeholder="t('case.drawer.web.storage_state_name_placeholder')"
                />
              </div>

              <div class="switch-card">
                <div class="switch-card-head">
                  <span class="switch-card-title">{{ t('case.drawer.web.use_storage_state') }}</span>
                  <a-switch v-model:checked="useStorageStateEnabled" size="small" />
                </div>
                <div class="switch-card-desc">{{ t('case.drawer.web.use_storage_state_hint') }}</div>
                <div v-if="useStorageStateEnabled" style="display: flex; gap: 6px; margin-top: 8px">
                  <a-auto-complete
                    v-model:value="useStorageStateName"
                    :options="storageStateOptions"
                    size="small"
                    style="flex: 1"
                    :placeholder="t('case.drawer.web.storage_state_name_placeholder')"
                  />
                  <a-button v-if="props.projectId" size="small" type="link" @click="refreshStorageStates">
                    刷新列表
                  </a-button>
                </div>
              </div>
            </div>

            <div class="switch-card" style="margin-bottom: 12px">
              <div class="switch-card-head">
                <span class="switch-card-title">{{ t('case.drawer.web.matrix_label') }}</span>
                <a-switch v-model:checked="matrixEnabled" size="small" />
              </div>
              <div class="switch-card-desc">{{ t('case.drawer.web.matrix_hint') }}</div>
              <div v-if="matrixEnabled" class="matrix-editor" style="margin-top: 10px">
                <div v-for="(variant, index) in matrixVariants" :key="index" class="matrix-row">
                  <a-select v-model:value="variant.browser" style="width: 120px">
                    <a-select-option value="chromium">Chromium</a-select-option>
                    <a-select-option value="firefox">Firefox</a-select-option>
                    <a-select-option value="webkit">WebKit</a-select-option>
                  </a-select>
                  <a-input-number v-model:value="variant.viewport.width" :min="320" :max="3840" style="width: 110px" />
                  <a-input-number v-model:value="variant.viewport.height" :min="240" :max="2160" style="width: 110px" />
                  <a-input v-model:value="variant.device" :placeholder="t('case.drawer.web.matrix_device_placeholder')" />
                  <a-button danger type="text" :disabled="matrixVariants.length <= 1" @click="matrixVariants.splice(index, 1)">×</a-button>
                </div>
                <a-button size="small" type="dashed" @click="addMatrixVariant">{{ t('case.drawer.web.matrix_add') }}</a-button>
              </div>
            </div>
          </template>
          <a-alert
            v-else-if="matrixEnabled || saveStorageStateEnabled || useStorageStateEnabled"
            :message="t('case.drawer.web.script_mode_config_warning')"
            type="warning"
            show-icon
            style="margin-bottom: 12px"
          />

          <CaseDatasetBinding
            v-model="datasetBinding"
            :project-id="projectId"
          />
        </a-tab-pane>

        <a-tab-pane key="details" :tab="t('case.studio.properties')" force-render>
          <a-row :gutter="12">
            <a-col :span="12">
              <a-form-item :label="t('case.filters.priority')">
                <a-select v-model:value="form.priority">
                  <a-select-option value="P0">P0</a-select-option>
                  <a-select-option value="P1">P1</a-select-option>
                  <a-select-option value="P2">P2</a-select-option>
                  <a-select-option value="P3">P3</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('case.filters.level')">
                <a-select v-model:value="form.case_level">
                  <a-select-option value="smoke">{{ t('case.levels.smoke') }}</a-select-option>
                  <a-select-option value="core">{{ t('case.levels.core') }}</a-select-option>
                  <a-select-option value="regression">{{ t('case.levels.regression') }}</a-select-option>
                  <a-select-option value="extended">{{ t('case.levels.extended') }}</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
          </a-row>
          <a-form-item :label="t('case.detail.tags')">
            <a-select
              v-model:value="form.tags"
              mode="tags"
              :placeholder="t('case.drawer.tags_placeholder')"
              :token-separators="[',']"
            />
          </a-form-item>
          <a-form-item :label="t('common.description')">
            <a-textarea v-model:value="form.description" :auto-size="{ minRows: 2, maxRows: 5 }" :placeholder="t('case.drawer.optional')" />
          </a-form-item>
        </a-tab-pane>
      </a-tabs>
    </a-form>

    <WebRecorderModal
      :open="recorderOpen"
      :project-id="projectId"
      :initial-browser="cfg.browser === 'firefox' || cfg.browser === 'webkit' ? cfg.browser : 'chromium'"
      :initial-storage-state="useStorageStateEnabled ? useStorageStateName.trim() || 'default' : undefined"
      :viewport-width="cfg.viewportWidth"
      :viewport-height="cfg.viewportHeight"
      :initial-url="resumeTargetIndex !== null ? resumeStartUrl : recordingStartUrl || inferFirstTargetUrl()"
      :replay-steps="resumeReplaySteps"
      :resume-target-index="resumeTargetIndex"
      :source="resumeTargetIndex !== null ? 'resume' : 'case_drawer'"
      @close="closeRecorderModal"
      @recorded="handleRecordedSteps"
      @stopped="handleRecorderStopped"
    />
    <RecordingHistoryDrawer
      v-model:open="historyDrawerOpen"
      :project-id="projectId"
      kind="web"
      mode="pick"
      @restore="handleImportHistoryRecord"
    />
    <GeneratedScriptModal
      :open="scriptPreviewOpen"
      :content="generatedScriptContent"
      kind="web"
      :saving="savingGeneratedScript"
      @close="scriptPreviewOpen = false"
      @save="handleSaveGeneratedScript"
    />
    <WebAssertionSuggestModal
      :open="webAssertSuggestOpen"
      :loading="suggestingWebAssertions"
      :source="webAssertSuggestSource"
      :suggestions="webAssertSuggestions"
      @close="webAssertSuggestOpen = false"
      @apply="handleApplyWebAssertionSuggestions"
    />

    <template #footer>
      <div class="studio-footer">
        <a-checkbox v-model:checked="autoApproveChecked">
          {{ t('case.drawer.auto_approve_label') }}
        </a-checkbox>
        <a-space>
          <a-button v-if="editMode === 'lowcode'" :disabled="initializing || saving || closing" @click="checkCase">
            {{ t('case.studio.check') }}
          </a-button>
          <a-button :loading="closing" @click="handleClose">
            {{ t(canStashSteps ? 'case.studio.stash' : 'common.cancel') }}
          </a-button>
          <a-button
            v-if="allowRun && editMode === 'lowcode' && !debugActive"
            :disabled="!!pendingDraft || initializing || closing || saving || scriptFilesSaving"
            data-testid="studio-save-run"
            @click="handleSave(true)"
          >{{ t('case.studio.save_run') }}</a-button>
          <a-button type="primary" :disabled="!!pendingDraft || initializing || closing || scriptFilesSaving || debugActive" :loading="saving" @click="handleSave()">
            {{ isEdit ? t('case.drawer.save_config') : t('case.drawer.create_case') }}
          </a-button>
        </a-space>
      </div>
    </template>
  </a-drawer>
</template>

<script setup lang="ts">
import './case-studio.css'
import { useStepRecovery } from './useStepRecovery'
import { computed, nextTick, ref, reactive, watch } from 'vue'
import { message } from 'ant-design-vue'
import { CodeOutlined, HistoryOutlined, UploadOutlined, CheckCircleOutlined, BulbOutlined, QuestionCircleOutlined } from '@ant-design/icons-vue'
import { getActivePinia } from 'pinia'
import { useI18n } from 'vue-i18n'
import WebAssertionSuggestModal from '@/components/common/WebAssertionSuggestModal.vue'
import {
  caseApi,
  projectApi,
  recordingRecordApi,
  scriptApi,
  webAssetsApi,
  type CaseLevel,
  type CasePriority,
  type CaseSummaryItem,
  type ModuleTreeItem,
  type WebAssertionSuggestionItem,
  type RecordingRecordItem,
  type WebElementAssetItem,
  type WebPageObjectItem,
  type WebRecordingItem,
  type WebStorageStateItem,
} from '@/api'
import { extractApiError } from '@/utils/apiError'
import MonacoEditor from '@/components/common/MonacoEditor.vue'
import LowcodeStepEditor from '@/components/common/LowcodeStepEditor.vue'
import RecordingHistoryDrawer from '@/components/common/RecordingHistoryDrawer.vue'
import WebRecorderModal from '@/components/common/WebRecorderModal.vue'
import GeneratedScriptModal from '@/components/common/GeneratedScriptModal.vue'
import { generateWebPythonScript } from '@/utils/pythonScriptGenerator'
import {
  clearLocalRecordingDraft,
  loadLastWebCaseModuleId,
  loadLocalRecordingDraft,
  saveLastWebCaseModuleId,
  saveLocalRecordingDraft,
} from '@/utils/recordingDraft'
import { useAuthStore } from '@/stores/auth'
import CaseDatasetBinding from '@/components/common/CaseDatasetBinding.vue'
import { buildCaseDatasetConfig, createCaseDatasetBinding, type CaseDatasetBinding as CaseDatasetBindingState } from '@/types/caseDataset'

type LowcodeStep = {
  action: string
  name: string
  params: Record<string, unknown>
}

type WebCaseConfig = Record<string, unknown> & {
  browser?: string
  headless?: boolean
  timeout?: number
  viewport?: Record<string, unknown> & {
    width?: number
    height?: number
  }
  browser_matrix?: Array<Record<string, unknown> & {
    browser?: string
    viewport?: Record<string, unknown> & { width?: number; height?: number }
    device?: string
  }>
  script_path?: string
  requirements_path?: string
  steps?: LowcodeStep[]
}

const props = defineProps<{
  open: boolean
  moduleId: number | null
  projectId: number | null
  modules?: ModuleTreeItem[]
  editCase?: CaseSummaryItem | null
  allowRun?: boolean
  initialUrl?: string
  recorderUnavailable?: boolean
  initialName?: string
  initialDescription?: string
  initialSteps?: LowcodeStep[]
  initialAssetIds?: number[]
  initialBrowser?: string
  initialDraftUpdatedAt?: string
  recordingRecordId?: number | null
  initialResumeStepIndex?: number | null
}>()
type RecordingConsumption = { recordingRecordId: number | null; localDraftUpdatedAt?: string }

const emit = defineEmits<{
  close: []
  saved: [caseId?: number, keepOpen?: boolean, consumption?: RecordingConsumption, runProjectId?: number]
}>()
const { t } = useI18n()
const debugActive = ref(false)
const recordingStartUrl = ref('')
const fullScreen = ref(false)
const closing = ref(false)
const stepEditor = ref<{ selectStep: (index: number) => void }>()

const isEdit = ref(false)
const initializing = ref(false)
const originalConfig = ref<WebCaseConfig>({})
const saving = ref(false)
const formRef = ref()
const localCaseId = ref<number | null>(null)

const editMode = ref<'lowcode' | 'script'>('lowcode')

const form = reactive({
  name: '',
  moduleId: null as number | null,
  description: '',
  tags: [] as string[],
  priority: 'P2' as CasePriority,
  case_level: 'regression' as CaseLevel,
})
const drawerModules = ref<ModuleTreeItem[]>([])

type ModuleTreeSelectNode = {
  value: number
  title: string
  children?: ModuleTreeSelectNode[]
}

function flattenModuleIds(tree: ModuleTreeItem[]): number[] {
  const ids: number[] = []
  for (const node of tree) {
    if (typeof node.id === 'number' && node.id > 0) ids.push(node.id)
    if (node.children?.length) ids.push(...flattenModuleIds(node.children))
  }
  return ids
}

function toTreeSelectData(tree: ModuleTreeItem[]): ModuleTreeSelectNode[] {
  return tree.map((node) => ({
    value: node.id,
    title: node.name,
    ...(node.children?.length ? { children: toTreeSelectData(node.children) } : {}),
  }))
}

const moduleTreeSelectData = computed(() => toTreeSelectData(drawerModules.value))

function resolveInitialModuleId(tree: ModuleTreeItem[]): number | null {
  const validIds = new Set(flattenModuleIds(tree))
  if (props.moduleId && (validIds.size === 0 || validIds.has(props.moduleId))) {
    return props.moduleId
  }
  const remembered = loadLastWebCaseModuleId(props.projectId, draftUserId)
  if (remembered && (validIds.size === 0 || validIds.has(remembered))) {
    return remembered
  }
  return flattenModuleIds(tree)[0] ?? props.moduleId ?? null
}

async function loadDrawerModules(projectId: number | null, seq: number) {
  if (props.modules?.length) {
    drawerModules.value = props.modules
    if (!isEdit.value) {
      form.moduleId = resolveInitialModuleId(props.modules)
    }
    return
  }
  if (!projectId || typeof projectApi?.getModules !== 'function') return
  try {
    const list = await projectApi.getModules(projectId, 'web')
    if (seq !== initSeq.value || !props.open) return
    let resolvedList = Array.isArray(list) ? list : []
    if (isEdit.value && form.moduleId && !flattenModuleIds(resolvedList).includes(form.moduleId)) {
      try {
        const fullTree = await projectApi.getModules(projectId)
        if (seq !== initSeq.value || !props.open) return
        const findNode = (nodes: ModuleTreeItem[]): ModuleTreeItem | null => {
          for (const n of nodes) {
            if (n.id === form.moduleId) return n
            if (n.children?.length) {
              const hit = findNode(n.children)
              if (hit) return hit
            }
          }
          return null
        }
        const legacyNode = findNode(Array.isArray(fullTree) ? fullTree : [])
        if (legacyNode) {
          resolvedList = [...resolvedList, { ...legacyNode, children: [] }]
        }
      } catch {
        // ignore fallback lookup error
      }
    }
    drawerModules.value = resolvedList
    if (!isEdit.value) {
      const validIds = flattenModuleIds(drawerModules.value)
      if (!form.moduleId || (validIds.length > 0 && !validIds.includes(form.moduleId))) {
        form.moduleId = resolveInitialModuleId(drawerModules.value)
        recovery.defaultModule(form.moduleId)
      }
    }
  } catch {
    // 保留当前模块状态，允许使用外部传入的 props.moduleId 兜底。
  }
}
const datasetBinding = ref<CaseDatasetBindingState>(createCaseDatasetBinding())

const cfg = reactive({
  browser: 'chromium',
  headless: true,
  timeout: 60,
  viewportWidth: 1280,
  viewportHeight: 720,
})

type WebMatrixVariant = Record<string, unknown> & {
  browser: 'chromium' | 'firefox' | 'webkit'
  viewport: Record<string, unknown> & { width: number; height: number }
  device: string
}

const matrixEnabled = ref(false)
const matrixVariants = ref<WebMatrixVariant[]>([])

const saveStorageStateEnabled = ref(false)
const saveStorageStateName = ref('default')
const useStorageStateEnabled = ref(false)
const useStorageStateName = ref('default')
const savedStorageStates = ref<WebStorageStateItem[]>([])
const storageStateOptions = computed(() =>
  savedStorageStates.value.map((item) => ({
    value: item.name,
    label: item.updated_at ? `${item.name} (${item.updated_at.slice(0, 16).replace('T', ' ')})` : item.name,
  })),
)
const autoApproveChecked = ref(true)
const lowcodeSteps = ref<LowcodeStep[]>([])
const recorderOpen = ref(false)
const historyDrawerOpen = ref(false)
const activeRecordingRecordId = ref<number | null>(null)
const recordedInDrawer = ref(false)
const stoppedRecording = ref<WebRecordingItem | null>(null)
const localDraftUpdatedAt = ref<string>()
let draftUserId: number | null = null
const recordedAssetIds = ref<number[]>([])
const lastRecordedTargetUrl = ref('')
const drawerSessionId = ref('')
const initialStepSignature = ref('')
const scriptPreviewOpen = ref(false)
const generatedScriptContent = ref('')
const pendingGeneratedScript = ref('')
const savingGeneratedScript = ref(false)
const scriptElementAssets = ref<WebElementAssetItem[]>([])
const scriptPageObjects = ref<WebPageObjectItem[]>([])
const scriptAssetsLoading = ref(false)

// Script
const scriptContent = ref('')
const scriptPath = ref<string | null>(null)
const requirementsPath = ref<string | null>(null)
const uploading = ref(false)
const savingScript = ref(false)
const loadingScript = ref(false)
const requirementsContent = ref('')
const savingRequirements = ref(false)
const scriptFilesSaving = computed(() =>
  uploading.value || savingScript.value || savingRequirements.value || savingGeneratedScript.value,
)
const initSeq = ref(0)
const resumeTargetIndex = ref<number | null>(null)
const resumeReplaySteps = ref<Array<Record<string, unknown>>>([])
const resumeStartUrl = ref('')

function hasOwn(obj: object | null | undefined, key: string) {
  return Object.prototype.hasOwnProperty.call(obj ?? {}, key)
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

const activeTab = ref<'steps' | 'strategy' | 'details'>('steps')

function applyViewportPreset(width: number, height: number) {
  cfg.viewportWidth = width
  cfg.viewportHeight = height
}

function resetDrawerState() {
  debugActive.value = false
  recordingStartUrl.value = props.initialUrl || ''
  fullScreen.value = false
  activeTab.value = 'steps'
  isEdit.value = false
  initializing.value = false
  originalConfig.value = {}
  localCaseId.value = null
  form.name = ''
  form.moduleId = props.moduleId ?? null
  form.description = ''
  drawerModules.value = props.modules ? [...props.modules] : []
  form.tags = []
  form.priority = 'P2'
  form.case_level = 'regression'
  datasetBinding.value = createCaseDatasetBinding()
  cfg.browser = 'chromium'
  cfg.headless = true
  cfg.timeout = 60
  cfg.viewportWidth = 1280
  cfg.viewportHeight = 720
  matrixEnabled.value = false
  matrixVariants.value = []
  saveStorageStateEnabled.value = false
  saveStorageStateName.value = 'default'
  useStorageStateEnabled.value = false
  useStorageStateName.value = 'default'
  autoApproveChecked.value = true
  scriptContent.value = ''
  scriptPath.value = null
  requirementsPath.value = null
  requirementsContent.value = ''
  uploading.value = false
  savingScript.value = false
  loadingScript.value = false
  savingRequirements.value = false
  lowcodeSteps.value = []
  editMode.value = 'lowcode'
  recorderOpen.value = false
  historyDrawerOpen.value = false
  activeRecordingRecordId.value = null
  recordedInDrawer.value = false
  stoppedRecording.value = null
  localDraftUpdatedAt.value = undefined
  recordedAssetIds.value = []
  lastRecordedTargetUrl.value = ''
  drawerSessionId.value = ''
  initialStepSignature.value = ''
  scriptPreviewOpen.value = false
  generatedScriptContent.value = ''
  pendingGeneratedScript.value = ''
  savingGeneratedScript.value = false
  scriptElementAssets.value = []
  scriptPageObjects.value = []
  scriptAssetsLoading.value = false
  resumeTargetIndex.value = null
  resumeReplaySteps.value = []
  resumeStartUrl.value = ''
}

function applyInitialDraft() {
  if (props.editCase) return
  if (props.initialName?.trim()) form.name = props.initialName.trim()
  if (props.initialDescription?.trim()) form.description = props.initialDescription.trim()
  if (isWebBrowser(props.initialBrowser)) cfg.browser = props.initialBrowser
  if (props.initialSteps?.length) {
    activeRecordingRecordId.value = props.recordingRecordId ?? null
    localDraftUpdatedAt.value = props.initialDraftUpdatedAt
    recordedAssetIds.value = [...(props.initialAssetIds ?? [])]
    lowcodeSteps.value = props.initialSteps.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...step.params },
    }))
  }
  initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
}

function isWebBrowser(value: unknown): value is WebMatrixVariant['browser'] {
  return value === 'chromium' || value === 'firefox' || value === 'webkit'
}

function resolveEditMode(config: WebCaseConfig) {
  if (hasOwn(config, 'steps')) {
    return 'lowcode' as const
  }
  if (config.script_path) {
    return 'script' as const
  }
  return 'lowcode' as const
}

async function loadScriptAssets(projectId: number, seq: number) {
  scriptAssetsLoading.value = true
  const [elements, pageObjects] = await Promise.allSettled([
    webAssetsApi.listElements(projectId),
    webAssetsApi.listPageObjects(projectId),
  ])
  if (seq !== initSeq.value || !props.open) return
  if (elements.status === 'fulfilled') scriptElementAssets.value = elements.value
  if (pageObjects.status === 'fulfilled') scriptPageObjects.value = pageObjects.value
  try {
    const listStates = webAssetsApi?.listStorageStates
    if (typeof listStates === 'function') {
      const states = await listStates(projectId)
      if (seq === initSeq.value && props.open && Array.isArray(states)) {
        savedStorageStates.value = states
      }
    }
  } catch {
    savedStorageStates.value = []
  }
  scriptAssetsLoading.value = false
}

async function refreshStorageStates() {
  if (!props.projectId) return
  try {
    const listStates = webAssetsApi?.listStorageStates
    if (typeof listStates === 'function') {
      savedStorageStates.value = await listStates(props.projectId)
    }
  } catch {
    // 忽略读取异常
  }
}

const recovery = useStepRecovery({
  platform: 'web',
  scope: () => ({
    user: draftUserId, project: props.projectId,
    id: props.editCase?.id, recording: props.recordingRecordId,
  }),
  active: () => props.open && editMode.value === 'lowcode',
  content: () => ({ name: form.name, moduleId: form.moduleId, steps: lowcodeSteps.value }),
  apply: snapshot => {
    form.name = snapshot.name
    form.moduleId = snapshot.moduleId ?? null
    lowcodeSteps.value = snapshot.steps
    activeTab.value = 'steps'
  },
})
const { pending: pendingDraft, note: draftNote } = recovery

watch(() => props.open, async (open) => {
  recovery.stop()
  if (!open) return
  const seq = ++initSeq.value
  resetDrawerState()
  const pinia = getActivePinia()
  draftUserId = pinia ? useAuthStore(pinia).user?.id ?? null : null

  if (props.projectId) void loadScriptAssets(props.projectId, seq)
  if (!props.editCase) {
    void loadDrawerModules(props.projectId, seq)
  }
  applyInitialDraft()
  if (!props.editCase) recovery.begin()

  if (props.editCase) {
    isEdit.value = true
    initializing.value = true
    try {
      const detail = await caseApi.get(props.editCase.id)
      if (seq !== initSeq.value || !props.open) return

      if (!hasOwn(detail, 'config') || !detail.config) {
        message.error(t('case.drawer.web.msg.config_missing_cancel'))
        emit('close')
        return
      }

      localCaseId.value = detail.id
      form.name = detail.name
      form.moduleId = detail.module_id ?? props.moduleId ?? null
      form.description = detail.description ?? ''
      form.tags = detail.tags ?? []
      form.priority = detail.priority ?? 'P2'
      form.case_level = detail.case_level ?? 'regression'
      const c = detail.config as WebCaseConfig
      originalConfig.value = c
      datasetBinding.value = {
        ...createCaseDatasetBinding(),
        datasetId: detail.dataset_id ?? null,
        datasetVersion: detail.dataset_version ?? null,
        strictSchema: Boolean(c.dataset_strict_schema),
        strategy: c.dataset_strategy === 'random' || c.dataset_strategy === 'fixed_count' || c.dataset_strategy === 'cartesian' || c.dataset_strategy === 'pairwise'
          ? c.dataset_strategy
          : 'sequential',
        fixedCount: c.dataset_fixed_count == null ? null : Number(c.dataset_fixed_count),
        seed: c.dataset_seed == null ? null : Number(c.dataset_seed),
        maxIterations: Number(c.dataset_max_iterations ?? 1000),
        combinationFields: Array.isArray(c.dataset_combination_fields) ? c.dataset_combination_fields.map(String) : [],
        redactFields: Array.isArray(c.dataset_redact_fields) ? c.dataset_redact_fields.map(String) : [],
      }
      cfg.browser = isWebBrowser(c.browser) ? c.browser : 'chromium'
      cfg.headless = c.headless ?? true
      cfg.timeout = c.timeout ?? 60
      cfg.viewportWidth = c.viewport?.width ?? 1280
      cfg.viewportHeight = c.viewport?.height ?? 720
      if (Array.isArray(c.browser_matrix) && c.browser_matrix.length) {
        matrixEnabled.value = true
        matrixVariants.value = c.browser_matrix.map((item) => ({
          ...item,
          browser: isWebBrowser(item.browser) ? item.browser : 'chromium',
          viewport: {
            ...item.viewport,
            width: Number(item.viewport?.width ?? 1280),
            height: Number(item.viewport?.height ?? 720),
          },
          device: String(item.device ?? ''),
        }))
      }
      scriptPath.value = c.script_path ?? null
      requirementsPath.value = typeof c.requirements_path === 'string' && c.requirements_path.trim() ? c.requirements_path.trim() : null
      lowcodeSteps.value = Array.isArray(c.steps) ? c.steps : []
      initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
      editMode.value = resolveEditMode(c)
      saveStorageStateEnabled.value = Boolean(c.save_storage_state)
      saveStorageStateName.value = typeof c.save_storage_state === 'string' ? c.save_storage_state : 'default'
      useStorageStateEnabled.value = Boolean(c.use_storage_state)
      useStorageStateName.value = typeof c.use_storage_state === 'string' ? c.use_storage_state : 'default'
      recovery.begin(String(detail.updated_at || ''))
      if (props.initialResumeStepIndex != null && editMode.value === 'lowcode') {
        handleResumeRecording(props.initialResumeStepIndex)
      }
    } catch {
      if (seq !== initSeq.value || !props.open) return
      message.error(t('case.drawer.web.msg.load_failed_cancel'))
      emit('close')
    } finally {
      if (seq === initSeq.value && props.open) initializing.value = false
    }
  }
}, { immediate: true })

watch(matrixEnabled, (enabled) => {
  if (enabled && matrixVariants.value.length === 0) {
    addMatrixVariant()
  }
})

watch(editMode, async (mode) => {
  debugActive.value = false
  if (!props.open) return
  if (mode === 'script') {
    if (!localCaseId.value) {
      scriptContent.value = ''
      requirementsContent.value = ''
      return
    }
    await loadScript()
    return
  }
  scriptContent.value = ''
})

let loadScriptSeq = 0

async function loadScript(options: { includeRequirements?: boolean } = {}) {
  const { includeRequirements = true } = options
  const targetCaseId = localCaseId.value
  if (!targetCaseId) return
  const seq = ++loadScriptSeq
  scriptContent.value = ''
  if (includeRequirements) {
    requirementsContent.value = ''
  }
  loadingScript.value = true
  try {
    const res = await scriptApi.get(targetCaseId)
    if (seq !== loadScriptSeq || localCaseId.value !== targetCaseId) return
    scriptContent.value = res.exists ? res.content : ''
  } catch {
    if (seq !== loadScriptSeq || localCaseId.value !== targetCaseId) return
    scriptContent.value = ''
  }
  if (includeRequirements) {
    try {
      const requirements = await scriptApi.getRequirements(targetCaseId)
      if (seq !== loadScriptSeq || localCaseId.value !== targetCaseId) return
      requirementsContent.value = requirements.exists ? requirements.content : ''
      if (requirements.requirements_path) {
        requirementsPath.value = requirements.requirements_path
      }
    } catch {
      if (seq !== loadScriptSeq || localCaseId.value !== targetCaseId) return
      requirementsContent.value = ''
    }
  }
  if (seq === loadScriptSeq) {
    loadingScript.value = false
  }
}

async function handleSaveRequirements() {
  if (!localCaseId.value || saving.value || scriptFilesSaving.value) return
  savingRequirements.value = true
  try {
    const result = await scriptApi.saveRequirements(localCaseId.value, requirementsContent.value)
    requirementsContent.value = result.content
    requirementsPath.value = result.requirements_path || requirementsPath.value
    message.success(t('case.drawer.msg.requirements_saved'))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.drawer.msg.save_failed')))
  } finally {
    savingRequirements.value = false
  }
}

async function handleUpload(file: File) {
  if (!localCaseId.value || saving.value || scriptFilesSaving.value) return false
  uploading.value = true
  try {
    const res = await scriptApi.upload(localCaseId.value, file)
    scriptPath.value = res.script_path
    message.success(t('case.drawer.msg.script_uploaded'))
    await loadScript({ includeRequirements: false })
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.drawer.msg.upload_failed')))
  } finally {
    uploading.value = false
  }
  return false
}

async function handleSaveScript() {
  if (!localCaseId.value || saving.value || scriptFilesSaving.value || !scriptContent.value.trim()) return
  savingScript.value = true
  try {
    const res = await scriptApi.saveContent(localCaseId.value, scriptContent.value)
    scriptPath.value = res.script_path
    message.success(t('case.drawer.msg.script_saved'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.drawer.msg.save_failed')))
  } finally {
    savingScript.value = false
  }
}

function openGeneratedScriptPreview() {
  if (scriptAssetsLoading.value) return
  if (!lowcodeSteps.value.length) {
    message.warning(t('case.drawer.web.msg.add_step_required'))
    return
  }
  generatedScriptContent.value = generateWebPythonScript(lowcodeSteps.value, {
    elementAssets: scriptElementAssets.value,
    pageObjects: scriptPageObjects.value,
  })
  scriptPreviewOpen.value = true
}

async function handleSaveGeneratedScript(content: string) {
  if (saving.value || scriptFilesSaving.value || !content.trim()) return
  generatedScriptContent.value = content
  savingGeneratedScript.value = true
  try {
    if (!localCaseId.value) {
      pendingGeneratedScript.value = content
      scriptPreviewOpen.value = false
      message.info(t('case.drawer.script_preview.save_note'))
      return
    }

    const response = await scriptApi.saveContent(localCaseId.value, content)
    scriptPath.value = response.script_path
    scriptContent.value = content
    scriptPreviewOpen.value = false
    message.success(t('case.drawer.msg.script_saved'))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.drawer.msg.save_failed')))
  } finally {
    savingGeneratedScript.value = false
  }
}

function buildConfig() {
  const config: WebCaseConfig = {
    ...originalConfig.value,
    browser: cfg.browser,
    headless: cfg.headless,
    timeout: cfg.timeout,
    viewport: { ...originalConfig.value.viewport, width: cfg.viewportWidth, height: cfg.viewportHeight },
  }
  for (const key of [
    'steps', 'script_path', 'requirements_path', 'browser_matrix', 'save_storage_state', 'use_storage_state',
    'dataset_strict_schema', 'dataset_strategy', 'dataset_fixed_count', 'dataset_seed',
    'dataset_max_iterations', 'dataset_combination_fields', 'dataset_redact_fields',
  ]) {
    delete config[key]
  }
  const datasetConfig = buildCaseDatasetConfig(datasetBinding.value)
  // 准备动作由数据集编辑器配置，此抽屉不负责修改。
  if (hasOwn(originalConfig.value, 'dataset_prepare_actions')) delete datasetConfig.dataset_prepare_actions
  Object.assign(config, datasetConfig)

  if (requirementsPath.value) config.requirements_path = requirementsPath.value
  if (scriptPath.value) config.script_path = scriptPath.value
  if (editMode.value === 'lowcode') {
    config.steps = lowcodeSteps.value
    if (matrixEnabled.value && matrixVariants.value.length) {
      config.browser_matrix = matrixVariants.value.map(({ device, ...variant }) => ({
        ...variant,
        ...(device.trim() ? { device: device.trim() } : {}),
      }))
    }
    if (saveStorageStateEnabled.value) config.save_storage_state = saveStorageStateName.value.trim() || 'default'
    if (useStorageStateEnabled.value) config.use_storage_state = useStorageStateName.value.trim() || 'default'
  }
  return config
}

function addMatrixVariant() {
  matrixVariants.value.push({
    browser: 'chromium',
    viewport: { width: 1280, height: 720 },
    device: '',
  })
}

function openRecorder() {
  if (lowcodeSteps.value.length) handleResumeRecording(lowcodeSteps.value.length)
  else recorderOpen.value = true
}

function handleResumeRecording(index: number) {
  if (!Number.isInteger(index) || index < 0 || index > lowcodeSteps.value.length || debugActive.value || props.recorderUnavailable) return
  resumeTargetIndex.value = index
  const beforeSteps = lowcodeSteps.value.slice(0, index)
  resumeReplaySteps.value = beforeSteps.map((s) => ({
    action: s.action,
    name: s.name,
    params: { ...s.params },
  }))
  const firstGoto = lowcodeSteps.value.find((step) => step.action === 'goto' && step.params?.url)
  resumeStartUrl.value = String(firstGoto?.params.url || recordingStartUrl.value || lastRecordedTargetUrl.value || '')
  recorderOpen.value = true
}

function closeRecorderModal() {
  recorderOpen.value = false
  stoppedRecording.value = null
  resumeTargetIndex.value = null
  resumeReplaySteps.value = []
  resumeStartUrl.value = ''
}

function inferFirstTargetUrl(): string | undefined {
  const gotoStep = lowcodeSteps.value.find((s) => s.action === 'goto' && typeof s.params?.url === 'string')
  const raw = gotoStep ? String(gotoStep.params?.url || '').trim() : ''
  return lastRecordedTargetUrl.value || raw || undefined
}

function persistLocalWebDraft() {
  if (!props.projectId || !lowcodeSteps.value.length) return
  const draft = saveLocalRecordingDraft({
    kind: 'web',
    projectId: props.projectId,
    moduleId: form.moduleId ?? props.moduleId,
    recordId: activeRecordingRecordId.value,
    title: form.name.trim() || undefined,
    targetUrl: inferFirstTargetUrl(),
    browser: cfg.browser,
    assetIds: recordedAssetIds.value,
    steps: lowcodeSteps.value.map((step) => ({
      action: step.action,
      name: step.name,
      params: { ...(step.params || {}) },
    })),
  }, draftUserId)
  if (draft) localDraftUpdatedAt.value = draft.updatedAt
  return draft
}

const canStashSteps = computed(() =>
  editMode.value === 'lowcode' && lowcodeSteps.value.length > 0 &&
  (recordedInDrawer.value || (!isEdit.value && JSON.stringify(lowcodeSteps.value) !== initialStepSignature.value)),
)

async function persistDraftBeforeClose(): Promise<boolean> {
  if (!props.projectId || editMode.value !== 'lowcode' || !lowcodeSteps.value.length) return false
  if (!canStashSteps.value) return false

  const local = persistLocalWebDraft()
  try {
    if (activeRecordingRecordId.value) {
      await recordingRecordApi.update(activeRecordingRecordId.value, {
        title: form.name.trim() || undefined,
        steps: lowcodeSteps.value,
      })
    } else {
      if (!drawerSessionId.value) {
        drawerSessionId.value = `web-drawer-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      }
      const created = await recordingRecordApi.create({
        project_id: props.projectId,
        kind: 'web',
        source: 'case_drawer',
        session_id: drawerSessionId.value,
        title: form.name.trim() || undefined,
        target_url: inferFirstTargetUrl(),
        browser: cfg.browser,
        case_id: localCaseId.value ?? undefined,
        status: 'draft',
        steps: lowcodeSteps.value,
        asset_ids: recordedAssetIds.value,
      })
      activeRecordingRecordId.value = created.id
      persistLocalWebDraft()
    }
    return true
  } catch {
    // 服务不可用时，确认本地副本确已落盘，避免提示已保存却丢失编辑。
    if (!local || local.steps.length !== lowcodeSteps.value.length) return false
    try {
      const stored = loadLocalRecordingDraft(local.projectId, local.kind, draftUserId)
      return stored?.updatedAt === local.updatedAt
    } catch {
      return false
    }
  }
}

async function handleClose() {
  if (closing.value || saving.value || scriptFilesSaving.value) return
  if (!canStashSteps.value && !recovery.leave()) return
  recovery.flush()
  closing.value = true
  try {
    const stashing = canStashSteps.value
    const savedDraft = await persistDraftBeforeClose()
    if (stashing && !savedDraft) {
      message.error(t('case.editing.cannot_save'))
      return
    }
    if (savedDraft) {
      recovery.saved()
      message.info(t('recording_history.draft_saved_on_close', { count: lowcodeSteps.value.length }))
    }
    emit('close')
  } finally {
    closing.value = false
  }
}

function handleRecorderStopped(recording: WebRecordingItem) {
  stoppedRecording.value = recording
}

const webAssertSuggestOpen = ref(false)
const suggestingWebAssertions = ref(false)
const webAssertSuggestions = ref<WebAssertionSuggestionItem[]>([])
const webAssertSuggestSource = ref<'llm' | 'heuristic'>('heuristic')

async function openWebAssertionSuggest() {
  if (!lowcodeSteps.value.length) return
  webAssertSuggestOpen.value = true
  suggestingWebAssertions.value = true
  webAssertSuggestions.value = []
  const firstGoto = lowcodeSteps.value.find((s) => s.action === 'goto')
  const startUrlFromStep = String(firstGoto?.params?.url || lastRecordedTargetUrl.value || '')
  try {
    const res = await caseApi.suggestWebAssertions({
      project_id: props.projectId,
      start_url: startUrlFromStep,
      current_url: lastRecordedTargetUrl.value || startUrlFromStep,
      steps: lowcodeSteps.value.map((s) => ({
        action: s.action,
        name: s.name,
        params: { ...(s.params || {}) },
      })),
    })
    webAssertSuggestions.value = res.assertions || []
    webAssertSuggestSource.value = res.source || 'heuristic'
  } catch (e: unknown) {
    message.error((e as { message?: string })?.message || t('case.drawer.web.recorder.error'))
    webAssertSuggestOpen.value = false
  } finally {
    suggestingWebAssertions.value = false
  }
}

function handleApplyWebAssertionSuggestions(picked: WebAssertionSuggestionItem[]) {
  const appended: LowcodeStep[] = picked.map((item) => ({
    action: item.action,
    name: item.name,
    params: { ...(item.params || {}) },
  }))
  lowcodeSteps.value = [...lowcodeSteps.value, ...appended]
  if (!isEdit.value || recordedInDrawer.value) persistLocalWebDraft()
  webAssertSuggestOpen.value = false
  message.success(t('case.drawer.web.recorder.ai_assert_applied', { count: appended.length }))
}

function handleImportHistoryRecord(record: RecordingRecordItem) {
  historyDrawerOpen.value = false
  if (!record.steps.length) return
  const wasEmpty = lowcodeSteps.value.length === 0
  const canLinkRecord = record.status !== 'saved' && !record.case_id && !isEdit.value
  const imported = record.steps.map((step) => ({
    action: step.action,
    name: step.name,
    params: { ...(step.params || {}) },
  }))
  if (wasEmpty) {
    lowcodeSteps.value = imported
    if (!isEdit.value) {
      if (!form.name.trim() && record.title) form.name = record.title
      if (isWebBrowser(record.browser)) cfg.browser = record.browser
    }
    initialStepSignature.value = JSON.stringify(lowcodeSteps.value)
    activeRecordingRecordId.value = canLinkRecord ? record.id : null
    recordedInDrawer.value = false
  } else {
    lowcodeSteps.value = [...lowcodeSteps.value, ...imported]
    if (canLinkRecord && !activeRecordingRecordId.value) {
      activeRecordingRecordId.value = record.id
    } else if (!canLinkRecord && activeRecordingRecordId.value === record.id) {
      activeRecordingRecordId.value = null
    }
  }
  if (record.target_url) {
    lastRecordedTargetUrl.value = record.target_url
  }
  if (record.asset_ids?.length) {
    recordedAssetIds.value = Array.from(new Set([...recordedAssetIds.value, ...record.asset_ids]))
  }
  if (canLinkRecord || !wasEmpty) {
    persistLocalWebDraft()
  }
  message.success(t('recording_history.imported_msg', { count: imported.length }))
}

function handleRecordedSteps(
  steps: LowcodeStep[],
  assetIds: number[] = [],
  recordingRecordId?: number | null,
  browser?: WebMatrixVariant['browser'],
) {
  const replacements = steps
    .filter((step) => typeof step.action === 'string' && step.action.trim())
    .map((step) => ({ ...step, params: { ...step.params } }))
  const index = resumeTargetIndex.value
  const existingSteps = lowcodeSteps.value
  if (index != null) {
    const before = existingSteps.slice(0, index)

    // 旧版录制器可能重复返回断点前的导航。回放后的点击等动作允许连续重复。
    const previous = before[before.length - 1]
    if (previous?.action === 'goto' && replacements[0]?.action === 'goto') {
      const url = String(replacements[0].params?.url || '').trim().replace(/\/$/, '')
      if (url && String(previous.params?.url || '').trim().replace(/\/$/, '') === url) {
        replacements.shift()
      }
    }
    if (!replacements.length) {
      message.warning(t('case.drawer.web.recorder.resume_no_replacement'))
      closeRecorderModal()
      return
    }
    lowcodeSteps.value = [...before, ...replacements, ...existingSteps.slice(index + 1)]
  } else {
    if (!replacements.length) return
    lowcodeSteps.value = [...existingSteps, ...replacements]
    if (!isEdit.value && !existingSteps.length && isWebBrowser(browser)) cfg.browser = browser
  }

  if (recordingRecordId) activeRecordingRecordId.value = recordingRecordId
  if (assetIds.length) recordedAssetIds.value = Array.from(new Set([...recordedAssetIds.value, ...assetIds]))
  const recording = stoppedRecording.value
  if (recording?.start_url && (recording.recording_record_id ?? null) === (recordingRecordId ?? null)) {
    lastRecordedTargetUrl.value = recording.start_url
  }
  recordedInDrawer.value = true
  persistLocalWebDraft()
  if (index != null) {
    message.success(t('case.drawer.web.recorder.resume_apply_success'))
    closeRecorderModal()
  } else {
    message.success(t('case.drawer.web.recorder.imported', { count: replacements.length }))
  }
}

async function consumeLinkedRecording(savedCaseId: number): Promise<RecordingConsumption | undefined> {
  if (editMode.value !== 'lowcode') return
  const recordingRecordId = activeRecordingRecordId.value
  const updatedAt = localDraftUpdatedAt.value
  if (!recordingRecordId && !updatedAt) return

  if (recordingRecordId) {
    try {
      await recordingRecordApi.update(recordingRecordId, { status: 'saved', case_id: savedCaseId })
    } catch {
      // 录制历史状态同步失败不影响已保存的用例。
    }
  }

  const draft = loadLocalRecordingDraft(props.projectId, 'web', draftUserId)
  if (draft && (updatedAt ? draft.updatedAt === updatedAt : draft.recordId === recordingRecordId)) {
    clearLocalRecordingDraft(props.projectId, 'web', draftUserId)
  }
  recordedInDrawer.value = false
  activeRecordingRecordId.value = null
  localDraftUpdatedAt.value = undefined
  return { recordingRecordId, ...(updatedAt ? { localDraftUpdatedAt: updatedAt } : {}) }
}

async function validateCase() {
  try { await formRef.value?.validate() } catch { return false }
  if (saving.value || scriptFilesSaving.value || !props.open) return false

  if (editMode.value === 'lowcode' && matrixEnabled.value && matrixVariants.value.length === 0) {
    activeTab.value = 'strategy'
    message.warning(t('case.drawer.web.matrix_hint'))
    return false
  }

  if (editMode.value === 'lowcode') {
    if (lowcodeSteps.value.length === 0) {
      activeTab.value = 'steps'
      message.warning(t('case.drawer.web.msg.add_step_required'))
      return false
    }
    const emptyAssertion = lowcodeSteps.value.findIndex(
      ({ action, params }) => action === 'assert_text' &&
        (typeof params?.text !== 'string' || !params.text.trim()),
    )
    if (emptyAssertion >= 0) {
      activeTab.value = 'steps'
      await nextTick()
      stepEditor.value?.selectStep?.(emptyAssertion)
      message.warning(t('case.drawer.web.msg.assert_text_required', { index: emptyAssertion + 1 }))
      return false
    }
  }

  return true
}

async function checkCase() {
  if (await validateCase()) message.success(t('case.studio.valid'))
}

async function handleSave(runAfter = false) {
  if (pendingDraft.value || debugActive.value) return
  if (closing.value) return
  const runProjectId = runAfter && props.allowRun && editMode.value === 'lowcode' ? props.projectId : null
  function saved(caseId: number, keepOpen: boolean, consumption?: RecordingConsumption) {
    recovery.saved()
    if (runProjectId && !keepOpen && !pendingGeneratedScript.value && props.open) {
      emit('saved', caseId, false, consumption, runProjectId)
    } else {
      emit('saved', caseId, keepOpen, consumption)
    }
  }
  if (initializing.value || saving.value || scriptFilesSaving.value || (isEdit.value && !localCaseId.value)) return
  if (!await validateCase() || closing.value || saving.value || !props.open) return

  saving.value = true
  try {
    const config = buildConfig()
    if (isEdit.value && localCaseId.value) {
      await caseApi.update(localCaseId.value, {
        name: form.name,
        description: form.description,
        tags: form.tags,
        priority: form.priority,
        case_level: form.case_level,
        dataset_id: datasetBinding.value.datasetId,
        dataset_version: datasetBinding.value.datasetVersion,
        config,
        preserve_script_files: true,
        auto_approve: autoApproveChecked.value,
      })
      const savedCaseId = localCaseId.value
      const consumption = await consumeLinkedRecording(savedCaseId)
      message.success(t('common.success'))
      saved(savedCaseId, false, consumption)
      emit('close')
    } else {
      const targetModuleId = form.moduleId ?? props.moduleId
      if (!targetModuleId) {
        message.warning(t('case.drawer.msg.module_required'))
        return
      }
      const newCase = await caseApi.create({
        name: form.name,
        description: form.description,
        case_type: 'web',
        tags: form.tags,
        priority: form.priority,
        case_level: form.case_level,
        module_id: targetModuleId,
        dataset_id: datasetBinding.value.datasetId,
        dataset_version: datasetBinding.value.datasetVersion,
        config,
        auto_approve: autoApproveChecked.value,
      })
      saveLastWebCaseModuleId(props.projectId, targetModuleId, draftUserId)
      localCaseId.value = newCase.id
      isEdit.value = true
      if (pendingGeneratedScript.value) {
        try {
          const response = await scriptApi.saveContent(newCase.id, pendingGeneratedScript.value)
          scriptPath.value = response.script_path
          scriptContent.value = pendingGeneratedScript.value
          pendingGeneratedScript.value = ''
          message.success(t('case.drawer.msg.script_saved'))
        } catch (error: unknown) {
          message.error(errorMessage(error, t('case.drawer.msg.save_failed')))
        }
      }
      const consumption = await consumeLinkedRecording(newCase.id)
      message.success(t('case.drawer.msg.case_created'))
      const keepOpen = editMode.value !== 'lowcode'
      saved(newCase.id, keepOpen, consumption)
      if (!keepOpen) {
        emit('close')
      }
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.drawer.msg.save_failed')))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.case-drawer-form :deep(.ant-form-item) {
  margin-bottom: 12px;
}

.drawer-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 14px;
}

.label-help-icon {
  margin-left: 6px;
  color: var(--c-text-tertiary);
  cursor: help;
}

.inline-switch-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 32px;
}

.inline-switch-hint {
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.35;
}

.strategy-card {
  background: var(--c-bg-surface);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 14px 16px 2px;
  margin-bottom: 12px;
}

.preset-tag {
  cursor: pointer;
  margin-inline-end: 0;
}

.switch-card-grid.two-cols {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.switch-card {
  background: var(--c-bg-surface);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 12px 14px;
}

.switch-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}

.switch-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-primary);
}

.switch-card-desc {
  font-size: 12px;
  line-height: 1.45;
  color: var(--c-text-tertiary);
}

.script-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}
.script-path-ok {
  color: #52c41a;
  font-size: 13px;
}
.script-path-empty {
  color: var(--c-text-tertiary);
  font-size: 13px;
}
</style>
