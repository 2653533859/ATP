<template>
  <div class="case-detail-page">
    <a-card class="header-card" :bordered="false">
      <div class="page-header">
        <div class="page-header-main">
          <div class="page-header-eyebrow">{{ t('case.detail.title') }}</div>
          <div class="page-header-title-row">
            <h2 class="case-detail-title" :title="detailTitle">{{ detailTitle }}</h2>
            <a-space v-if="caseDetail" wrap size="small">
              <a-tag :color="statusColor(caseDetail.status)">{{ statusLabel(caseDetail.status) }}</a-tag>
              <a-tag :color="reviewStatusColor(caseDetail.review_status)">{{ reviewStatusLabel(caseDetail.review_status) }}</a-tag>
              <a-tooltip :title="stabilityHint">
                <a-tag :color="stabilityTagColor" data-test="case-stability-tag">{{ stabilityTagLabel }}</a-tag>
              </a-tooltip>
              <a-tag :color="caseTypeColor(caseDetail.case_type)">{{ caseTypeLabel(caseDetail.case_type) }}</a-tag>
              <a-tag v-if="caseDetail.ai_generated" color="purple">{{ t('case.detail.ai_generated') }}</a-tag>
              <a-tag v-if="caseDetail.script_status" :color="scriptStatusColor(caseDetail.script_status)">{{ scriptStatusLabel(caseDetail.script_status) }}</a-tag>
              <a-tag v-if="caseDetail.automation_status" :color="automationStatusColor(caseDetail.automation_status)">{{ automationStatusLabel(caseDetail.automation_status) }}</a-tag>
            </a-space>
          </div>
          <p class="page-header-code">{{ detailCode }}</p>
          <p class="page-header-description">{{ detailDescription }}</p>
        </div>

        <div class="page-header-actions">
          <a-space wrap>
            <a-button @click="goBack">{{ t('case.detail.back') }}</a-button>
            <a-button @click="loadCase">{{ t('common.refresh') }}</a-button>
            <a-button v-if="canModify && caseDetail" data-test="case-detail-edit-btn" @click="openEditDrawer">{{ t('case.actions.edit') }}</a-button>
            <a-button :loading="copying" :disabled="!canModify" @click="handleCopy">{{ t('case.actions.copy') }}</a-button>
            <a-button :disabled="!caseDetail" @click="openHistory">{{ t('case.actions.history') }}</a-button>
            <a-button v-if="canSubmitReview" @click="handleWorkflow('submitReview')">{{ t('case.actions.submit_review') }}</a-button>
            <a-button v-if="canApprove" type="primary" ghost @click="handleWorkflow('approve')">{{ t('case.actions.approve') }}</a-button>
            <a-button v-if="canReject" danger @click="handleWorkflow('reject')">{{ t('case.actions.reject') }}</a-button>
            <a-dropdown v-if="canDeprecate || canReactivate">
              <a-button>
                {{ t('common.more') }} <DownOutlined />
              </a-button>
              <template #overlay>
                <a-menu>
                  <a-menu-item v-if="canDeprecate" danger @click="handleWorkflow('deprecate')">
                    {{ t('case.actions.deprecate') }}
                  </a-menu-item>
                  <a-menu-item v-if="canReactivate" @click="handleWorkflow('reactivate')">
                    {{ t('case.actions.reactivate') }}
                  </a-menu-item>
                </a-menu>
              </template>
            </a-dropdown>
            <a-tooltip :title="caseDetail?.is_ready_for_execution ? t('case.detail.run_tooltip') : t('case.detail.run_disabled_tooltip')">
              <a-button type="primary" :disabled="!canModify || !caseDetail?.is_ready_for_execution" @click="openRunModal">
                {{ t('case.actions.run') }}
              </a-button>
            </a-tooltip>
          </a-space>
        </div>
      </div>
    </a-card>

    <a-spin :spinning="loading">
      <template v-if="caseDetail">
        <div class="summary-grid">
          <a-card class="summary-card" :bordered="false">
            <div class="summary-label">{{ t('common.project') }}</div>
            <div class="summary-value">{{ projectName }}</div>
            <div class="summary-hint">{{ t('case.detail.current_project') }}</div>
          </a-card>

          <a-card class="summary-card" :bordered="false">
            <div class="summary-label">{{ t('common.module') }}</div>
            <div class="summary-value">{{ moduleName }}</div>
            <div class="summary-hint">{{ t('case.detail.current_module') }}</div>
          </a-card>

          <a-card class="summary-card" :bordered="false">
            <div class="summary-label">{{ t('case.filters.review_status') }}</div>
            <div class="summary-value">
              <a-tag :color="reviewStatusColor(caseDetail.review_status)">{{ reviewStatusLabel(caseDetail.review_status) }}</a-tag>
            </div>
            <div class="summary-hint">{{ t('case.detail.reviewed_at', { time: formatDateTime(caseDetail.reviewed_at) }) }}</div>
          </a-card>

          <a-card class="summary-card" :bordered="false">
            <div class="summary-label">{{ t('case.detail.execution_status') }}</div>
            <div class="summary-value">
              <a-space wrap size="small">
                <a-tooltip :title="stabilityHint">
                  <a-tag :color="stabilityTagColor" data-test="stability-summary-tag">{{ stabilityTagLabel }}</a-tag>
                </a-tooltip>
                <a-tag :color="executionStatusColor">{{ executionStatusLabel }}</a-tag>
              </a-space>
            </div>
            <div class="summary-hint">{{ stabilityHint }}</div>
            <div v-if="!caseDetail.is_ready_for_execution" class="summary-hint">{{ executionStatusHint }}</div>
          </a-card>
        </div>

        <a-row :gutter="[16, 16]" class="detail-grid">
          <a-col :xs="24" :xl="16">
            <a-card class="detail-card" :title="t('case.detail.basic_info')" :bordered="false">
              <a-descriptions bordered size="small" :column="2">
                <a-descriptions-item :label="t('case.detail.code')">{{ caseDetail.case_code }}</a-descriptions-item>
                <a-descriptions-item :label="t('common.type')">
                  <a-tag :color="caseTypeColor(caseDetail.case_type)">{{ caseTypeLabel(caseDetail.case_type) }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('common.project')">{{ projectName }}</a-descriptions-item>
                <a-descriptions-item :label="t('common.module')">{{ moduleName }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.filters.priority')">
                  <a-tag :color="priorityColor(caseDetail.priority)">{{ caseDetail.priority }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.filters.level')">{{ caseLevelLabel(caseDetail.case_level) }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.columns.lifecycle')">
                  <a-tag :color="statusColor(caseDetail.status)">{{ statusLabel(caseDetail.status) }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.filters.review_status')">
                  <a-tag :color="reviewStatusColor(caseDetail.review_status)">{{ reviewStatusLabel(caseDetail.review_status) }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.filters.automation_status')">
                  <a-tag :color="automationStatusColor(caseDetail.automation_status)">{{ automationStatusLabel(caseDetail.automation_status) }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.script_status')">
                  <a-tag :color="scriptStatusColor(caseDetail.script_status)">{{ scriptStatusLabel(caseDetail.script_status) }}</a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.executable')">
                  <a-tag :color="caseDetail.is_ready_for_execution ? 'success' : 'default'">
                    {{ caseDetail.is_ready_for_execution ? t('common.yes') : t('common.no') }}
                  </a-tag>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.stability')" :span="2">
                  <a-space wrap size="small">
                    <a-tag :color="stabilityTagColor" data-test="basic-stability-tag">{{ stabilityTagLabel }}</a-tag>
                    <span class="stability-detail-hint">{{ stabilityHint }}</span>
                  </a-space>
                </a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.summary')" :span="2">{{ caseDetail.summary || '-' }}</a-descriptions-item>
                <a-descriptions-item :label="t('common.description')" :span="2">{{ caseDetail.description || '-' }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.tags')" :span="2">
                  <a-space wrap>
                    <a-tag v-for="tag in caseDetail.tags" :key="tag" color="blue">{{ tag }}</a-tag>
                    <span v-if="!caseDetail.tags.length">-</span>
                  </a-space>
                </a-descriptions-item>
                <a-descriptions-item v-if="aiSourceSummary" :label="t('case.detail.ai_source')" :span="2">
                  {{ aiSourceSummary }}
                </a-descriptions-item>
                <a-descriptions-item :label="t('common.created_at')">{{ formatDateTime(caseDetail.created_at) }}</a-descriptions-item>
                <a-descriptions-item :label="t('common.updated_at')">{{ formatDateTime(caseDetail.updated_at) }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.creator_id')">{{ caseDetail.creator_id }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.owner_id')">{{ caseDetail.owner_id ?? '-' }}</a-descriptions-item>
              </a-descriptions>
            </a-card>
          </a-col>

          <a-col :xs="24" :xl="8">
            <a-card class="detail-card" :title="t('case.detail.review_info')" :bordered="false">
              <a-descriptions bordered size="small" :column="1">
                <a-descriptions-item :label="t('case.detail.submitted_at')">{{ formatDateTime(caseDetail.submitted_at) }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.review_time')">{{ formatDateTime(caseDetail.reviewed_at) }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.reviewer')">{{ caseDetail.reviewed_by ?? '-' }}</a-descriptions-item>
                <a-descriptions-item :label="t('case.detail.remarks')">{{ caseDetail.review_comment || '-' }}</a-descriptions-item>
              </a-descriptions>
            </a-card>
          </a-col>

          <a-col :xs="24" :xl="12">
            <a-card class="detail-card detail-card--compact" :title="t('case.detail.preconditions')" :bordered="false">
              <template v-if="caseDetail.preconditions.length">
                <div class="condition-tags">
                  <a-tag v-for="item in caseDetail.preconditions" :key="item">{{ item }}</a-tag>
                </div>
              </template>
              <a-empty v-else :description="t('case.detail.no_preconditions')" :image="Empty.PRESENTED_IMAGE_SIMPLE" />
            </a-card>
          </a-col>

          <a-col :xs="24" :xl="12">
            <a-card class="detail-card detail-card--compact" :title="t('case.detail.postconditions')" :bordered="false">
              <template v-if="caseDetail.postconditions.length">
                <div class="condition-tags">
                  <a-tag v-for="item in caseDetail.postconditions" :key="item">{{ item }}</a-tag>
                </div>
              </template>
              <a-empty v-else :description="t('case.detail.no_postconditions')" :image="Empty.PRESENTED_IMAGE_SIMPLE" />
            </a-card>
          </a-col>

          <!-- API 自动化场景步骤流水线 -->
          <a-col v-if="apiScenarioSteps.length" :span="24">
            <a-card class="detail-card table-card" :title="`自动化场景执行流 (${apiScenarioSteps.length} 步骤)`" :bordered="false">
              <div class="api-steps-flow">
                <div v-for="(step, idx) in apiScenarioSteps" :key="idx" class="api-step-row">
                  <div class="step-badge-col">
                    <span class="step-num-pill">Step {{ idx + 1 }}</span>
                    <span class="method-tag" :class="`method-${String(step.method || 'GET').toUpperCase()}`">
                      {{ String(step.method || 'GET').toUpperCase() }}
                    </span>
                  </div>
                  <div class="step-info-col">
                    <div class="step-name" :title="String(step.name || `步骤 ${idx + 1}`)">
                      <strong>{{ String(step.name || `步骤 ${idx + 1}`) }}</strong>
                    </div>
                    <code class="step-url" :title="String(step.url || step.endpoint || '—')">{{ String(step.url || step.endpoint || '—') }}</code>
                  </div>
                  <div class="step-meta-col">
                    <a-tag v-if="Array.isArray(step.depends_on) && step.depends_on.length" color="orange">
                      依赖: {{ step.depends_on.map((d: unknown) => `Step ${Number(d) + 1}`).join(', ') }}
                    </a-tag>
                    <a-tag v-for="ext in (Array.isArray(step.extractions) ? step.extractions : [])" :key="String(ext.variable)" color="green">
                      导出: {{ String(ext.variable) }}
                    </a-tag>
                    <a-tag v-if="Array.isArray(step.assertions) && step.assertions.length" color="blue">
                      {{ step.assertions.length }} 条断言
                    </a-tag>
                  </div>
                </div>
              </div>
            </a-card>
          </a-col>

          <a-col v-else :span="24">
            <a-card class="detail-card table-card" :title="t('case.detail.standard_steps')" :bordered="false">
              <a-table
                v-if="caseDetail.steps.length"
                :columns="stepColumns"
                :data-source="caseDetail.steps"
                row-key="id"
                size="small"
                :pagination="false"
                :scroll="{ x: 1000 }"
                :locale="{ emptyText: t('common.no_data') }"
              >
                <template #bodyCell="{ column, record }">
                  <template v-if="column.key === 'is_key_step'">
                    <a-tag :color="record.is_key_step ? 'red' : 'default'">
                      {{ record.is_key_step ? t('case.detail.key_step') : t('case.detail.normal_step') }}
                    </a-tag>
                  </template>
                </template>
              </a-table>
              <a-empty
                v-else
                :description="t('case.detail.no_standard_steps')"
                :image="Empty.PRESENTED_IMAGE_SIMPLE"
              />
            </a-card>
          </a-col>

          <a-col :span="24">
            <a-card class="detail-card" :title="t('case.detail.execution_config')" :bordered="false">
              <pre class="config-block">{{ prettyConfig }}</pre>
            </a-card>
          </a-col>
        </a-row>
      </template>

      <a-card v-else class="detail-card empty-card" :bordered="false">
        <a-empty :description="t('case.detail.not_found')" />
      </a-card>
    </a-spin>

    <a-modal
      v-model:open="runModalOpen"
      :title="t('case.run_modal_title')"
      :ok-text="t('case.actions.run')"
      :cancel-text="t('common.cancel')"
      :confirm-loading="runConfirming"
      @ok="confirmRun"
    >
      <p class="run-tip">{{ t('case.run_modal_tip') }}</p>
      <a-select
        v-model:value="(runEnvId as number | undefined)"
        :placeholder="t('case.no_environment')"
        allow-clear
        style="width: 100%"
        :options="runEnvOptions"
        :loading="runEnvLoading"
      />
    </a-modal>

    <CaseHistoryDrawer
      :open="historyOpen"
      :case-id="caseId"
      :can-modify="canModify"
      @close="historyOpen = false"
      @rolled="handleRolled"
    />

    <CaseFormDrawer
      v-if="editFormOpen !== undefined"
      :open="editFormOpen"
      :module-id="caseDetail?.module_id ?? null"
      :project-id="resolvedProjectId ?? null"
      :edit-case="caseDetail"
      @close="editFormOpen = false"
      @saved="handleEdited"
    />

    <WebCaseDrawer
      v-if="webEditOpen !== undefined"
      :open="webEditOpen"
      :module-id="caseDetail?.module_id ?? null"
      :project-id="resolvedProjectId ?? null"
      :edit-case="caseDetail"
      @close="webEditOpen = false"
      @saved="handleEdited"
    />

    <AndroidCaseDrawer
      v-if="androidEditOpen !== undefined"
      :open="androidEditOpen"
      :module-id="caseDetail?.module_id ?? null"
      :project-id="resolvedProjectId ?? null"
      :edit-case="caseDetail"
      @close="androidEditOpen = false"
      @saved="handleEdited"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Empty, message, Modal } from 'ant-design-vue'
import { DownOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { caseApi, environmentApi, projectApi } from '@/api'
import type {
  AutomationStatus,
  CaseDetailItem,
  CaseLevel,
  CasePriority,
  CaseStatus,
  CaseType,
  ModuleTreeItem,
  ProjectItem,
  ReviewStatus,
} from '@/api'
import CaseHistoryDrawer from '@/views/case/CaseHistoryDrawer.vue'
import { useAuthStore } from '@/stores/auth'
import { buildEnvironmentOptions, buildRunDetailLocation, buildRunPayload } from '@/utils/caseExecution'
import { flakyTooltipParams } from '@/utils/caseList'
import { canEditProjectByRole } from '@/utils/permissions'

function asyncDrawerComponent<T extends ReturnType<typeof defineAsyncComponent>>(
  loader: () => Promise<unknown>,
  openRef: () => Ref<boolean | undefined>,
) {
  let loaded = false
  return defineAsyncComponent({
    loader: async () => {
      const mod = await loader()
      loaded = true
      return mod as never
    },
    suspensible: false,
    onError(error, retry, fail) {
      if (!loaded && openRef().value) {
        openRef().value = false
      }
      if (error) {
        fail()
      } else {
        retry()
      }
    },
  }) as unknown as T
}

const CaseFormDrawer = asyncDrawerComponent(() => import('@/components/common/CaseFormDrawer.vue'), () => editFormOpen)
const WebCaseDrawer = asyncDrawerComponent(() => import('@/views/case/WebCaseDrawer.vue'), () => webEditOpen)
const AndroidCaseDrawer = asyncDrawerComponent(() => import('@/views/case/AndroidCaseDrawer.vue'), () => androidEditOpen)

type WorkflowAction = 'submitReview' | 'approve' | 'reject' | 'deprecate' | 'reactivate'
type ErrorLike = {
  message?: unknown
  response?: {
    data?: {
      detail?: unknown
    }
  }
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { t } = useI18n()

const loading = ref(false)
const copying = ref(false)
const caseDetail = ref<CaseDetailItem | null>(null)
const projects = ref<ProjectItem[]>([])
const moduleNameMap = ref<Record<number, string>>({})
const historyOpen = ref(false)
const editFormOpen = ref<boolean>()
const webEditOpen = ref<boolean>()
const androidEditOpen = ref<boolean>()
const isAnyEditDrawerOpen = computed(() => Boolean(editFormOpen.value || webEditOpen.value || androidEditOpen.value))
const runModalOpen = ref(false)
const runEnvId = ref<number | null>(null)
const runEnvOptions = ref<Array<{ label: string; value: number }>>([])
const runEnvLoading = ref(false)
const runConfirming = ref(false)

const stepColumns = computed(() => [
  { title: '#', dataIndex: 'step_no', key: 'step_no', width: 70 },
  { title: t('case.detail.step_action'), dataIndex: 'action', key: 'action', width: 220 },
  { title: t('case.detail.test_data'), dataIndex: 'test_data', key: 'test_data', width: 220 },
  { title: t('case.detail.expected_result'), dataIndex: 'expected_result', key: 'expected_result', width: 260 },
  { title: t('common.type'), key: 'is_key_step', width: 100 },
  { title: t('case.detail.remarks'), dataIndex: 'remarks', key: 'remarks', width: 180 },
])

const caseId = computed(() => parsePositiveInt(route.params.caseId))
const projectQueryId = computed(() => parsePositiveInt(route.query.project_id))
const resolvedProjectId = computed(() => (caseDetail.value as { project_id?: number | null } | null)?.project_id ?? projectQueryId.value)
const currentProject = computed(() => projects.value.find((item) => item.id === resolvedProjectId.value))
const canModify = computed(() => canEditProjectByRole(auth.user?.role, currentProject.value?.current_user_role))
const moduleQueryId = computed(() => parsePositiveInt(route.query.module_id))
const backQuery = computed<Record<string, string>>(() => {
  const query: Record<string, string> = {}
  if (projectQueryId.value) {
    query.project_id = String(projectQueryId.value)
  }
  if (moduleQueryId.value) {
    query.module_id = String(moduleQueryId.value)
  }
  return query
})

const projectName = computed(() => {
  if (!resolvedProjectId.value) {
    return '-'
  }
  return currentProject.value?.name ?? t('case.project_fallback', { id: resolvedProjectId.value })
})

const moduleName = computed(() => {
  if (!caseDetail.value) {
    return '-'
  }
  return moduleNameMap.value[caseDetail.value.module_id] ?? t('case.module_fallback', { id: caseDetail.value.module_id })
})

const detailTitle = computed(() => caseDetail.value?.name || t('case.detail.title'))
const detailCode = computed(() => caseDetail.value?.case_code || t('case.detail.case_fallback', { id: caseId.value ?? '-' }))
const detailDescription = computed(() => {
  const parts: string[] = []
  if (projectName.value !== '-') {
    parts.push(t('case.detail.project_part', { name: projectName.value }))
  }
  if (moduleName.value !== '-') {
    parts.push(t('case.detail.module_part', { name: moduleName.value }))
  }
  if (caseDetail.value?.summary) {
    parts.push(caseDetail.value.summary)
  }
  return parts.length ? parts.join(' | ' ) : t('case.detail.default_description')
})
const executionStatusLabel = computed(() => caseDetail.value?.is_ready_for_execution ? t('case.detail.executable_yes') : t('case.detail.executable_no'))
const executionStatusColor = computed(() => caseDetail.value?.is_ready_for_execution ? 'success' : 'warning')
const executionStatusHint = computed(() => caseDetail.value?.is_ready_for_execution
  ? t('case.detail.execution_ready_hint')
  : t('case.detail.run_disabled_tooltip')
)
const flakyStats = computed(() => caseDetail.value?.flaky_stats)
const hasRunHistory = computed(() => Boolean(flakyStats.value && flakyStats.value.total_runs > 0))
const stabilityState = computed<'unexecuted' | 'flaky' | 'stable'>(() => {
  if (!hasRunHistory.value) return 'unexecuted'
  return flakyStats.value?.is_flaky ? 'flaky' : 'stable'
})
const stabilityTagColor = computed(() => ({
  unexecuted: 'default',
  flaky: 'error',
  stable: 'success',
}[stabilityState.value]))
const stabilityTagLabel = computed(() => ({
  unexecuted: t('case.flaky.no_runs'),
  flaky: t('case.flaky.flaky'),
  stable: t('case.flaky.stable'),
}[stabilityState.value]))
const stabilityHint = computed(() => {
  const params = flakyTooltipParams(flakyStats.value)
  return params ? t('case.flaky.tooltip', params) : t('case.detail.unexecuted_hint')
})
const apiScenarioSteps = computed<Array<Record<string, unknown>>>(() => {
  if (caseDetail.value?.case_type !== 'api') return []
  const steps = caseDetail.value?.config?.steps
  return Array.isArray(steps) ? steps as Array<Record<string, unknown>> : []
})
const prettyConfig = computed(() => JSON.stringify(caseDetail.value?.config ?? {}, null, 2))
const aiSourceSummary = computed(() => {
  const raw = caseDetail.value?.config?._ai_source
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return ''
  const source = raw as Record<string, unknown>
  const parts: string[] = []
  if (source.provider || source.model_name) {
    parts.push(`${String(source.provider || '-')} / ${String(source.model_name || '-')}`)
  }
  if (source.endpoint_count !== undefined) parts.push(`${String(source.endpoint_count)} ${t('case.detail.ai_source_endpoints')}`)
  if (source.dataset_id) {
    const version = source.dataset_version ? ` v${String(source.dataset_version)}` : ''
    parts.push(`${t('case.detail.ai_source_dataset')} #${String(source.dataset_id)}${version}`)
  }
  const mockCount = Array.isArray(source.mock_rule_ids) ? source.mock_rule_ids.length : 0
  if (mockCount) parts.push(`${t('case.detail.ai_source_mocks')} ${mockCount}`)
  if (source.generated_at) parts.push(formatDateTime(String(source.generated_at)))
  return parts.join(' · ')
})
const canSubmitReview = computed(() => canModify.value && !!caseDetail.value && caseDetail.value.status !== 'deprecated' && caseDetail.value.review_status !== 'pending')
const canApprove = computed(() => canModify.value && !!caseDetail.value && caseDetail.value.status !== 'deprecated' && caseDetail.value.review_status === 'pending')
const canReject = computed(() => canModify.value && !!caseDetail.value && caseDetail.value.review_status === 'pending')
const canDeprecate = computed(() => canModify.value && !!caseDetail.value && caseDetail.value.status !== 'deprecated')
const canReactivate = computed(() => canModify.value && !!caseDetail.value && caseDetail.value.status === 'deprecated' && caseDetail.value.review_status === 'approved')

function parsePositiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function flattenModules(nodes: ModuleTreeItem[], acc: Record<number, string> = {}) {
  for (const node of nodes) {
    acc[node.id] = node.name
    if (Array.isArray(node.children) && node.children.length) {
      flattenModules(node.children, acc)
    }
  }
  return acc
}

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  if (typeof error === 'object' && error !== null) {
    const typed = error as ErrorLike
    if (typeof typed.response?.data?.detail === 'string') return typed.response.data.detail
    if (typeof typed.message === 'string') return typed.message
  }
  return fallback
}

function formatDateTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function caseTypeLabel(type: CaseType) {
  return t(`case.types.${type}`)
}

function caseTypeColor(type: CaseType) {
  return {
    api: 'geekblue',
    graphql: 'orange',
    websocket: 'cyan',
    grpc: 'red',
    web: 'purple',
    android: 'green',
    ios: 'blue',
  }[type] ?? 'default'
}

function caseLevelLabel(level: CaseLevel) {
  return {
    smoke: t('case.levels.smoke'),
    core: t('case.levels.core'),
    regression: t('case.levels.regression'),
    extended: t('case.levels.extended'),
  }[level]
}

function priorityColor(priority: CasePriority) {
  return {
    P0: 'red',
    P1: 'orange',
    P2: 'gold',
    P3: 'default',
  }[priority]
}

function reviewStatusLabel(status: ReviewStatus) {
  return {
    pending: t('case.review_statuses.pending'),
    approved: t('case.review_statuses.approved'),
    rejected: t('case.review_statuses.rejected'),
  }[status]
}

function reviewStatusColor(status: ReviewStatus) {
  return {
    pending: 'processing',
    approved: 'success',
    rejected: 'error',
  }[status]
}

function statusLabel(status: CaseStatus) {
  return {
    draft: t('case.statuses.draft'),
    active: t('case.statuses.active'),
    deprecated: t('case.statuses.deprecated'),
  }[status]
}

function statusColor(status: CaseStatus) {
  return {
    draft: 'default',
    active: 'success',
    deprecated: 'warning',
  }[status]
}

function automationStatusLabel(status: AutomationStatus) {
  return {
    manual: t('case.automation_statuses.manual'),
    semi_auto: t('case.automation_statuses.semi_auto'),
    auto: t('case.automation_statuses.auto'),
  }[status]
}

function automationStatusColor(status: AutomationStatus) {
  return {
    manual: 'default',
    semi_auto: 'processing',
    auto: 'success',
  }[status]
}

function scriptStatusLabel(status: CaseDetailItem['script_status']) {
  return t(`case.script_statuses.${status ?? 'not_applicable'}`)
}

function scriptStatusColor(status: CaseDetailItem['script_status']) {
  return {
    generated: 'success',
    missing: 'warning',
    not_applicable: 'default',
  }[status ?? 'not_applicable']
}

let projectsLoadPromise: Promise<ProjectItem[]> | null = null
let loadCaseSeq = 0
let metaSeq = 0
let runEnvSeq = 0
let loadedModuleProjectId: number | null = null
let skipRouteCaseReloadId: number | null = null

async function fetchProjectsOnce(): Promise<ProjectItem[]> {
  if (projects.value.length) return projects.value
  if (!projectsLoadPromise) {
    projectsLoadPromise = projectApi.list()
      .then((list) => {
        projects.value = list
        return list
      })
      .finally(() => {
        projectsLoadPromise = null
      })
  }
  return projectsLoadPromise
}

async function loadMeta() {
  const seq = ++metaSeq
  const targetProjectId = (caseDetail.value as { project_id?: number | null } | null)?.project_id ?? projectQueryId.value ?? null
  try {
    const [projectList, modules] = await Promise.all([
      fetchProjectsOnce(),
      targetProjectId ? projectApi.getModules(targetProjectId) : Promise.resolve([]),
    ])
    if (seq !== metaSeq) return
    projects.value = projectList
    moduleNameMap.value = flattenModules(modules)
    loadedModuleProjectId = targetProjectId
  } catch {
    if (seq !== metaSeq) return
    if (!projects.value.length) {
      projects.value = []
    }
    moduleNameMap.value = {}
    loadedModuleProjectId = null
  }
}

async function loadCase() {
  const seq = ++loadCaseSeq
  const targetCaseId = caseId.value
  if (!targetCaseId) {
    caseDetail.value = null
    loading.value = false
    return
  }

  loading.value = true
  try {
    const detail = await caseApi.get(targetCaseId)
    if (seq !== loadCaseSeq || caseId.value !== targetCaseId) return
    caseDetail.value = detail
    const cidProjectId = (detail as { project_id?: number | null } | null)?.project_id ?? null
    if (cidProjectId && (!projects.value.length || loadedModuleProjectId !== cidProjectId)) {
      await loadMeta()
    }
  } catch (error: unknown) {
    if (seq !== loadCaseSeq || caseId.value !== targetCaseId) return
    caseDetail.value = null
    message.error(errorMessage(error, t('case.detail.msg.load_failed')))
  } finally {
    if (seq === loadCaseSeq) {
      loading.value = false
    }
  }
}

function goBack() {
  const navigateBack = () => {
    void router.push({ name: 'cases', query: backQuery.value })
  }
  if (!isAnyEditDrawerOpen.value) {
    navigateBack()
    return
  }
  Modal.confirm({
    title: t('case.detail.unsaved_leave_title'),
    content: t('case.detail.unsaved_leave_confirm'),
    okText: t('common.ok'),
    cancelText: t('common.cancel'),
    onOk: () => {
      editFormOpen.value = false
      webEditOpen.value = false
      androidEditOpen.value = false
      navigateBack()
    },
  })
}

function openEditDrawer() {
  if (!canModify.value || !caseDetail.value) return
  if (caseDetail.value.case_type === 'web') {
    webEditOpen.value = true
    return
  }
  if (caseDetail.value.case_type === 'android') {
    androidEditOpen.value = true
    return
  }
  editFormOpen.value = true
}

async function handleEdited() {
  editFormOpen.value = false
  webEditOpen.value = false
  androidEditOpen.value = false
  await loadCase()
}

function handleBeforeUnload(event: BeforeUnloadEvent) {
  if (!isAnyEditDrawerOpen.value) return
  event.preventDefault()
  event.returnValue = ''
}

async function handleCopy() {
  if (!caseId.value || !canModify.value) {
    return
  }

  copying.value = true
  try {
    const copied = await caseApi.copy(caseId.value)
    loadCaseSeq += 1
    loading.value = false
    caseDetail.value = copied
    skipRouteCaseReloadId = copied.id
    message.success(t('case.msg.copied', { code: copied.case_code }))
    void router.replace({ name: 'case-detail', params: { caseId: String(copied.id) }, query: backQuery.value })
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.copy_failed')))
  } finally {
    copying.value = false
  }
}

async function handleWorkflow(action: WorkflowAction) {
  if (!caseId.value || !canModify.value) {
    return
  }

  try {
    switch (action) {
      case 'submitReview':
        caseDetail.value = await caseApi.submitReview(caseId.value)
        message.success(t('case.msg.submit_review_done'))
        break
      case 'approve':
        caseDetail.value = await caseApi.approve(caseId.value)
        message.success(t('case.msg.approve_done'))
        break
      case 'reject':
        caseDetail.value = await caseApi.reject(caseId.value)
        message.success(t('case.msg.reject_done'))
        break
      case 'deprecate':
        caseDetail.value = await caseApi.deprecate(caseId.value)
        message.success(t('case.msg.deprecate_done'))
        break
      case 'reactivate':
        caseDetail.value = await caseApi.reactivate(caseId.value)
        message.success(t('case.msg.reactivate_done'))
        break
    }
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.workflow_failed')))
  }
}

function openHistory() {
  historyOpen.value = true
}

async function openRunModal() {
  if (!canModify.value) {
    return
  }
  const seq = ++runEnvSeq
  runEnvId.value = null
  runEnvOptions.value = []
  runModalOpen.value = true

  const envProjectId = resolvedProjectId.value
  if (!envProjectId) {
    runEnvLoading.value = false
    return
  }

  runEnvLoading.value = true
  try {
    const environments = await environmentApi.list(envProjectId)
    if (seq !== runEnvSeq || resolvedProjectId.value !== envProjectId) return
    runEnvOptions.value = buildEnvironmentOptions(environments)
  } catch {
    if (seq !== runEnvSeq || resolvedProjectId.value !== envProjectId) return
    runEnvOptions.value = []
    message.warning(t('case.msg.load_env_failed'))
  } finally {
    if (seq === runEnvSeq) {
      runEnvLoading.value = false
    }
  }
}

async function confirmRun() {
  if (!caseId.value || !canModify.value) {
    return
  }

  runConfirming.value = true
  try {
    const run = await caseApi.run(caseId.value, buildRunPayload(runEnvId.value))
    runModalOpen.value = false
    message.success(t('case.msg.run_started'))
    void router.push(buildRunDetailLocation(run.id, resolvedProjectId.value))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('case.msg.run_failed')))
  } finally {
    runConfirming.value = false
  }
}

async function handleRolled() {
  await loadCase()
}

watch(
  () => route.params.caseId,
  (nextRaw) => {
    const nextId = parsePositiveInt(nextRaw)
    if (nextId && skipRouteCaseReloadId === nextId) {
      skipRouteCaseReloadId = null
      return
    }
    skipRouteCaseReloadId = null
    runEnvSeq += 1
    runEnvLoading.value = false
    runModalOpen.value = false
    historyOpen.value = false
    void loadCase()
  },
)

onMounted(async () => {
  if (typeof window !== 'undefined') {
    window.addEventListener('beforeunload', handleBeforeUnload)
  }
  await Promise.all([loadMeta(), loadCase()])
})

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('beforeunload', handleBeforeUnload)
  }
})
</script>

<style scoped>
.case-detail-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.header-card,
.summary-card,
.detail-card {
  border-radius: var(--radius-lg);
  border: 1px solid var(--c-border);
  box-shadow: var(--shadow-xs);
}

.header-card :deep(.ant-card-body) {
  padding: 20px 24px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}

.page-header-main {
  min-width: 0;
  flex: 1 1 auto;
}

.page-header-eyebrow {
  margin-bottom: var(--space-2);
  color: var(--c-primary);
  font-size: 12px;
  font-weight: 600;
}

.page-header-title-row {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  flex-wrap: wrap;
  min-width: 0;
}

.page-header-title-row h2,
.case-detail-title {
  margin: 0;
  color: var(--c-text);
  font-size: 20px;
  font-weight: 600;
  line-height: 1.35;
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.page-header-code {
  margin: var(--space-2) 0 0;
  color: var(--c-text);
  font-family: var(--font-mono);
  font-size: 14px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.page-header-description {
  margin: var(--space-2) 0 0;
  color: var(--c-text-secondary);
  line-height: 1.55;
  max-width: 65ch;
  overflow-wrap: anywhere;
}

.stability-detail-hint {
  color: var(--c-text-secondary);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.page-header-actions {
  flex: 0 0 auto;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.summary-card :deep(.ant-card-body) {
  padding: 18px 20px;
}

.summary-label {
  color: var(--c-text-secondary);
  font-size: 12px;
}

.summary-value {
  margin-top: var(--space-2);
  color: var(--c-text);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
  word-break: break-word;
}

.summary-hint {
  margin-top: var(--space-2);
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.5;
}

.detail-card :deep(.ant-card-head) {
  min-height: 52px;
  border-bottom: 1px solid var(--c-border);
}

.detail-card :deep(.ant-card-head-title) {
  font-weight: 600;
}

.detail-card :deep(.ant-card-body) {
  padding: 18px 20px;
}

.detail-card--compact :deep(.ant-card-body) {
  min-height: 112px;
}

.table-card :deep(.ant-card-body) {
  padding: 0;
}

.table-card :deep(.ant-empty) {
  margin: 40px 0;
}

.condition-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.config-block {
  margin: 0;
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  overflow-x: auto;
  font-family: var(--font-mono, Consolas, monospace);
  font-size: 12px;
  line-height: 1.6;
  color: var(--c-text);
}
.api-steps-flow {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
}

.api-step-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: 10px 14px;
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
}

.step-badge-col {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}

.step-num-pill {
  font-size: 12px;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  color: var(--c-warning);
  background: var(--c-warning-soft);
  padding: 2px 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
}

.step-info-col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.step-name {
  font-size: 13px;
  color: var(--c-text);
  overflow-wrap: anywhere;
  word-break: break-word;
  line-height: 1.45;
}

.step-url {
  font-size: 11px;
  font-family: var(--font-mono);
  color: var(--c-text-secondary);
  overflow-wrap: anywhere;
  word-break: break-word;
  line-height: 1.45;
}

.step-meta-col {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  flex-wrap: wrap;
}

.method-tag {
  display: inline-block;
  padding: 2px 6px;
  font-size: 11px;
  font-weight: 600;
  border-radius: 4px;
  text-align: center;
  min-width: 44px;
}

.method-GET { background: var(--c-info-soft); color: var(--c-info); border: 1px solid var(--c-border); }
.method-POST { background: var(--c-success-soft); color: var(--c-success); border: 1px solid var(--c-border); }
.method-PUT { background: var(--c-warning-soft); color: var(--c-warning); border: 1px solid var(--c-border); }
.method-DELETE { background: var(--c-error-soft); color: var(--c-error); border: 1px solid var(--c-border); }

.empty-card :deep(.ant-card-body) {
  padding: 40px 24px;
}

.run-tip {
  margin-bottom: 12px;
  color: var(--c-text-tertiary);
}

@media (max-width: 1280px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 960px) {
  .page-header {
    flex-direction: column;
    align-items: stretch;
  }

  .page-header-actions {
    width: 100%;
  }

  .summary-grid {
    grid-template-columns: 1fr;
  }
}
</style>
