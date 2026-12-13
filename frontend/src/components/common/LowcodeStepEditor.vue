<template>
  <div class="step-editor" :class="{ 'studio-editor': studio }" @keydown="workspace?.shortcut($event)">
    <div v-if="steps.length || !split" class="step-toolbar">
      <slot v-if="steps.length || !split" name="actions" />
      <a-button v-if="steps.length || !split" @click="addStep">
        <PlusOutlined /> {{ t('case.step_editor.add_step') }}
      </a-button>
      <a-button v-if="steps.length || !split" type="text" class="add-assert-text-btn" @click="appendAssertion('assert_text')">
        <CheckCircleOutlined /> {{ t('case.lowcode_editor.add_assert_text') }}
      </a-button>
      <a-button v-if="steps.length || !split" type="text" class="add-assert-visible-btn" @click="appendAssertion('assert_visible')">
        <CheckCircleOutlined /> {{ t('case.lowcode_editor.add_assert_visible') }}
      </a-button>
      <a-button v-if="studio && steps.length" type="text" class="layout-switch" @click="stacked = !stacked">
        {{ t(split ? 'case.studio.stacked' : 'case.studio.split') }}
      </a-button>
      <span v-else-if="!studio" class="drag-hint">{{ t('case.lowcode_editor.drag_hint') }}</span>
      <span class="variable-library-status">
        <span class="variable-library-mark">{{ '{}' }}</span>
        {{ variablesLoading
          ? t('case.lowcode_editor.variables_loading')
          : t('case.lowcode_editor.variables_available', { count: availableVariables.length }) }}
      </span>
    </div>

    <div v-if="studio && (busy || connected || trialError)" class="trial-feedback" role="status">
      <span v-if="trialError" class="trial-error">{{ trialError }}</span>
      <span v-else>{{ stopping ? t('case.editing.stopping') : busy ? t('case.editing.running') : summary || t('case.editing.connected') }}</span>
      <a-button v-if="busy" size="small" :disabled="stopping" @click="stopping = true">{{ t('case.editing.stop') }}</a-button>
      <a-button v-else-if="connected" size="small" data-testid="end-debug" @click="endTrial">{{ t('case.editing.end') }}</a-button>
    </div>
    <StepWorkspace
      ref="workspace"
      :studio="studio"
      :busy="busy"
      :results="results"
      :allocate-key="allocateStepKey"
      :model-value="steps"
      :actions="actionOptions"
      :split="split"
      @reorder="reorder"
      @add="addStep"
      @duplicate="duplicateStep"
    >
      <template #start><slot name="actions" /></template>
      <template #item="{ element: step, index }">
        <a-card size="small" class="step-card" :class="{ 'is-assertion': isAssertionStep(step.action) }" :key="step._key">
          <template #title>
            <div class="step-header">
              <HolderOutlined v-if="!split" class="drag-handle" />
              <span v-if="!split" class="step-index">#{{ index + 1 }}</span>
              <a-tag v-if="!split && isAssertionStep(step.action)" color="green" class="assertion-tag">
                {{ t('case.lowcode_editor.assertion_tag') }}
              </a-tag>
              <a-input
                v-model:value="step.name"
                size="small"
                :placeholder="t('case.lowcode_editor.step_name')"
                style="width: 200px"
                @input="emitUpdate"
              />
              <a-select
                v-model:value="step.action"
                size="small"
                style="width: 160px"
                :options="actionOptions"
                @change="() => onActionChange(step)"
              />
              <a-dropdown :trigger="['click']">
                <a-button type="link" size="small" class="insert-assert-btn">
                  <CheckCircleOutlined /> {{ t('case.lowcode_editor.insert_assert') }}
                </a-button>
                <template #overlay>
                  <a-menu @click="({ key }) => insertAssertionAfter(index, String(key) as WebAssertionAction)">
                    <a-menu-item key="assert_text">{{ t('case.lowcode_editor.actions.assert_text') }}</a-menu-item>
                    <a-menu-item key="assert_visible">{{ t('case.lowcode_editor.actions.assert_visible') }}</a-menu-item>
                  </a-menu>
                </template>
              </a-dropdown>
              <a-tooltip :title="t('case.drawer.web.recorder.resume_from_here_tip')">
                <a-button
                  type="link"
                  size="small"
                  class="resume-record-btn"
                  :disabled="busy || connected || (studio && !trialSettings)"
                  @click="emit('resume-recording', index)"
                >
                  <PlayCircleOutlined /> {{ t('case.drawer.web.recorder.resume_from_here') }}
                </a-button>
              </a-tooltip>
              <a-button
                type="text"
                danger
                size="small"
                @click="removeStep(index)"
              >
                <DeleteOutlined />
              </a-button>
            </div>
          </template>

          <div v-if="studio && trialSettings" class="trial-actions">
            <a-button size="small" data-testid="web-trial" :disabled="busy" @click="trySteps(index, false)">
              <PlayCircleOutlined /> {{ t('case.editing.trial') }}
            </a-button>
            <a-button size="small" data-testid="web-trial-from" :disabled="busy" @click="trySteps(index, true)">
              {{ t('case.editing.run_from') }}
            </a-button>
            <span v-if="results[step._key]" :class="{ 'trial-error': results[step._key].state === 'failed' }">
              {{ results[step._key].label }}
            </span>
            <small>{{ t('case.editing.acts') }}</small>
          </div>
          <!-- goto -->
          <template v-if="step.action === 'goto'">
            <a-form-item label="URL" :label-col="{ span: 3 }">
              <VariableReferenceInput
                v-model="step.params.url"
                :variables="availableVariables"
                :loading="variablesLoading"
                :placeholder="t('case.lowcode_editor.url_placeholder', { syntax: variableSyntax })"
                @update:modelValue="emitUpdate"
              />
              <div style="margin-top: 4px; font-size: 11px; color: var(--c-text-tertiary)">
                支持完整网址、变量（如 &#123;&#123;web_base_url&#125;&#125;/login）或以 <code>/</code> 开头的相对路径（执行时自动拼接所选环境测试地址）。
              </div>
            </a-form-item>
          </template>

          <!-- upload -->
          <template v-else-if="step.action === 'upload'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 6 }">
                  <a-input v-model:value="step.params.selector" :placeholder="t('case.lowcode_editor.selector_placeholder')" @input="emitUpdate" />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.file')" :label-col="{ span: 6 }">
                  <a-upload :show-upload-list="false" :before-upload="(file: File) => uploadWebFile(file, step)">
                    <a-button size="small" :disabled="!props.projectId">{{ t('case.lowcode_editor.choose_file') }}</a-button>
                  </a-upload>
                  <a-input v-model:value="step.params.object_name" readonly :placeholder="t('case.lowcode_editor.file_ref_placeholder')" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- click -->
          <template v-else-if="step.action === 'click'">
            <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 3 }">
              <a-input
                v-model:value="step.params.selector"
                :placeholder="t('case.lowcode_editor.selector_playwright_placeholder')"
                @input="emitUpdate"
              />
            </a-form-item>
          </template>

          <!-- fill -->
          <template v-else-if="step.action === 'fill'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 6 }">
                  <a-input
                    v-model:value="step.params.selector"
                    :placeholder="t('case.lowcode_editor.selector_placeholder')"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.input_value')" :label-col="{ span: 6 }">
                <VariableReferenceInput
                  v-model="step.params.value"
                  :variables="availableVariables"
                  :loading="variablesLoading"
                  :placeholder="t('case.lowcode_editor.input_value_placeholder', { syntax: variableSyntax })"
                  @update:modelValue="emitUpdate"
                />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- assert_text -->
          <template v-else-if="step.action === 'assert_text'">
            <a-form-item
              :label="t('case.lowcode_editor.assert_text')"
              :label-col="{ span: 3 }"
              :validate-status="hasAssertionText(step) ? undefined : 'error'"
              :help="hasAssertionText(step) ? undefined : t('case.lowcode_editor.assert_text_required')"
            >
              <VariableReferenceInput
                  v-model="step.params.text"
                  :variables="availableVariables"
                  :loading="variablesLoading"
                  :placeholder="t('case.lowcode_editor.assert_text_placeholder')"
                  @update:modelValue="emitUpdate"
                />
            </a-form-item>
          </template>

          <!-- assert_visible -->
          <template v-else-if="step.action === 'assert_visible'">
            <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 3 }">
              <a-input
                v-model:value="step.params.selector"
                :placeholder="t('case.lowcode_editor.assert_visible_placeholder')"
                @input="emitUpdate"
              />
            </a-form-item>
          </template>

          <!-- wait -->
          <template v-else-if="step.action === 'wait'">
            <a-form-item :label="t('case.lowcode_editor.wait_time')" :label-col="{ span: 3 }">
              <a-input-number
                v-model:value="step.params.ms"
                :min="100"
                :max="30000"
                addon-after="ms"
                style="width: 200px"
                @change="emitUpdate"
              />
            </a-form-item>
          </template>

          <!-- screenshot -->
          <template v-else-if="step.action === 'screenshot'">
            <a-alert :message="t('case.lowcode_editor.screenshot_hint')" type="info" show-icon />
          </template>

          <!-- select -->
          <template v-else-if="step.action === 'select'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 6 }">
                  <a-input
                    v-model:value="step.params.selector"
                    :placeholder="t('case.lowcode_editor.select_placeholder')"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.option_value')" :label-col="{ span: 6 }">
                <VariableReferenceInput
                  v-model="step.params.value"
                  :variables="availableVariables"
                  :loading="variablesLoading"
                  :placeholder="t('case.lowcode_editor.option_value_placeholder')"
                  @update:modelValue="emitUpdate"
                />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- press -->
          <template v-else-if="step.action === 'press'">
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.key')" :label-col="{ span: 6 }">
                  <a-input
                    v-model:value="step.params.key"
                    :placeholder="t('case.lowcode_editor.key_placeholder')"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('case.lowcode_editor.target_element')" :label-col="{ span: 6 }">
                  <a-input
                    v-model:value="step.params.selector"
                    :placeholder="t('case.lowcode_editor.target_element_placeholder')"
                    @input="emitUpdate"
                  />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- hover -->
          <template v-else-if="step.action === 'hover'">
           <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 3 }">
             <a-input
               v-model:value="step.params.selector"
               :placeholder="t('case.lowcode_editor.hover_placeholder')"
               @input="emitUpdate"
             />
           </a-form-item>
          </template>

          <!-- download -->
          <template v-else-if="step.action === 'download'">
            <a-form-item :label="t('case.lowcode_editor.selector')" :label-col="{ span: 3 }">
              <a-input v-model:value="step.params.selector" :placeholder="t('case.lowcode_editor.download_selector_placeholder')" @input="emitUpdate" />
            </a-form-item>
          </template>

          <!-- visual assertion -->
          <template v-else-if="step.action === 'visual_assert'">
            <a-row :gutter="12">
              <a-col :span="16">
                <a-form-item :label="t('case.lowcode_editor.visual_baseline')" :label-col="{ span: 8 }">
                  <a-select
                    v-model:value="step.params.baseline_id"
                    show-search
                    :loading="visualBaselinesLoading"
                    :options="visualBaselineOptions"
                    :placeholder="t('case.lowcode_editor.visual_baseline_placeholder')"
                    option-filter-prop="label"
                    @change="emitUpdate"
                  />
                </a-form-item>
              </a-col>
              <a-col :span="8">
                <a-form-item :label="t('case.lowcode_editor.visual_threshold')" :label-col="{ span: 12 }">
                  <a-input-number v-model:value="step.params.threshold" :min="0" :max="1" :step="0.001" @change="emitUpdate" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <!-- page object -->
          <template v-else-if="step.action === 'page_object'">
            <a-form-item :label="t('case.lowcode_editor.page_object')" :label-col="{ span: 5 }">
              <a-select
                v-model:value="step.params.page_object_id"
                show-search
                :loading="pageObjectsLoading"
                :options="pageObjectOptions"
                :placeholder="t('case.lowcode_editor.page_object_placeholder')"
                option-filter-prop="label"
                @change="emitUpdate"
              />
            </a-form-item>
          </template>

          <!-- save_storage_state -->
          <template v-else-if="step.action === 'save_storage_state'">
            <a-form-item :label="t('case.lowcode_editor.storage_state_name')" :label-col="{ span: 4 }">
              <a-input
                v-model:value="step.params.name"
                :placeholder="t('case.lowcode_editor.storage_state_name_placeholder')"
                style="width: 240px"
                @input="emitUpdate"
              />
              <span style="margin-left: 8px; color: var(--c-text-tertiary); font-size: 12px">
                {{ t('case.lowcode_editor.save_storage_state_tip') }}
              </span>
            </a-form-item>
          </template>

          <a-form-item
            v-if="selectorActions.includes(step.action)"
            :label="t('case.lowcode_editor.element_asset')"
            :label-col="{ span: 3 }"
          >
            <a-select
              v-model:value="step.params.element_asset_id"
              allow-clear
              show-search
              :loading="elementAssetsLoading"
              :options="elementAssetOptions"
              :placeholder="t('case.lowcode_editor.element_asset_placeholder')"
              option-filter-prop="label"
              @change="emitUpdate"
            />
          </a-form-item>
        </a-card>
      </template>
    </StepWorkspace>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined, DeleteOutlined, HolderOutlined, PlayCircleOutlined, CheckCircleOutlined } from '@ant-design/icons-vue'
import { useWebStepTrial, type TrialSettings } from './useWebStepTrial'
import StepWorkspace from './StepWorkspace.vue'
import { useI18n } from 'vue-i18n'
import { environmentApi, webAssetsApi, webFilesApi, webVisualApi, type EnvironmentItem, type WebElementAssetItem, type WebPageObjectItem, type WebVisualBaselineItem } from '@/api'
import VariableReferenceInput, { type VariableReference } from './VariableReferenceInput.vue'

type StepParams = Record<string, unknown>
type ExternalStep = { action: string; name: string; params: StepParams }
type WebAssertionAction = 'assert_text' | 'assert_visible'

function hasAssertionText(step: StepDef) {
  return typeof step.params.text === 'string' && Boolean(step.params.text.trim())
}

function isAssertionStep(action: string) {
  return action.startsWith('assert_') || action === 'visual_assert'
}

interface StepDef {
  action: string
  name: string
  params: StepParams
  _key: number
}

const props = defineProps<{
  studio?: boolean
  trialSettings?: TrialSettings
  modelValue: ExternalStep[]
  projectId?: number | null
}>()
const emit = defineEmits<{
  'update:modelValue': [value: ExternalStep[]]
  'debug-change': [active: boolean]
  'resume-recording': [stepIndex: number]
}>()
const { t } = useI18n()
const variableSyntax = '{{VAR}}'
const availableVariables = ref<VariableReference[]>([])
const variablesLoading = ref(false)
const elementAssets = ref<WebElementAssetItem[]>([])
const elementAssetsLoading = ref(false)
const visualBaselines = ref<WebVisualBaselineItem[]>([])
const visualBaselinesLoading = ref(false)
const pageObjects = ref<WebPageObjectItem[]>([])
const pageObjectsLoading = ref(false)
let variableRequestId = 0
let elementAssetRequestId = 0

let keyCounter = 0
function allocateStepKey() { return keyCounter++ }

const actionOptions = computed(() => [
  { label: t('case.lowcode_editor.actions.goto'), value: 'goto' },
  { label: t('case.lowcode_editor.actions.upload'), value: 'upload' },
  { label: t('case.lowcode_editor.actions.download'), value: 'download' },
  { label: t('case.lowcode_editor.actions.visual_assert'), value: 'visual_assert' },
  { label: t('case.lowcode_editor.actions.page_object'), value: 'page_object' },
  { label: t('case.lowcode_editor.actions.click'), value: 'click' },
  { label: t('case.lowcode_editor.actions.fill'), value: 'fill' },
  { label: t('case.lowcode_editor.actions.assert_text'), value: 'assert_text' },
  { label: t('case.lowcode_editor.actions.assert_visible'), value: 'assert_visible' },
  { label: t('case.lowcode_editor.actions.wait'), value: 'wait' },
  { label: t('case.lowcode_editor.actions.screenshot'), value: 'screenshot' },
  { label: t('case.lowcode_editor.actions.select'), value: 'select' },
  { label: t('case.lowcode_editor.actions.press'), value: 'press' },
  { label: t('case.lowcode_editor.actions.hover'), value: 'hover' },
  { label: t('case.lowcode_editor.actions.save_storage_state'), value: 'save_storage_state' },
])
const selectorActions = ['click', 'fill', 'assert_visible', 'select', 'press', 'hover']
const elementAssetOptions = computed(() => elementAssets.value.map((asset) => ({
  label: asset.page_url ? `${asset.name} · ${asset.page_url}` : asset.name,
  value: asset.id,
})))
const visualBaselineOptions = computed(() => visualBaselines.value.map((baseline) => ({
  label: baseline.page_url ? `${baseline.name} · ${baseline.page_url}` : baseline.name,
  value: baseline.id,
})))
const pageObjectOptions = computed(() => pageObjects.value.map((pageObject) => ({
  label: pageObject.url_pattern ? `${pageObject.name} · ${pageObject.url_pattern}` : pageObject.name,
  value: pageObject.id,
})))

const defaultParams: Record<string, () => StepParams> = {
  goto: () => ({ url: '' }),
  upload: () => ({ selector: '', object_name: '' }),
  download: () => ({ selector: '' }),
  visual_assert: () => ({ baseline_id: undefined, threshold: undefined }),
  page_object: () => ({ page_object_id: undefined }),
  click: () => ({ selector: '' }),
  fill: () => ({ selector: '', value: '' }),
  assert_text: () => ({ text: '' }),
  assert_visible: () => ({ selector: '' }),
  wait: () => ({ ms: 1000 }),
  screenshot: () => ({}),
  select: () => ({ selector: '', value: '' }),
  press: () => ({ key: 'Enter', selector: '' }),
  hover: () => ({ selector: '' }),
  save_storage_state: () => ({ name: 'default' }),
}

function toInternal(items: ExternalStep[]): StepDef[] {
  const keyPool = new Map<string, number[]>()

  for (const step of steps.value) {
    const signature = JSON.stringify(toExternal([step])[0])
    const keys = keyPool.get(signature) ?? []
    keys.push(step._key)
    keyPool.set(signature, keys)
  }

  return items.map((item) => {
    const params = { ...item.params }
    const signature = JSON.stringify({ action: item.action, name: item.name, params })
    const reusableKey = keyPool.get(signature)?.shift()

    return {
      ...item,
      params,
      _key: reusableKey ?? keyCounter++,
    }
  })
}

function toExternal(items: StepDef[]): ExternalStep[] {
  return items.map(({ action, name, params }) => ({ action, name, params }))
}

const steps = ref<StepDef[]>([])
const workspace = ref<{ shortcut: (event: KeyboardEvent) => void; selectStep: (index: number, reveal: boolean) => void; showRecorder: () => void }>()
const { run: trySteps, end: endTrial, busy, results, stopping, error: trialError, summary, connected } =
  useWebStepTrial(() => props.trialSettings, () => props.projectId, () => steps.value, selectStep)
watch(() => busy.value || connected.value, active => emit('debug-change', active))

const stacked = ref(false)
const split = computed(() => Boolean(props.studio && !stacked.value))

function reorder(items: StepDef[]) {
  steps.value = items
  emitUpdate()
}

function selectStep(index: number) {
  workspace.value?.selectStep(index, true)
}

function duplicateStep(index: number) {
  const source = steps.value[index]
  if (!source) return
  const copy = { ...source, _key: keyCounter++, params: JSON.parse(JSON.stringify(source.params)) }
  steps.value.splice(index + 1, 0, copy)
  emitUpdate()
}

defineExpose({ selectStep })


async function loadEnvironmentVariables() {
  const requestId = ++variableRequestId
  const projectId = props.projectId
  availableVariables.value = []

  if (!projectId) {
    variablesLoading.value = false
    return
  }

  variablesLoading.value = true
  try {
    const environments = await environmentApi.list(projectId)
    const variableMap = new Map<string, Set<string>>()
    const results = await Promise.allSettled(
      environments.map(async (environment: EnvironmentItem) => ({
        environment,
        variables: await environmentApi.getVariables(environment.id),
      })),
    )

    for (const result of results) {
      if (result.status !== 'fulfilled') continue
      for (const variable of result.value.variables) {
        const environmentNames = variableMap.get(variable.key) ?? new Set<string>()
        environmentNames.add(result.value.environment.name)
        variableMap.set(variable.key, environmentNames)
      }
    }

    if (requestId !== variableRequestId) return
    availableVariables.value = [...variableMap.entries()]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([key, environmentNames]) => ({
        key,
        token: `{{${key}}}`,
        environmentLabel: [...environmentNames].join('、'),
      }))
  } catch {
    if (requestId === variableRequestId) availableVariables.value = []
  } finally {
    if (requestId === variableRequestId) variablesLoading.value = false
  }
}

async function loadElementAssets() {
  const requestId = ++elementAssetRequestId
  const projectId = props.projectId
  elementAssets.value = []
  if (!projectId) {
    elementAssetsLoading.value = false
    return
  }
  elementAssetsLoading.value = true
  try {
    const items = await webAssetsApi.listElements(projectId)
    if (requestId === elementAssetRequestId) elementAssets.value = items
  } catch {
    if (requestId === elementAssetRequestId) elementAssets.value = []
  } finally {
    if (requestId === elementAssetRequestId) elementAssetsLoading.value = false
  }
}

async function loadVisualBaselines() {
  const projectId = props.projectId
  visualBaselines.value = []
  if (!projectId) {
    visualBaselinesLoading.value = false
    return
  }
  visualBaselinesLoading.value = true
  try {
    visualBaselines.value = await webVisualApi.listBaselines(projectId)
  } catch {
    visualBaselines.value = []
  } finally {
    visualBaselinesLoading.value = false
  }
}

async function loadPageObjects() {
  const projectId = props.projectId
  pageObjects.value = []
  if (!projectId) {
    pageObjectsLoading.value = false
    return
  }
  pageObjectsLoading.value = true
  try {
    pageObjects.value = await webAssetsApi.listPageObjects(projectId)
  } catch {
    pageObjects.value = []
  } finally {
    pageObjectsLoading.value = false
  }
}

watch(() => props.projectId, () => {
  void loadEnvironmentVariables()
  void loadElementAssets()
  void loadVisualBaselines()
  void loadPageObjects()
}, { immediate: true })

function isSameSteps(items: ExternalStep[]) {
  return JSON.stringify(items) === JSON.stringify(toExternal(steps.value))
}

watch(
  () => props.modelValue,
  (val) => {
    const nextSteps = val || []
    if (isSameSteps(nextSteps)) {
      return
    }
    steps.value = toInternal(nextSteps)
  },
  { immediate: true },
)

function emitUpdate() {
  emit('update:modelValue', toExternal(steps.value))
}

function addStep() {
  const action = 'goto'
  steps.value = [
    ...steps.value,
    {
      action,
      name: t('case.step_editor.step_title', { index: steps.value.length + 1 }),
      params: defaultParams[action](),
      _key: keyCounter++,
    },
  ]
  emitUpdate()
}

function createAssertionStep(action: WebAssertionAction, baseStep?: StepDef): StepDef {
  const params = defaultParams[action]()
  if (action === 'assert_visible' && baseStep && ['fill', 'select', 'hover'].includes(baseStep.action)) {
    const selector = String(baseStep.params?.selector || '').trim()
    if (selector) {
      params.selector = selector
    }
    if (typeof baseStep.params?.element_asset_id === 'number') {
      params.element_asset_id = baseStep.params.element_asset_id
    }
  }
  return {
    action,
    name: t(`case.lowcode_editor.actions.${action}`),
    params,
    _key: keyCounter++,
  }
}

function appendAssertion(action: WebAssertionAction) {
  steps.value = [...steps.value, createAssertionStep(action)]
  emitUpdate()
}

function insertAssertionAfter(index: number, action: WebAssertionAction) {
  const next = [...steps.value]
  next.splice(index + 1, 0, createAssertionStep(action, steps.value[index]))
  steps.value = next
  emitUpdate()
}

function removeStep(index: number) {
  steps.value = steps.value.filter((_, i) => i !== index)
  emitUpdate()
}

function onActionChange(step: StepDef) {
  step.params = defaultParams[step.action]?.() ?? {}
  emitUpdate()
}

async function uploadWebFile(file: File, step: StepDef) {
  if (!props.projectId) {
    message.warning(t('case.lowcode_editor.project_required'))
    return false
  }
  try {
    const result = await webFilesApi.upload(props.projectId, file)
    step.params.object_name = result.object_name
    step.params.filename = result.filename
    emitUpdate()
    message.success(t('case.lowcode_editor.file_uploaded'))
  } catch {
    message.error(t('case.lowcode_editor.file_upload_failed'))
  }
  return false
}
</script>

<style scoped>
.trial-actions, .trial-feedback { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.trial-actions small { flex-basis: 100%; color: var(--c-text-secondary); font-size: 12px; }
.trial-feedback { justify-content: space-between; background: var(--c-bg-subtle); padding: 8px 12px; }
.trial-error { color: var(--c-error); overflow-wrap: anywhere; }
.step-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.step-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.variable-library-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  color: var(--c-text-tertiary, #8c8c8c);
  font-size: 12px;
}
.variable-library-mark {
  color: var(--c-primary, #635bff);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-weight: 600;
}
.step-card {
  margin-bottom: 8px;
}
.step-card.is-assertion {
  border-left: 3px solid var(--c-success);
}
.assertion-tag {
  margin-inline-end: 0;
}
.insert-assert-btn {
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0 4px;
}
.step-card :deep(.ant-card-head) {
  min-height: 40px;
  padding: 0 12px;
}
.step-card :deep(.ant-card-head-title) {
  padding: 6px 0;
}
.step-card :deep(.ant-card-body) {
  padding: 8px 12px;
}
.step-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.drag-handle {
  cursor: grab;
  color: var(--c-text-tertiary);
  font-size: 16px;
}
.drag-handle:active {
  cursor: grabbing;
}
.step-index {
  font-weight: 600;
  color: var(--c-text-secondary);
  min-width: 28px;
}
.resume-record-btn {
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0 4px;
}
</style>
