<template>
  <div class="page-shell system-page">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.ai_llm.title') }}</h2>
      </div>
      <a-button type="primary" @click="openCreate">{{ t('system_pages.ai_llm.new') }}</a-button>
    </div>

    <a-spin :spinning="loading">
      <a-card class="table-panel" :bordered="false">
      <a-table
        :data-source="configs"
        :columns="columns"
        :locale="{ emptyText: t('common.no_data') }"
        :pagination="{ pageSize: 20 }"
        :scroll="{ x: 1060 }"
        row-key="id"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'name'">
            <div class="llm-name-cell-wrap">
              <a-tooltip :title="record.name">
                <span class="llm-name-title" data-test="config-name-cell">{{ record.name }}</span>
              </a-tooltip>
              <a-tooltip v-if="record.description" :title="record.description">
                <span class="llm-name-desc" data-test="config-desc-cell">{{ record.description }}</span>
              </a-tooltip>
            </div>
          </template>
          <template v-else-if="column.key === 'provider'">
            <a-tag :color="providerColor(record.provider)">{{ providerLabel(record.provider) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'model_name'">
            <div class="llm-model-cell-wrap">
              <a-tooltip :title="record.model_name">
                <span class="llm-model-cell" data-test="model-name-cell">{{ record.model_name }}</span>
              </a-tooltip>
              <a-button
                type="text"
                size="small"
                class="llm-copy-btn"
                :aria-label="copyModelLabel"
                :title="copyModelLabel"
                data-test="copy-model-btn"
                @click="copyModelName(asConfig(record))"
              >
                <CopyOutlined />
              </a-button>
            </div>
          </template>
          <template v-else-if="column.key === 'endpoint'">
            <a-tooltip v-if="record.endpoint" :title="record.endpoint">
              <span class="llm-endpoint-cell" data-test="endpoint-cell">{{ record.endpoint }}</span>
            </a-tooltip>
            <span v-else class="llm-muted-cell">—</span>
          </template>
          <template v-else-if="column.key === 'enabled'">
            <a-tag :color="record.enabled ? 'green' : 'default'">
              {{ record.enabled ? t('common.enabled') : t('common.disabled') }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'has_api_key'">
            <a-tag :color="record.has_api_key ? 'blue' : 'red'" data-test="api-key-status">
              {{ record.has_api_key ? maskedKeyRecordedLabel : t('system_pages.ai_llm.no_key') }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'supports_vision'">
            <a-tag :color="record.supports_vision ? 'geekblue' : 'default'">
              {{ record.supports_vision ? t('common.enabled') : t('common.disabled') }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'action'">
            <a-button type="link" size="small" @click="openEdit(asConfig(record))">{{ t('common.edit') }}</a-button>
            <a-popconfirm
              :title="t('system_pages.ai_llm.confirm_delete', { name: record.name })"
              :ok-text="t('common.delete')"
              :cancel-text="t('common.cancel')"
              @confirm="handleDelete(record.id)"
            >
              <a-button type="link" size="small" danger>{{ t('common.delete') }}</a-button>
            </a-popconfirm>
          </template>
        </template>
      </a-table>
      </a-card>
    </a-spin>

    <a-modal
      v-model:open="showModal"
      :title="editing ? t('system_pages.ai_llm.edit_title', { name: editing.name }) : t('system_pages.ai_llm.new_full')"
      :confirm-loading="saving"
      :cancel-text="t('common.cancel')"
      :ok-text="t('common.ok')"
      width="720px"
      centered
      @ok="handleSave"
      @cancel="resetForm"
    >
      <div class="llm-modal-body">
        <a-form layout="vertical" class="llm-config-form">
          <a-row :gutter="16">
            <a-col :xs="24" :sm="12">
              <a-form-item :label="t('common.name')" required>
                <a-input v-model:value="form.name" :placeholder="t('system_pages.ai_llm.name_placeholder')" />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12">
              <a-form-item :label="t('system_pages.ai_llm.provider_label')" required>
                <a-select
                  v-model:value="form.provider"
                  :options="providerOptions"
                  option-label-prop="label"
                  :placeholder="t('system_pages.ai_llm.provider_placeholder')"
                  @change="handleProviderChange"
                >
                  <template #option="{ label, desc }">
                    <div class="provider-option-item">
                      <span class="provider-option-title">{{ label }}</span>
                      <span class="provider-option-desc">{{ desc }}</span>
                    </div>
                  </template>
                </a-select>
              </a-form-item>
            </a-col>
          </a-row>

          <a-row :gutter="16">
            <a-col :xs="24" :sm="12">
              <a-form-item
                :label="editing ? t('system_pages.ai_llm.api_key_new') : t('system_pages.ai_llm.api_key_label')"
                :required="!editing"
              >
                <a-input-password
                  v-model:value="form.api_key"
                  :placeholder="currentApiKeyPlaceholder"
                  autocomplete="new-password"
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12">
              <a-form-item
                :label="t('system_pages.ai_llm.base_url_label')"
                :required="form.provider === 'openai_compatible'"
              >
                <a-input
                  v-model:value="form.endpoint"
                  :placeholder="currentEndpointPlaceholder"
                />
              </a-form-item>
            </a-col>
          </a-row>
          <div v-if="providerEndpointHint" class="endpoint-hint-banner">{{ providerEndpointHint }}</div>

          <a-form-item :label="t('system_pages.ai_llm.model_name')" required>
            <div class="model-picker">
              <a-auto-complete
                v-model:value="form.model_name"
                :options="modelSelectOptions"
                :placeholder="currentModelPlaceholder"
                class="model-picker-input"
                @select="handleModelSelect"
              />
              <a-button :loading="discoveringModels" @click="handleDiscoverModels">
                {{ t('system_pages.ai_llm.fetch_models') }}
              </a-button>
              <a-button :loading="testingConnection" @click="handleTestConnection">
                {{ t('system_pages.ai_llm.test_connection') }}
              </a-button>
            </div>
            <div v-if="modelOptions.length" class="model-picker-hint">
              {{ t('system_pages.ai_llm.models_loaded', { count: modelOptions.length }) }}
            </div>
          </a-form-item>

          <a-row :gutter="16">
            <a-col :xs="24" :sm="12">
              <a-form-item :label="t('system_pages.ai_llm.thinking_label')">
                <a-select
                  v-model:value="thinkingMode"
                  :options="thinkingModeOptions"
                  @change="handleThinkingModeChange"
                />
                <div class="field-sub-hint">{{ reasoningCapabilityHint }}</div>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12">
              <div class="switch-panel">
                <div class="switch-row">
                  <span class="switch-label">{{ t('common.enabled') }}</span>
                  <a-switch v-model:checked="form.enabled" />
                </div>
                <div class="switch-row">
                  <span class="switch-label">{{ t('system_pages.ai_llm.vision_label') }}</span>
                  <a-switch v-model:checked="form.supports_vision" />
                </div>
                <div
                  v-if="selectedModelOption?.supports_vision === false"
                  class="capability-warning-line"
                >
                  {{ t('system_pages.ai_llm.vision_not_detected') }}
                </div>
                <div v-else class="field-sub-hint">
                  {{
                    selectedModelOption?.supports_vision === true
                      ? t('system_pages.ai_llm.vision_detected')
                      : t('system_pages.ai_llm.vision_hint')
                  }}
                </div>
              </div>
            </a-col>
          </a-row>

          <a-form-item :label="t('system_pages.ai_llm.default_params')">
            <SmartJsonEditor
              v-model:value="defaultParamsText"
              compact
              :templates="LLM_PARAMS_TEMPLATES"
              :rows="3"
              placeholder='{"temperature": 0.4}'
            />
            <span v-if="defaultParamsError" style="color: var(--c-error); font-size: 12px">
              {{ defaultParamsError }}
            </span>
            <a-alert
              type="info"
              show-icon
              :message="t('system_pages.ai_llm.params_hint')"
              style="margin-top: 8px"
            />
          </a-form-item>

          <a-form-item :label="t('common.description')" style="margin-bottom: 0">
            <a-textarea v-model:value="form.description" :rows="2" :placeholder="t('system_pages.ai_llm.desc_placeholder')" />
          </a-form-item>
        </a-form>
      </div>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { message } from 'ant-design-vue'
import { CopyOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { LLM_PARAMS_TEMPLATES } from '@/utils/smartJson'
import SmartJsonEditor from '@/components/common/SmartJsonEditor.vue'
import {
  aiLLMConfigApi,
  type AILLMConfigItem,
  type AILLMModelOption,
  type LLMProvider,
} from '@/api'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asConfig = (record: unknown) => record as AILLMConfigItem

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')

const baseUrlColumnTitle = computed(() => (isEn.value ? 'Base URL' : '基础地址'))
const maskedKeyRecordedLabel = computed(() => (isEn.value ? 'Key Recorded' : '密钥已录入'))
const copyModelLabel = computed(() => (isEn.value ? 'Copy model name' : '复制模型名称'))

interface FormState {
  name: string
  provider: LLMProvider
  api_key: string
  endpoint: string
  model_name: string
  enabled: boolean
  supports_vision: boolean
  description: string
}

type ThinkingMode = '' | 'thinking' | 'enable_thinking' | 'reasoning_effort_low' | 'reasoning_effort_medium' | 'reasoning_effort_high'

const THINKING_PARAM_KEYS = ['thinking', 'enable_thinking', 'reasoning_effort'] as const

const configs = ref<AILLMConfigItem[]>([])
const loading = ref(false)
const saving = ref(false)
const showModal = ref(false)
const editing = ref<AILLMConfigItem | null>(null)
const defaultParamsText = ref('{}')
const defaultParamsError = ref('')
const thinkingMode = ref<ThinkingMode>('')
const thinkingModeDirty = ref(false)
const modelOptions = ref<AILLMModelOption[]>([])
const discoveringModels = ref(false)
const testingConnection = ref(false)
let discoverSeq = 0
let syncingDefaultParams = false

function setDefaultParamsTextProgrammatically(nextText: string) {
  syncingDefaultParams = true
  try {
    defaultParamsText.value = nextText
  } finally {
    syncingDefaultParams = false
  }
}

watch(
  defaultParamsText,
  () => {
    if (syncingDefaultParams) return
    thinkingModeDirty.value = false
  },
  { flush: 'sync' },
)

const form = ref<FormState>({
  name: '',
  provider: 'openai_compatible',
  api_key: '',
  endpoint: '',
  model_name: '',
  enabled: true,
  supports_vision: false,
  description: '',
})

const providerOptions = computed(() => [
  {
    label: t('system_pages.ai_llm.providers.openai_compatible'),
    value: 'openai_compatible',
    desc: t('system_pages.ai_llm.provider_desc.openai_compatible'),
  },
  {
    label: t('system_pages.ai_llm.providers.openai_responses'),
    value: 'openai_responses',
    desc: t('system_pages.ai_llm.provider_desc.openai_responses'),
  },
  {
    label: t('system_pages.ai_llm.providers.anthropic'),
    value: 'anthropic',
    desc: t('system_pages.ai_llm.provider_desc.anthropic'),
  },
])

const providerLabelMap = computed<Record<LLMProvider, string>>(() => ({
  openai_compatible: t('system_pages.ai_llm.providers.openai_compatible'),
  openai_responses: t('system_pages.ai_llm.providers.openai_responses'),
  anthropic: t('system_pages.ai_llm.providers.anthropic'),
  deepseek: 'DeepSeek',
  claude: 'Anthropic',
  openai: 'OpenAI',
  qwen: t('system_pages.ai_llm.providers.qwen'),
  ollama: 'Ollama',
}))

const providerColorMap: Record<LLMProvider, string> = {
  openai_compatible: 'blue',
  openai_responses: 'geekblue',
  anthropic: 'purple',
  deepseek: 'cyan',
  claude: 'purple',
  openai: 'geekblue',
  qwen: 'orange',
  ollama: 'green',
}

const modelSelectOptions = computed(() => modelOptions.value.map((model) => {
  const capabilities = [
    model.supports_vision ? t('system_pages.ai_llm.vision_badge') : '',
    model.supports_reasoning ? t('system_pages.ai_llm.reasoning_badge') : '',
  ].filter(Boolean)
  const suffix = capabilities.length ? ` · ${capabilities.join(' / ')}` : ''
  return { value: model.id, label: `${model.label}${suffix}` }
}))

const selectedModelOption = computed(() =>
  modelOptions.value.find((model) => model.id === form.value.model_name),
)

const thinkingModeOptions = computed(() => [
  { value: '', label: t('system_pages.ai_llm.thinking_options.off') },
  { value: 'thinking', label: t('system_pages.ai_llm.thinking_options.thinking') },
  { value: 'enable_thinking', label: t('system_pages.ai_llm.thinking_options.enable_thinking') },
  { value: 'reasoning_effort_low', label: t('system_pages.ai_llm.thinking_options.low') },
  { value: 'reasoning_effort_medium', label: t('system_pages.ai_llm.thinking_options.medium') },
  { value: 'reasoning_effort_high', label: t('system_pages.ai_llm.thinking_options.high') },
])

const reasoningCapabilityHint = computed(() => {
  if (selectedModelOption.value?.supports_reasoning === true) {
    return t('system_pages.ai_llm.reasoning_supported')
  }
  if (selectedModelOption.value?.supports_reasoning === false) {
    return t('system_pages.ai_llm.reasoning_not_detected')
  }
  return t('system_pages.ai_llm.reasoning_unknown')
})

const currentApiKeyPlaceholder = computed(() => {
  if (editing.value) return t('system_pages.ai_llm.api_key_keep_placeholder')
  return t('system_pages.ai_llm.api_key_placeholder')
})

const currentEndpointPlaceholder = computed(() => {
  const map: Partial<Record<LLMProvider, string>> = {
    openai_compatible: 'https://your-gateway.example.com/v1',
    openai_responses: 'https://api.openai.com',
    anthropic: 'https://api.anthropic.com',
  }
  return map[form.value.provider] || t('system_pages.ai_llm.endpoint_placeholder')
})

const currentModelPlaceholder = computed(() => {
  const map: Partial<Record<LLMProvider, string>> = {
    openai_compatible: 'gpt-4o-mini / deepseek-chat / qwen-plus',
    openai_responses: 'gpt-4.1 / o4-mini',
    anthropic: 'claude-3-7-sonnet-latest',
  }
  return map[form.value.provider] || t('system_pages.ai_llm.model_placeholder')
})

const providerEndpointHint = computed(() => {
  if (form.value.provider === 'anthropic' || form.value.provider === 'claude') {
    return t('system_pages.ai_llm.claude_endpoint_hint')
  }
  if (form.value.provider === 'openai_responses') return t('system_pages.ai_llm.openai_endpoint_hint')
  if (form.value.provider === 'openai_compatible') return t('system_pages.ai_llm.openai_compatible_endpoint_hint')
  return t('system_pages.ai_llm.compatible_endpoint_hint')
})

const providerLabel = (p: LLMProvider) => providerLabelMap.value[p] ?? p
const providerColor = (p: LLMProvider) => providerColorMap[p] ?? 'default'

const columns = computed(() => [
  {
    title: t('system_pages.ai_llm.columns.name'),
    dataIndex: 'name',
    key: 'name',
    width: 170,
    ellipsis: { showTitle: false },
  },
  { title: t('system_pages.ai_llm.columns.provider'), key: 'provider', width: 116 },
  {
    title: t('system_pages.ai_llm.columns.model'),
    dataIndex: 'model_name',
    key: 'model_name',
    width: 220,
    ellipsis: { showTitle: false },
  },
  {
    title: baseUrlColumnTitle.value,
    dataIndex: 'endpoint',
    key: 'endpoint',
    width: 168,
    ellipsis: { showTitle: false },
  },
  { title: t('system_pages.ai_llm.columns.api_key'), key: 'has_api_key', width: 112 },
  { title: t('system_pages.ai_llm.columns.vision'), dataIndex: 'supports_vision', key: 'supports_vision', width: 82 },
  { title: t('system_pages.ai_llm.columns.status'), key: 'enabled', width: 76 },
  { title: t('system_pages.ai_llm.columns.action'), key: 'action', width: 116 },
])

type ErrorLike = {
  response?: {
    data?: {
      detail?: unknown
    }
  }
}

function sanitizeSecretText(text: string): string {
  let sanitized = text
  const currentApiKey = form.value.api_key.trim()
  if (currentApiKey.length >= 4) {
    sanitized = sanitized.split(currentApiKey).join('***')
  }
  sanitized = sanitized.replace(/\bBearer\s+[A-Za-z0-9._-]{4,}/gi, 'Bearer ***')
  sanitized = sanitized.replace(/\bsk-[A-Za-z0-9_-]{4,}/gi, '***')
  sanitized = sanitized.replace(/((?:api[_-]?key|x-api-key|secret|token)\s*[:=]\s*['"]?)([^\s,'"&;]+)/gi, '$1***')
  return sanitized
}

function errorMessage(error: unknown, fallback: string) {
  let raw = fallback
  if (typeof error === 'object' && error !== null) {
    const typed = error as ErrorLike
    if (typeof typed.response?.data?.detail === 'string' && typed.response.data.detail) {
      raw = typed.response.data.detail
    } else if (error instanceof Error && error.message) {
      raw = error.message
    }
  } else if (typeof error === 'string' && error) {
    raw = error
  }
  return sanitizeSecretText(raw)
}

async function copyModelName(record: AILLMConfigItem) {
  const modelName = record.model_name?.trim()
  if (!modelName) return
  if (typeof navigator === 'undefined' || !navigator.clipboard?.writeText) {
    message.error(isEn.value ? 'Clipboard unavailable, please copy manually' : '当前环境不支持自动复制，请手动复制模型名')
    return
  }
  try {
    await navigator.clipboard.writeText(modelName)
    message.success(isEn.value ? `Copied model: ${modelName}` : `已复制模型名：${modelName}`)
  } catch (e: unknown) {
    message.error(errorMessage(e, isEn.value ? 'Failed to copy model name' : '复制模型名失败'))
  }
}

async function loadConfigs() {
  loading.value = true
  try {
    configs.value = await aiLLMConfigApi.list()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.ai_llm.msg.load_failed')))
  } finally {
    loading.value = false
  }
}

const LEGACY_PROVIDER_DEFAULTS: Partial<Record<LLMProvider, { provider: LLMProvider; endpoint: string }>> = {
  claude: { provider: 'anthropic', endpoint: 'https://api.anthropic.com' },
  deepseek: { provider: 'openai_compatible', endpoint: 'https://api.deepseek.com' },
  openai: { provider: 'openai_compatible', endpoint: 'https://api.openai.com/v1' },
  qwen: { provider: 'openai_compatible', endpoint: 'https://dashscope.aliyuncs.com/compatible-mode/v1' },
  ollama: { provider: 'openai_compatible', endpoint: 'http://localhost:11434/v1' },
}

function resetForm() {
  discoverSeq += 1
  discoveringModels.value = false
  editing.value = null
  setDefaultParamsTextProgrammatically('{}')
  defaultParamsError.value = ''
  thinkingMode.value = ''
  thinkingModeDirty.value = false
  modelOptions.value = []
  form.value = {
    name: '',
    provider: 'openai_compatible',
    api_key: '',
    endpoint: '',
    model_name: '',
    enabled: true,
    supports_vision: false,
    description: '',
  }
}

function openCreate() {
  resetForm()
  showModal.value = true
}

function openEdit(record: AILLMConfigItem) {
  discoverSeq += 1
  discoveringModels.value = false
  editing.value = record
  setDefaultParamsTextProgrammatically(JSON.stringify(record.default_params ?? {}, null, 2))
  defaultParamsError.value = ''
  thinkingMode.value = inferThinkingMode(record.default_params ?? {})
  thinkingModeDirty.value = false
  modelOptions.value = []
  const mapped = LEGACY_PROVIDER_DEFAULTS[record.provider]
  form.value = {
    name: record.name,
    provider: mapped ? mapped.provider : record.provider,
    api_key: '',
    endpoint: record.endpoint ?? (mapped?.endpoint ?? ''),
    model_name: record.model_name,
    enabled: record.enabled,
    supports_vision: record.supports_vision,
    description: record.description ?? '',
  }
  showModal.value = true
}

function handleProviderChange() {
  discoverSeq += 1
  discoveringModels.value = false
  modelOptions.value = []
  form.value.model_name = ''
  form.value.supports_vision = false
  thinkingMode.value = ''
  thinkingModeDirty.value = false
}

function handleModelSelect(value: unknown) {
  if (typeof value !== 'string') return
  form.value.model_name = value
  const option = modelOptions.value.find((model) => model.id === value)
  form.value.supports_vision = option?.supports_vision === true
}

function inferThinkingMode(params: Record<string, unknown>): ThinkingMode {
  if (params.thinking === true) return 'thinking'
  if (params.enable_thinking === true) return 'enable_thinking'
  if (params.reasoning_effort === 'low') return 'reasoning_effort_low'
  if (params.reasoning_effort === 'medium') return 'reasoning_effort_medium'
  if (params.reasoning_effort === 'high') return 'reasoning_effort_high'
  return ''
}

function applyThinkingMode(params: Record<string, unknown>) {
  for (const key of THINKING_PARAM_KEYS) delete params[key]
  if (thinkingMode.value === 'thinking') params.thinking = true
  if (thinkingMode.value === 'enable_thinking') params.enable_thinking = true
  if (thinkingMode.value.startsWith('reasoning_effort_')) {
    params.reasoning_effort = thinkingMode.value.replace('reasoning_effort_', '')
  }
}

function parseDefaultParamsText(): Record<string, unknown> | null {
  const text = (defaultParamsText.value ?? '').trim()
  if (!text) return {}
  try {
    const parsed = JSON.parse(text)
    if (typeof parsed !== 'object' || Array.isArray(parsed) || parsed === null) {
      defaultParamsError.value = t('system_pages.ai_llm.msg.params_object_required')
      return null
    }
    defaultParamsError.value = ''
    return parsed as Record<string, unknown>
  } catch (e) {
    defaultParamsError.value = t('system_pages.ai_llm.msg.params_parse_failed')
    return null
  }
}

function handleThinkingModeChange(value: unknown) {
  thinkingMode.value = typeof value === 'string' && thinkingModeOptions.value.some((option) => option.value === value)
    ? value as ThinkingMode
    : ''
  thinkingModeDirty.value = true
  const params = parseDefaultParamsText()
  if (params === null) return
  applyThinkingMode(params)
  setDefaultParamsTextProgrammatically(JSON.stringify(params, null, 2))
}

async function handleDiscoverModels() {
  const apiKey = form.value.api_key.trim()
  if (!editing.value && !apiKey) {
    message.warning(t('system_pages.ai_llm.msg.api_key_required'))
    return
  }

  const seq = ++discoverSeq
  const requestProvider = form.value.provider
  discoveringModels.value = true
  try {
    const result = await aiLLMConfigApi.discoverModels({
      config_id: editing.value?.id,
      provider: requestProvider,
      api_key: apiKey || undefined,
      endpoint: form.value.endpoint.trim() || null,
    })
    if (seq !== discoverSeq || form.value.provider !== requestProvider) return
    modelOptions.value = result.models
    if (!result.models.length) {
      message.warning(t('system_pages.ai_llm.msg.no_models'))
    } else {
      message.success(t('system_pages.ai_llm.msg.models_loaded', { count: result.models.length }))
    }
  } catch (error: unknown) {
    if (seq !== discoverSeq || form.value.provider !== requestProvider) return
    message.error(errorMessage(error, t('system_pages.ai_llm.msg.models_load_failed')))
  } finally {
    if (seq === discoverSeq) {
      discoveringModels.value = false
    }
  }
}

async function handleTestConnection() {
  if (!form.value.model_name.trim()) {
    message.warning(t('system_pages.ai_llm.msg.required'))
    return
  }
  const apiKey = form.value.api_key.trim()
  if (!editing.value && !apiKey) {
    message.warning(t('system_pages.ai_llm.msg.api_key_required'))
    return
  }
  const params = parseDefaultParams()
  if (params === null) return

  testingConnection.value = true
  try {
    const result = await aiLLMConfigApi.testConnection({
      config_id: editing.value?.id,
      provider: form.value.provider,
      api_key: apiKey || undefined,
      endpoint: form.value.endpoint.trim() || null,
      model_name: form.value.model_name.trim(),
      default_params: params,
    })
    message.success(t('system_pages.ai_llm.msg.connection_success', { latency: result.latency_ms }))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('system_pages.ai_llm.msg.connection_failed')))
  } finally {
    testingConnection.value = false
  }
}

function parseDefaultParams(): Record<string, unknown> | null {
  const params = parseDefaultParamsText()
  if (params !== null && thinkingModeDirty.value) applyThinkingMode(params)
  return params
}

async function handleSave() {
  if (!form.value.name.trim() || !form.value.model_name.trim()) {
    message.warning(t('system_pages.ai_llm.msg.required'))
    return
  }
  if (!editing.value && !form.value.api_key.trim()) {
    message.warning(t('system_pages.ai_llm.msg.api_key_required'))
    return
  }
  if (form.value.provider === 'openai_compatible' && !form.value.endpoint.trim()) {
    message.warning(t('system_pages.ai_llm.msg.compatible_endpoint_required'))
    return
  }
  const params = parseDefaultParams()
  if (params === null) return

  saving.value = true
  try {
    if (editing.value) {
      const payload: Record<string, unknown> = {
        name: form.value.name.trim(),
        provider: form.value.provider,
        endpoint: form.value.endpoint.trim() || null,
        model_name: form.value.model_name.trim(),
        default_params: params,
        enabled: form.value.enabled,
        supports_vision: form.value.supports_vision,
        description: form.value.description.trim() || null,
      }
      if (form.value.api_key.trim()) {
        payload.api_key = form.value.api_key.trim()
      }
      await aiLLMConfigApi.update(editing.value.id, payload)
      message.success(t('system_pages.ai_llm.msg.update_success'))
    } else {
      await aiLLMConfigApi.create({
        name: form.value.name.trim(),
        provider: form.value.provider,
        api_key: form.value.api_key.trim(),
        endpoint: form.value.endpoint.trim() || null,
        model_name: form.value.model_name.trim(),
        default_params: params,
        enabled: form.value.enabled,
        supports_vision: form.value.supports_vision,
        description: form.value.description.trim() || null,
      })
      message.success(t('system_pages.ai_llm.msg.create_success'))
    }
    showModal.value = false
    resetForm()
    await loadConfigs()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.ai_llm.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function handleDelete(id: number) {
  try {
    await aiLLMConfigApi.delete(id)
    message.success(t('system_pages.ai_llm.msg.delete_success'))
    await loadConfigs()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.ai_llm.msg.delete_failed')))
  }
}

onMounted(loadConfigs)
</script>

<style scoped>
.llm-name-cell-wrap {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}

.llm-name-title {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
  color: var(--c-text);
}

.llm-name-desc {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  line-height: 1.4;
  color: var(--c-text-secondary);
}

.llm-model-cell-wrap {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-width: 0;
}

.llm-model-cell,
.llm-endpoint-cell {
  display: block;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--font-mono);
  font-size: 12.5px;
}

.llm-copy-btn {
  flex: 0 0 auto;
  color: var(--c-text-tertiary);
  padding: 0 var(--space-1);
}

.llm-copy-btn:hover {
  color: var(--c-primary);
}

.llm-muted-cell {
  color: var(--c-text-tertiary);
}

.llm-modal-body {
  max-height: 70vh;
  overflow-y: auto;
  overflow-x: hidden;
  padding-right: 6px;
}

.llm-config-form :deep(.ant-form-item) {
  margin-bottom: var(--space-3);
}

.llm-config-form :deep(.ant-form-item-label > label) {
  width: 100%;
  font-weight: 500;
}

.provider-option-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 2px 0;
}

.provider-option-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text);
  line-height: 1.3;
}

.provider-option-desc {
  font-size: 11px;
  color: var(--c-text-secondary);
  line-height: 1.3;
}

.endpoint-hint-banner {
  margin: -6px 0 var(--space-3);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}

.model-picker {
  display: flex;
  gap: var(--space-2);
}

.model-picker-input {
  flex: 1;
  min-width: 0;
}

.model-picker-hint,
.field-sub-hint {
  color: var(--c-text-secondary);
  font-size: 12px;
  margin-top: var(--space-1);
  line-height: 1.5;
}

.switch-panel {
  padding: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-subtle);
}

.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-1) 0;
}

.switch-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text);
}

.capability-warning-line {
  margin-top: var(--space-1);
  color: var(--c-warning);
  font-size: 12px;
  line-height: 1.5;
}
</style>
