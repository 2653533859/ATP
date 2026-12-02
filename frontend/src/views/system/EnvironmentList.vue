<template>
  <div class="page-shell" style="display: flex; flex-direction: column; height: 100%">
    <div class="page-hero">
      <div>
        <h2 class="page-title">{{ t('system_pages.environment.title') }}</h2>
      </div>
      <a-space>
        <a-select
          v-model:value="(selectedProjectId as number | undefined)"
          :placeholder="t('mobile_special.select_project')"
          style="width: 220px"
          :options="projectOptions"
          @change="onProjectChange"
        />
        <a-button type="primary" :disabled="!selectedProjectId" @click="showCreateModal = true">
          {{ t('system_pages.environment.new') }}
        </a-button>
      </a-space>
    </div>

    <a-spin :spinning="loading">
      <div v-if="!selectedProjectId">
        <a-empty :description="t('system_pages.environment.select_project_first')" />
      </div>

      <div v-else style="display: flex; gap: 16px; min-height: 400px">
        <!-- Left: environment list -->
        <a-card :title="t('system_pages.environment.list_title')" style="width: 280px; flex-shrink: 0">
          <a-empty v-if="environments.length === 0" :description="t('system_pages.environment.no_environments')" />
          <a-list v-else :data-source="environments" size="small">
            <template #renderItem="{ item }">
              <a-list-item
                style="cursor: pointer; padding: 8px 12px"
                :style="{ background: selectedEnvId === item.id ? 'var(--c-primary-soft)' : 'transparent' }"
                @click="selectEnv(item)"
              >
                <a-list-item-meta :title="item.name">
                  <template #description>
                    <div>{{ item.description || t('system_pages.environment.no_description') }}</div>
                    <div v-if="item.base_url || item.web_base_url" style="margin-top: 4px; font-size: 11px; color: var(--c-text-secondary); word-break: break-all">
                      <div v-if="item.base_url">API: {{ item.base_url }}</div>
                      <div v-if="item.web_base_url">Web: {{ item.web_base_url }}</div>
                    </div>
                    <a-tag v-if="item.auth_config?.enabled" color="green" style="margin-top: 4px">
                      自动登录已启用
                    </a-tag>
                  </template>
                </a-list-item-meta>
                <template #actions>
                  <a-button type="link" size="small" @click.stop="openEditModal(item)">{{ t('common.edit') }}</a-button>
                  <a-popconfirm
                    :title="t('system_pages.environment.confirm_delete')"
                    @confirm="handleDeleteEnv(item.id)"
                  >
                    <a-button type="link" size="small" danger @click.stop>{{ t('common.delete') }}</a-button>
                  </a-popconfirm>
                </template>
              </a-list-item>
            </template>
          </a-list>
        </a-card>

        <!-- Right: variable editor -->
        <a-card
          style="flex: 1"
          :title="selectedEnv ? t('system_pages.environment.variables_for', { name: selectedEnv.name }) : t('system_pages.environment.variables_title')"
        >
          <template v-if="!selectedEnvId">
            <a-empty :description="t('system_pages.environment.select_env_first')" />
          </template>
          <template v-else>
            <a-tabs v-model:activeKey="rightTab" size="small">
              <a-tab-pane key="variables" tab="环境变量">
                <a-spin :spinning="varsLoading">
                  <div v-if="selectedEnv?.base_url || selectedEnv?.web_base_url" style="margin-bottom: 12px; padding: 8px 12px; border-radius: 6px; background: var(--c-bg-subtle); font-size: 12px">
                    <div v-if="selectedEnv?.base_url"><b>默认接口地址 (base_url):</b> {{ selectedEnv.base_url }}</div>
                    <div v-if="selectedEnv?.web_base_url"><b>WebUI 地址 (web_base_url):</b> {{ selectedEnv.web_base_url }}</div>
                    <div style="color: var(--c-text-tertiary); margin-top: 2px">
                      提示：已配置的测试地址会自动注入为 &#123;&#123;base_url&#125;&#125; / &#123;&#123;web_base_url&#125;&#125;，并支持以 <code>/</code> 开头的相对路径自动拼接。
                    </div>
                  </div>
                  <div style="margin-bottom: 12px">
                    <a-space>
                      <a-button type="dashed" @click="addVariable">{{ t('system_pages.environment.add_variable') }}</a-button>
                      <TemplatePickerPopover
                        :items="envPresetPickerItems"
                        :width="360"
                        placement="bottomLeft"
                        :searchable="false"
                        @select="(item) => handleApplyEnvPreset({ key: item.id })"
                      >
                        <a-button>{{ t('system_pages.environment.apply_preset') }}</a-button>
                      </TemplatePickerPopover>
                    </a-space>
                  </div>
                  <a-table
                    :data-source="editingVars"
                    :columns="varColumns"
                    :pagination="false"
                    row-key="_idx"
                    size="small"
                  >
                    <template #bodyCell="{ column, record, index }">
                      <template v-if="column.key === 'key'">
                        <a-input v-model:value="record.key" :placeholder="t('system_pages.environment.key_placeholder')" />
                      </template>
                      <template v-else-if="column.key === 'value'">
                        <a-input-password
                          v-if="record.is_secret"
                          v-model:value="record.value"
                          :placeholder="record._wasSecret ? t('system_pages.environment.keep_secret_placeholder') : t('system_pages.environment.value_placeholder')"
                        />
                        <a-input v-else v-model:value="record.value" :placeholder="t('system_pages.environment.value_placeholder')" />
                      </template>
                      <template v-else-if="column.key === 'is_secret'">
                        <a-switch v-model:checked="record.is_secret" />
                      </template>
                      <template v-else-if="column.key === 'action'">
                        <a-button type="link" danger size="small" @click="removeVariable(index)">
                          {{ t('common.delete') }}
                        </a-button>
                      </template>
                    </template>
                  </a-table>
                  <div style="margin-top: 12px; text-align: right">
                    <a-button type="primary" :loading="saving" @click="handleSaveVars">
                      {{ t('system_pages.environment.save_variables') }}
                    </a-button>
                  </div>
                </a-spin>
              </a-tab-pane>

              <a-tab-pane key="auth" tab="接口自动登录 (鉴权复用)">
                <div class="env-auth-pane">
                  <div style="margin-bottom: 12px; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px">
                    <a-space>
                      <a-switch v-model:checked="authForm.enabled" />
                      <span><b>启用环境级自动登录</b>（单接口调试与执行时自动获取并注入 Token / Cookie）</span>
                    </a-space>
                    <a-space v-if="selectedEnv?.auth_cache_status">
                      <a-tag :color="selectedEnv.auth_cache_status.has_cache && !selectedEnv.auth_cache_status.expired ? 'green' : 'default'">
                        <template v-if="selectedEnv.auth_cache_status.has_cache && !selectedEnv.auth_cache_status.expired">
                          已缓存登录态（变量: {{ (selectedEnv.auth_cache_status.variable_keys || []).join(', ') || 'Cookie' }}）
                        </template>
                        <template v-else-if="selectedEnv.auth_cache_status.has_cache">
                          登录态缓存已过期
                        </template>
                        <template v-else>
                          暂无缓存
                        </template>
                      </a-tag>
                    </a-space>
                  </div>

                  <a-form v-if="authForm.enabled" layout="vertical" size="small">
                    <a-form-item label="获取方式">
                      <a-radio-group v-model:value="authForm.mode" button-style="solid">
                        <a-radio-button value="http">直接配置登录接口</a-radio-button>
                        <a-radio-button value="case">复用已有登录用例</a-radio-button>
                      </a-radio-group>
                    </a-form-item>

                    <template v-if="authForm.mode === 'case'">
                      <a-form-item label="选择 API 登录用例（将按步骤执行并保留 Cookie 与提取变量）">
                        <a-select
                          v-model:value="(authForm.login_case_id as number | undefined)"
                          :options="apiLoginCaseOptions"
                          allow-clear
                          show-search
                          option-filter-prop="label"
                          placeholder="请选择项目下的 API 登录用例"
                        />
                      </a-form-item>
                    </template>

                    <template v-else>
                      <a-row :gutter="12">
                        <a-col :span="5">
                          <a-form-item label="请求方法">
                            <a-select v-model:value="authForm.method">
                              <a-select-option value="POST">POST</a-select-option>
                              <a-select-option value="GET">GET</a-select-option>
                              <a-select-option value="PUT">PUT</a-select-option>
                            </a-select>
                          </a-form-item>
                        </a-col>
                        <a-col :span="19">
                          <a-form-item label="登录接口地址（支持相对路径如 /api/v1/auth/login 或完整 URL）">
                            <a-input v-model:value="authForm.url" placeholder="/api/v1/auth/login" />
                          </a-form-item>
                        </a-col>
                      </a-row>
                      <a-form-item label="请求体类型与内容（JSON）">
                        <a-radio-group v-model:value="authForm.body_type" style="margin-bottom: 6px">
                          <a-radio-button value="json">JSON</a-radio-button>
                          <a-radio-button value="form">Form</a-radio-button>
                          <a-radio-button value="none">None</a-radio-button>
                        </a-radio-group>
                        <a-textarea
                          v-if="authForm.body_type !== 'none'"
                          v-model:value="authBodyText"
                          :rows="4"
                          placeholder='{"username": "{{auth_username}}", "password": "{{auth_password}}"}'
                        />
                        <div style="margin-top: 4px; font-size: 11px; color: var(--c-text-tertiary)">
                          建议将账号密码保存为左侧「环境变量」中的敏感字段（如 <code>auth_password</code>），此处用 <code>&#123;&#123;auth_password&#125;&#125;</code> 引用；直接填写明文密码也会在读取响应中自动脱敏。
                        </div>
                      </a-form-item>
                    </template>

                    <a-form-item label="提取变量（如 JSONPath $.data.token -> token）">
                      <div v-for="(ext, idx) in authForm.extractions" :key="idx" style="display: flex; gap: 8px; margin-bottom: 6px">
                        <a-input v-model:value="ext.variable" placeholder="变量名，如 token" style="width: 150px" />
                        <a-select v-model:value="ext.type" style="width: 110px">
                          <a-select-option value="jsonpath">JSONPath</a-select-option>
                          <a-select-option value="regex">Regex</a-select-option>
                          <a-select-option value="xpath">XPath</a-select-option>
                        </a-select>
                        <a-input v-model:value="ext.expression" placeholder="表达式，如 $.data.access_token" style="flex: 1" />
                        <a-button danger size="small" @click="removeAuthExtraction(idx)">删除</a-button>
                      </div>
                      <a-button type="dashed" size="small" @click="addAuthExtraction">+ 添加提取变量</a-button>
                    </a-form-item>

                    <a-row :gutter="12">
                      <a-col :span="8">
                        <a-form-item label="自动注入请求头名">
                          <a-input v-model:value="authForm.inject_header_name" placeholder="Authorization" />
                        </a-form-item>
                      </a-col>
                      <a-col :span="16">
                        <a-form-item label="请求头值模板">
                          <a-input v-model:value="authForm.inject_header_template" placeholder="Bearer {{token}}" />
                        </a-form-item>
                      </a-col>
                    </a-row>

                    <a-row :gutter="12">
                      <a-col :span="12">
                        <a-form-item label="自动保留并注入登录 Cookie">
                          <a-switch v-model:checked="authForm.persist_cookies" />
                        </a-form-item>
                      </a-col>
                      <a-col :span="12">
                        <a-form-item label="登录态缓存有效期（秒）">
                          <a-input-number v-model:value="authForm.cache_ttl_seconds" :min="30" :max="86400" style="width: 100%" />
                        </a-form-item>
                      </a-col>
                    </a-row>
                  </a-form>

                  <div style="margin-top: 12px; display: flex; gap: 8px; justify-content: flex-end">
                    <a-button :disabled="!selectedEnv?.auth_cache_status?.has_cache" :loading="authClearing" @click="handleClearAuthCache">
                      清空缓存
                    </a-button>
                    <a-button :disabled="!authForm.enabled" :loading="authRefreshing" @click="handleRefreshAuth">
                      保存并立即测试刷新登录态
                    </a-button>
                    <a-button type="primary" :loading="authSaving" @click="handleSaveAuthConfig">
                      保存鉴权配置
                    </a-button>
                  </div>
                </div>
              </a-tab-pane>
            </a-tabs>
          </template>
        </a-card>
      </div>
    </a-spin>

    <!-- Create/Edit modal -->
    <a-modal
      v-model:open="showCreateModal"
      :title="editingEnv ? t('system_pages.environment.edit') : t('system_pages.environment.new')"
      :confirm-loading="envSaving"
      width="520px"
      centered
      @ok="handleSaveEnv"
      @cancel="resetEnvForm"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('common.name')" required>
          <a-input v-model:value="envForm.name" :placeholder="t('system_pages.environment.name_placeholder')" />
        </a-form-item>
        <a-form-item label="默认接口地址 (Base URL)">
          <a-input v-model:value="envForm.base_url" placeholder="https://api-staging.example.com" />
        </a-form-item>
        <a-form-item label="WebUI 测试地址（可选，留空默认复用接口地址）">
          <a-input v-model:value="envForm.web_base_url" placeholder="https://web-staging.example.com" />
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-textarea v-model:value="envForm.description" :rows="2" :placeholder="t('system_pages.environment.desc_placeholder')" />
        </a-form-item>
        <a-form-item v-if="!editingEnv" :label="t('system_pages.environment.initial_preset')" style="margin-bottom: 0">
          <a-select
            v-model:value="initialPresetId"
            allow-clear
            :placeholder="t('system_pages.environment.initial_preset_placeholder')"
          >
            <a-select-option v-for="preset in ENVIRONMENT_VARIABLE_PRESETS" :key="preset.id" :value="preset.id">
              {{ preset.label }}
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import {
  caseApi,
  projectApi,
  environmentApi,
  type CaseSummaryItem,
  type EnvAuthConfig,
  type ProjectItem,
  type EnvironmentItem,
} from '@/api'
import { extractApiError } from '@/utils/apiError'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import { ENVIRONMENT_VARIABLE_PRESETS } from '@/utils/apiTemplates'
import TemplatePickerPopover from '@/components/common/TemplatePickerPopover.vue'
import { toEnvPresetPickerItems } from '@/utils/templatePickerItems'

const { t } = useI18n()
const route = useRoute()

type EditingVariable = {
  key: string
  value: string
  is_secret: boolean
  _idx: number
  _wasSecret: boolean
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

// -- Project selection --
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<Array<{ label: string; value: number }>>([])
const selectedProjectId = ref<number | null>(null)
const apiCases = ref<CaseSummaryItem[]>([])
const apiLoginCaseOptions = computed(() =>
  apiCases.value
    .filter((c) => c.case_type === 'api')
    .map((c) => ({ label: `${c.name} · ${c.case_code}`, value: c.id })),
)

// -- Environment list --
const environments = ref<EnvironmentItem[]>([])
const selectedEnvId = ref<number | null>(null)
const selectedEnv = ref<EnvironmentItem | null>(null)
const loading = ref(false)
const rightTab = ref<'variables' | 'auth'>('variables')

// -- Variable editor --
const editingVars = ref<EditingVariable[]>([])
const varsLoading = ref(false)
const saving = ref(false)
const envSaving = ref(false)
const authSaving = ref(false)
const authRefreshing = ref(false)
const authClearing = ref(false)
let varIdx = 0

function createDefaultAuthForm(): EnvAuthConfig {
  return {
    enabled: false,
    mode: 'http',
    login_case_id: null,
    method: 'POST',
    url: '/api/v1/auth/login',
    headers: {},
    params: {},
    body_type: 'json',
    body: null,
    extractions: [{ variable: 'token', type: 'jsonpath', expression: '$.data.token' }],
    inject_header_name: 'Authorization',
    inject_header_template: 'Bearer {{token}}',
    persist_cookies: true,
    cache_ttl_seconds: 1800,
    timeout: 15,
  }
}

const authForm = ref<EnvAuthConfig>(createDefaultAuthForm())
const authBodyText = ref('{\n  "username": "{{auth_username}}",\n  "password": "{{auth_password}}"\n}')

const varColumns = computed(() => [
  { title: t('system_pages.environment.columns.key'), key: 'key', dataIndex: 'key', width: '30%' },
  { title: t('system_pages.environment.columns.value'), key: 'value', dataIndex: 'value', width: '35%' },
  { title: t('system_pages.environment.columns.secret'), key: 'is_secret', dataIndex: 'is_secret', width: '15%' },
  { title: t('system_pages.environment.columns.action'), key: 'action', width: '20%' },
])

// -- Create/Edit env form --
const showCreateModal = ref(false)
const editingEnv = ref<EnvironmentItem | null>(null)
const envForm = ref({ name: '', base_url: '', web_base_url: '', description: '' })
const initialPresetId = ref<string | undefined>(undefined)
const envPresetPickerItems = toEnvPresetPickerItems(ENVIRONMENT_VARIABLE_PRESETS)

onMounted(async () => {
  try {
    const list = await projectApi.list()
    projects.value = list
    projectOptions.value = list.map((p) => ({ label: p.name, value: p.id }))
    selectedProjectId.value = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), list) ?? null
    await Promise.all([loadEnvironments(), loadProjectApiCases()])
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.load_projects_failed')))
  }
})

async function onProjectChange() {
  selectedEnvId.value = null
  selectedEnv.value = null
  editingVars.value = []
  await Promise.all([loadEnvironments(), loadProjectApiCases()])
}

async function loadProjectApiCases() {
  if (!selectedProjectId.value) {
    apiCases.value = []
    return
  }
  try {
    const listFn = caseApi?.list
    if (typeof listFn !== 'function') return
    apiCases.value = await listFn({ project_id: selectedProjectId.value, case_type: 'api' })
  } catch {
    apiCases.value = []
  }
}

async function loadEnvironments() {
  if (!selectedProjectId.value) return
  loading.value = true
  try {
    environments.value = await environmentApi.list(selectedProjectId.value)
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.load_envs_failed')))
  } finally {
    loading.value = false
  }
}

function syncAuthFormFromEnv(env: EnvironmentItem | null) {
  const defaults = createDefaultAuthForm()
  const raw = env?.auth_config || {}
  authForm.value = {
    ...defaults,
    ...raw,
    extractions: Array.isArray(raw.extractions) && raw.extractions.length
      ? raw.extractions.map((item) => ({ ...item }))
      : defaults.extractions,
  }
  if (raw.body !== undefined && raw.body !== null) {
    authBodyText.value = typeof raw.body === 'string' ? raw.body : JSON.stringify(raw.body, null, 2)
  } else {
    authBodyText.value = '{\n  "username": "{{auth_username}}",\n  "password": "{{auth_password}}"\n}'
  }
}

async function selectEnv(env: EnvironmentItem) {
  selectedEnvId.value = env.id
  selectedEnv.value = env
  syncAuthFormFromEnv(env)
  await loadVariables()
}

async function loadVariables() {
  if (!selectedEnvId.value) return
  varsLoading.value = true
  try {
    const vars = await environmentApi.getVariables(selectedEnvId.value)
    editingVars.value = vars.map((v) => ({
      key: v.key,
      value: v.is_secret ? '' : v.value,
      is_secret: v.is_secret,
      _idx: varIdx++,
      _wasSecret: v.is_secret,
    }))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.load_vars_failed')))
  } finally {
    varsLoading.value = false
  }
}

function addVariable() {
  editingVars.value = [
    ...editingVars.value,
    { key: '', value: '', is_secret: false, _idx: varIdx++, _wasSecret: false },
  ]
}

function handleApplyEnvPreset({ key }: { key: string | number }) {
  const preset = ENVIRONMENT_VARIABLE_PRESETS.find((item) => item.id === String(key))
  if (!preset) return

  const existingKeys = new Set(
    editingVars.value.map((v) => v.key.trim().toLowerCase()).filter(Boolean),
  )
  const appended: EditingVariable[] = []
  let skipped = 0

  for (const item of preset.variables) {
    if (existingKeys.has(item.key.toLowerCase())) {
      skipped += 1
      continue
    }
    existingKeys.add(item.key.toLowerCase())
    appended.push({
      key: item.key,
      value: item.value,
      is_secret: item.is_secret,
      _idx: varIdx++,
      _wasSecret: false,
    })
  }

  if (appended.length > 0) {
    editingVars.value = [...editingVars.value, ...appended]
    message.success(t('system_pages.environment.msg.preset_applied', { added: appended.length, skipped }))
  } else {
    message.info(t('system_pages.environment.msg.preset_all_exist'))
  }
}

function removeVariable(index: number) {
  editingVars.value = editingVars.value.filter((_, i) => i !== index)
}

async function handleSaveVars() {
  if (!selectedEnvId.value) return
  const variables = editingVars.value
    .filter((v) => v.key.trim() !== '')
    .map((v) => ({ key: v.key.trim(), value: v.value, is_secret: v.is_secret }))

  // Check duplicate keys
  const keys = variables.map((v) => v.key)
  const duplicates = keys.filter((k, i) => keys.indexOf(k) !== i)
  if (duplicates.length > 0) {
    message.warning(t('system_pages.environment.msg.duplicate_keys', { keys: [...new Set(duplicates)].join(', ') }))
    return
  }

  // Warn about empty secret values
  const emptySecrets = editingVars.value.filter(
    (v) => v.is_secret && v._wasSecret && v.value.trim() === '' && v.key.trim() !== ''
  )
  if (emptySecrets.length > 0) {
    message.warning(t('system_pages.environment.msg.empty_secrets', { count: emptySecrets.length }))
    return
  }

  saving.value = true
  try {
    await environmentApi.saveVariables(selectedEnvId.value, { variables })
    message.success(t('system_pages.environment.msg.variables_saved'))
    await loadVariables()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.save_vars_failed')))
  } finally {
    saving.value = false
  }
}

function addAuthExtraction() {
  authForm.value.extractions.push({ variable: '', type: 'jsonpath', expression: '' })
}

function removeAuthExtraction(idx: number) {
  authForm.value.extractions.splice(idx, 1)
}

function buildAuthConfigPayload(): EnvAuthConfig {
  let parsedBody: unknown = selectedEnv.value?.auth_config?.body ?? null
  if (authForm.value.enabled) {
    if (authForm.value.body_type === 'none') {
      parsedBody = null
    } else if ((authForm.value.body_type === 'json' || authForm.value.body_type === 'form') && authBodyText.value.trim()) {
      parsedBody = JSON.parse(authBodyText.value)
    } else if (authBodyText.value.trim()) {
      parsedBody = authBodyText.value
    } else {
      parsedBody = null
    }
  }
  return {
    ...authForm.value,
    url: authForm.value.url.trim(),
    inject_header_name: authForm.value.inject_header_name.trim(),
    inject_header_template: authForm.value.inject_header_template.trim(),
    body: parsedBody,
    extractions: authForm.value.extractions.filter((e) => e.variable.trim() && e.expression.trim()),
  }
}

async function handleSaveAuthConfig(): Promise<boolean> {
  if (!selectedEnvId.value) return false
  let payload: EnvAuthConfig
  try {
    payload = buildAuthConfigPayload()
  } catch {
    message.warning('请求体不是合法的 JSON 格式')
    return false
  }
  authSaving.value = true
  try {
    const updated = await environmentApi.update(selectedEnvId.value, { auth_config: payload })
    selectedEnv.value = updated
    environments.value = environments.value.map((e) => (e.id === updated.id ? updated : e))
    syncAuthFormFromEnv(updated)
    message.success('环境鉴权配置已保存')
    return true
  } catch (e: unknown) {
    message.error(errorMessage(e, '保存环境鉴权配置失败'))
    return false
  } finally {
    authSaving.value = false
  }
}

async function handleRefreshAuth() {
  if (!selectedEnvId.value) return
  const saved = await handleSaveAuthConfig()
  if (!saved) return
  authRefreshing.value = true
  try {
    const res = await environmentApi.refreshAuth(selectedEnvId.value)
    if (selectedEnv.value) {
      selectedEnv.value = { ...selectedEnv.value, auth_cache_status: res }
      environments.value = environments.value.map((e) => (e.id === selectedEnv.value!.id ? selectedEnv.value! : e))
    }
    const keys = res.variable_keys?.length ? `（已提取变量: ${res.variable_keys.join(', ')}）` : ''
    message.success(`登录态刷新成功${keys}`)
  } catch (e: unknown) {
    message.error(errorMessage(e, '测试并刷新登录态失败'))
  } finally {
    authRefreshing.value = false
  }
}

async function handleClearAuthCache() {
  if (!selectedEnvId.value) return
  authClearing.value = true
  try {
    await environmentApi.clearAuthCache(selectedEnvId.value)
    await loadEnvironments()
    const updated = environments.value.find((e) => e.id === selectedEnvId.value)
    if (updated) selectedEnv.value = updated
    message.success('已清空登录态缓存')
  } catch (e: unknown) {
    message.error(errorMessage(e, '清空登录态缓存失败'))
  } finally {
    authClearing.value = false
  }
}

// -- Environment CRUD --
function openEditModal(env: EnvironmentItem) {
  editingEnv.value = env
  envForm.value = {
    name: env.name,
    base_url: env.base_url || '',
    web_base_url: env.web_base_url || '',
    description: env.description || '',
  }
  showCreateModal.value = true
}

function resetEnvForm() {
  editingEnv.value = null
  envForm.value = { name: '', base_url: '', web_base_url: '', description: '' }
  initialPresetId.value = undefined
}

async function handleSaveEnv() {
  if (!envForm.value.name.trim()) {
    message.warning(t('system_pages.environment.new'))
    return
  }

  envSaving.value = true
  try {
    if (editingEnv.value) {
      await environmentApi.update(editingEnv.value.id, {
        name: envForm.value.name.trim(),
        base_url: envForm.value.base_url.trim() || null,
        web_base_url: envForm.value.web_base_url.trim() || null,
        description: envForm.value.description.trim() || undefined,
      })
      message.success(t('system_pages.environment.msg.env_saved'))
    } else {
      const created = await environmentApi.create({
        name: envForm.value.name.trim(),
        base_url: envForm.value.base_url.trim() || null,
        web_base_url: envForm.value.web_base_url.trim() || null,
        description: envForm.value.description.trim() || undefined,
        project_id: selectedProjectId.value!,
      })
      if (initialPresetId.value && created?.id) {
        const preset = ENVIRONMENT_VARIABLE_PRESETS.find((item) => item.id === initialPresetId.value)
        if (preset) {
          try {
            await environmentApi.saveVariables(created.id, {
              variables: preset.variables.map((item) => ({
                key: item.key,
                value: item.value,
                is_secret: item.is_secret,
              })),
            })
          } catch {
            message.warning(t('system_pages.environment.msg.save_vars_failed'))
          }
        }
      }
      message.success(t('system_pages.environment.msg.env_saved'))
    }
    showCreateModal.value = false
    resetEnvForm()
    await loadEnvironments()
    // Refresh selectedEnv if it was the one being edited
    if (selectedEnvId.value) {
      const updated = environments.value.find((e) => e.id === selectedEnvId.value)
      if (updated) {
        selectedEnv.value = updated
        syncAuthFormFromEnv(updated)
      }
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.save_env_failed')))
  } finally {
    envSaving.value = false
  }
}

async function handleDeleteEnv(id: number) {
  try {
    await environmentApi.delete(id)
    message.success(t('system_pages.environment.msg.env_deleted'))
    if (selectedEnvId.value === id) {
      selectedEnvId.value = null
      selectedEnv.value = null
      editingVars.value = []
    }
    await loadEnvironments()
  } catch (e: unknown) {
    message.error(errorMessage(e, t('system_pages.environment.msg.delete_env_failed')))
  }
}
</script>
