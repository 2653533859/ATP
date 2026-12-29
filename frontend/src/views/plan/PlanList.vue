<template>
  <div class="page-shell plan-page">
    <header class="plan-toolbar toolbar">
      <div class="toolbar-left">
        <CalendarOutlined class="toolbar-icon" />
        <h2 class="toolbar-title page-title">{{ t('plan.title') }}</h2>
      </div>
      <div class="toolbar-right">
        <a-select
          v-model:value="projectId"
          size="small"
          :placeholder="t('plan.select_project')"
          style="width: 200px"
          allow-clear
          :options="projectOptions"
          @change="handleProjectChange"
        />
        <a-radio-group v-model:value="statusFilter" size="small" button-style="solid" @change="handleStatusFilterChange">
          <a-radio-button value="all">{{ t('plan.status.all') }}</a-radio-button>
          <a-radio-button value="scheduled">{{ t('plan.status.scheduled') }}</a-radio-button>
          <a-radio-button value="unscheduled">{{ t('plan.status.unscheduled') }}</a-radio-button>
          <a-radio-button value="paused">{{ t('plan.status.paused') }}</a-radio-button>
        </a-radio-group>
        <a-button type="primary" size="small" @click="openCreate" :disabled="!projectId || !canEditProject(projectId)">
          <PlusOutlined /> {{ t('plan.new') }}
        </a-button>
      </div>
    </header>
    <div class="plan-bento-grid">
      <div class="kpi-card">
        <div class="kpi-label-row">
          <span class="kpi-label">{{ t('plan.kpi.total') }}</span>
          <a-tooltip :title="t('plan.kpi.total_tip')">
            <QuestionCircleOutlined class="kpi-help-icon" />
          </a-tooltip>
        </div>
        <div class="kpi-num tabular-nums">{{ plans.length }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label-row">
          <span class="kpi-label">{{ t('plan.kpi.enabled') }}</span>
          <a-tooltip :title="t('plan.kpi.enabled_tip')">
            <QuestionCircleOutlined class="kpi-help-icon" />
          </a-tooltip>
        </div>
        <div class="kpi-num tabular-nums" style="color: var(--c-success)">{{ enabledPlanCount }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label-row">
          <span class="kpi-label">{{ t('plan.kpi.cron') }}</span>
          <a-tooltip :title="t('plan.kpi.cron_tip')">
            <QuestionCircleOutlined class="kpi-help-icon" />
          </a-tooltip>
        </div>
        <div class="kpi-num tabular-nums" style="color: var(--c-primary)">{{ cronPlanCount }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label-row">
          <span class="kpi-label">{{ t('plan.kpi.linked_suites') }}</span>
          <a-tooltip :title="t('plan.kpi.linked_suites_tip')">
            <QuestionCircleOutlined class="kpi-help-icon" />
          </a-tooltip>
        </div>
        <div class="kpi-num tabular-nums">{{ totalLinkedSuiteCount }}</div>
      </div>
    </div>

    <BatchOperationBar :selected-count="selectedRowKeys.length" @cancel="selectedRowKeys = []">
      <a-button size="small" :disabled="!canEditSelectedPlans" @click="handleBatchToggle(true)">{{ t('plan.batch_enable') }}</a-button>
      <a-button size="small" :disabled="!canEditSelectedPlans" @click="handleBatchToggle(false)">{{ t('plan.batch_disable') }}</a-button>
      <a-button size="small" danger :disabled="!canEditSelectedPlans" @click="confirmBatchDelete">{{ t('plan.batch_delete') }}</a-button>
    </BatchOperationBar>

    <div class="table-panel">
      <a-table
      :columns="columns"
      :data-source="filteredPlans"
      :loading="loading"
      :locale="{ emptyText: emptyTablePrompt }"
      row-key="id"
      size="middle"
      :pagination="{ pageSize: 20, showSizeChanger: true }"
      :row-selection="{ selectedRowKeys, onChange: (keys: (string | number)[]) => (selectedRowKeys = keys as number[]) }"
    >
      <template #emptyText>
        <div class="table-empty-guide" data-test="plan-empty-guide">
          {{ emptyTablePrompt }}
        </div>
      </template>
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'schedule_type'">
          <a-tag :color="scheduleColor(record.schedule_type)">{{ scheduleLabel(record.schedule_type) }}</a-tag>
          <span v-if="record.schedule_type === 'cron'" class="plan-cron-expr tabular-nums">
            {{ record.cron_expression }}
          </span>
        </template>

        <template v-if="column.key === 'is_enabled'">
          <a-tag :color="planStatusColor(asPlan(record))" data-test="plan-status-tag">
            {{ planStatusLabel(asPlan(record)) }}
          </a-tag>
        </template>

        <template v-if="column.key === 'suites'">
          <span class="tabular-nums">{{ t('plan.suite_count', { count: (record.suite_ids || []).length }) }}</span>
        </template>

        <template v-if="column.key === 'next_run_at'">
          <span
            v-if="record.is_enabled && record.schedule_type === 'cron' && record.next_run_at"
            class="plan-next-run-active tabular-nums"
            data-test="plan-next-run"
          >
            {{ formatTime(record.next_run_at) }}
          </span>
          <span v-else class="plan-next-run-muted" data-test="plan-next-run">
            {{ nextRunFallbackLabel(asPlan(record)) }}
          </span>
        </template>

        <template v-if="column.key === 'action'">
          <a-space>
            <a-button type="link" size="small" :disabled="!canEditProject(record.project_id)" @click="openEdit(asPlan(record))">{{ t('plan.actions.edit') }}</a-button>
            <a-button type="link" size="small" :disabled="!canEditProject(record.project_id)" :loading="runningId === record.id" @click="handleRun(asPlan(record))">{{ t('plan.actions.run') }}</a-button>
            <a-button type="link" size="small" @click="viewRuns(asPlan(record))">{{ t('plan.actions.records') }}</a-button>
            <a-popconfirm :title="t('plan.confirm_delete_one')" :disabled="!canEditProject(record.project_id)" @confirm="handleDelete(record.id, record.project_id)">
              <a-button type="link" size="small" danger :disabled="!canEditProject(record.project_id)">{{ t('plan.actions.delete') }}</a-button>
            </a-popconfirm>
          </a-space>
        </template>
      </template>
      </a-table>
    </div>
    <a-drawer
      v-model:open="formOpen"
      :title="isEdit ? t('plan.edit_full') : t('plan.new_full')"
      width="680"
      :destroy-on-close="true"
      @close="formOpen = false"
    >
      <a-alert
        v-if="hermesDraftLoaded"
        type="info"
        show-icon
        :message="t('plan.hermes_draft_imported')"
        :description="t('plan.hermes_draft_imported_hint', hermesDraftScope)"
        style="margin-bottom: 16px"
      />
      <a-form :model="form" layout="vertical">
        <a-form-item :label="t('plan.form.name')" :rules="[{ required: true }]">
          <a-input v-model:value="form.name" :placeholder="t('plan.form.name_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('common.description')">
          <a-textarea v-model:value="form.description" :rows="2" :placeholder="t('case.drawer.optional')" />
        </a-form-item>

        <a-form-item :label="t('plan.form.suites')">
          <a-select
            v-model:value="selectedSuiteIds"
            mode="multiple"
            :placeholder="t('plan.form.select_suites')"
            :options="suiteOptions"
            :loading="suitesLoading"
            style="width: 100%"
          />
        </a-form-item>

        <a-divider orientation="left" style="font-size: 13px">{{ t('plan.form.schedule_config') }}</a-divider>
        <a-form-item :label="t('plan.form.schedule_type')">
          <a-radio-group v-model:value="form.schedule_type">
            <a-radio-button value="manual">{{ t('plan.schedule_types.manual_trigger') }}</a-radio-button>
            <a-radio-button value="cron">{{ t('plan.schedule_types.cron_full') }}</a-radio-button>
            <a-radio-button value="webhook">Webhook</a-radio-button>
          </a-radio-group>
        </a-form-item>

        <template v-if="form.schedule_type === 'cron'">
          <a-form-item :label="t('plan.form.config_mode')">
            <a-radio-group v-model:value="cronMode">
              <a-radio-button value="daily">{{ t('plan.cron_modes.daily') }}</a-radio-button>
              <a-radio-button value="weekly">{{ t('plan.cron_modes.weekly') }}</a-radio-button>
              <a-radio-button value="custom">{{ t('plan.cron_modes.custom') }}</a-radio-button>
            </a-radio-group>
          </a-form-item>

          <a-row v-if="cronMode === 'daily'" :gutter="12">
            <a-col :span="12">
              <a-form-item :label="t('plan.form.execution_hour')">
                <a-select v-model:value="cronHour" :options="hourOptions" />
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('plan.form.execution_minute')">
                <a-select v-model:value="cronMinute" :options="minuteOptions" />
              </a-form-item>
            </a-col>
          </a-row>

          <template v-else-if="cronMode === 'weekly'">
            <a-form-item :label="t('plan.form.execution_weekday')">
              <a-select v-model:value="cronWeekday" :options="weekdayOptions" />
            </a-form-item>
            <a-row :gutter="12">
              <a-col :span="12">
                <a-form-item :label="t('plan.form.execution_hour')">
                  <a-select v-model:value="cronHour" :options="hourOptions" />
                </a-form-item>
              </a-col>
              <a-col :span="12">
                <a-form-item :label="t('plan.form.execution_minute')">
                  <a-select v-model:value="cronMinute" :options="minuteOptions" />
                </a-form-item>
              </a-col>
            </a-row>
          </template>

          <a-form-item v-else :label="t('plan.form.cron_expression')">
            <a-input v-model:value="customCronExpression" placeholder="*/30 * * * *" />
            <div class="cron-help-text">
              {{ t('plan.form.cron_help') }}
            </div>
          </a-form-item>

          <a-alert
            v-if="cronValidationError"
            type="error"
            show-icon
            :message="cronValidationError"
            style="margin-bottom: 16px"
          />
          <a-alert
            v-else
            type="info"
            show-icon
            style="margin-bottom: 16px"
            :message="t('plan.form.cron_preview', { expression: cronPreviewExpression })"
            :description="cronDescription"
          />
        </template>

        <a-form-item v-if="form.schedule_type === 'webhook' && editingPlan?.webhook_secret" label="Webhook Secret">
          <a-input-group compact>
            <a-input :value="editingPlan.webhook_secret" readonly style="width: calc(100% - 80px); font-family: monospace; font-size: 12px" />
            <a-button @click="copySecret">{{ t('plan.form.copy_secret') }}</a-button>
          </a-input-group>
          <div class="cron-help-text">
            {{ t('plan.form.webhook_secret_hint', { secret: editingPlan.webhook_secret?.slice(0, 8) }) }}
          </div>
        </a-form-item>

        <a-form-item :label="t('plan.form.default_environment')">
          <a-select
            v-model:value="(form.env_id as number | undefined)"
            :placeholder="t('plan.form.no_environment')"
            allow-clear
            style="width: 100%"
            :options="envOptions"
            :loading="envLoading"
          />
        </a-form-item>

        <a-form-item :label="t('plan.form.enable_schedule')">
          <a-switch v-model:checked="form.is_enabled" />
        </a-form-item>

        <a-form-item :label="t('plan.form.auto_create_bugs')">
          <a-switch v-model:checked="form.auto_create_bugs" />
        </a-form-item>

        <a-form-item :label="t('plan.form.execution_strategy')">
          <a-row :gutter="16">
            <a-col :span="12">
              <a-form-item :label="t('plan.form.execution_mode')">
                <a-select v-model:value="form.config.execution_mode" :options="planExecutionModeOptions" />
              </a-form-item>
            </a-col>
            <a-col :span="12">
              <a-form-item :label="t('plan.form.fail_strategy')">
                <a-select v-model:value="form.config.fail_strategy" :options="planFailStrategyOptions" />
              </a-form-item>
            </a-col>
          </a-row>
          <a-row v-if="form.config.execution_mode === 'parallel' || form.config.fail_strategy === 'require-minimum-pass-rate'" :gutter="16">
            <a-col v-if="form.config.execution_mode === 'parallel'" :span="12">
              <a-form-item :label="t('plan.form.max_workers')">
                <a-input-number
                  v-model:value="form.config.max_workers"
                  :min="1"
                  :max="10"
                  :precision="0"
                  style="width: 100%"
                />
              </a-form-item>
            </a-col>
            <a-col v-if="form.config.fail_strategy === 'require-minimum-pass-rate'" :span="12">
              <a-form-item :label="t('plan.form.min_pass_rate')">
                <a-input-number
                  v-model:value="form.config.min_pass_rate"
                  :min="0"
                  :max="1"
                  :step="0.05"
                  style="width: 100%"
                />
              </a-form-item>
            </a-col>
          </a-row>
        </a-form-item>
      </a-form>
      <template #footer>
        <div class="drawer-footer-actions">
          <a-button @click="formOpen = false">{{ t('common.cancel') }}</a-button>
          <a-button type="primary" :loading="saving" @click="handleSave">{{ t('common.save') }}</a-button>
        </div>
      </template>
    </a-drawer>

    <a-modal v-model:open="runsOpen" :title="t('plan.runs_modal_title')" width="800px" :footer="null">
      <a-table
        :columns="runColumns"
        :data-source="planRuns"
        :loading="runsLoading"
        row-key="id"
        size="small"
        :pagination="{ pageSize: 10 }"
        :expandedRowKeys="expandedRunKeys"
        @expand="onRunExpand"
      >
        <template #expandedRowRender="{ record }">
          <GroupRecoveryPanel
            kind="plan" :run-id="record.id" :run-status="record.status"
            :active="runsOpen && expandedRunKeys.includes(record.id)"
            @changed="refreshPlanRecovery"
          />
          <div class="aggregate-report-panel auto-bugs-panel">
            <div class="aggregate-report-title">{{ t('plan.report.title') }}</div>
            <div class="aggregate-report-grid">
              <div class="aggregate-report-card">
                <div class="aggregate-report-label">{{ t('plan.report.pass_rate') }}</div>
                <div class="aggregate-report-value">{{ formatPercent(getPlanRunPassRate(record)) }}</div>
              </div>
              <div class="aggregate-report-card">
                <div class="aggregate-report-label">{{ t('plan.report.failures') }}</div>
                <div class="aggregate-report-value danger">{{ getPlanRunFailureCount(record) }}</div>
              </div>
              <div class="aggregate-report-card">
                <div class="aggregate-report-label">{{ t('plan.report.duration') }}</div>
                <div class="aggregate-report-value">{{ formatDuration(record.duration_ms) }}</div>
              </div>
              <div class="aggregate-report-card">
                <div class="aggregate-report-label">{{ t('plan.report.related_suites') }}</div>
                <div class="aggregate-report-value">{{ record.suite_run_ids?.length ?? 0 }}</div>
              </div>
            </div>
            <div class="aggregate-report-section">
              <div class="aggregate-report-subtitle">{{ t('plan.report.failure_top') }}</div>
              <a-empty v-if="!getPlanRunFailureItems(record).length" :description="t('plan.report.no_failures')" :image="false" />
              <a-list v-else size="small" :data-source="getPlanRunFailureItems(record).slice(0, 5)">
                <template #renderItem="{ item }">
                  <a-list-item>
                    <a-space direction="vertical" :size="2" style="width: 100%">
                      <span>
                        <a-tag :color="String(item.status) === 'failed' ? 'red' : 'orange'">{{ item.status }}</a-tag>
                        {{ getSuiteRunReportName(item) }}
                      </span>
                      <span class="aggregate-report-reason">{{ getSuiteRunReportReason(item) }}</span>
                    </a-space>
                  </a-list-item>
                </template>
              </a-list>
            </div>
            <div class="aggregate-report-section">
              <div class="aggregate-report-subtitle">{{ t('plan.report.suite_details') }}</div>
              <a-table
                :columns="planRunSuiteColumns"
                :data-source="record.suite_run_ids"
                row-key="suite_run_id"
                size="small"
                :pagination="false"
                :scroll="record.suite_run_ids?.length ? { x: 520 } : undefined"
              >
                <template #bodyCell="{ column, record: suiteRun }">
                  <template v-if="column.key === 'status'">
                    <a-tag :color="String(suiteRun.status) === 'passed' ? 'green' : String(suiteRun.status) === 'failed' ? 'red' : String(suiteRun.status) === 'error' ? 'orange' : 'default'">{{ suiteRun.status === 'cancelled' ? t('run.statuses.cancelled') : suiteRun.status }}</a-tag>
                  </template>
                  <template v-if="column.key === 'suite_run_id'">
                    <span>{{ suiteRun.suite_run_id ?? '-' }}</span>
                  </template>
                  <template v-if="column.key === 'reason'">
                    <span class="aggregate-report-reason">{{ getSuiteRunReportReason(suiteRun) }}</span>
                  </template>
                  <template v-if="column.key === 'action'">
                    <a-button
                      type="link"
                      size="small"
                      :disabled="!positiveInt(suiteRun.suite_run_id)"
                      @click="openSuiteRun(suiteRun)"
                    >
                      {{ t('common.view_detail') }}
                    </a-button>
                  </template>
                </template>
              </a-table>
            </div>
            <div class="aggregate-report-section">
            <template v-if="record.result_summary?.auto_bugs_error">
              <a-alert type="error" show-icon :message="record.result_summary.auto_bugs_error" />
            </template>
            <template v-else-if="record.result_summary?.auto_bugs?.length">
              <div class="auto-bugs-title">{{ t('plan.auto_bugs.title') }}</div>
              <a-table
                :columns="autoBugColumns"
                :data-source="record.result_summary.auto_bugs"
                row-key="bug_id"
                size="small"
                :pagination="false"
              >
                <template #bodyCell="{ column, record: autoBug }">
                  <template v-if="column.key === 'bug_id'">
                    <a v-if="autoBug.bug_url" :href="autoBug.bug_url" target="_blank">{{ autoBug.bug_id }}</a>
                    <span v-else>{{ autoBug.bug_id }}</span>
                  </template>
                  <template v-if="column.key === 'duplicate'">
                    <a-tag :color="autoBug.duplicate ? 'orange' : 'green'">{{ autoBug.duplicate ? t('plan.auto_bugs.duplicate_yes') : t('plan.auto_bugs.duplicate_no') }}</a-tag>
                  </template>
                  <template v-if="column.key === 'attachment_uploaded'">
                    <a-tag :color="autoBug.attachment_uploaded ? 'blue' : 'default'">{{ autoBug.attachment_uploaded ? t('plan.auto_bugs.attachment_yes') : t('plan.auto_bugs.attachment_no') }}</a-tag>
                  </template>
                </template>
              </a-table>
            </template>
            <template v-else>
              <a-empty :description="t('plan.auto_bugs.empty')" :image="false" />
            </template>
            </div>
          </div>
        </template>
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="runStatusColor(record.status)">{{ t(`run.statuses.${record.status}`) }}</a-tag>
          </template>
          <template v-if="column.key === 'trigger_type'">
            <a-tag>{{ scheduleLabel(record.trigger_type) }}</a-tag>
          </template>
          <template v-if="column.key === 'summary'">
            <span v-if="record.result_summary">
              {{ t('plan.runs_summary', { passed: record.result_summary.passed || 0, total: record.result_summary.total || 0 }) }}
            </span>
          </template>
          <template v-if="column.key === 'auto_bugs'">
            <a-tag v-if="record.result_summary?.auto_bugs_error" color="red">{{ t('plan.auto_bugs.error_tag') }}</a-tag>
            <a-tag v-else-if="record.result_summary?.auto_bugs?.length" color="blue">{{ t('plan.auto_bugs.count_tag', { count: record.result_summary.auto_bugs.length }) }}</a-tag>
            <span v-else style="color: var(--c-text-tertiary)">-</span>
          </template>
          <template v-if="column.key === 'duration_ms'">
            {{ formatDuration(record.duration_ms) }}
          </template>
          <template v-if="column.key === 'export'">
            <a-space>
              <a-button type="link" size="small" :loading="exportingPlanRunHtmlId === record.id" @click="handleExportPlanRunHtml(record.id)">HTML</a-button>
              <a-button type="link" size="small" :loading="exportingPlanRunPdfId === record.id" @click="handleExportPlanRunPdf(record.id)">PDF</a-button>
              <a-button type="link" size="small" :loading="exportingPlanRunJunitId === record.id" @click="handleExportPlanRunJunit(record.id)">JUnit</a-button>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { CalendarOutlined, PlusOutlined, QuestionCircleOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { useConfirmedSelection } from '@/composables/useConfirmedSelection'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import type {
  EnvironmentItem,
  PlanItem,
  PlanRunItem,
  ProjectItem,
  ScheduleType,
  SuiteExecutionMode,
  SuiteFailStrategy,
  SuiteItem,
} from '@/api'
import { environmentApi, planApi, projectApi, suiteApi } from '@/api'
import BatchOperationBar from '@/components/common/BatchOperationBar.vue'
import GroupRecoveryPanel from '@/components/common/GroupRecoveryPanel.vue'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { downloadBlob } from '@/utils/download'
import { canEditProjectByRole } from '@/utils/permissions'
import { projectIdFromQuery, selectAvailableProjectId } from '@/utils/projectContext'
import {
  buildPlanMutationPayload,
  createDefaultPlanConfig,
  formatDuration,
  formatPercent,
  getCronValidationErrorKey,
  getPlanRunFailureCount,
  getPlanRunFailureItems,
  getPlanRunPassRate,
  getPlanSaveValidationError,
  normalizePlanConfig,
  buildCronExpression,
  formatCronTime,
  parseCronPreset,
  runStatusColor,
  scheduleColor,
  type CronMode,
} from '@/utils/planList'

// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asPlan = (record: unknown) => record as PlanItem

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const emptyTablePrompt = computed(() => {
  if (!projectId.value) {
    return isEn.value
      ? 'Select a project above to view or create test plans.'
      : '请先在顶部选择项目，再查看或创建测试计划。'
  }
  if (!plans.value.length) {
    return isEn.value
      ? 'No test plans in this project yet. Prepare at least 1 suite with edit permission, then click New Plan to configure a schedule.'
      : '当前项目暂无测试计划。请先准备至少 1 个测试套件并具备编辑权限，再点击右上角「新建计划」配置调度。'
  }
  return isEn.value
    ? 'No test plans match the current status filter.'
    : '当前状态筛选下暂无匹配计划，可切换状态筛选查看全部。'
})
const router = useRouter()
const auth = useAuthStore()

type SelectOption = { label: string; value: number }
type HermesPlanDraftHandoff = {
  projectId: number
  name: string
  objective: string
  testPoints: string[]
  moduleIds: number[]
  caseIds: number[]
  regressionTaskIds: string[]
  suiteIds: number[]
}
type HermesDraftScopeSummary = {
  modules: number
  cases: number
  regressions: number
}

const planExecutionModeOptions = computed<Array<{ label: string; value: SuiteExecutionMode }>>(() => [
  { label: t('suite.execution_modes.sequential'), value: 'sequential' },
  { label: t('suite.execution_modes.parallel'), value: 'parallel' },
])

const planFailStrategyOptions = computed<Array<{ label: string; value: SuiteFailStrategy }>>(() => [
  { label: t('suite.fail_strategies.continue'), value: 'continue' },
  { label: t('suite.fail_strategies.fast-fail'), value: 'fast-fail' },
  { label: t('suite.fail_strategies.require-minimum-pass-rate'), value: 'require-minimum-pass-rate' },
])

function weekdayLabel(day: number) {
  return t(`plan.weekdays.${day}`)
}

const weekdayOptions = computed(() => Array.from({ length: 7 }, (_, value) => ({
  label: weekdayLabel(value),
  value,
})))
const hourOptions = computed(() => Array.from({ length: 24 }, (_, value) => ({
  label: t('plan.form.hour_option', { value: String(value).padStart(2, '0') }),
  value,
})))
const minuteOptions = computed(() => Array.from({ length: 60 }, (_, value) => ({
  label: t('plan.form.minute_option', { value: String(value).padStart(2, '0') }),
  value,
})))

function canEditProject(pid?: number | null): boolean {
  if (auth.user?.role === 'admin') return true
  if (!pid) return false
  const proj = projects.value.find((p) => p.id === pid)
  return canEditProjectByRole(auth.user?.role, proj?.current_user_role)
}

function positiveInt(value: unknown) {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function formatTime(t: string) {
  return formatLocalDateTime(t)
}

function validateCronExpression(expression: string) {
  const errorKey = getCronValidationErrorKey(expression)
  return errorKey ? t(`plan.cron_errors.${errorKey}`) : ''
}

const plans = ref<PlanItem[]>([])
type PlanStatusFilter = 'all' | 'scheduled' | 'unscheduled' | 'paused'
function parseStatusFilter(value: unknown): PlanStatusFilter {
  const raw = Array.isArray(value) ? value[0] : value
  return raw === 'scheduled' || raw === 'unscheduled' || raw === 'paused' ? raw : 'all'
}
const statusFilter = ref<PlanStatusFilter>('all')

function resolvePlanStatusKind(plan: PlanItem): 'scheduled' | 'unscheduled' | 'paused' {
  if (!plan.is_enabled) return 'paused'
  return plan.schedule_type === 'cron' ? 'scheduled' : 'unscheduled'
}

function planStatusColor(plan: PlanItem) {
  return {
    scheduled: 'green',
    unscheduled: 'blue',
    paused: 'default',
  }[resolvePlanStatusKind(plan)]
}

function planStatusLabel(plan: PlanItem) {
  return t(`plan.status.${resolvePlanStatusKind(plan)}`)
}

function nextRunFallbackLabel(plan: PlanItem) {
  if (!plan.is_enabled) return t('plan.next_run.paused')
  if (plan.schedule_type !== 'cron') return t('plan.next_run.unscheduled')
  return t('plan.next_run.pending')
}

const filteredPlans = computed(() => {
  if (statusFilter.value === 'all') return plans.value
  return plans.value.filter((plan) => resolvePlanStatusKind(plan) === statusFilter.value)
})

const enabledPlanCount = computed(() => plans.value.filter((p) => p.is_enabled).length)
const cronPlanCount = computed(() => plans.value.filter((p) => p.schedule_type === 'cron').length)
const totalLinkedSuiteCount = computed(() => {
  const ids = new Set<number>()
  plans.value.forEach((p) => {
    (p.suite_ids || []).forEach((item: unknown) => {
      if (typeof item === 'number') ids.add(item)
      else if (item && typeof item === 'object' && 'suite_id' in item) {
        ids.add(Number((item as { suite_id: unknown }).suite_id))
      }
    })
  })
  return ids.size
})
const loading = ref(false)
const selectedRowKeys = ref<number[]>([])
const projectId = ref<number | undefined>(undefined)
const route = useRoute()
statusFilter.value = parseStatusFilter(route.query?.status)
const projects = ref<ProjectItem[]>([])
const projectOptions = ref<SelectOption[]>([])
const canEditSelectedPlans = computed(() =>
  selectedRowKeys.value.length > 0 &&
  selectedRowKeys.value.every((id) => {
    const plan = plans.value.find((item) => item.id === id)
    return plan ? canEditProject(plan.project_id) : false
  }),
)

watch(projectId, () => {
  selectedRowKeys.value = []
})

function syncPlanQuery(nextProjectId = projectId.value, nextStatus = statusFilter.value) {
  const nextQuery: Record<string, string> = {}
  for (const [k, v] of Object.entries(route.query || {})) {
    if (typeof v === 'string' && k !== 'project_id' && k !== 'status') {
      nextQuery[k] = v
    }
  }
  if (nextProjectId) nextQuery.project_id = String(nextProjectId)
  if (nextStatus !== 'all') nextQuery.status = nextStatus
  router.replace?.({ query: nextQuery })
}

function handleProjectChange() {
  syncPlanQuery(projectId.value, statusFilter.value)
  void loadPlans()
}

function handleStatusFilterChange() {
  selectedRowKeys.value = []
  syncPlanQuery(projectId.value, statusFilter.value)
}

watch(
  () => route.query?.project_id,
  (raw) => {
    if (!projects.value.length) return
    const nextPid = projectIdFromQuery(raw)
    if (nextPid === undefined) {
      if (projectId.value !== undefined) {
        projectId.value = undefined
        void loadPlans()
      }
      return
    }
    if (projects.value.some((p) => p.id === nextPid) && nextPid !== projectId.value) {
      projectId.value = nextPid
      void loadPlans()
    }
  },
)

watch(
  () => route.query?.status,
  (raw) => {
    const nextStatus = parseStatusFilter(raw)
    if (nextStatus !== statusFilter.value) {
      statusFilter.value = nextStatus
      selectedRowKeys.value = []
    }
  },
)

const formOpen = ref(false)
const hermesDraftLoaded = ref(false)
const hermesDraftScope = ref<HermesDraftScopeSummary>({ modules: 0, cases: 0, regressions: 0 })
const isEdit = ref(false)
const saving = ref(false)
const editingPlan = ref<PlanItem | null>(null)
const runningId = ref<number | null>(null)

const selectedSuiteIds = ref<number[]>([])
const suiteOptions = ref<SelectOption[]>([])
const suitesLoading = ref(false)

const envOptions = ref<SelectOption[]>([])
const envLoading = ref(false)

const form = ref({
  name: '',
  description: '',
  schedule_type: 'manual' as ScheduleType,
  cron_expression: '',
  is_enabled: true,
  auto_create_bugs: false,
  env_id: null as number | null,
  config: createDefaultPlanConfig(),
})

const cronMode = ref<CronMode>('daily')
const cronHour = ref(9)
const cronMinute = ref(0)
const cronWeekday = ref(1)
const customCronExpression = ref('')

const cronPreviewExpression = computed(() => {
  if (form.value.schedule_type !== 'cron') return ''
  return buildCronExpression({
    mode: cronMode.value,
    hour: cronHour.value,
    minute: cronMinute.value,
    weekday: cronWeekday.value,
    customExpression: customCronExpression.value,
  })
})

const cronValidationError = computed(() => {
  if (form.value.schedule_type !== 'cron') return ''
  return validateCronExpression(cronPreviewExpression.value)
})

const cronDescription = computed(() => {
  if (form.value.schedule_type !== 'cron') return ''
  if (cronValidationError.value) return t('plan.cron_descriptions.fix_first')
  const time = formatCronTime(cronHour.value, cronMinute.value)
  if (cronMode.value === 'daily') return t('plan.cron_descriptions.daily', { time })
  if (cronMode.value === 'weekly') return t('plan.cron_descriptions.weekly', { weekday: weekdayLabel(cronWeekday.value), time })
  return t('plan.cron_descriptions.custom')
})

watch(
  [cronMode, cronHour, cronMinute, cronWeekday, customCronExpression, () => form.value.schedule_type],
  () => {
    form.value.cron_expression = form.value.schedule_type === 'cron' ? cronPreviewExpression.value : ''
  },
  { immediate: true },
)

watch(
  () => form.value.schedule_type,
  (value) => {
    if (value !== 'cron') {
      form.value.cron_expression = ''
    }
  },
)

const runsOpen = ref(false)
const planRuns = ref<PlanRunItem[]>([])
const activeRunPlanId = ref<number | null>(null)
const runsLoading = ref(false)
const expandedRunKeys = ref<number[]>([])
const exportingPlanRunHtmlId = ref<number | null>(null)
const exportingPlanRunPdfId = ref<number | null>(null)
const exportingPlanRunJunitId = ref<number | null>(null)

const columns = computed(() => [
  { title: t('plan.columns.name'), dataIndex: 'name', key: 'name', ellipsis: true },
  { title: t('plan.columns.schedule_type'), key: 'schedule_type', width: 160 },
  { title: t('plan.columns.suites'), key: 'suites', width: 90 },
  { title: t('plan.columns.enabled'), key: 'is_enabled', width: 80 },
  { title: t('plan.columns.next_run_at'), key: 'next_run_at', width: 170 },
  { title: t('plan.columns.action'), key: 'action', width: 220, fixed: 'right' as const },
])

const runColumns = computed(() => [
  { title: t('plan.runs_columns.id'), dataIndex: 'id', width: 60 },
  { title: t('plan.runs_columns.trigger_type'), key: 'trigger_type', width: 100 },
  { title: t('plan.runs_columns.status'), key: 'status', width: 90 },
  { title: t('plan.runs_columns.summary'), key: 'summary', width: 120 },
  { title: t('plan.runs_columns.auto_bugs'), key: 'auto_bugs', width: 120 },
  { title: t('plan.runs_columns.duration_ms'), key: 'duration_ms', width: 90 },
  {
    title: t('plan.runs_columns.time'),
    dataIndex: 'created_at',
    width: 170,
    customRender: ({ text }: { text?: string }) => formatTime(text ?? ''),
  },
  { title: t('plan.runs_columns.export'), key: 'export', width: 205 },
])

const autoBugColumns = computed(() => [
  { title: t('plan.auto_bugs.col_case_id'), dataIndex: 'case_id', key: 'case_id', width: 90 },
  { title: t('plan.auto_bugs.col_bug_id'), key: 'bug_id', width: 180 },
  { title: t('plan.auto_bugs.col_duplicate'), key: 'duplicate', width: 100 },
  { title: t('plan.auto_bugs.col_attachment'), key: 'attachment_uploaded', width: 100 },
])

const planRunSuiteColumns = computed(() => [
  { title: t('plan.report.columns.suite_id'), dataIndex: 'suite_id', key: 'suite_id', width: 100 },
  { title: t('plan.report.columns.suite_run_id'), key: 'suite_run_id', width: 120 },
  { title: t('plan.report.columns.status'), key: 'status', width: 100 },
  { title: t('plan.report.columns.reason'), key: 'reason', width: 220 },
  { title: t('common.action'), key: 'action', width: 100 },
])

function scheduleLabel(type: string) {
  const key = `plan.schedule_types.${type}`
  const translated = t(key)
  return translated === key ? type : translated
}
function getSuiteRunReportName(item: Record<string, unknown>) {
  return String(item.suite_name || t('plan.report.suite_fallback', { id: item.suite_id ?? '-' }))
}

function getSuiteRunReportReason(item: Record<string, unknown>) {
  return String(item.error_message || item.error || item.reason || t('plan.report.no_reason'))
}

function openSuiteRun(item: Record<string, unknown>) {
  const runId = positiveInt(item.suite_run_id)
  if (!runId) return
  const query: Record<string, string> = { run_id: String(runId) }
  if (projectId.value) query.project_id = String(projectId.value)
  void router.push({ path: '/suites', query })
}

function resetCronEditor(expression?: string | null) {
  const parsed = parseCronPreset(expression)
  cronMode.value = parsed.mode
  cronHour.value = parsed.hour
  cronMinute.value = parsed.minute
  cronWeekday.value = parsed.weekday
  customCronExpression.value = parsed.customExpression
}

onMounted(async () => {
  try {
    const list = await projectApi.list()
    projects.value = list
    projectOptions.value = list.map((p: ProjectItem) => ({ label: p.name, value: p.id }))
    projectId.value = selectAvailableProjectId(projectIdFromQuery(route.query.project_id), list)
    await loadPlans()
    await openRequestedRun()
    applyHermesDraft()
  } catch (error: unknown) {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projectOptions.value = [
        { label: 'LexGuard Mobile Clean', value: 1 },
        { label: 'ATP 移动端核心业务', value: 2 },
      ]
      projectId.value = 1
      void loadPlans()
      return
    }
    projectOptions.value = []
    message.error(extractApiError(error, t('plan.msg.load_projects_failed')))
  }
})

function boundedStringArray(value: unknown, max: number) {
  if (!Array.isArray(value)) return []
  return value
    .filter((item): item is string => typeof item === 'string' && item.trim().length > 0)
    .map((item) => item.trim().slice(0, 512))
    .slice(0, max)
}

function boundedNumberArray(value: unknown, max: number) {
  if (!Array.isArray(value)) return []
  return value
    .filter((item): item is number => Number.isInteger(item) && item > 0)
    .slice(0, max)
}

function readHermesPlanDraft(): HermesPlanDraftHandoff | null {
  if (route.query.hermes_draft !== '1' || typeof window === 'undefined') return null
  const raw = window.history.state?.hermesPlanDraft
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const draftProjectId = positiveInt(value.projectId)
  const name = typeof value.name === 'string' ? value.name.trim().slice(0, 256) : ''
  if (!draftProjectId || !name) return null
  return {
    projectId: draftProjectId,
    name,
    objective: typeof value.objective === 'string' ? value.objective.trim().slice(0, 2000) : '',
    testPoints: boundedStringArray(value.testPoints, 16),
    moduleIds: boundedNumberArray(value.moduleIds, 16),
    caseIds: boundedNumberArray(value.caseIds, 16),
    regressionTaskIds: boundedStringArray(value.regressionTaskIds, 16),
    suiteIds: boundedNumberArray(value.suiteIds, 16),
  }
}

function clearHermesDraftMarker() {
  const query = { ...route.query }
  delete query.hermes_draft
  void router.replace({ query })
}

function applyHermesDraft() {
  if (route.query.hermes_draft !== '1') return
  const draft = readHermesPlanDraft()
  if (!draft || draft.projectId !== projectId.value) {
    clearHermesDraftMarker()
    return
  }
  if (!canEditProject(draft.projectId)) {
    clearHermesDraftMarker()
    return
  }
  openCreate()
  form.value.name = draft.name
  form.value.description = [draft.objective, ...draft.testPoints.map((point) => `• ${point}`)].filter(Boolean).join('\n')
  form.value.is_enabled = false
  selectedSuiteIds.value = draft.suiteIds
  hermesDraftScope.value = {
    modules: draft.moduleIds.length,
    cases: draft.caseIds.length,
    regressions: draft.regressionTaskIds.length,
  }
  hermesDraftLoaded.value = true
  clearHermesDraftMarker()
}

let plansLoadSeq = 0

async function loadPlans() {
  const seq = ++plansLoadSeq
  const targetProjectId = projectId.value
  selectedRowKeys.value = []
  if (!targetProjectId) {
    plans.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const list = await planApi.list({ project_id: targetProjectId })
    if (seq !== plansLoadSeq || projectId.value !== targetProjectId) return
    plans.value = list
  } catch (error: unknown) {
    if (seq !== plansLoadSeq || projectId.value !== targetProjectId) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      plans.value = [
        {
          id: 1,
          name: '每日定时自动化回归计划 (Nightly)',
          description: '每天凌晨 02:00 自动触发全量回归并生成测试报告',
          project_id: targetProjectId || 1,
          suite_ids: [{ suite_id: 1, sort: 0 }, { suite_id: 2, sort: 1 }],
          schedule_type: 'cron',
          cron_expression: '0 2 * * *',
          is_enabled: true,
          next_run_at: new Date(Date.now() + 28800000).toISOString(),
          auto_create_bugs: true,
          config: { execution_mode: 'parallel', fail_strategy: 'continue', max_workers: 3, min_pass_rate: 0.95 },
          created_at: new Date().toISOString(),
        },
      ] as unknown as PlanItem[]
      return
    }
    plans.value = []
    message.error(extractApiError(error, t('plan.msg.load_failed')))
  } finally {
    if (seq === plansLoadSeq) {
      loading.value = false
    }
  }
}

const captureSelection = useConfirmedSelection(projectId, selectedRowKeys, canEditSelectedPlans)

function confirmBatchDelete() {
  if (!selectedRowKeys.value.length || !canEditSelectedPlans.value) return
  Modal.confirm({
    title: t('plan.confirm_delete_batch', { count: selectedRowKeys.value.length }),
    okText: t('common.delete'),
    cancelText: t('common.cancel'),
    okButtonProps: { danger: true },
    onOk: captureSelection(handleBatchDelete),
  })
}

async function handleBatchDelete(ids: number[], isSameProject: () => boolean) {
  try {
    const result = await planApi.batchDelete(ids)
    if (!isSameProject()) return
    message.success(t('plan.msg.batch_delete_success', { processed: result.processed, requested: result.requested }))
    const removed = new Set(ids)
    selectedRowKeys.value = selectedRowKeys.value.filter(id => !removed.has(id))
    if (selectedRowKeys.value.length) {
      plans.value = plans.value.filter(row => !removed.has(row.id))
    } else {
      await loadPlans()
    }
  } catch (error: unknown) {
    if (isSameProject()) message.error(extractApiError(error, t('plan.msg.batch_delete_failed')))
  }
}

async function handleBatchToggle(isEnabled: boolean) {
  if (!selectedRowKeys.value.length || !canEditSelectedPlans.value) return
  try {
    const result = await planApi.batchToggle(selectedRowKeys.value, isEnabled)
    message.success(
      t('plan.msg.batch_toggle_success', {
        action: isEnabled ? t('common.enabled') : t('common.disabled'),
        processed: result.processed,
        requested: result.requested,
      }),
    )
    selectedRowKeys.value = []
    await loadPlans()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.batch_toggle_failed')))
  }
}

let suitesLoadSeq = 0
let envsLoadSeq = 0

async function loadSuites() {
  const seq = ++suitesLoadSeq
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    suiteOptions.value = []
    suitesLoading.value = false
    return
  }
  suitesLoading.value = true
  try {
    const list = await suiteApi.list({ project_id: targetProjectId })
    if (seq !== suitesLoadSeq || projectId.value !== targetProjectId) return
    suiteOptions.value = list.map((s: SuiteItem) => ({ label: s.name, value: s.id }))
  } catch (error: unknown) {
    if (seq !== suitesLoadSeq || projectId.value !== targetProjectId) return
    suiteOptions.value = []
    message.error(extractApiError(error, t('plan.msg.load_suites_failed')))
  } finally {
    if (seq === suitesLoadSeq) {
      suitesLoading.value = false
    }
  }
}

async function loadEnvs() {
  const seq = ++envsLoadSeq
  const targetProjectId = projectId.value
  if (!targetProjectId) {
    envOptions.value = []
    envLoading.value = false
    return
  }
  envLoading.value = true
  try {
    const list = await environmentApi.list(targetProjectId)
    if (seq !== envsLoadSeq || projectId.value !== targetProjectId) return
    envOptions.value = list.map((e: EnvironmentItem) => ({ label: e.name, value: e.id }))
  } catch (error: unknown) {
    if (seq !== envsLoadSeq || projectId.value !== targetProjectId) return
    envOptions.value = []
    message.error(extractApiError(error, t('plan.msg.load_envs_failed')))
  } finally {
    if (seq === envsLoadSeq) {
      envLoading.value = false
    }
  }
}

function openCreate() {
  if (!canEditProject(projectId.value)) return
  hermesDraftLoaded.value = false
  hermesDraftScope.value = { modules: 0, cases: 0, regressions: 0 }
  isEdit.value = false
  editingPlan.value = null
  form.value = {
    name: '',
    description: '',
    schedule_type: 'manual',
    cron_expression: '',
    is_enabled: true,
    auto_create_bugs: false,
    env_id: null,
    config: createDefaultPlanConfig(),
  }
  selectedSuiteIds.value = []
  resetCronEditor('0 9 * * *')
  formOpen.value = true
  loadSuites()
  loadEnvs()
}

function openEdit(record: PlanItem) {
  if (!canEditProject(record.project_id)) return
  hermesDraftLoaded.value = false
  hermesDraftScope.value = { modules: 0, cases: 0, regressions: 0 }
  isEdit.value = true
  editingPlan.value = record
  form.value = {
    name: record.name,
    description: record.description ?? '',
    schedule_type: record.schedule_type,
    cron_expression: record.cron_expression ?? '',
    is_enabled: record.is_enabled,
    auto_create_bugs: record.auto_create_bugs ?? false,
    env_id: record.env_id ?? null,
    config: normalizePlanConfig(record.config ?? null),
  }
  resetCronEditor(record.cron_expression)
  selectedSuiteIds.value = (record.suite_ids || []).map((s) => s.suite_id)
  formOpen.value = true
  loadSuites()
  loadEnvs()
}

async function handleSave() {
  if (saving.value) return
  const targetPid = isEdit.value && editingPlan.value ? editingPlan.value.project_id : projectId.value
  if (!canEditProject(targetPid)) return
  const validationError = getPlanSaveValidationError(
    form.value,
    selectedSuiteIds.value,
    cronValidationError.value,
  )
  if (validationError === 'name') {
    message.warning(t('plan.msg.name_required'))
    return
  }
  if (validationError === 'suite') {
    message.warning(t('plan.msg.suite_required'))
    return
  }
  if (validationError === 'cron') {
    message.warning(cronValidationError.value)
    return
  }
  if (form.value.schedule_type === 'cron') {
    form.value.cron_expression = cronPreviewExpression.value
  }

  const submittedForm = form.value
  const updating = isEdit.value
  saving.value = true
  try {
    const payload = buildPlanMutationPayload(form.value, selectedSuiteIds.value)
    if (isEdit.value && editingPlan.value) {
      await planApi.update(editingPlan.value.id, payload)
    } else {
      await planApi.create({ ...payload, project_id: projectId.value })
    }
    message.success(updating ? t('plan.msg.update_success') : t('plan.msg.create_success'))
    if (form.value === submittedForm) formOpen.value = false
    void loadPlans()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.save_failed')))
  } finally {
    saving.value = false
  }
}

async function handleRun(record: PlanItem) {
  if (!canEditProject(record.project_id)) return
  runningId.value = record.id
  try {
    await planApi.run(record.id)
    message.success(t('plan.msg.run_started'))
    void loadPlans()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.run_failed')))
  } finally {
    runningId.value = null
  }
}

async function handleDelete(id: number, targetProjectId?: number) {
  const pid = targetProjectId ?? plans.value.find((p) => p.id === id)?.project_id ?? projectId.value
  if (!canEditProject(pid)) return
  try {
    await planApi.delete(id)
    message.success(t('plan.msg.delete_success'))
    void loadPlans()
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.delete_failed')))
  }
}

let runsLoadSeq = 0

async function viewRuns(record: PlanItem) {
  const seq = ++runsLoadSeq
  activeRunPlanId.value = record.id
  runsOpen.value = true
  runsLoading.value = true
  expandedRunKeys.value = []
  planRuns.value = []
  try {
    const runs = await planApi.listRuns({ plan_id: record.id })
    if (seq !== runsLoadSeq || activeRunPlanId.value !== record.id) return
    planRuns.value = runs
  } catch (error: unknown) {
    if (seq !== runsLoadSeq || activeRunPlanId.value !== record.id) return
    planRuns.value = []
    message.error(extractApiError(error, t('plan.msg.load_runs_failed')))
  } finally {
    if (seq === runsLoadSeq) {
      runsLoading.value = false
    }
  }
}

async function openRequestedRun() {
  const runId = positiveInt(route.query.run_id)
  if (!runId) return
  try {
    const run = await planApi.getRun(runId)
    const plan = plans.value.find((item) => item.id === run.plan_id)
    if (!plan) return
    await viewRuns(plan)
    expandedRunKeys.value = [runId]
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.load_runs_failed')))
  }
}

function onRunExpand(expanded: boolean, record: PlanRunItem) {
  if (expanded) {
    expandedRunKeys.value = [record.id]
    return
  }
  expandedRunKeys.value = expandedRunKeys.value.filter(id => id !== record.id)
}

async function handleExportPlanRunHtml(runId: number) {
  exportingPlanRunHtmlId.value = runId
  try {
    const blob = await planApi.exportRunHtml(runId)
    downloadBlob(blob, `plan-run-${runId}-report.html`)
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.export_html_failed')))
  } finally {
    exportingPlanRunHtmlId.value = null
  }
}

async function handleExportPlanRunPdf(runId: number) {
  exportingPlanRunPdfId.value = runId
  try {
    const blob = await planApi.exportRunPdf(runId)
    downloadBlob(blob, `plan-run-${runId}-report.pdf`)
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.export_pdf_failed')))
  } finally {
    exportingPlanRunPdfId.value = null
  }
}

async function handleExportPlanRunJunit(runId: number) {
  exportingPlanRunJunitId.value = runId
  try {
    const blob = await planApi.exportRunJunit(runId)
    downloadBlob(blob, `plan-run-${runId}-junit.xml`)
  } catch (error: unknown) {
    message.error(extractApiError(error, t('plan.msg.export_junit_failed')))
  } finally {
    exportingPlanRunJunitId.value = null
  }
}

async function copySecret() {
  const secret = editingPlan.value?.webhook_secret
  if (!secret) return
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(secret)
      message.success(t('plan.msg.secret_copied'))
      return
    }
    throw new Error('Clipboard API unavailable')
  } catch (error: unknown) {
    try {
      if (typeof document !== 'undefined') {
        const textarea = document.createElement('textarea')
        textarea.value = secret
        textarea.style.position = 'fixed'
        textarea.style.opacity = '0'
        document.body.appendChild(textarea)
        textarea.select()
        const copied = typeof document.execCommand === 'function' && document.execCommand('copy')
        textarea.remove()
        if (copied) {
          message.success(t('plan.msg.secret_copied'))
          return
        }
      }
      message.error(extractApiError(error, isEn.value ? 'Copy failed, please copy manually' : '复制失败，请手动复制'))
    } catch (fallbackError: unknown) {
      message.error(extractApiError(fallbackError, isEn.value ? 'Copy failed, please copy manually' : '复制失败，请手动复制'))
    }
  }
}

async function refreshPlanRecovery() {
  const targetPlanId = activeRunPlanId.value
  if (!targetPlanId) return
  const seq = ++runsLoadSeq
  try {
    const runs = await planApi.listRuns({ plan_id: targetPlanId })
    if (seq !== runsLoadSeq || activeRunPlanId.value !== targetPlanId) return
    planRuns.value = runs
  } catch (error: unknown) {
    if (seq !== runsLoadSeq || activeRunPlanId.value !== targetPlanId) return
    message.error(error instanceof Error ? error.message : String(error))
  }
}
</script>

<style scoped>
.plan-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.plan-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  min-height: 48px;
  padding: var(--space-2) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.toolbar-icon {
  color: var(--c-primary);
  font-size: 16px;
}
.toolbar-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
  color: var(--c-text);
  white-space: nowrap;
}
.toolbar-divider {
  color: var(--c-text-tertiary);
  font-size: 13px;
}
.toolbar-subtitle {
  color: var(--c-text-secondary);
  font-size: 12px;
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  flex-shrink: 0;
}
.plan-bento-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);
  margin-bottom: var(--space-4);
}
.kpi-label-row {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
.kpi-help-icon {
  color: var(--c-text-tertiary);
  font-size: 12px;
  cursor: help;
}
.plan-cron-expr {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text-tertiary);
  margin-left: var(--space-1);
}
.plan-next-run-active {
  color: var(--c-primary);
  font-weight: 600;
  font-size: 13px;
}
.plan-next-run-muted {
  color: var(--c-text-tertiary);
  font-size: 12px;
}
@media (max-width: 900px) {
  .plan-bento-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
@media (max-width: 480px) {
  .plan-bento-grid {
    grid-template-columns: 1fr;
  }
}

.cron-help-text {
  margin-top: 4px;
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.auto-bugs-panel {
  padding: 8px 0;
}

.auto-bugs-title {
  font-weight: 600;
  margin-bottom: 8px;
  color: var(--c-text-secondary);
}

.drawer-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.table-empty-guide {
  padding: var(--space-4) var(--space-3);
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.55;
}
</style>
