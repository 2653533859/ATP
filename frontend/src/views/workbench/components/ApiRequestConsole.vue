<template>
  <section class="request-console" aria-label="HTTP request console">
    <header class="console-heading">
      <div class="request-identity">
        <h2>{{ caseDetail?.name || t('api_workbench.console.untitled') }}</h2>
        <span v-if="caseDetail" class="request-code">{{ caseDetail.case_code }}</span>
      </div>
      <div class="heading-actions">
        <a-button v-if="caseDetail" @click="emit('detail')">{{ t('common.view_detail') }}</a-button>
        <a-button v-if="caseDetail" :disabled="!canModify" @click="emit('edit')">{{ t('api_workbench.console.advanced_edit') }}</a-button>
        <a-button v-if="caseDetail" :disabled="!canModify || !caseDetail.is_ready_for_execution" @click="emit('run')">{{ t('api_workbench.console.run_case') }}</a-button>
        <a-button :disabled="!canModify" :title="!moduleId ? t('api_workbench.select_module_first') : undefined" @click="saveDraft">
          {{ t('api_workbench.console.save_as_case') }}
        </a-button>
      </div>
    </header>

    <div class="request-line">
      <a-select
        v-if="environmentOptions.length"
        v-model:value="selectedEnvId"
        :options="environmentOptions"
        allow-clear
        placeholder="测试环境"
        class="env-select"
      />
      <a-select v-model:value="draft.method" class="method-select" :aria-label="t('api_workbench.console.method')">
        <a-select-option v-for="method in methods" :key="method" :value="method">{{ method }}</a-select-option>
      </a-select>
      <a-input
        v-model:value="draft.url"
        class="url-input"
        placeholder="输入完整 URL 或相对路径（如 /api/v1/users）"
        @blur="normalizeDraftUrl"
        @pressEnter="sendRequest"
      />
      <TemplatePickerPopover
        :items="requestTemplatePickerItems"
        :width="390"
        placement="bottomRight"
        searchable
        :footer-action-label="canModify ? `+ ${t('smart_json.save_as_template')}` : ''"
        @select="(item) => handleApplyRequestTemplate({ key: item.id })"
        @delete="handleDeleteCustomTemplate"
        @footer-action="openSaveCustomTemplateModal"
      >
        <a-button class="template-quick-btn" :title="t('api_scenario.request_template_label')">
          <ThunderboltOutlined />
        </a-button>
      </TemplatePickerPopover>
      <a-button v-if="sending" class="cancel-button" @click="cancelRequest">{{ t('api_workbench.console.cancel') }}</a-button>
      <a-button type="primary" class="send-button" :loading="sending" :disabled="!canModify || !draft.url.trim()" @click="sendRequest">
        {{ t('api_workbench.console.send') }}
      </a-button>
    </div>
    <div v-if="resolvedBaseUrlHint" class="env-url-hint">
      <span>环境基址：<code>{{ resolvedBaseUrlHint }}</code></span>
      <span v-if="selectedEnv?.auth_config?.enabled" class="env-auth-badge">· 已启用自动登录复用</span>
    </div>

    <div class="console-split-body">
      <div class="console-request-pane">
        <div class="request-section-heading">
          <span>{{ t('api_workbench.console.request_options') }}</span>
        </div>
        <a-tabs v-model:activeKey="requestTab" class="request-tabs" size="small">
      <a-tab-pane key="params" :tab="t('api_workbench.console.params')"><KvEditor v-model:value="draft.params" preset-kind="params" /></a-tab-pane>
      <a-tab-pane key="headers" :tab="t('api_workbench.console.headers')"><KvEditor v-model:value="draft.headers" preset-kind="headers" /></a-tab-pane>
      <a-tab-pane key="body" :tab="t('api_workbench.console.body')">
        <div class="body-header-row">
          <a-radio-group v-model:value="draft.body_type" size="small" class="body-kind">
            <a-radio-button value="none">{{ t('case_form.body_types.none') }}</a-radio-button>
            <a-radio-button value="json">JSON</a-radio-button>
            <a-radio-button value="form">Form</a-radio-button>
            <a-radio-button value="raw">Raw</a-radio-button>
            <a-radio-button value="xml">XML</a-radio-button>
            <a-radio-button value="multipart">Multipart</a-radio-button>
          </a-radio-group>
          <div v-if="draft.body_type === 'raw'" class="body-format-actions">
            <TemplatePickerPopover
              :items="rawBodyPickerItems"
              :width="380"
              searchable
              @select="(item) => handleApplyBodyTemplate({ key: item.id })"
            >
              <a-button size="small">
                <ThunderboltOutlined /> {{ t('api_scenario.body_template_label') }} <DownOutlined style="font-size: 9px" />
              </a-button>
            </TemplatePickerPopover>
            <a-space size="small">
              <a-button size="small" @click="handleFormatBody">
                <FormatPainterOutlined /> 格式化 JSON
              </a-button>
              <a-button size="small" @click="handleCompressBody">
                压缩
              </a-button>
            </a-space>
          </div>
        </div>
        <KvEditor v-if="draft.body_type === 'form'" v-model:value="formBody" show-dynamic-vars />
        <SmartJsonEditor
          v-else-if="draft.body_type === 'json'"
          v-model:value="bodyText"
          allow-templates
          show-dynamic-vars
          :templates="bodyTemplates"
          :rows="8"
          :placeholder="jsonBodyPlaceholder"
          :disabled="!canModify"
        />
        <a-textarea
          v-else-if="draft.body_type !== 'none' && draft.body_type !== 'multipart'"
          v-model:value="bodyText"
          class="body-editor"
          :rows="8"
          :placeholder="t('api_workbench.console.body_placeholder')"
        />
        <a-alert v-else-if="draft.body_type === 'multipart'" type="info" :message="t('api_workbench.console.multipart_hint')" />
        <div v-else class="option-empty">{{ t('api_workbench.console.no_body') }}</div>
      </a-tab-pane>
      <a-tab-pane key="auth" :tab="t('api_workbench.console.auth')">
        <div class="auth-grid">
          <label>{{ t('case_form.auth.label') }}</label>
          <a-select v-model:value="authType" :options="authOptions" />
          <template v-if="authType === 'bearer'">
            <label>{{ t('case_form.auth.token_label') }}</label>
            <a-input-password v-model:value="authToken" autocomplete="off" />
          </template>
          <template v-if="authType === 'basic' || authType === 'digest'">
            <label>{{ t('case_form.auth.username_label') }}</label>
            <a-input v-model:value="authUsername" autocomplete="off" />
            <label>{{ t('case_form.auth.password_label') }}</label>
            <a-input-password v-model:value="authPassword" autocomplete="off" />
          </template>
          <template v-if="authType === 'apikey'">
            <label>{{ t('case_form.auth.header_label') }}</label>
            <a-input v-model:value="authHeader" placeholder="X-API-Key" />
            <label>{{ t('case_form.auth.value_label') }}</label>
            <a-input-password v-model:value="authValue" autocomplete="off" />
          </template>
          <a-alert v-if="authType === 'oauth2_client_credentials'" type="info" :message="t('api_workbench.console.advanced_auth_hint')" />
        </div>
      </a-tab-pane>
      <a-tab-pane key="cookies" :tab="t('api_workbench.console.cookies')"><KvEditor v-model:value="draft.cookies" preset-kind="cookies" /></a-tab-pane>
        </a-tabs>
      </div>

      <div class="console-response-pane">
        <div class="response-divider">
          <div style="font-weight: 600; font-size: 13px; color: var(--c-text)">
            {{ t('api_workbench.console.response') }}
          </div>
          <div v-if="result" class="response-metrics">
            <span class="status-pill" :class="result.status_code < 400 ? 'status-ok' : 'status-error'">{{ result.status_code }} {{ result.reason }}</span>
            <span>{{ result.duration_ms }} ms</span>
            <span>{{ formatSize(result.size_bytes) }}</span>
            <span v-if="result.truncated">{{ t('api_workbench.console.truncated') }}</span>
            <a-button
              v-if="projectId"
              size="small"
              type="primary"
              ghost
              :loading="aiSuggestBusy"
              @click="requestConsoleAiSuggestions"
            >
              AI 校验建议
            </a-button>
          </div>
        </div>
        <a-alert v-if="errorText" type="error" show-icon class="request-error" :message="errorText" />
        <div v-if="lastRequest && (result || errorText)" class="response-context">
          <div class="context-row">
            <span class="context-label">{{ t('api_workbench.console.sent_request') }}</span>
            <code class="context-url"><strong>{{ lastRequest.method }}</strong> {{ lastRequest.url }}</code>
          </div>
          <template v-if="result">
            <div class="context-row">
              <span class="context-label">{{ t('api_workbench.console.server_result') }}</span>
              <span>{{ result.status_code }} {{ result.reason || '' }} · {{ result.size_bytes === 0 ? t('api_workbench.console.no_response_body') : formatSize(result.size_bytes) }}</span>
            </div>
            <div v-if="responseContentType" class="context-row">
              <span class="context-label">Content-Type</span>
              <span>{{ responseContentType }}</span>
            </div>
            <div v-if="responseRequestId" class="context-row">
              <span class="context-label">Request ID</span>
              <code>{{ responseRequestId }}</code>
            </div>
            <div v-if="responseLocation" class="context-row">
              <span class="context-label">Location</span>
              <code class="context-url">{{ responseLocation }}</code>
            </div>
            <div v-if="responseAllow" class="context-row">
              <span class="context-label">Allow</span>
              <span>{{ responseAllow }}</span>
            </div>
            <div v-if="responseDiagnosis" class="diagnosis" :class="result.status_code >= 400 ? 'diagnosis-error' : 'diagnosis-notice'">
              <strong>{{ responseDiagnosis.title }}</strong>
              <span>{{ responseDiagnosis.description }}</span>
            </div>
            <div v-if="modelListPathSuggestion" class="path-suggestion">
              <div>
                <strong>{{ t('api_workbench.console.model_path.title') }}</strong>
                <span>{{ t('api_workbench.console.model_path.description') }}</span>
                <code>{{ modelListPathSuggestion }}</code>
                <small>{{ t('api_workbench.console.model_path.auth_hint') }}</small>
              </div>
              <a-button size="small" type="primary" @click="applyModelListPathSuggestion">
                {{ t('api_workbench.console.model_path.apply') }}
              </a-button>
            </div>
          </template>
        </div>
        <div v-if="result" class="response-content">
          <a-tabs v-model:activeKey="responseTab" size="small">
            <a-tab-pane key="body" :tab="t('api_workbench.console.response_body')">
              <ResponseBodyViewer :body="result.body" :content-type="responseContentType" :size-bytes="result.size_bytes" />
            </a-tab-pane>
            <a-tab-pane key="headers" :tab="t('api_workbench.console.response_headers')">
              <pre class="response-code">{{ formattedHeaders }}</pre>
            </a-tab-pane>
            <a-tab-pane key="fields" :tab="`字段 & AI 校验 (${flattenedFields.length})`">
              <div v-if="aiSuggestResult" class="console-ai-box">
                <div class="console-ai-head">
                  <span>
                    已生成 <strong>{{ aiSuggestResult.assertions.length }}</strong> 条验证通过的断言
                    <span class="console-ai-source">({{ aiSuggestResult.source === 'llm' ? 'AI' : '规则' }})</span>
                    <span v-if="aiSuggestResult.filtered_count" class="console-ai-filtered">
                      · 已过滤 {{ aiSuggestResult.filtered_count }} 条无效/动态值
                    </span>
                  </span>
                  <a-button size="small" type="link" @click="copySuggestedAssertionsJson">复制断言 JSON</a-button>
                </div>
                <ul class="console-ai-list">
                  <li v-for="(item, idx) in aiSuggestResult.assertions" :key="idx">
                    <code>{{ item.expression || item.target }}</code> {{ item.operator }} <code>{{ item.expected || '非空' }}</code>
                    <small v-if="item.description"> · {{ item.description }}</small>
                  </li>
                </ul>
              </div>
              <div v-if="flattenedFields.length" class="console-field-list">
                <div v-for="field in flattenedFields" :key="field.path" class="console-field-row">
                  <div class="console-field-info">
                    <code>{{ field.path }}</code>
                    <span :title="field.displayValue">{{ field.displayValue }}</span>
                  </div>
                  <a-button size="small" type="link" @click="copyJsonPath(field.path)">复制路径</a-button>
                </div>
              </div>
              <div v-else class="option-empty">当前响应体不是结构化 JSON，暂无可提取字段。</div>
            </a-tab-pane>
          </a-tabs>
        </div>
        <div v-else-if="!errorText" class="response-empty">
          <strong>{{ t('api_workbench.console.empty_response_title') }}</strong>
        </div>
      </div>
    </div>

    <a-modal
      v-model:open="saveTemplateOpen"
      :title="t('smart_json.save_template_title')"
      width="420px"
      centered
      @ok="confirmSaveCustomTemplate"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('smart_json.save_template_name')" required>
          <a-input v-model:value="saveTemplateForm.label" :placeholder="t('smart_json.save_template_name')" />
        </a-form-item>
        <a-form-item :label="t('smart_json.save_template_desc')" style="margin-bottom: 0">
          <a-input v-model:value="saveTemplateForm.description" :placeholder="t('smart_json.save_template_desc')" />
        </a-form-item>
      </a-form>
    </a-modal>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { FormatPainterOutlined, ThunderboltOutlined, DownOutlined } from '@ant-design/icons-vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import {
  caseApi,
  type AIAssertionSuggestResult,
  type ApiContractAssetItem,
  type ApiRequestPreviewPayload,
  type ApiRequestPreviewResult,
  type ApiSchemaAssetItem,
  type CaseDetailItem,
  type EnvironmentItem,
} from '@/api'
import { tryFormatJson, tryCompressJson } from '@/utils/jsonFormat'
import { API_BODY_TEMPLATES } from '@/utils/smartJson'
import { API_REQUEST_TEMPLATES, type ApiRequestTemplate } from '@/utils/apiTemplates'
import { buildSchemaDerivedTemplates } from '@/utils/schemaSampleGenerator'
import {
  deleteCustomRequestTemplate,
  loadCustomRequestTemplates,
  saveCustomRequestTemplate,
} from '@/utils/customApiTemplates'
import KvEditor from '@/components/common/KvEditor.vue'
import SmartJsonEditor from '@/components/common/SmartJsonEditor.vue'
import TemplatePickerPopover from '@/components/common/TemplatePickerPopover.vue'
import { toBodyTemplatePickerItems, toRequestTemplatePickerItems } from '@/utils/templatePickerItems'
import ResponseBodyViewer from './ResponseBodyViewer.vue'

const props = withDefaults(
  defineProps<{
    projectId: number | null
    moduleId: number | null
    canModify: boolean
    caseDetail: CaseDetailItem | null
    environments?: EnvironmentItem[]
    schemaAssets?: ApiSchemaAssetItem[]
    contractAssets?: ApiContractAssetItem[]
    resetKey: number
  }>(),
  {
    environments: () => [],
    schemaAssets: () => [],
    contractAssets: () => [],
  },
)
const emit = defineEmits<{
  'save-draft': [value: ApiRequestPreviewPayload]
  edit: []
  detail: []
  run: []
}>()
const { t } = useI18n()
const methods = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']
const jsonBodyPlaceholder = JSON.stringify({ key: 'value' }, null, 2)
const requestTab = ref('params')
const responseTab = ref('body')
const sending = ref(false)
const selectedEnvId = ref<number | undefined>(undefined)
const environmentOptions = computed(() =>
  props.environments.map((env) => ({
    label: env.base_url ? `${env.name} (${env.base_url})` : env.name,
    value: env.id,
  })),
)
const selectedEnv = computed(() => props.environments.find((env) => env.id === selectedEnvId.value) ?? null)
const resolvedBaseUrlHint = computed(() => selectedEnv.value?.base_url || '')
const errorText = ref('')
const result = ref<ApiRequestPreviewResult | null>(null)
const lastRequest = ref<{ method: string; url: string } | null>(null)
const aiSuggestBusy = ref(false)
const aiSuggestResult = ref<AIAssertionSuggestResult | null>(null)
const bodyText = ref('')
const formBody = ref<Record<string, string>>({})
const draft = reactive<ApiRequestPreviewPayload>({
  method: 'GET', url: '', headers: {}, params: {}, cookies: {}, body_type: 'none', body: null,
  multipart: [], auth: { type: 'none' }, timeout: 30,
})
let controller: AbortController | null = null

const bodyTemplates = computed(() => [
  ...API_BODY_TEMPLATES,
  ...buildSchemaDerivedTemplates(props.schemaAssets, props.contractAssets),
])
const rawBodyPickerItems = computed(() =>
  toBodyTemplatePickerItems(bodyTemplates.value, {
    builtin: t('smart_json.templates_builtin'),
    schema: t('smart_json.templates_schema'),
  }),
)
const customTemplates = ref<ApiRequestTemplate[]>(loadCustomRequestTemplates(props.projectId))
const requestTemplatePickerItems = computed(() =>
  toRequestTemplatePickerItems(
    API_REQUEST_TEMPLATES,
    customTemplates.value,
    {
      builtin: t('smart_json.templates_builtin'),
      custom: t('smart_json.custom_templates_label'),
    },
    props.canModify,
  ),
)
const saveTemplateOpen = ref(false)
const saveTemplateForm = reactive({ label: '', description: '' })

watch(
  [() => props.projectId, () => props.environments],
  ([_pid, nextEnvs]) => {
    if (selectedEnvId.value && !nextEnvs.some((item) => item.id === selectedEnvId.value)) {
      selectedEnvId.value = undefined
    }
  },
)
watch(
  () => props.projectId,
  (nextProjectId) => {
    customTemplates.value = loadCustomRequestTemplates(nextProjectId)
  },
)

function openSaveCustomTemplateModal() {
  saveTemplateForm.label = props.caseDetail?.name || `${draft.method} ${draft.url || '请求模板'}`
  saveTemplateForm.description = `${draft.method} · ${draft.body_type}`
  saveTemplateOpen.value = true
}

function confirmSaveCustomTemplate() {
  const label = saveTemplateForm.label.trim()
  if (!label) {
    message.warning(t('smart_json.save_template_name'))
    return
  }
  let parsedJsonBody: Record<string, unknown> | unknown[] | undefined
  if (draft.body_type === 'json' && bodyText.value.trim()) {
    try {
      const parsed = JSON.parse(bodyText.value)
      if (parsed && typeof parsed === 'object') {
        parsedJsonBody = parsed as Record<string, unknown> | unknown[]
      }
    } catch {
      // Save fallback as raw text if body is currently non-strict template JSON
    }
  }
  customTemplates.value = saveCustomRequestTemplate(props.projectId, {
    label,
    description: saveTemplateForm.description.trim() || `${draft.method} · ${draft.body_type}`,
    method: (['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].includes(draft.method)
      ? draft.method
      : 'POST') as ApiRequestTemplate['method'],
    url: draft.url || undefined,
    headers: Object.keys(draft.headers || {}).length ? { ...draft.headers } : undefined,
    params: Object.keys(draft.params || {}).length ? { ...draft.params } : undefined,
    cookies: Object.keys(draft.cookies || {}).length ? { ...draft.cookies } : undefined,
    bodyType:
      draft.body_type === 'form'
        ? 'form'
        : draft.body_type === 'xml'
          ? 'xml'
          : draft.body_type === 'json'
            ? (parsedJsonBody ? 'json' : 'raw')
            : draft.body_type === 'none'
              ? 'none'
              : 'raw',
    jsonBody: parsedJsonBody,
    formBody: draft.body_type === 'form' ? { ...formBody.value } : undefined,
    rawBody: !parsedJsonBody && (draft.body_type === 'raw' || draft.body_type === 'xml' || draft.body_type === 'json') ? bodyText.value : undefined,
  })
  saveTemplateOpen.value = false
  message.success(t('smart_json.save_template_success', { name: label }))
}

function handleDeleteCustomTemplate(id: string) {
  customTemplates.value = deleteCustomRequestTemplate(props.projectId, id)
  message.success(t('smart_json.delete_template_success'))
}

function handleApplyRequestTemplate({ key }: { key: string | number }) {
  const keyStr = String(key)
  if (keyStr === '__save_current__') {
    openSaveCustomTemplateModal()
    return
  }
  const tpl = [...API_REQUEST_TEMPLATES, ...customTemplates.value].find((item) => item.id === keyStr)
  if (!tpl) return
  draft.method = tpl.method
  if (tpl.url && !draft.url.trim()) draft.url = tpl.url
  if (tpl.headers) draft.headers = { ...draft.headers, ...tpl.headers }
  if (tpl.params) draft.params = { ...draft.params, ...tpl.params }
  if (tpl.cookies) draft.cookies = { ...draft.cookies, ...tpl.cookies }
  if (tpl.bodyType) draft.body_type = tpl.bodyType
  if (tpl.bodyType === 'form' && tpl.formBody) {
    formBody.value = { ...tpl.formBody }
  } else if (tpl.bodyType === 'json' && tpl.jsonBody !== undefined) {
    bodyText.value = JSON.stringify(tpl.jsonBody, null, 2)
  } else if ((tpl.bodyType === 'raw' || tpl.bodyType === 'xml') && tpl.rawBody !== undefined) {
    bodyText.value = tpl.rawBody
  }
  message.success(t('api_scenario.template_applied', { name: tpl.label }))
}

function handleApplyBodyTemplate({ key }: { key: string | number }) {
  const tpl = bodyTemplates.value.find((item) => item.id === String(key))
  if (!tpl) return
  draft.body_type = 'json'
  bodyText.value = tpl.value
  message.success(t('api_scenario.template_applied', { name: tpl.label }))
}

const authType = computed({
  get: () => String(draft.auth.type || 'none'),
  set: (value: string) => { draft.auth = { ...draft.auth, type: value } },
})
function authField(key: string) {
  return computed({
    get: () => String(draft.auth[key] || ''),
    set: (value: string) => { draft.auth = { ...draft.auth, [key]: value } },
  })
}
const authToken = authField('token')
const authUsername = authField('username')
const authPassword = authField('password')
const authHeader = authField('header')
const authValue = authField('value')
const authOptions = computed(() => [
  { value: 'none', label: t('case_form.auth.none') },
  { value: 'bearer', label: t('case_form.auth.bearer') },
  { value: 'basic', label: t('case_form.auth.basic') },
  { value: 'apikey', label: t('case_form.auth.apikey') },
  { value: 'digest', label: t('case_form.auth.digest') },
  { value: 'oauth2_client_credentials', label: t('case_form.auth.oauth2_client_credentials') },
])

function cancelRequest() {
  controller?.abort()
  controller = null
  sending.value = false
}

function clearResult() {
  cancelRequest()
  result.value = null
  errorText.value = ''
  lastRequest.value = null
  aiSuggestResult.value = null
}

function resetDraft() {
  clearResult()
  Object.assign(draft, {
    method: 'GET', url: '', headers: {}, params: {}, cookies: {}, body_type: 'none', body: null,
    multipart: [], auth: { type: 'none' }, timeout: 30,
  })
  bodyText.value = ''
  formBody.value = {}
  requestTab.value = 'params'
}

watch(() => props.resetKey, resetDraft)
watch(() => props.caseDetail, (detail) => {
  if (!detail || detail.case_type !== 'api') return
  const config = detail.config as Record<string, unknown>
  const step = (Array.isArray(config.steps) ? config.steps[0] : config) as Record<string, unknown> | undefined
  if (!step) return
  clearResult()
  Object.assign(draft, {
    method: String(step.method || 'GET'),
    url: String(step.url || ''),
    headers: { ...((step.headers || {}) as Record<string, string>) },
    params: { ...((step.params || {}) as Record<string, string>) },
    cookies: { ...((step.cookies || {}) as Record<string, string>) },
    body_type: String(step.body_type || 'none'),
    body: step.body ?? null,
    multipart: Array.isArray(step.multipart) ? step.multipart.map((part) => ({ ...part })) : [],
    auth: { ...((step.auth || { type: 'none' }) as Record<string, unknown>) },
    timeout: Number(step.timeout || 30),
  })
  bodyText.value = typeof step.body === 'string' ? step.body : step.body == null ? '' : JSON.stringify(step.body, null, 2)
  formBody.value = draft.body_type === 'form' && step.body && typeof step.body === 'object'
    ? { ...(step.body as Record<string, string>) }
    : {}
}, { immediate: true })
watch(draft, clearResult, { deep: true })
watch(bodyText, clearResult)
watch(formBody, clearResult, { deep: true })
onBeforeUnmount(cancelRequest)

import { extractApiError } from '@/utils/apiError'
import { normalizeHttpUrlInput } from '@/utils/urlNormalize'

function normalizeDraftUrl() {
  const next = normalizeHttpUrlInput(draft.url)
  if (next !== draft.url) {
    draft.url = next
  }
}

function payload(): ApiRequestPreviewPayload {
  normalizeDraftUrl()
  let body: unknown = null
  if (draft.body_type === 'form') body = { ...formBody.value }
  else if (draft.body_type === 'json') body = bodyText.value.trim() ? JSON.parse(bodyText.value) : null
  else if (draft.body_type !== 'none') body = bodyText.value
  return {
    method: draft.method, url: draft.url.trim(), headers: { ...draft.headers }, params: { ...draft.params },
    cookies: { ...draft.cookies }, body_type: draft.body_type, body,
    multipart: draft.multipart.map((part) => ({ ...part })), auth: { ...draft.auth },
    timeout: Math.min(Math.max(draft.timeout || 30, 1), 60),
    ...(selectedEnvId.value ? { env_id: selectedEnvId.value } : {}),
  }
}

function saveDraft() {
  if (!props.moduleId) {
    errorText.value = t('api_workbench.select_module_first')
    return
  }
  try {
    const draftPayload = payload()
    if (result.value) {
      draftPayload.status_code = result.value.status_code
      draftPayload.response_body = result.value.body
      draftPayload.response_headers = result.value.headers
    }
    emit('save-draft', draftPayload)
  } catch {
    errorText.value = t('case_form.preview.invalid_json')
  }
}

async function sendRequest() {
  if (!props.projectId || !props.canModify || sending.value) return
  let request: ApiRequestPreviewPayload
  try {
    request = payload()
  } catch {
    errorText.value = t('case_form.preview.invalid_json')
    return
  }
  if (!request.url) return
  clearResult()
  lastRequest.value = { method: request.method, url: requestUrl(request) }
  const activeController = new AbortController()
  controller = activeController
  sending.value = true
  try {
    result.value = await caseApi.previewRequest(props.projectId, request, activeController.signal)
    responseTab.value = 'body'
  } catch (error) {
    if (!activeController.signal.aborted) {
      errorText.value = extractApiError(error, t('common.failed'))
    }
  } finally {
    if (controller === activeController) {
      controller = null
      sending.value = false
    }
  }
}

function formatSize(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`
}
function requestUrl(request: ApiRequestPreviewPayload) {
  try {
    const url = new URL(request.url)
    Object.entries(request.params).forEach(([key, value]) => url.searchParams.set(key, value))
    return url.toString()
  } catch {
    return request.url
  }
}
function responseHeader(name: string) {
  const entry = Object.entries(result.value?.headers || {}).find(([key]) => key.toLowerCase() === name)
  return entry?.[1] || ''
}
const responseContentType = computed(() => responseHeader('content-type'))
const responseRequestId = computed(() => responseHeader('x-request-id') || responseHeader('x-correlation-id') || responseHeader('trace-id'))
const responseLocation = computed(() => responseHeader('location'))
const responseAllow = computed(() => responseHeader('allow'))
const responseDiagnosis = computed(() => {
  const status = result.value?.status_code
  if (!status) return null
  let key = ''
  if (status === 404) key = 'not_found'
  else if (status === 405) key = 'method_not_allowed'
  else if (status === 401) key = 'unauthorized'
  else if (status === 403) key = 'forbidden'
  else if (status === 400 || status === 422) key = 'bad_request'
  else if (status === 429) key = 'rate_limited'
  else if (status >= 500) key = 'server_error'
  else if (status >= 300) key = 'redirect'
  if (!key) return null
  return {
    title: t(`api_workbench.console.diagnosis.${key}.title`),
    description: t(`api_workbench.console.diagnosis.${key}.description`),
  }
})
const modelListPathSuggestion = computed(() => {
  if (result.value?.status_code !== 404 || lastRequest.value?.method !== 'GET') return ''
  try {
    const url = new URL(lastRequest.value.url)
    if (!/\/v1\/model\/?$/i.test(url.pathname)) return ''
    url.pathname = url.pathname.replace(/\/model\/?$/i, '/models')
    return url.toString()
  } catch {
    return ''
  }
})
function applyModelListPathSuggestion() {
  if (!modelListPathSuggestion.value) return
  draft.url = modelListPathSuggestion.value
}

function handleFormatBody() {
  bodyText.value = tryFormatJson(bodyText.value)
}

function handleCompressBody() {
  bodyText.value = tryCompressJson(bodyText.value)
}
const formattedHeaders = computed(() =>
  Object.entries(result.value?.headers || {}).map(([key, value]) => `${key}: ${value}`).join('\n'),
)

const parsedResponseJson = computed<unknown>(() => {
  const raw = result.value?.body
  if (raw == null) return null
  if (typeof raw === 'object') return raw
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if ((trimmed.startsWith('{') && trimmed.endsWith('}')) || (trimmed.startsWith('[') && trimmed.endsWith(']'))) {
      try {
        return JSON.parse(trimmed)
      } catch {
        return null
      }
    }
  }
  return null
})

const flattenedFields = computed(() => {
  const root = parsedResponseJson.value
  if (root === null || typeof root !== 'object') return []
  const items: Array<{ path: string; displayValue: string }> = []
  const walk = (node: unknown, prefix: string, depth: number) => {
    if (items.length >= 120 || depth > 6 || node == null) return
    if (Array.isArray(node)) {
      node.slice(0, 3).forEach((child, idx) => walk(child, `${prefix}[${idx}]`, depth + 1))
      return
    }
    if (typeof node === 'object') {
      for (const [key, val] of Object.entries(node as Record<string, unknown>)) {
        const nextPath = `${prefix}.${key}`
        if (val !== null && typeof val === 'object') {
          items.push({
            path: nextPath,
            displayValue: Array.isArray(val) ? `[数组 ${val.length} 项]` : '{对象}',
          })
          walk(val, nextPath, depth + 1)
        } else {
          const text = String(val ?? 'null')
          items.push({
            path: nextPath,
            displayValue: text.length > 72 ? `${text.slice(0, 72)}…` : text,
          })
        }
      }
    }
  }
  walk(root, '$', 0)
  return items
})

async function copyJsonPath(path: string) {
  try {
    await navigator.clipboard.writeText(path)
    message.success(`已复制路径: ${path}`)
  } catch {
    message.warning(`请手动复制: ${path}`)
  }
}

async function copySuggestedAssertionsJson() {
  if (!aiSuggestResult.value) return
  try {
    await navigator.clipboard.writeText(JSON.stringify(aiSuggestResult.value.assertions, null, 2))
    message.success('已复制推荐断言 JSON')
  } catch {
    message.warning('复制失败，请手动选中复制')
  }
}

async function requestConsoleAiSuggestions() {
  if (!props.projectId || !result.value || aiSuggestBusy.value) return
  aiSuggestBusy.value = true
  try {
    const suggestBody = parsedResponseJson.value ?? result.value.body
    aiSuggestResult.value = await caseApi.suggestAssertions({
      project_id: props.projectId,
      method: draft.method,
      url: lastRequest.value?.url || draft.url,
      status_code: result.value.status_code,
      response_body: suggestBody,
      response_headers: result.value.headers,
    })
    responseTab.value = 'fields'
  } catch (err) {
    message.error(extractApiError(err, '生成 AI 校验建议失败'))
  } finally {
    aiSuggestBusy.value = false
  }
}
</script>

<style scoped>
.request-console { container: console / inline-size; min-width: 0; display: flex; flex-direction: column; background: transparent; color: var(--c-text); }
.console-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; padding: 16px 20px 14px; border-bottom: 1px solid var(--c-border); }
.request-identity { min-width: 0; overflow-wrap: anywhere; }
.request-identity h2 { display: inline-block; margin: 0 9px 0 0; color: var(--c-text); font-size: 16px; font-weight: 600; }
.request-code { color: var(--c-text-tertiary); font-size: 11px; font-family: 'JetBrains Mono', Consolas, monospace; }
.heading-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.request-line { display: flex; gap: 0; padding: 16px 20px; }
.env-select :deep(.ant-select-selector) { height: 38px !important; align-items: center; }
.env-select { width: 142px; flex-shrink: 0; margin-right: 8px; }
.env-url-hint { padding: 0 20px 10px; font-size: 11px; color: var(--c-text-tertiary); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.env-auth-badge { color: var(--c-success); font-weight: 500; }
.method-select { width: 104px; flex-shrink: 0; }
.method-select :deep(.ant-select-selector) { height: 38px !important; align-items: center; border-radius: var(--radius-sm) 0 0 var(--radius-sm) !important; background: var(--c-bg-subtle) !important; color: var(--c-text) !important; border-color: var(--c-border) !important; font-family: 'JetBrains Mono', Consolas, monospace; font-weight: 600; }
.url-input { min-width: 0; height: 38px; border-radius: 0; background: var(--c-bg-elevated); color: var(--c-text); border-color: var(--c-border); font-family: 'JetBrains Mono', Consolas, monospace; font-size: 13px; }
.send-button { width: 100px; height: 38px; flex-shrink: 0; border-radius: 0 var(--radius-sm) var(--radius-sm) 0; font-weight: 600; }
.cancel-button { height: 38px; border-radius: 0; }
.request-section-heading { display: flex; justify-content: space-between; gap: 12px; padding: 0 20px; color: var(--c-text); font-size: 12px; font-weight: 600; }
.request-tabs { min-height: 195px; padding: 0 20px 14px; }
.request-tabs :deep(.ant-tabs-content-holder) { min-height: 126px; }
.body-header-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.body-kind { margin-bottom: 0; }
.body-format-actions { display: flex; align-items: center; gap: 8px; }
.body-editor :deep(textarea) { font-family: 'JetBrains Mono', Consolas, monospace; font-size: 12px; background: var(--c-bg-subtle); color: var(--c-text); border-color: var(--c-border); }
.option-empty { padding: 16px 0; color: var(--c-text-tertiary); font-size: 12px; }
.auth-grid { display: grid; grid-template-columns: 132px minmax(0, 360px); align-items: center; gap: 11px 14px; max-width: 550px; color: var(--c-text-secondary); font-size: 12px; }
.auth-grid :deep(.ant-alert) { grid-column: 1 / -1; }
.response-divider { display: flex; align-items: center; justify-content: space-between; gap: 15px; padding: 14px 20px 10px; border-top: 1px solid var(--c-border); }
.response-metrics { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; color: var(--c-text-secondary); font-size: 12px; font-family: 'JetBrains Mono', Consolas, monospace; }
.status-pill { padding: 2px 8px; border-radius: var(--radius-xs); font-weight: 600; }
.status-ok { background: var(--c-success-soft); color: var(--c-success); }
.status-error { background: var(--c-error-soft); color: var(--c-error); }
.request-error { margin: 0 20px 16px; }
.response-context { display: grid; gap: 8px; margin: 0 20px 14px; padding: 12px 14px; border: 1px solid var(--c-border); border-radius: var(--radius-sm); background: var(--c-bg-subtle); color: var(--c-text); font-size: 12px; }
.context-row { display: grid; grid-template-columns: 104px minmax(0, 1fr); gap: 12px; align-items: start; }
.context-label { color: var(--c-text-tertiary); }
.context-url { min-width: 0; overflow-wrap: anywhere; color: var(--c-text); font: 12px/1.5 'JetBrains Mono', Consolas, monospace; }
.context-url strong { color: var(--c-primary); }
.diagnosis { display: flex; flex-direction: column; gap: 4px; margin-top: 4px; padding: 10px 12px; border-radius: var(--radius-xs); line-height: 1.55; }
.diagnosis-error { background: var(--c-error-soft); color: var(--c-error); }
.diagnosis-notice { background: var(--c-primary-soft); color: var(--c-primary); }
.path-suggestion { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding: 12px; border: 1px solid var(--c-border); border-radius: var(--radius-sm); background: var(--c-primary-soft); color: var(--c-text); }
.path-suggestion > div { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.path-suggestion code { overflow-wrap: anywhere; font: 12px/1.5 'JetBrains Mono', Consolas, monospace; }
.path-suggestion small { color: var(--c-text-secondary); line-height: 1.5; }
.path-suggestion :deep(.ant-btn) { flex-shrink: 0; }
.response-content { padding: 0 20px 20px; }
.response-code { min-height: 210px; max-height: 460px; margin: 0; padding: 14px 16px; overflow: auto; border: 1px solid var(--c-border); border-radius: var(--radius-sm); background: var(--c-bg-subtle); color: var(--c-text); font: 12px/1.65 'JetBrains Mono', Consolas, monospace; white-space: pre-wrap; overflow-wrap: anywhere; }
.response-empty {
  min-height: 180px;
  display: grid;
  place-items: center;
  margin: 0 20px 20px;
  background: var(--c-bg-subtle);
  border-radius: var(--radius-sm);
  color: var(--c-text-secondary);
}
.response-empty strong { font-size: 13px; font-weight: 400; }
.console-split-body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.console-request-pane,
.console-response-pane {
  min-width: 0;
}
@container console (min-width: 840px) {
  .console-split-body {
    flex: 1;
    min-height: 0;
    overflow: hidden;
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
    align-items: stretch;
  }
  .console-request-pane,
  .console-response-pane {
    max-height: max(440px, 58dvh);
    overflow-y: auto;
  }
  .console-response-pane {
    border-left: 1px solid var(--c-border);
  }
  .response-divider {
    padding-top: 0;
    border-top: 0;
  }
}
.console-ai-box {
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-primary-soft);
}
.console-ai-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 6px;
}
.console-ai-source,
.console-ai-filtered {
  color: var(--c-text-secondary);
  font-size: 11.5px;
}
.console-ai-list {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  line-height: 1.7;
}
.console-field-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.console-field-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-xs);
  background: var(--c-bg-subtle);
}
.console-field-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}
.console-field-info code {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-primary);
}
.console-field-info span {
  font-size: 11.5px;
  color: var(--c-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@container console (max-width: 680px) {
  .console-heading, .response-divider { align-items: flex-start; flex-direction: column; }
  .request-line { flex-wrap: wrap; row-gap: 8px; }
  .env-select { width: 100%; margin: 0; }
  .url-input { flex: 1; }
  .context-row { grid-template-columns: 1fr; gap: 2px; }
  .path-suggestion { align-items: stretch; flex-direction: column; }
  .auth-grid { grid-template-columns: 1fr; }
}
@container console (max-width: 480px) {
  .console-heading, .request-line, .request-section-heading, .request-tabs,
  .response-divider, .response-content { padding-inline: 0; }
  .response-context, .response-empty { margin-inline: 0; }
  .send-button { width: 100%; border-radius: var(--radius-sm); }
  .method-select { width: 92px; }
}
.template-quick-btn {
  height: 38px;
  border-radius: 0;
  border-left: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--c-text-secondary);
  background: var(--c-bg-subtle);
}
</style>
