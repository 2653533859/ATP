<template>
  <a-drawer
    :open="open"
    :title="t('case.ai.title')"
    width="920px"
    :destroy-on-close="true"
    @close="$emit('close')"
  >
    <a-alert
      v-if="open && projectId != null && !modulesLoading && !moduleOptions.length"
      type="warning"
      :message="t('case.ai.select_module_alert')"
      style="margin-bottom: 12px"
    />

    <!-- 1. 目标与规格配置（置顶一屏可见，先定目标类型与归属） -->
    <a-card size="small" class="ai-section-card" title="生成目标与规格">
      <a-form layout="vertical" size="small">
        <a-row :gutter="12">
          <a-col :span="10">
            <a-form-item :label="t('case.ai.case_type')">
              <a-select
                v-model:value="caseType"
                :options="caseTypeOptions"
                data-testid="ai-generate-case-type-select"
              />
            </a-form-item>
          </a-col>
          <a-col :span="14">
            <a-form-item :label="t('case.ai.target_module_label')">
              <a-select
                v-model:value="targetModuleId"
                allow-clear
                show-search
                option-filter-prop="label"
                :loading="modulesLoading"
                :options="moduleOptions"
                :placeholder="t('case.ai.target_module_placeholder')"
                data-testid="ai-generate-module-select"
              />
            </a-form-item>
          </a-col>
        </a-row>
        <a-row :gutter="12">
          <a-col :span="8">
            <a-form-item :label="t('case.filters.priority')" style="margin-bottom: 0">
              <a-select v-model:value="priority" :options="priorityOptions" />
            </a-form-item>
          </a-col>
          <a-col :span="8">
            <a-form-item :label="t('case.ai.case_level')" style="margin-bottom: 0">
              <a-select v-model:value="caseLevel" :options="caseLevelOptions" />
            </a-form-item>
          </a-col>
          <a-col :span="8">
            <a-form-item :label="t('case.ai.max_cases')" style="margin-bottom: 0">
              <a-input-number
                v-model:value="maxCases"
                :min="1"
                :max="20"
                style="width: 100%"
              />
            </a-form-item>
          </a-col>
        </a-row>
      </a-form>
    </a-card>

    <!-- 2. 接口文档/抓包来源（仅 API/协议用例默认显示，UI 用例可按需展开） -->
    <a-card
      v-if="isApiProtocolCase || showOptionalApiSource"
      size="small"
      class="ai-section-card"
      :title="t('case.ai.source_title')"
    >
      <template #extra>
        <a-space size="small">
          <a-button
            v-if="sourceType !== 'natural'"
            size="small"
            @click="triggerSchemaFileUpload"
          >
            <UploadOutlined /> 上传文档文件
          </a-button>
          <a-button
            v-if="!isApiProtocolCase"
            size="small"
            type="link"
            @click="showOptionalApiSource = false"
          >
            收起接口区
          </a-button>
        </a-space>
      </template>
      <input
        ref="schemaFileInputRef"
        type="file"
        accept=".json,.yaml,.yml,.txt,.har,.curl"
        style="display: none"
        @change="handleSchemaFileSelected"
      />
      <a-radio-group v-model:value="sourceType" style="margin-bottom: 10px">
        <a-radio value="openapi">{{ t('case.ai.source_types.openapi') }}</a-radio>
        <a-radio value="postman">{{ t('case.ai.source_types.postman') }}</a-radio>
        <a-radio value="curl">{{ t('case.ai.curl_command') }}</a-radio>
        <a-radio value="sample">{{ t('case.ai.interface_sample') }}</a-radio>
        <a-radio value="natural">{{ t('case.ai.natural_language') }}</a-radio>
      </a-radio-group>

      <a-alert
        v-if="sourceType === 'natural'"
        type="info"
        show-icon
        :message="t('case.ai.natural_hint')"
        style="margin-bottom: 4px"
      />
      <template v-else>
        <a-textarea
          v-model:value="schemaText"
          :rows="5"
          :placeholder="placeholderForType"
        />
        <div class="source-toolbar">
          <div class="source-toolbar-left">
            <a-button size="small" :loading="parsing" :disabled="!schemaText.trim()" @click="handleParse">
              {{ t('case.ai.parse') }}
            </a-button>
            <a-button
              v-if="sourceType === 'openapi' || sourceType === 'postman'"
              size="small"
              :disabled="!schemaText.trim()"
              @click="schemaText = tryFormatJson(schemaText)"
            >
              <FormatPainterOutlined /> 格式化 JSON
            </a-button>
            <a-button v-if="parsedEndpoints.length" size="small" @click="clearParsed">
              {{ t('case.ai.clear_parsed') }}
            </a-button>
            <a-button
              v-if="parsedEndpoints.length"
              size="small"
              type="dashed"
              :loading="importing"
              :disabled="!selectedEndpointKeys.length || targetModuleId == null"
              @click="handleImportSelected"
            >
              {{ t('case.ai.import_selected') }}
            </a-button>
          </div>
          <div v-if="sourceType === 'openapi'" class="source-toolbar-right">
            <span class="toolbar-inline-label">外部 $ref 策略：</span>
            <a-select
              v-model:value="externalRefPolicy"
              size="small"
              style="width: 150px"
              :aria-label="t('case.ai.external_ref_policy_label')"
            >
              <a-select-option value="warn">{{ t('case.ai.external_ref_policy_warn') }}</a-select-option>
              <a-select-option value="reject">{{ t('case.ai.external_ref_policy_reject') }}</a-select-option>
            </a-select>
          </div>
        </div>
        <div class="generation-context-hint">
          {{ t('case.ai.parse_hint') }}
          <span v-if="sourceType === 'openapi'"> · {{ t('case.ai.external_ref_policy_hint') }}</span>
        </div>
      </template>

      <a-alert
        v-for="(w, idx) in parseWarnings"
        :key="idx"
        type="warning"
        :message="w"
        style="margin-top: 8px"
      />

      <div v-if="parsedEndpoints.length" class="parsed-endpoints-box">
        <div class="parsed-endpoints-head">
          <strong>{{ t('case.ai.select_endpoint_title') }}</strong>
          <span>{{ t('case.ai.selected_endpoint_count', { selected: selectedEndpointKeys.length, total: parsedEndpoints.length }) }}</span>
        </div>
        <a-table
          :data-source="parsedEndpoints"
          :columns="endpointColumns"
          :pagination="false"
          size="small"
          row-key="rowKey"
          :scroll="{ y: 200 }"
          :row-selection="{
            selectedRowKeys: selectedEndpointKeys,
            onChange: (keys: (string | number)[]) => (selectedEndpointKeys = keys as string[]),
          }"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'method'">
              <a-tag :color="methodColor(record.method)">{{ record.method }}</a-tag>
            </template>
          </template>
        </a-table>
      </div>
    </a-card>

    <!-- 3. 业务需求描述（统一主输入区 + 场景快捷模板 + 可选上下文折叠） -->
    <a-card size="small" class="ai-section-card" title="业务需求与测试场景">
      <template #extra>
        <a-space size="small">
          <a-button
            v-if="!isApiProtocolCase && !showOptionalApiSource"
            size="small"
            type="link"
            @click="showOptionalApiSource = true"
          >
            + 补充接口文档上下文
          </a-button>
          <a-button size="small" @click="triggerRequirementFileUpload">
            <UploadOutlined /> 导入需求文档
          </a-button>
          <a-button
            v-if="userRequirement.trim()"
            size="small"
            type="link"
            danger
            @click="userRequirement = ''"
          >
            清空
          </a-button>
        </a-space>
      </template>
      <input
        ref="requirementFileInputRef"
        type="file"
        accept=".txt,.md,.markdown,.json"
        style="display: none"
        @change="handleRequirementFileSelected"
      />
      <div class="scenario-chips-bar">
        <span class="chips-label">快捷场景模板：</span>
        <a-button
          v-for="preset in activeScenarioPresets"
          :key="preset.id"
          size="small"
          class="scenario-chip-btn"
          :data-testid="`ai-preset-${preset.id}`"
          @click="appendScenarioPreset(preset.prompt)"
        >
          + {{ preset.label }}
        </a-button>
      </div>
      <a-textarea
        v-model:value="userRequirement"
        :rows="4"
        :placeholder="requirementPlaceholder"
      />

      <!-- 高级上下文（数据集 & Mock 规则）默认折叠，减少首屏干扰 -->
      <a-collapse v-model:activeKey="contextCollapseKeys" ghost class="advanced-context-collapse">
        <a-collapse-panel key="context">
          <template #header>
            <span class="collapse-header-text">
              可选上下文（绑定测试数据集{{ isApiProtocolCase ? ' / Mock 规则' : '' }}）
            </span>
            <a-tag v-if="selectedContextCount > 0" color="blue" style="margin-left: 8px">
              已配置 {{ selectedContextCount }} 项
            </a-tag>
          </template>
          <a-row :gutter="12">
            <a-col :span="isApiProtocolCase ? 12 : 24">
              <a-form-item :label="t('case.ai.dataset_label')" style="margin-bottom: 0">
                <a-select
                  v-model:value="datasetId"
                  allow-clear
                  :loading="contextLoading"
                  :options="datasetOptions"
                  :placeholder="t('case.ai.dataset_placeholder')"
                  @change="handleDatasetChange"
                />
                <div class="generation-context-hint">{{ t('case.ai.dataset_hint') }}</div>
              </a-form-item>
            </a-col>
            <a-col v-if="isApiProtocolCase" :span="12">
              <a-form-item :label="t('case.ai.mock_rules_label')" style="margin-bottom: 0">
                <a-select
                  v-model:value="mockRuleIds"
                  mode="multiple"
                  allow-clear
                  :loading="contextLoading"
                  :options="mockRuleOptions"
                  :placeholder="t('case.ai.mock_rules_placeholder')"
                  :max-tag-count="2"
                  :max-count="MAX_AI_MOCK_RULES"
                  @change="handleMockRuleChange"
                />
                <div class="generation-context-hint">{{ t('case.ai.mock_rules_hint') }}</div>
              </a-form-item>
            </a-col>
          </a-row>
        </a-collapse-panel>
      </a-collapse>

      <a-alert
        v-for="(w, idx) in generateWarnings"
        :key="idx"
        type="warning"
        :message="w"
        style="margin-top: 8px"
      />
    </a-card>

    <!-- 4. 生成结果草稿列表 -->
    <a-card
      v-if="drafts.length"
      :title="t('case.ai.drafts_title', { count: drafts.length })"
      size="small"
      class="ai-section-card"
    >
      <template #extra>
        <a-tag v-if="generationSource" color="geekblue">
          模型: {{ generationSource.model_name }} · 接口: {{ generationSource.endpoint_count }}
        </a-tag>
      </template>
      <a-table
        :data-source="draftRows"
        :columns="draftColumns"
        :pagination="false"
        size="small"
        row-key="rowKey"
        :row-selection="{
          selectedRowKeys: selectedDraftKeys,
          onChange: (keys: (string | number)[]) => (selectedDraftKeys = keys as string[]),
        }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'draftAction'">
            <a-space size="small">
              <a-button type="link" size="small" @click="openDraftEditor(asDraft(record))">
                {{ t('common.edit') }}
              </a-button>
              <a-button type="link" size="small" danger @click="removeDraftByRowKey(asDraft(record).rowKey)">
                删除
              </a-button>
            </a-space>
          </template>
        </template>
        <template #expandedRowRender="{ record }">
          <div style="padding: 8px 10px; background: var(--c-bg-subtle, #fafafa); border-radius: 6px">
            <p v-if="record.description"><b>{{ t('case.ai.description_prefix') }}</b>{{ record.description }}</p>
            <p v-if="record.preconditions?.length">
              <b>{{ t('case.ai.preconditions_prefix') }}</b>{{ (record.preconditions as string[]).join(t('case.ai.list_separator')) }}
            </p>
            <a-table
              :data-source="withStepKeys(record.steps)"
              :columns="stepColumns"
              :pagination="false"
              size="small"
              row-key="_stepKey"
            />
          </div>
        </template>
      </a-table>
    </a-card>

    <!-- 固定吸底操作栏：任何滚动位置都能一键生成或保存 -->
    <template #footer>
      <div class="drawer-footer-bar">
        <div class="drawer-footer-status">
          <span
            v-if="generateDisabledReason"
            style="color: #faad14"
            data-testid="ai-generate-disabled-reason"
          >
            {{ generateDisabledReason }}
          </span>
          <span v-else-if="drafts.length && selectedDraftKeys.length && targetModuleId == null" style="color: #faad14">
            {{ t('case.ai.save_select_module_hint') }}
          </span>
          <span v-else-if="drafts.length" class="footer-meta-text">
            已勾选 {{ selectedDraftKeys.length }} / {{ drafts.length }} 条草稿
          </span>
          <span v-else class="footer-meta-text">
            将生成「{{ currentCaseTypeLabel }}」草稿，可先预览编辑后再保存入库
          </span>
        </div>
        <a-space>
          <a-button v-if="drafts.length" @click="resetGeneration">
            {{ t('case.ai.clear_drafts') }}
          </a-button>
          <a-button
            :type="drafts.length ? 'default' : 'primary'"
            :loading="generating"
            :disabled="!canGenerate"
            @click="handleGenerate"
          >
            {{ drafts.length ? '重新生成' : t('case.ai.generate_drafts') }}
          </a-button>
          <a-button
            v-if="drafts.length"
            type="primary"
            :loading="saving"
            :disabled="!selectedDraftKeys.length || targetModuleId == null"
            @click="handleSaveSelected"
          >
            {{ t('case.ai.save_selected', { count: selectedDraftKeys.length }) }}
          </a-button>
        </a-space>
      </div>
    </template>
  </a-drawer>

  <a-modal
    v-model:open="draftEditorOpen"
    :title="t('case.ai.edit_draft_title')"
    :ok-text="t('common.save')"
    :cancel-text="t('common.cancel')"
    width="760px"
    @ok="saveDraftEditor"
  >
    <a-form layout="vertical">
      <a-form-item :label="t('common.name')" required>
        <a-input v-model:value="draftEditor.name" />
      </a-form-item>
      <a-form-item :label="t('case.detail.summary')">
        <a-input v-model:value="(draftEditor.summary as string | undefined)" />
      </a-form-item>
      <a-form-item :label="t('common.description')">
        <a-textarea v-model:value="(draftEditor.description as string | undefined)" :rows="3" />
      </a-form-item>
      <a-row :gutter="12">
        <a-col :span="8">
          <a-form-item :label="t('case.filters.priority')">
            <a-select v-model:value="draftEditor.priority" :options="priorityOptions" />
          </a-form-item>
        </a-col>
        <a-col :span="8">
          <a-form-item :label="t('case.ai.case_level')">
            <a-select v-model:value="draftEditor.case_level" :options="caseLevelOptions" />
          </a-form-item>
        </a-col>
        <a-col :span="8">
          <a-form-item :label="t('case.ai.case_type')">
            <a-select v-model:value="draftEditor.case_type" :options="caseTypeOptions" />
          </a-form-item>
        </a-col>
      </a-row>
      <a-form-item :label="t('case.detail.tags')">
        <a-select
          v-model:value="draftEditor.tags"
          mode="tags"
          :placeholder="t('case.drawer.tags_placeholder_simple')"
          style="width: 100%"
        />
      </a-form-item>
      <a-form-item :label="t('case.ai.steps_json')">
        <template #extra>
          <div style="display: flex; justify-content: flex-end; margin-top: 4px">
            <a-button size="small" type="link" style="padding: 0" @click="draftEditorStepsJson = tryFormatJson(draftEditorStepsJson)">
              <FormatPainterOutlined /> 格式化 JSON
            </a-button>
          </div>
        </template>
        <a-textarea
          v-model:value="draftEditorStepsJson"
          :rows="8"
          :placeholder="t('case.ai.steps_json_placeholder')"
        />
      </a-form-item>
    </a-form>
  </a-modal>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { FormatPainterOutlined, UploadOutlined } from '@ant-design/icons-vue'
import { tryFormatJson } from '@/utils/jsonFormat'
import { useI18n } from 'vue-i18n'
import {
  aiCaseGenerationApi,
  caseApi,
  datasetApi,
  mockRuleApi,
  projectApi,
  type AICaseDraft,
  type AICaseGenerationSource,
  type AICaseStepDraft,
  type AIEndpointSummary,
  type CaseImportResult,
  type CaseSavePayload,
  type DatasetListItem,
  type MockRuleItem,
  type ModuleTreeItem,
  type CaseLevel,
  type CasePriority,
  type CaseType,
  type SchemaSourceType,
} from '@/api'

const asDraft = (record: unknown) => record as AICaseDraft & { rowKey?: string }

type GenerationSourceType = SchemaSourceType | 'natural'

const props = defineProps<{
  open: boolean
  projectId: number | null
  moduleId: number | null
  allowedCaseTypes?: CaseType[]
  initialDatasetId?: number | null
  initialDatasetVersion?: number | null
  initialMockRuleIds?: number[]
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'saved'): void
}>()

const { t } = useI18n()

const sourceType = ref<GenerationSourceType>('openapi')
const schemaText = ref('')
const externalRefPolicy = ref<'warn' | 'reject'>('warn')
const parsing = ref(false)
const importing = ref(false)
const parsedEndpoints = ref<(AIEndpointSummary & { rowKey: string })[]>([])
const selectedEndpointKeys = ref<string[]>([])
const parseWarnings = ref<string[]>([])
const showOptionalApiSource = ref(false)
const contextCollapseKeys = ref<string[]>([])
const schemaFileInputRef = ref<HTMLInputElement | null>(null)
const requirementFileInputRef = ref<HTMLInputElement | null>(null)

const userRequirement = ref('')
const caseType = ref<CaseType>('api')
const priority = ref<CasePriority>('P2')
const caseLevel = ref<CaseLevel>('regression')
const maxCases = ref(5)
const MAX_AI_MOCK_RULES = 20
const datasetId = ref<number | undefined>(undefined)
const datasetVersion = ref<number | null>(null)
const mockRuleIds = ref<number[]>([])
const targetModuleId = ref<number | undefined>(props.moduleId ?? undefined)
const moduleTree = ref<ModuleTreeItem[]>([])
const modulesLoading = ref(false)
const availableDatasets = ref<DatasetListItem[]>([])
const availableMockRules = ref<MockRuleItem[]>([])
const contextLoading = ref(false)

const generating = ref(false)
const generateWarnings = ref<string[]>([])
const drafts = ref<AICaseDraft[]>([])
const selectedDraftKeys = ref<string[]>([])
const generationSource = ref<AICaseGenerationSource | null>(null)

const saving = ref(false)
const draftEditorOpen = ref(false)
const draftEditorIndex = ref<number | null>(null)
const draftEditorStepsJson = ref('')
const draftEditor = ref<AICaseDraft>({
  name: '',
  summary: '',
  description: '',
  case_type: 'api',
  priority: 'P2',
  case_level: 'regression',
  tags: [],
  preconditions: [],
  postconditions: [],
  steps: [],
  config: {},
})

type DraftRecordRender = { record: AICaseDraft }
type TableIndexRender = { index: number }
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

const isApiProtocolCase = computed(() => ['api', 'graphql', 'websocket', 'grpc'].includes(caseType.value))
const selectedContextCount = computed(() => (datasetId.value != null ? 1 : 0) + (isApiProtocolCase.value && mockRuleIds.value.length ? 1 : 0))

const SCENARIO_PRESETS_BY_TYPE: Record<'api' | 'web' | 'android', Array<{ id: string; label: string; prompt: string }>> = {
  api: [
    { id: 'auth', label: '登录鉴权与无权限拦截', prompt: '覆盖正常登录签发 Token、Token 过期/无效、未携带认证头访问受保护接口返回 401/403 的场景。' },
    { id: 'validation', label: '参数边界与异常入参', prompt: '覆盖必填字段缺失、非法数据类型、超长字符串、越界数值和重复提交幂等校验，验证对应 400/422 错误提示。' },
    { id: 'crud', label: '完整 CRUD 闭环', prompt: '覆盖资源创建、列表分页/筛选查询、详情校验、更新和删除，以及删除后再查询返回 404 的闭环验证。' },
  ],
  web: [
    { id: 'web_login', label: '登录态与页面跳转', prompt: '覆盖账号密码正确登录跳转到控制台首页、错误密码提示以及刷新页面保持登录态的场景。' },
    { id: 'web_form', label: '表单提交与校验提示', prompt: '覆盖表单必填校验、非法格式错误提示、提交成功后的列表回显与数据一致性断言。' },
    { id: 'web_table', label: '列表检索与分页交互', prompt: '覆盖关键字搜索过滤、条件重置、分页切换及空数据态提示验证。' },
  ],
  android: [
    { id: 'app_login', label: '冷启动登录流程', prompt: '覆盖 App 启动、隐私弹窗确认、输入账号密码登录、成功进入首页核心视图验证。' },
    { id: 'app_list', label: '列表滑动与详情返回', prompt: '覆盖首页列表上下滑动加载、点击卡片进入详情页并校验关键控件文本后返回。' },
    { id: 'app_exception', label: '弱网/退后台恢复', prompt: '覆盖操作过程中切到后台再切回前台的状态保持，以及异常提示弹框处理。' },
  ],
}

const activeScenarioPresets = computed(() => {
  if (caseType.value === 'web') return SCENARIO_PRESETS_BY_TYPE.web
  if (caseType.value === 'android') return SCENARIO_PRESETS_BY_TYPE.android
  return SCENARIO_PRESETS_BY_TYPE.api
})

function appendScenarioPreset(promptText: string) {
  const trimmed = userRequirement.value.trim()
  if (trimmed.includes(promptText)) return
  userRequirement.value = trimmed ? `${trimmed}\n${promptText}` : promptText
}

const requirementPlaceholder = computed(() => {
  if (caseType.value === 'web') {
    return '例如：测试后台管理登录与用户管理流程，包含正常登录跳转、表单必填校验、搜索列表和异常提示断言。'
  }
  if (caseType.value === 'android') {
    return '例如：测试 App 启动登录及首页核心交互，包含权限弹框处理、输入登录、列表滑动点击详情与文本断言。'
  }
  return t('case.ai.requirement_placeholder')
})

const placeholderForType = computed(() => {
  switch (sourceType.value) {
    case 'openapi':
      return t('case.ai.placeholders.openapi')
    case 'postman':
      return t('case.ai.placeholders.postman')
    case 'curl':
      return t('case.ai.placeholders.curl')
    case 'sample':
      return t('case.ai.placeholders.sample')
    case 'natural':
      return t('case.ai.requirement_placeholder')
    default:
      return ''
  }
})

const caseTypeOptions = computed<Array<{ label: string; value: CaseType }>>(() => ([
  { label: t('case.types.api'), value: 'api' },
  { label: t('case.types.graphql'), value: 'graphql' },
  { label: t('case.types.websocket'), value: 'websocket' },
  { label: t('case.types.grpc'), value: 'grpc' },
  { label: t('case.types.web'), value: 'web' },
  { label: t('case.types.android'), value: 'android' },
] as Array<{ label: string; value: CaseType }>).filter((item) => !props.allowedCaseTypes?.length || props.allowedCaseTypes.includes(item.value)))

const currentCaseTypeLabel = computed(() => caseTypeOptions.value.find((item) => item.value === caseType.value)?.label || caseType.value)
const priorityOptions = ['P0', 'P1', 'P2', 'P3'].map((v) => ({ label: v, value: v }))
const caseLevelOptions = computed(() => [
  { label: t('case.levels.smoke'), value: 'smoke' },
  { label: t('case.levels.core'), value: 'core' },
  { label: t('case.levels.regression'), value: 'regression' },
  { label: t('case.levels.extended'), value: 'extended' },
])

const datasetOptions = computed(() => availableDatasets.value.map((dataset) => ({
  label: `${dataset.name} (${dataset.row_count})`,
  value: dataset.id,
})))

const mockRuleOptions = computed(() => availableMockRules.value.map((rule) => ({
  label: `${rule.method} ${rule.path} · ${rule.name}`,
  value: rule.id,
})))

const endpointColumns = computed(() => [
  { title: t('case.ai.endpoint_columns.method'), key: 'method', dataIndex: 'method', width: 90 },
  { title: t('case.ai.endpoint_columns.path'), key: 'path', dataIndex: 'path' },
  { title: t('case.detail.summary'), key: 'summary', dataIndex: 'summary', ellipsis: true },
])

const draftColumns = computed(() => [
  { title: t('common.name'), dataIndex: 'name', key: 'name' },
  { title: t('case.detail.summary'), dataIndex: 'summary', key: 'summary', ellipsis: true },
  { title: t('case.ai.step_count'), key: 'stepCount', width: 72, customRender: ({ record }: DraftRecordRender) => record.steps?.length ?? 0 },
  { title: t('case.filters.priority'), dataIndex: 'priority', key: 'priority', width: 72 },
  { title: t('common.actions'), key: 'draftAction', width: 120 },
])

const stepColumns = computed(() => [
  { title: '#', key: 'idx', width: 50, customRender: ({ index }: TableIndexRender) => index + 1 },
  { title: t('case.ai.action'), dataIndex: 'action', key: 'action' },
  { title: t('case.detail.test_data'), dataIndex: 'test_data', key: 'test_data', ellipsis: true },
  { title: t('case.detail.expected_result'), dataIndex: 'expected_result', key: 'expected_result', ellipsis: true },
])

const draftRows = computed(() => drafts.value.map((d, i) => ({ ...d, rowKey: String(i) })))

function withStepKeys(steps: AICaseStepDraft[] | undefined) {
  return (steps ?? []).map((s, idx) => ({ ...s, _stepKey: idx }))
}

function flattenModuleOptions(
  nodes: ModuleTreeItem[],
  prefix = '',
): Array<{ label: string; value: number }> {
  const options: Array<{ label: string; value: number }> = []
  for (const node of nodes) {
    const label = prefix ? `${prefix} / ${node.name}` : node.name
    options.push({ label, value: node.id })
    if (node.children?.length) {
      options.push(...flattenModuleOptions(node.children, label))
    }
  }
  return options
}

const moduleOptions = computed(() => flattenModuleOptions(moduleTree.value))

const canGenerate = computed(() => {
  if (props.projectId == null) return false
  if (selectedEndpointKeys.value.length > 0) return true
  return userRequirement.value.trim().length > 0
})

const generateDisabledReason = computed(() => {
  if (props.projectId == null) return t('case.ai.select_project_hint')
  if (selectedEndpointKeys.value.length === 0 && userRequirement.value.trim().length === 0) {
    return t('case.ai.generate_disabled_hint')
  }
  return ''
})

function methodColor(method: string) {
  const m = method.toUpperCase()
  if (m === 'GET') return 'blue'
  if (m === 'POST') return 'green'
  if (m === 'PUT' || m === 'PATCH') return 'orange'
  if (m === 'DELETE') return 'red'
  return 'default'
}

function readLocalTextFile(file: File, onDone: (content: string) => void) {
  if (file.size > 2 * 1024 * 1024) {
    message.warning('文件大小不能超过 2MB')
    return
  }
  const reader = new FileReader()
  reader.onload = () => {
    const content = typeof reader.result === 'string' ? reader.result : ''
    onDone(content)
  }
  reader.onerror = () => message.error('读取本地文件失败')
  reader.readAsText(file, 'utf-8')
}

function triggerSchemaFileUpload() {
  schemaFileInputRef.value?.click()
}

function handleSchemaFileSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  readLocalTextFile(file, (content) => {
    schemaText.value = content
    message.success(`已读取 ${file.name}，可直接点击「解析接口」`)
  })
}

function triggerRequirementFileUpload() {
  requirementFileInputRef.value?.click()
}

function handleRequirementFileSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  readLocalTextFile(file, (content) => {
    const trimmed = content.trim()
    if (!trimmed) return
    userRequirement.value = userRequirement.value.trim() ? `${userRequirement.value.trim()}\n\n${trimmed}` : trimmed
    message.success(`已导入需求文档 ${file.name}`)
  })
}

async function handleParse() {
  if (sourceType.value === 'natural') return
  parsing.value = true
  parseWarnings.value = []
  try {
    const result = await aiCaseGenerationApi.parseSchema({
      source_type: sourceType.value,
      content: schemaText.value,
      external_ref_policy: sourceType.value === 'openapi' ? externalRefPolicy.value : 'warn',
    })
    parsedEndpoints.value = result.endpoints.map((e, i) => ({
      ...e,
      rowKey: `${e.method}:${e.path}:${i}`,
    }))
    selectedEndpointKeys.value = parsedEndpoints.value.map((e) => e.rowKey)
    parseWarnings.value = result.warnings ?? []
    if (parsedEndpoints.value.length === 0) {
      message.warning(t('case.ai.msg.no_endpoints'))
    } else {
      message.success(t('case.ai.msg.parsed', { count: parsedEndpoints.value.length }))
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.ai.msg.parse_failed')))
  } finally {
    parsing.value = false
  }
}

function clearParsed() {
  parsedEndpoints.value = []
  selectedEndpointKeys.value = []
  parseWarnings.value = []
}

function endpointToCaseConfig(endpoint: AIEndpointSummary) {
  const base = (endpoint.base_url ?? '').replace(/\/$/, '')
  const path = endpoint.path.startsWith('/') ? endpoint.path : `/${endpoint.path}`
  const url = `${base}${path}`.replace(/\{([^}]+)\}/g, '{{\$1}}')
  const headers: Record<string, string> = {}
  const params: Record<string, string> = {}
  for (const parameter of endpoint.parameters ?? []) {
    const value = parameter.example == null ? `{{${parameter.name}}}` : String(parameter.example)
    if (parameter.location === 'header') headers[parameter.name] = value
    if (parameter.location === 'query') params[parameter.name] = value
  }
  const body = endpoint.request_body_example
  const bodyType = body == null ? 'none' : typeof body === 'object' ? 'json' : 'raw'
  const expectedStatus = endpoint.response_status ?? 200
  return {
    steps: [{
      name: endpoint.summary || `${endpoint.method} ${endpoint.path}`,
      url,
      method: endpoint.method.toUpperCase(),
      headers,
      params,
      body_type: bodyType,
      body: body ?? null,
      assertions: [{ target: 'status_code', operator: 'eq', expected: String(expectedStatus) }],
      extractions: [],
    }],
  }
}

async function importWithPreview(payloads: CaseSavePayload[]): Promise<CaseImportResult | null> {
  if (props.projectId == null) {
    message.warning(t('case.ai.msg.select_project_module'))
    return null
  }
  const preview = await caseApi.previewImport(props.projectId, payloads)
  if (preview.errors.length) {
    message.error(preview.errors.slice(0, 3).join(t('case.ai.list_separator')))
    return null
  }

  let policy: 'fail' | 'skip' = 'fail'
  if (preview.conflicts.length) {
    const conflictNames = preview.conflicts
      .slice(0, 5)
      .map((item) => item.name)
      .join(t('case.ai.list_separator'))
    const confirmed = await new Promise<boolean>((resolve) => {
      Modal.confirm({
        title: t('case.ai.msg.import_conflict_title', { count: preview.conflicts.length }),
        content: t('case.ai.msg.import_conflict_content', {
          names: conflictNames,
          more: preview.conflicts.length > 5 ? t('case.ai.msg.import_conflict_more') : '',
        }),
        okText: t('case.ai.msg.import_conflict_confirm'),
        cancelText: t('common.cancel'),
        onOk: () => resolve(true),
        onCancel: () => resolve(false),
      })
    })
    if (!confirmed) return null
    policy = 'skip'
  }
  return caseApi.importCases(props.projectId, payloads, policy)
}

async function handleImportSelected() {
  if (targetModuleId.value == null) {
    message.warning(t('case.ai.msg.no_module'))
    return
  }
  const importModuleId = targetModuleId.value
  const selected = new Set(selectedEndpointKeys.value)
  const targets = parsedEndpoints.value.filter((endpoint) => selected.has(endpoint.rowKey))
  if (!targets.length) return
  importing.value = true
  try {
    const result = await importWithPreview(targets.map((endpoint) => ({
      name: endpoint.summary || `${endpoint.method} ${endpoint.path}`,
      description: endpoint.description ?? undefined,
      case_type: 'api',
      module_id: importModuleId,
      priority: priority.value,
      case_level: caseLevel.value,
      tags: [...new Set(['imported', sourceType.value])],
      config: endpointToCaseConfig(endpoint),
      steps: [{
        action: `发送 ${endpoint.method.toUpperCase()} ${endpoint.path}`,
        expected_result: `返回 ${endpoint.response_status ?? 200} 状态码`,
        is_key_step: true,
      }],
    })))
    if (!result) return
    if (result.skipped_count) {
      message.warning(t('case.ai.msg.import_done_with_skips', { imported: result.imported, skipped: result.skipped_count }))
    } else {
      message.success(t('case.ai.msg.import_success', { count: result.imported }))
    }
    if (result.imported) emit('saved')
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.ai.msg.import_failed')))
  } finally {
    importing.value = false
  }
}

function resetGeneration() {
  drafts.value = []
  selectedDraftKeys.value = []
  generateWarnings.value = []
  generationSource.value = null
  externalRefPolicy.value = 'warn'
}

function removeDraftByRowKey(rowKey?: string) {
  const index = Number(rowKey)
  if (!Number.isInteger(index) || index < 0 || index >= drafts.value.length) return
  const selectedSet = new Set(selectedDraftKeys.value)
  drafts.value = drafts.value.filter((_, idx) => idx !== index)
  const nextSelected: string[] = []
  let nextIdx = 0
  for (let oldIdx = 0; oldIdx <= drafts.value.length; oldIdx++) {
    if (oldIdx === index) continue
    if (selectedSet.has(String(oldIdx))) {
      nextSelected.push(String(nextIdx))
    }
    nextIdx += 1
  }
  selectedDraftKeys.value = nextSelected
}

function cloneDraft(draft: AICaseDraft): AICaseDraft {
  return {
    ...draft,
    tags: [...(draft.tags ?? [])],
    preconditions: [...(draft.preconditions ?? [])],
    postconditions: [...(draft.postconditions ?? [])],
    steps: (draft.steps ?? []).map((step) => ({ ...step })),
    config: { ...(draft.config ?? {}) },
  }
}

function openDraftEditor(record: AICaseDraft & { rowKey?: string }) {
  const index = Number(record.rowKey)
  if (!Number.isInteger(index) || !drafts.value[index]) return
  draftEditorIndex.value = index
  draftEditor.value = cloneDraft(drafts.value[index])
  draftEditorStepsJson.value = JSON.stringify(draftEditor.value.steps ?? [], null, 2)
  draftEditorOpen.value = true
}

function normalizeDraftSteps(raw: unknown): AICaseStepDraft[] {
  if (!Array.isArray(raw)) throw new Error(t('case.ai.msg.steps_json_array_required'))
  return raw.map((item) => {
    if (!item || typeof item !== 'object') {
      throw new Error(t('case.ai.msg.steps_json_object_required'))
    }
    const step = item as Partial<AICaseStepDraft>
    const action = String(step.action ?? '').trim()
    if (!action) throw new Error(t('case.ai.msg.steps_json_action_required'))
    return {
      action,
      test_data: step.test_data ?? null,
      expected_result: step.expected_result ?? null,
      is_key_step: Boolean(step.is_key_step),
      remarks: step.remarks ?? null,
    }
  })
}

function saveDraftEditor() {
  if (draftEditorIndex.value == null) return
  const name = draftEditor.value.name.trim()
  if (!name) {
    message.warning(t('case.ai.msg.name_required'))
    return
  }
  let steps: AICaseStepDraft[]
  try {
    steps = normalizeDraftSteps(JSON.parse(draftEditorStepsJson.value || '[]'))
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.ai.msg.steps_json_invalid')))
    return
  }
  drafts.value[draftEditorIndex.value] = {
    ...cloneDraft(draftEditor.value),
    name,
    steps,
  }
  draftEditorOpen.value = false
  message.success(t('common.saved'))
}

async function handleGenerate() {
  if (props.projectId == null) {
    message.warning(t('case.ai.select_project_hint'))
    return
  }
  generating.value = true
  resetGeneration()
  try {
    const selectedSet = new Set(selectedEndpointKeys.value)
    const selectedEndpoints = parsedEndpoints.value
      .filter((e) => selectedSet.has(e.rowKey))
      .map(({ rowKey: _rowKey, ...rest }) => rest)
    const result = await aiCaseGenerationApi.generate({
      project_id: props.projectId,
      module_id: targetModuleId.value ?? null,
      endpoints: selectedEndpoints,
      user_requirement: userRequirement.value,
      case_type: caseType.value,
      priority: priority.value,
      case_level: caseLevel.value,
      max_cases: maxCases.value,
      dataset_id: datasetId.value ?? null,
      dataset_version: datasetVersion.value,
      mock_rule_ids: isApiProtocolCase.value ? mockRuleIds.value : [],
    })
    drafts.value = result.drafts ?? []
    selectedDraftKeys.value = drafts.value.map((_, i) => String(i))
    generationSource.value = result.source ?? null
    generateWarnings.value = result.warnings ?? []
    if (!drafts.value.length) {
      message.warning(t('case.ai.msg.no_drafts'))
    } else {
      message.success(t('case.ai.msg.generated', { count: drafts.value.length }))
    }
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.ai.msg.generate_failed')))
  } finally {
    generating.value = false
  }
}

async function handleSaveSelected() {
  if (targetModuleId.value == null) {
    message.warning(t('case.ai.msg.no_module'))
    return
  }
  const saveModuleId = targetModuleId.value
  const selectedSet = new Set(selectedDraftKeys.value)
  const targets = drafts.value.filter((_, i) => selectedSet.has(String(i)))
  if (!targets.length) return

  saving.value = true
  try {
    const result = await importWithPreview(targets.map((draft) => {
      const boundDatasetId = draft.dataset_id ?? datasetId.value ?? null
      const boundDatasetVersion = draft.dataset_version ?? datasetVersion.value
      return {
        name: draft.name,
        description: draft.description ?? undefined,
        summary: draft.summary ?? undefined,
        case_type: draft.case_type,
        module_id: saveModuleId,
        dataset_id: boundDatasetId,
        dataset_version: boundDatasetVersion,
        tags: draft.tags ?? [],
        preconditions: draft.preconditions ?? [],
        postconditions: draft.postconditions ?? [],
        priority: draft.priority,
        case_level: draft.case_level,
        steps: (draft.steps ?? []).map((s) => ({
          action: s.action,
          test_data: s.test_data ?? null,
          expected_result: s.expected_result ?? null,
          is_key_step: !!s.is_key_step,
          remarks: s.remarks ?? null,
        })),
        config: {
          ...(draft.config ?? {}),
          _ai_generated: true,
          _ai_source: {
            ...(generationSource.value ?? {}),
            dataset_id: boundDatasetId,
            dataset_version: boundDatasetVersion,
            mock_rule_ids: isApiProtocolCase.value ? [...new Set(mockRuleIds.value)] : [],
          },
        },
      }
    }))
    if (!result) return
    if (result.skipped_count) {
      message.warning(t('case.ai.msg.import_done_with_skips', { imported: result.imported, skipped: result.skipped_count }))
    } else {
      message.success(t('case.ai.msg.save_success', { count: result.imported }))
    }
    if (result.imported) emit('saved')
    if (result.imported && !result.skipped_count) emit('close')
  } catch (e: unknown) {
    message.error(errorMessage(e, t('case.ai.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function loadModulesForDrawer() {
  if (props.projectId == null || typeof projectApi?.getModules !== 'function') {
    moduleTree.value = []
    return
  }
  modulesLoading.value = true
  try {
    moduleTree.value = await projectApi.getModules(props.projectId)
    const options = moduleOptions.value
    if (options.length > 0 && (targetModuleId.value == null || !options.some((item) => item.value === targetModuleId.value))) {
      targetModuleId.value = options[0].value
    }
  } catch {
    moduleTree.value = []
  } finally {
    modulesLoading.value = false
  }
}

async function loadGenerationContext() {
  if (props.projectId == null) return
  contextLoading.value = true
  try {
    const [datasets, mockRules] = await Promise.all([
      datasetApi.list(props.projectId),
      mockRuleApi.list({ project_id: props.projectId }),
    ])
    availableDatasets.value = datasets
    availableMockRules.value = mockRules
  } catch (error: unknown) {
    availableDatasets.value = []
    availableMockRules.value = []
    message.error(errorMessage(error, t('case.ai.context_load_failed')))
  } finally {
    contextLoading.value = false
  }
}

async function handleDatasetChange(value: unknown) {
  datasetVersion.value = null
  const datasetIdValue = typeof value === 'number' ? value : null
  if (datasetIdValue == null) return
  try {
    const versions = await datasetApi.listVersions(datasetIdValue)
    datasetVersion.value = versions[0]?.version ?? null
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.ai.context_load_failed')))
  }
}

function handleMockRuleChange(value: unknown) {
  const ids = Array.isArray(value)
    ? [...new Set(value.map((item) => Number(item)).filter((item) => Number.isInteger(item) && item > 0))]
    : []
  if (ids.length > MAX_AI_MOCK_RULES) {
    mockRuleIds.value = ids.slice(0, MAX_AI_MOCK_RULES)
    message.warning(t('case.ai.mock_rules_max', { count: MAX_AI_MOCK_RULES }))
    return
  }
  mockRuleIds.value = ids
}

watch(
  caseType,
  (nextType) => {
    if (nextType === 'web' || nextType === 'android') {
      sourceType.value = 'natural'
      showOptionalApiSource.value = false
    } else if (!['api', 'graphql', 'websocket', 'grpc'].includes(nextType)) {
      sourceType.value = 'natural'
    }
  },
)

watch(
  sourceType,
  (value) => {
    if (value === 'natural') {
      clearParsed()
      parseWarnings.value = []
      return
    }
    resetGeneration()
  },
)

watch(
  caseTypeOptions,
  (options) => {
    if (options.length && !options.some((item) => item.value === caseType.value)) {
      caseType.value = options[0].value
    }
  },
  { immediate: true },
)

watch(
  () => props.moduleId,
  (value) => {
    if (value != null) {
      targetModuleId.value = value
    }
  },
)

watch(
  () => props.open,
  (val) => {
    if (val) {
      targetModuleId.value = props.moduleId ?? undefined
      datasetId.value = props.initialDatasetId ?? undefined
      datasetVersion.value = props.initialDatasetVersion ?? null
      mockRuleIds.value = [...(props.initialMockRuleIds ?? [])]
      showOptionalApiSource.value = false
      void loadModulesForDrawer()
      void loadGenerationContext()
      if (datasetId.value != null && datasetVersion.value == null) {
        void handleDatasetChange(datasetId.value)
      }
    } else {
      schemaText.value = ''
      externalRefPolicy.value = 'warn'
      parsedEndpoints.value = []
      selectedEndpointKeys.value = []
      parseWarnings.value = []
      showOptionalApiSource.value = false
      contextCollapseKeys.value = []
      userRequirement.value = ''
      targetModuleId.value = props.moduleId ?? undefined
      moduleTree.value = []
      datasetId.value = undefined
      datasetVersion.value = null
      mockRuleIds.value = []
      availableDatasets.value = []
      availableMockRules.value = []
      resetGeneration()
    }
  },
  { immediate: true },
)

watch(
  () => props.projectId,
  (value, previous) => {
    if (props.open && value !== previous) {
      targetModuleId.value = undefined
      moduleTree.value = []
      datasetId.value = undefined
      datasetVersion.value = null
      mockRuleIds.value = []
      void loadModulesForDrawer()
      void loadGenerationContext()
    }
  },
)
</script>

<style scoped>
.ai-section-card {
  margin-bottom: 14px;
}

.source-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}

.source-toolbar-left,
.source-toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.toolbar-inline-label {
  font-size: 12px;
  color: var(--c-text-secondary, #666);
}

.generation-context-hint {
  margin-top: 6px;
  color: var(--c-text-tertiary, #888);
  font-size: 12px;
  line-height: 1.4;
}

.parsed-endpoints-box {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--c-border, #e5e7eb);
}

.parsed-endpoints-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--c-text-secondary, #666);
}

.scenario-chips-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}

.chips-label {
  font-size: 12px;
  color: var(--c-text-secondary, #666);
}

.scenario-chip-btn {
  border-radius: 12px;
  font-size: 12px;
}

.advanced-context-collapse {
  margin-top: 8px;
}

.advanced-context-collapse :deep(.ant-collapse-header) {
  padding: 6px 0 !important;
}

.collapse-header-text {
  font-size: 12px;
  color: var(--c-text-secondary, #666);
}

.drawer-footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
}

.drawer-footer-status {
  font-size: 12px;
}

.footer-meta-text {
  color: var(--c-text-tertiary, #888);
}
</style>
