<template>
  <div class="page-shell ui-workbench">
    <header class="ui-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-identity">
          <DesktopOutlined class="toolbar-icon" />
          <span class="toolbar-name">{{ t('ui_workbench.title') }}</span>
        </div>
        <div class="toolbar-project">
          <label class="sr-only">{{ t('ui_workbench.project_label') }}</label>
          <a-select
            v-model:value="projectSelectId"
            :options="projectOptions"
            allow-clear
            size="small"
            class="project-select-dropdown"
            :placeholder="t('ui_workbench.project_placeholder')"
            @change="handleProjectChange"
          />
        </div>
        <div class="toolbar-status">
          <a-tooltip :title="workerHint">
            <span class="live-dot" :class="{ muted: !workerReady }" />
            <span>{{ workerLabel }}</span>
          </a-tooltip>
          <span v-if="selectedProjectName" class="project-pill-tag">{{ selectedProjectName }}</span>
        </div>
      </div>

      <div class="toolbar-right">
        <a-button size="small" :loading="loading" class="toolbar-btn" @click="refreshWorkbench">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button v-if="selectedProjectId" size="small" class="toolbar-btn" @click="historyDrawerOpen = true">
          <HistoryOutlined />
          {{
            webDraftCount
              ? t('recording_history.open_button_with_count', { count: webDraftCount })
              : t('recording_history.open_button')
          }}
        </a-button>
        <a-button size="small" class="toolbar-btn" @click="() => openAssets()">
          <SettingOutlined /> {{ t('ui_workbench.asset_management') }}
        </a-button>
      </div>
    </header>

    <a-alert
      v-if="workerStatusError"
      class="worker-alert"
      type="warning"
      show-icon
      :message="t('ui_workbench.worker_status_error')"
      :description="workerStatusError"
    />
    <a-alert
      v-if="selectedProjectId && !canModify"
      class="readonly-alert"
      type="info"
      show-icon
      :message="t('ui_workbench.readonly_title')"
      :description="t('ui_workbench.readonly_description')"
    />
    <a-empty v-if="!selectedProjectId" class="project-empty" :description="t('ui_workbench.select_project_hint')" />

    <template v-else>
      <a-alert
        v-if="recoverableDraftBanner && !draftBannerDismissed"
        class="recording-draft-alert"
        type="info"
        show-icon
        :message="t('recording_history.draft_banner_title', { title: recoverableDraftBanner.title })"
      >
        <template #description>
          <div class="draft-banner-body">
            <span>
              {{
                t('recording_history.draft_banner_meta', {
                  steps: recoverableDraftBanner.stepsCount,
                  assertions: recoverableDraftBanner.assertionCount,
                })
              }}
            </span>
            <span
              v-if="recoverableDraftBanner.traceUrl || recoverableDraftBanner.harUrl || recoverableDraftBanner.reportUrl"
              class="draft-banner-artifacts"
            >
              <a
                v-if="recoverableDraftBanner.traceUrl"
                :href="recoverableDraftBanner.traceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="draft-artifact-link"
              >
                {{ t('recording_history.artifact_trace') }}
              </a>
              <a
                v-if="recoverableDraftBanner.harUrl"
                :href="recoverableDraftBanner.harUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="draft-artifact-link"
              >
                {{ t('recording_history.artifact_har') }}
              </a>
              <a
                v-if="recoverableDraftBanner.reportUrl"
                :href="recoverableDraftBanner.reportUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="draft-artifact-link"
              >
                {{ t('recording_history.artifact_report') }}
              </a>
            </span>
            <a-space size="small" wrap class="draft-banner-actions">
              <a-button
                type="primary"
                size="small"
                :disabled="!canModify || !recoverableDraftBanner.stepsCount"
                @click="restoreRecoverableDraft"
              >
                {{ t('recording_history.restore_to_case') }}
              </a-button>
              <a-button size="small" @click="historyDrawerOpen = true">
                {{ t('recording_history.open_button') }}
              </a-button>
              <a-button
                v-if="canModify"
                size="small"
                type="text"
                danger
                data-test="discard-draft-btn"
                @click="discardRecoverableDraft"
              >
                {{ t('recording_history.discard_draft') }}
              </a-button>
              <a-button size="small" type="text" @click="dismissDraftBanner">
                {{ t('recording_history.dismiss_banner') }}
              </a-button>
            </a-space>
          </div>
        </template>
      </a-alert>

      <section class="signal-grid" aria-label="UI workspace summary">
        <div class="signal-card signal-card-primary">
          <span class="signal-label">{{ t('ui_workbench.signals.web_cases') }}</span>
          <strong>{{ webCases.length }}</strong>
          <span class="signal-note">{{ t('ui_workbench.signals.project_scope') }}</span>
        </div>
        <div class="signal-card">
          <span class="signal-label">{{ t('ui_workbench.signals.ready_cases') }}</span>
          <strong>{{ readyCaseCount }}</strong>
          <span class="signal-note">{{ t('ui_workbench.signals.script_ready') }}</span>
        </div>
        <div class="signal-card">
          <span class="signal-label">{{ t('ui_workbench.signals.web_assets') }}</span>
          <strong>{{ assetCount }}</strong>
          <span class="signal-note">{{ t('ui_workbench.signals.asset_breakdown', { elements: elements.length, objects: pageObjects.length, baselines: baselines.length }) }}</span>
        </div>
        <div class="signal-card signal-card-run">
          <span class="signal-label">{{ t('ui_workbench.signals.recent_pass_rate') }}</span>
          <strong>{{ recentPassRate }}%</strong>
          <span class="signal-note">{{ recentRuns.length ? t('ui_workbench.signals.recent_runs', { count: recentRuns.length }) : t('ui_workbench.signals.no_runs') }}</span>
        </div>
      </section>

      <section class="studio-grid">
        <aside class="module-rail panel">
          <h2>{{ t('ui_workbench.module_title') }}</h2>
          <ModuleTree
            :key="selectedProjectId"
            :project-id="selectedProjectId"
            show-reset
            :reset-disabled="!selectedModuleId"
            :editable="canModify"
            @select="handleModuleSelect"
            @reset="handleModuleReset"
          />

          <div class="rail-divider" />
          <div class="asset-links">
            <button type="button" @click="openAssets('elements')"><span class="asset-link-mark mint" />{{ t('ui_workbench.element_assets') }}<strong>{{ elements.length }}</strong></button>
            <button type="button" @click="openAssets('page_objects')"><span class="asset-link-mark coral" />{{ t('ui_workbench.page_objects') }}<strong>{{ pageObjects.length }}</strong></button>
            <button type="button" @click="openAssets('visual_baselines')"><span class="asset-link-mark violet" />{{ t('ui_workbench.visual_baselines') }}<strong>{{ baselines.length }}</strong></button>
          </div>
        </aside>

        <main class="browser-console panel">
          <div class="console-head">
            <div>
              <h2>{{ selectedModuleId ? t('ui_workbench.selected_module', { name: selectedModuleName }) : t('ui_workbench.all_cases') }}</h2>
            </div>
            <div class="console-actions">
              <a-button :disabled="!canModify || !Object.keys(moduleNameMap).length" @click="openCreateCase">
                <PlusOutlined /> {{ t('ui_workbench.new_case') }}
              </a-button>
              <a-button type="primary" :disabled="!canRecord" @click="openRecorder('case')">
                <VideoCameraOutlined /> {{ t('ui_workbench.record_case') }}
              </a-button>
            </div>
          </div>

          <div class="browser-launch-bar">
            <a-input v-model:value="recordingUrl" :placeholder="t('ui_workbench.url_placeholder')" style="flex: 1">
              <template #prefix><GlobalOutlined /></template>
            </a-input>
            <a-button :disabled="!canRecord" @click="openRecorder('case')"><VideoCameraOutlined /> {{ t('ui_workbench.record_steps') }}</a-button>
            <a-button :disabled="!canRecord" @click="openRecorder('baseline')"><EyeOutlined /> {{ t('ui_workbench.capture_baseline') }}</a-button>
          </div>

          <div v-if="recordedAssetCount" class="recorded-note">
            <CheckCircleOutlined /> {{ t('ui_workbench.recorded_assets', { count: recordedAssetCount }) }}
          </div>

          <div class="case-list-head">
            <span>{{ t('ui_workbench.case_catalog') }}</span>
            <span>{{ t('ui_workbench.case_count', { count: webCases.length }) }}</span>
          </div>
          <div v-if="webCases.length" class="case-list">
            <button
              v-for="item in webCases"
              :key="item.id"
              type="button"
              class="case-row"
              :aria-label="`${t('common.view_detail')}：${item.name}`"
              :class="{ selected: item.id === selectedCaseId }"
              @click="selectCase(item)"
            >
              <span class="case-row-mark" :class="item.id === selectedCaseId ? 'active' : ''" />
              <span class="case-row-main">
                <strong>{{ item.name }}</strong>
                <small>{{ item.case_code }} · {{ moduleNameMap[item.module_id] || t('ui_workbench.module_fallback', { id: item.module_id }) }}</small>
              </span>
              <span class="case-row-meta">
                <a-tag :color="item.script_status === 'generated' ? 'green' : 'orange'">{{ item.script_status === 'generated' ? t('ui_workbench.script_ready') : t('ui_workbench.script_missing') }}</a-tag>
                <span class="case-level">{{ t(`case.levels.${item.case_level}`) }}</span>
              </span>
            </button>
          </div>
          <a-empty v-else :description="t('ui_workbench.empty_cases')" />

          <section v-if="selectedCase" class="case-detail">
            <div class="detail-head">
              <div>
                <span class="case-code">{{ selectedCase.case_code }}</span>
                <h3>{{ selectedCase.name }}</h3>
              </div>
              <a-space>
                <a-select
                  v-if="isClientMode"
                  v-model:value="webExecutionTarget"
                  size="small"
                  style="min-width: 196px"
                  data-testid="web-execution-target-select"
                  :options="webExecutionTargetOptions"
                />
                <a-button size="small" @click="router.push({ name: 'case-detail', params: { caseId: selectedCase.id } })"><EyeOutlined /> {{ t('common.view_detail') }}</a-button>
                <a-button size="small" :disabled="!canModify" @click="openEditCase"><SettingOutlined /> {{ t('ui_workbench.edit_case') }}</a-button>
                <a-button type="primary" size="small" :disabled="!canRunSelected" :loading="runLoading" @click="runSelectedCase"><PlayCircleOutlined /> {{ t('ui_workbench.run_case') }}</a-button>
              </a-space>
            </div>
            <div class="detail-meta">
              <span>{{ moduleNameMap[selectedCase.module_id] || selectedModuleName || t('ui_workbench.module_fallback', { id: selectedCase.module_id }) }}</span>
              <span>{{ t(`case.levels.${selectedCase.case_level}`) }}</span>
              <span>{{ selectedConfig.browser || 'chromium' }}</span>
              <span>{{ selectedConfig.headless === false ? t('ui_workbench.headed') : t('ui_workbench.headless') }}</span>
            </div>
            <div class="trace-strip detail-trace">
              <span class="trace-step trace-active"><b>01</b>{{ t('ui_workbench.trace.record') }}</span>
              <span class="trace-line" />
              <span class="trace-step trace-active"><b>02</b>{{ t('ui_workbench.trace.configure') }}</span>
              <span class="trace-line" />
              <span class="trace-step" :class="{ 'trace-active': selectedRuns.length }"><b>03</b>{{ t('ui_workbench.trace.observe') }}</span>
            </div>
            <div class="step-preview">
              <div class="step-preview-head"><strong>{{ t('ui_workbench.step_preview') }}</strong><span>{{ t('ui_workbench.step_count', { count: selectedSteps.length }) }}</span></div>
              <div v-if="selectedSteps.length" class="step-chips">
                <span v-for="(step, index) in selectedSteps.slice(0, 8)" :key="`${step.action}-${index}`" class="step-chip"><b>{{ index + 1 }}</b>{{ step.action }}</span>
                <span v-if="selectedSteps.length > 8" class="step-chip more">+{{ selectedSteps.length - 8 }}</span>
              </div>
              <a-empty v-else :description="t('ui_workbench.no_steps')" />
            </div>
            <div class="config-grid">
              <div><span>{{ t('ui_workbench.browser') }}</span><strong>{{ selectedConfig.browser || 'chromium' }}</strong></div>
              <div><span>{{ t('ui_workbench.viewport') }}</span><strong>{{ selectedViewport }}</strong></div>
              <div><span>{{ t('ui_workbench.trace_status') }}</span><strong>{{ selectedRuns.some((run) => Boolean(run.trace_id)) ? t('ui_workbench.connected') : t('ui_workbench.created_on_run') }}</strong></div>
              <div><span>{{ t('ui_workbench.script_status') }}</span><strong>{{ selectedCase.script_status === 'generated' ? t('ui_workbench.script_ready') : t('ui_workbench.script_missing') }}</strong></div>
            </div>
          </section>
          <a-spin v-if="detailLoading" class="detail-loading" />
        </main>

        <aside class="observe-rail panel">
          <h2>{{ t('ui_workbench.observe_title') }}</h2>
          <div class="observe-metric-row">
            <div><strong>{{ failedRunCount }}</strong><span>{{ t('ui_workbench.failed_runs') }}</span></div>
            <div><strong>{{ traceRunCount }}</strong><span>{{ t('ui_workbench.trace_runs') }}</span></div>
          </div>
          <div class="rail-divider" />
          <div class="panel-kicker">{{ t('ui_workbench.recent_runs') }}</div>
          <div v-if="recentRuns.length" class="run-list">
            <button v-for="run in recentRuns.slice(0, 7)" :key="run.id" type="button" class="run-row" @click="openRunDetail(run.id)">
              <span class="run-status-dot" :class="`status-${run.status}`" />
              <span class="run-row-main"><strong>{{ run.case_name || t('ui_workbench.run_case_fallback', { id: run.id }) }}</strong><small>#{{ run.id }} · {{ formatTime(run.created_at) }} · {{ runStatusLabel(run.status) }}</small></span>
              <span class="run-arrow">↗</span>
            </button>
          </div>
          <a-empty v-else :description="t('ui_workbench.no_runs')" />
          <a-button block class="observe-all" @click="openRunList"><HistoryOutlined /> {{ t('ui_workbench.view_all_runs') }}</a-button>
        </aside>
      </section>

      <section class="asset-band panel">
        <div class="asset-band-head">
          <div><h2>{{ t('ui_workbench.asset_title') }}</h2></div>
          <a-button type="link" @click="() => openAssets()">{{ t('ui_workbench.open_assets') }} ↗</a-button>
        </div>
        <div class="asset-band-grid">
          <button type="button" class="asset-card asset-card-mint" @click="openAssets('elements')"><strong>{{ t('ui_workbench.element_assets') }}</strong><b>{{ elements.length }}</b></button>
          <button type="button" class="asset-card asset-card-coral" @click="openAssets('page_objects')"><strong>{{ t('ui_workbench.page_objects') }}</strong><b>{{ pageObjects.length }}</b></button>
          <button type="button" class="asset-card asset-card-violet" @click="openAssets('visual_baselines')"><strong>{{ t('ui_workbench.visual_baselines') }}</strong><b>{{ baselines.length }}</b></button>
          <div class="asset-card asset-card-note"><strong>{{ t('ui_workbench.diagnostics') }}</strong><span class="diagnostic-tags"><a-tag v-if="failedAssetCount" color="orange">{{ t('ui_workbench.asset_failures', { count: failedAssetCount }) }}</a-tag><a-tag v-else color="green">{{ t('ui_workbench.assets_healthy') }}</a-tag><a-tag>{{ t('ui_workbench.trace_network') }}</a-tag></span></div>
        </div>
      </section>
    </template>

    <WebRecorderModal
      :open="recorderOpen"
      :project-id="selectedProjectId"
      :initial-url="recordingUrl"
      :show-capture="recorderMode === 'baseline'"
      :auto-apply="false"
      :source="recorderMode === 'baseline' ? 'assets' : 'workbench'"
      @close="handleRecorderClose"
      @recorded="handleRecorded"
      @stopped="handleRecorderStopped"
      @captured="handleScreenshotCaptured"
    />
    <WebCaseDrawer
      :open="caseDrawerOpen"
      :module-id="caseDrawerModuleId"
      :modules="moduleTree"
      :project-id="selectedProjectId"
      :edit-case="editingCase"
      :initial-name="initialCaseName"
      :initial-description="initialCaseDescription"
      :initial-steps="initialCaseSteps"
      :initial-asset-ids="initialCaseAssetIds"
      :initial-browser="initialCaseBrowser"
      :initial-draft-updated-at="initialDraftUpdatedAt"
      :recording-record-id="activeRecordingRecordId"
      @close="handleCaseDrawerClose"
      @saved="handleCaseSaved"
    />
    <RecordingHistoryDrawer
      v-model:open="historyDrawerOpen"
      :project-id="selectedProjectId"
      kind="web"
      mode="manage"
      :can-modify="canModify"
      @restore="handleRestoreFromHistory"
      @open-case="openCaseById"
      @deleted="handleRecordDeleted"
      @loaded="syncRecordingRecords"
    />
    <a-modal
      v-model:open="runModalOpen"
      :title="t('case.run_modal_title')"
      :ok-text="t('ui_workbench.run_case')"
      :confirm-loading="runLoading"
      :ok-button-props="{ disabled: runEnvLoading }"
      :mask-closable="false"
      @ok="confirmRun"
      @cancel="cancelRun"
    >
      <p>{{ t('case.run_modal_tip') }}</p>
      <a-select
        v-model:value="runEnvId"
        :placeholder="t('case.no_environment')"
        :options="runEnvOptions"
        :loading="runEnvLoading"
        allow-clear
        style="width: 100%"
      />
    </a-modal>
    <a-modal
      v-model:open="baselineModalOpen"
      :title="t('ui_workbench.baseline_modal_title')"
      :confirm-loading="baselineSaving"
      :mask-closable="false"
      @ok="saveBaseline"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('ui_workbench.baseline_name')" required><a-input v-model:value="baselineName" /></a-form-item>
        <a-form-item :label="t('ui_workbench.baseline_url')"><a-input v-model:value="baselinePageUrl" /></a-form-item>
        <a-row :gutter="12">
          <a-col :span="12"><a-form-item :label="t('ui_workbench.threshold')"><a-input-number v-model:value="baselineThreshold" :min="0" :max="1" :step="0.001" style="width: 100%" /></a-form-item></a-col>
          <a-col :span="12"><a-form-item :label="t('ui_workbench.pixel_threshold')"><a-input-number v-model:value="baselinePixelThreshold" :min="0" :max="255" style="width: 100%" /></a-form-item></a-col>
        </a-row>
        <a-alert v-if="baselineFile" type="success" show-icon :message="baselineFile.name" />
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import {
  CheckCircleOutlined,
  DesktopOutlined,
  EyeOutlined,
  GlobalOutlined,
  HistoryOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  SettingOutlined,
  VideoCameraOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import {
  caseApi,
  environmentApi,
  projectApi,
  recordingRecordApi,
  runApi,
  webAssetsApi,
  webRecordingApi,
  webVisualApi,
  type CaseDetailItem,
  type CaseSummaryItem,
  type ModuleTreeItem,
  type ProjectItem,
  type RecordingRecordItem,
  type RunDetailItem,
  type WebElementAssetItem,
  type WebPageObjectItem,
  type WebRecordingItem,
  type WebRecordingStep,
  type WebRecordingWorkersResponse,
  type WebVisualBaselineItem,
} from '@/api'
import ModuleTree from '@/components/common/ModuleTree.vue'
import RecordingHistoryDrawer from '@/components/common/RecordingHistoryDrawer.vue'
import WebRecorderModal from '@/components/common/WebRecorderModal.vue'
import WebCaseDrawer from '@/views/case/WebCaseDrawer.vue'
import {
  clearLocalRecordingDraft,
  loadLastWebCaseModuleId,
  loadLocalRecordingDraft,
  safeArtifactUrl,
  saveLocalRecordingDraft,
  type LocalRecordingDraft,
} from '@/utils/recordingDraft'
import { canEditProjectByRole } from '@/utils/permissions'
import { extractApiError } from '@/utils/apiError'
import { buildEnvironmentOptions, buildRunDetailLocation, buildRunPayload } from '@/utils/caseExecution'
import { useAuthStore } from '@/stores/auth'
import { useClientApp } from '@/composables/useClientApp'

type SelectOption<T extends string | number> = { label: string; value: T }
type RecorderMode = 'case' | 'baseline'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { clientInfo, isClientMode, webPlaywrightAvailable, refreshClientInfo } = useClientApp()
const webExecutionTarget = ref<'auto' | 'server'>('auto')
const webExecutionTargetOptions = computed(() => [
  {
    label: webPlaywrightAvailable.value
      ? t('ui_workbench.execution_target_local')
      : t('ui_workbench.execution_target_fallback_tip'),
    value: 'auto' as const,
  },
  { label: t('ui_workbench.execution_target_server'), value: 'server' as const },
])

const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(positiveInt(route.query.project_id))
const selectedModuleId = ref<number | null>(positiveInt(route.query.module_id))
const moduleTree = ref<ModuleTreeItem[]>([])
const moduleNameMap = ref<Record<number, string>>({})
const draftTargetModuleId = ref<number | null>(null)
const caseDrawerModuleId = computed(() => draftTargetModuleId.value ?? selectedModuleId.value)
const webCases = ref<CaseSummaryItem[]>([])
const recentRuns = ref<RunDetailItem[]>([])
const elements = ref<WebElementAssetItem[]>([])
const pageObjects = ref<WebPageObjectItem[]>([])
const baselines = ref<WebVisualBaselineItem[]>([])
const workerStatus = ref<WebRecordingWorkersResponse | null>(null)
const workerStatusError = ref('')
const selectedCaseId = ref<number | null>(null)
const selectedCaseDetail = ref<CaseDetailItem | null>(null)
const keyword = ref('')
const recordingUrl = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const workerLoading = ref(false)
const runLoading = ref(false)
const runModalOpen = ref(false)
const runEnvLoading = ref(false)
const runEnvId = ref<number>()
const runEnvOptions = ref<SelectOption<number>[]>([])
const pendingRun = ref<{ caseId: number; projectId: number } | null>(null)
let runSelectionSequence = 0
const recorderOpen = ref(false)
const recorderMode = ref<RecorderMode>('case')
const recordedDraftSteps = ref<WebRecordingStep[]>([])
const recordedAssetCount = ref(0)
const caseDrawerOpen = ref(false)
const editingCase = ref<CaseSummaryItem | null>(null)
const initialCaseName = ref('')
const initialCaseDescription = ref('')
const initialCaseSteps = ref<WebRecordingStep[]>([])
const initialCaseBrowser = ref<string>()
const initialDraftUpdatedAt = ref<string>()
const baselineModalOpen = ref(false)
const baselineSaving = ref(false)
const baselineFile = ref<File | null>(null)
const baselineName = ref('')
const baselinePageUrl = ref('')
const baselineThreshold = ref(0.01)
const baselinePixelThreshold = ref(10)
let loadSequence = 0
let detailSequence = 0
let moduleSequence = 0
let projectDataSequence = 0

const projectSelectId = computed<number | undefined>({
  get: () => selectedProjectId.value ?? undefined,
  set: (value) => { selectedProjectId.value = positiveInt(value) },
})
const projectOptions = computed<SelectOption<number>[]>(() => projects.value.map((item) => ({ label: item.name, value: item.id })))
const selectedProject = computed(() => projects.value.find((item) => item.id === selectedProjectId.value))
const selectedProjectName = computed(() => selectedProject.value?.name || '')
const selectedModuleName = computed(() => selectedModuleId.value ? (moduleNameMap.value[selectedModuleId.value] || t('ui_workbench.module_fallback', { id: selectedModuleId.value })) : '')
const canModify = computed(() => canEditProjectByRole(auth.user?.role, selectedProject.value?.current_user_role))
const workerReady = computed(() => Boolean(workerStatus.value && (workerStatus.value.mode !== 'worker' || workerStatus.value.ready)))
const workerLabel = computed(() => {
  if (!workerStatus.value) return t('ui_workbench.worker_checking')
  if (workerStatus.value.mode !== 'worker') return t('ui_workbench.worker_local')
  return workerStatus.value.ready ? t('ui_workbench.worker_ready', { count: workerStatus.value.available_count }) : t('ui_workbench.worker_unavailable')
})
const workerHint = computed(() => workerStatus.value?.mode === 'worker' ? t('ui_workbench.worker_remote_hint') : t('ui_workbench.worker_local_hint'))
const canRecord = computed(() => Boolean(canModify.value && workerReady.value))
const selectedCase = computed(() => webCases.value.find((item) => item.id === selectedCaseId.value) || null)
const selectedConfig = computed<Record<string, unknown>>(() =>
  selectedCaseDetail.value?.id === selectedCaseId.value ? (selectedCaseDetail.value?.config || {}) : {},
)
const selectedSteps = computed<WebRecordingStep[]>(() => Array.isArray(selectedConfig.value.steps) ? selectedConfig.value.steps as WebRecordingStep[] : [])
const selectedViewport = computed(() => {
  const viewport = selectedConfig.value.viewport
  if (!viewport || typeof viewport !== 'object') return '1280 × 720'
  const value = viewport as { width?: unknown; height?: unknown }
  return `${Number(value.width || 1280)} × ${Number(value.height || 720)}`
})
const selectedRuns = computed(() => selectedCaseId.value ? recentRuns.value.filter((run) => run.case_id === selectedCaseId.value) : [])
const readyCaseCount = computed(() => webCases.value.filter((item) => item.is_ready_for_execution).length)
const assetCount = computed(() => elements.value.length + pageObjects.value.length + baselines.value.length)
const failedAssetCount = computed(() => elements.value.filter((item) => Boolean(item.last_failed_at)).length)
const failedRunCount = computed(() => recentRuns.value.filter((run) => ['failed', 'error'].includes(run.status)).length)
const traceRunCount = computed(() => recentRuns.value.filter((run) => Boolean(run.trace_id)).length)
const recentPassRate = computed(() => {
  if (!recentRuns.value.length) return 0
  return Math.round((recentRuns.value.filter((run) => run.status === 'passed').length / recentRuns.value.length) * 100)
})

function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function flattenModules(items: ModuleTreeItem[], result: Record<number, string> = {}) {
  for (const item of items) {
    result[item.id] = item.name
    flattenModules(item.children || [], result)
  }
  return result
}

function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

const recordingRecords = ref<RecordingRecordItem[]>([])
const historyDrawerOpen = ref(false)
const draftBannerDismissed = ref(false)
const activeRecordingRecordId = ref<number | null>(null)
const localDraftRecord = ref<LocalRecordingDraft | null>(null)
const recordedAssetIds = ref<number[]>([])
const initialCaseAssetIds = ref<number[]>([])
let recordLoadSequence = 0

function isAssertionAction(action: unknown) {
  return String(action || '').startsWith('assert_')
}

function hasRecordArtifacts(record: RecordingRecordItem) {
  return Boolean(
    safeArtifactUrl(record.artifacts?.trace?.url)
    || safeArtifactUrl(record.artifacts?.har?.url)
    || safeArtifactUrl(record.artifacts?.report?.url),
  )
}

const webDraftCount = computed(() => {
  const serverDrafts = recordingRecords.value.filter(
    (item) => item.kind === 'web' && item.source !== 'assets' && item.status === 'draft',
  ).length
  if (serverDrafts > 0) return serverDrafts
  return localDraftRecord.value?.steps.length ? 1 : 0
})

const recoverableDraftBanner = computed(() => {
  const projectId = selectedProjectId.value
  if (!projectId) return null
  const serverDraft = recordingRecords.value.find(
    (item) =>
      item.kind === 'web'
      && item.source !== 'assets'
      && !item.case_id
      && (item.steps_count > 0 || hasRecordArtifacts(item)),
  )
  if (serverDraft) {
    return {
      id: serverDraft.id,
      title: serverDraft.title,
      browser: serverDraft.browser || undefined,
      moduleId: localDraftRecord.value?.recordId === serverDraft.id ? localDraftRecord.value.moduleId ?? null : null,
      localUpdatedAt: localDraftRecord.value?.recordId === serverDraft.id ? localDraftRecord.value.updatedAt : undefined,
      steps: serverDraft.steps,
      stepsCount: serverDraft.steps_count,
      assertionCount: serverDraft.assertion_count,
      assetIds: serverDraft.asset_ids || [],
      traceUrl: safeArtifactUrl(serverDraft.artifacts?.trace?.url),
      harUrl: safeArtifactUrl(serverDraft.artifacts?.har?.url),
      reportUrl: safeArtifactUrl(serverDraft.artifacts?.report?.url),
    }
  }
  const local = localDraftRecord.value
  if (local && local.projectId === projectId && local.steps.length > 0) {
    const assertionCount = local.steps.filter((step) => isAssertionAction(step.action)).length
    return {
      id: local.recordId ?? null,
      browser: local.browser,
      moduleId: local.moduleId ?? null,
      localUpdatedAt: local.updatedAt,
      title: local.title || local.targetUrl || t('ui_workbench.recorded_case_prefix'),
      steps: local.steps,
      stepsCount: local.steps.length,
      assertionCount,
      assetIds: local.assetIds || [],
      traceUrl: null,
      harUrl: null,
      reportUrl: null,
    }
  }
  return null
})

async function loadRecordingRecords(projectId: number) {
  const sequence = ++recordLoadSequence
  try {
    const result = await recordingRecordApi.list({ project_id: projectId, kind: 'web', limit: 30 })
    if (sequence === recordLoadSequence && selectedProjectId.value === projectId) {
      recordingRecords.value = result
    }
  } catch {
    if (sequence === recordLoadSequence && selectedProjectId.value === projectId) {
      recordingRecords.value = []
    }
  }
}

function hydrateRecoverableWebDraft(projectId: number) {
  localDraftRecord.value = loadLocalRecordingDraft(projectId, 'web', auth.user?.id)
}

function ensureTargetModuleForRestore(preferredModuleId?: number | null): number | null {
  if (preferredModuleId && moduleNameMap.value[preferredModuleId]) return preferredModuleId
  if (selectedModuleId.value && moduleNameMap.value[selectedModuleId.value]) return selectedModuleId.value
  const lastUsed = loadLastWebCaseModuleId(selectedProjectId.value, auth.user?.id)
  if (lastUsed && moduleNameMap.value[lastUsed]) return lastUsed
  return Object.keys(moduleNameMap.value)
    .map(Number)
    .find((id) => Number.isInteger(id) && id > 0) ?? null
}

function openDraftInCaseDrawer(payload: {
  recordId: number | null
  steps: WebRecordingStep[]
  assetIds?: number[]
  title?: string
  browser?: string
  localUpdatedAt?: string
  moduleId?: number | null
}) {
  if (!payload.steps.length) return
  const targetModuleId = ensureTargetModuleForRestore(payload.moduleId)
  if (!targetModuleId) {
    message.warning(t('ui_workbench.select_module_first'))
    return
  }
  draftTargetModuleId.value = targetModuleId
  editingCase.value = null
  activeRecordingRecordId.value = payload.recordId
  initialCaseBrowser.value = payload.browser
  initialDraftUpdatedAt.value = payload.localUpdatedAt
  initialCaseName.value = payload.title || t('ui_workbench.recorded_case_prefix')
  initialCaseDescription.value = t('ui_workbench.recorded_case_description', {
    count: payload.assetIds?.length || 0,
  })
  initialCaseSteps.value = payload.steps.map((step) => ({
    ...step,
    params: { ...(step.params || {}) },
  }))
  initialCaseAssetIds.value = [...(payload.assetIds || [])]
  caseDrawerOpen.value = true
}

function restoreRecoverableDraft() {
  if (!canModify.value || !recoverableDraftBanner.value) return
  openDraftInCaseDrawer({
    recordId: recoverableDraftBanner.value.id,
    steps: recoverableDraftBanner.value.steps,
    assetIds: recoverableDraftBanner.value.assetIds,
    title: recoverableDraftBanner.value.title,
    browser: recoverableDraftBanner.value.browser,
    localUpdatedAt: recoverableDraftBanner.value.localUpdatedAt,
    moduleId: recoverableDraftBanner.value.moduleId,
  })
}

async function discardRecoverableDraft() {
  const banner = recoverableDraftBanner.value
  if (!banner) return
  if (banner.id && typeof recordingRecordApi?.delete === 'function') {
    try {
      await recordingRecordApi.delete(banner.id)
    } catch (error: unknown) {
      message.error(errorMessage(error, t('recording_history.delete_failed')))
      return
    }
    handleRecordDeleted(banner.id)
  }
  if (selectedProjectId.value) {
    clearLocalRecordingDraft(selectedProjectId.value, 'web', auth.user?.id)
  }
  localDraftRecord.value = null
  draftBannerDismissed.value = true
  message.success(t('recording_history.discarded'))
}

function dismissDraftBanner() {
  draftBannerDismissed.value = true
}

function handleRestoreFromHistory(record: RecordingRecordItem) {
  historyDrawerOpen.value = false
  if (record.case_id && !record.steps.length) {
    void openCaseById(record.case_id)
    return
  }
  if (!canModify.value) return
  const recoverableRecordId = record.status !== 'saved' && !record.case_id ? record.id : null
  openDraftInCaseDrawer({
    recordId: recoverableRecordId,
    steps: record.steps,
    assetIds: record.asset_ids || [],
    title: record.title,
    browser: record.browser || undefined,
    localUpdatedAt: localDraftRecord.value?.recordId === recoverableRecordId && recoverableRecordId !== null
      ? localDraftRecord.value?.updatedAt
      : undefined,
  })
}

async function openCaseById(caseId: number) {
  historyDrawerOpen.value = false
  try {
    const detail = await caseApi.get(caseId)
    editingCase.value = detail
    activeRecordingRecordId.value = null
    initialCaseBrowser.value = undefined
    initialDraftUpdatedAt.value = undefined
    initialCaseName.value = ''
    initialCaseDescription.value = ''
    initialCaseSteps.value = []
    initialCaseAssetIds.value = []
    caseDrawerOpen.value = true
  } catch (error: unknown) {
    message.error(errorMessage(error, t('ui_workbench.detail_failed')))
  }
}

function syncRecordingRecords(items: RecordingRecordItem[]) {
  recordingRecords.value = items
}

function handleRecordDeleted(recordId: number) {
  recordingRecords.value = recordingRecords.value.filter((item) => item.id !== recordId)
  if (activeRecordingRecordId.value === recordId) {
    activeRecordingRecordId.value = null
    recordedDraftSteps.value = []
    recordedAssetCount.value = 0
    recordedAssetIds.value = []
  }
  if (localDraftRecord.value?.recordId === recordId) {
    localDraftRecord.value = null
    clearLocalRecordingDraft(selectedProjectId.value, 'web', auth.user?.id)
  }
}

function runStatusLabel(status: string) {
  const key = ['pending', 'running', 'passed', 'failed', 'error', 'cancelled', 'stopped'].includes(status) ? status : 'unknown'
  return t(`ui_workbench.run_status.${key}`)
}

function syncRoute() {
  void router.replace({ query: {
    ...(selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {}),
    ...(selectedModuleId.value ? { module_id: String(selectedModuleId.value) } : {}),
  } })
}

async function loadWorkerStatus() {
  workerLoading.value = true
  workerStatusError.value = ''
  try {
    workerStatus.value = await webRecordingApi.workers()
  } catch (error: unknown) {
    workerStatus.value = null
    workerStatusError.value = errorMessage(error, t('ui_workbench.worker_status_error'))
  } finally {
    workerLoading.value = false
  }
}

async function loadModules(projectId: number) {
  try {
    const tree = await projectApi.getModules(projectId)
    if (selectedProjectId.value !== projectId) return
    moduleTree.value = tree
    moduleNameMap.value = flattenModules(tree)
    if (selectedModuleId.value && !moduleNameMap.value[selectedModuleId.value]) selectedModuleId.value = null
  } catch {
    if (selectedProjectId.value !== projectId) return
    moduleTree.value = []
    moduleNameMap.value = {}
  }
}

async function loadRuns(projectId: number, moduleId: number | null, search: string, sequence: number) {
  try {
    const result = await runApi.list({
      project_id: projectId,
      case_type: 'web',
      ...(moduleId ? { module_id: moduleId } : {}),
      ...(search ? { keyword: search } : {}),
      page: 1,
      page_size: 100,
    })
    if (sequence === loadSequence) recentRuns.value = result.items
  } catch {
    if (sequence === loadSequence) recentRuns.value = []
  }
}

async function loadCases(projectId: number) {
  const sequence = ++loadSequence
  const moduleId = selectedModuleId.value
  const search = keyword.value.trim()
  try {
    const result = await caseApi.list({ project_id: projectId, module_id: moduleId ?? undefined, case_type: 'web', keyword: search || undefined })
    if (sequence !== loadSequence) return
    webCases.value = result.filter((item) => item.case_type === 'web')
    const nextId = selectedCaseId.value && webCases.value.some((item) => item.id === selectedCaseId.value) ? selectedCaseId.value : webCases.value[0]?.id ?? null
    selectedCaseId.value = nextId
    if (!nextId) {
      detailSequence += 1
      detailLoading.value = false
      selectedCaseDetail.value = null
      recentRuns.value = []
      return
    }
    await Promise.all([loadCaseDetail(nextId, sequence), loadRuns(projectId, moduleId, search, sequence)])
  } catch (error: unknown) {
    if (sequence === loadSequence) message.error(errorMessage(error, t('ui_workbench.load_failed')))
  }
}

async function loadAssets(projectId: number) {
  try {
    const [elementItems, objectItems, baselineItems] = await Promise.all([
      webAssetsApi.listElements(projectId),
      webAssetsApi.listPageObjects(projectId),
      webVisualApi.listBaselines(projectId),
    ])
    if (selectedProjectId.value !== projectId) return
    elements.value = elementItems
    pageObjects.value = objectItems
    baselines.value = baselineItems
  } catch {
    if (selectedProjectId.value !== projectId) return
    elements.value = []
    pageObjects.value = []
    baselines.value = []
  }
}

function clearProjectData() {
  loadSequence += 1
  detailSequence += 1
  recordLoadSequence += 1
  projectDataSequence += 1
  cancelRun()
  caseDrawerOpen.value = false
  draftTargetModuleId.value = null
  recorderOpen.value = false
  moduleTree.value = []
  moduleNameMap.value = {}
  webCases.value = []
  recentRuns.value = []
  elements.value = []
  pageObjects.value = []
  baselines.value = []
  recordingRecords.value = []
  localDraftRecord.value = null
  activeRecordingRecordId.value = null
  recordedDraftSteps.value = []
  recordedAssetCount.value = 0
  recordedAssetIds.value = []
  initialCaseAssetIds.value = []
  draftBannerDismissed.value = false
  workerStatus.value = null
  workerStatusError.value = ''
  selectedCaseId.value = null
  selectedCaseDetail.value = null
  detailLoading.value = false
  loading.value = false
}

async function loadProjectData() {
  const projectId = selectedProjectId.value
  if (!projectId) {
    clearProjectData()
    return
  }
  const sequence = ++projectDataSequence
  loading.value = true
  hydrateRecoverableWebDraft(projectId)
  try {
    await loadModules(projectId)
    if (sequence !== projectDataSequence) return
    await Promise.all([
      loadCases(projectId),
      loadAssets(projectId),
      loadWorkerStatus(),
      loadRecordingRecords(projectId),
    ])
  } finally {
    if (sequence === projectDataSequence) {
      loading.value = false
    }
  }
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
    if (!selectedProjectId.value || !projects.value.some((item) => item.id === selectedProjectId.value)) selectedProjectId.value = projects.value[0]?.id ?? null
    await loadProjectData()
    syncRoute()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('ui_workbench.load_failed')))
  }
}

async function refreshWorkbench() { await loadProjects() }

async function handleProjectChange(value: unknown) {
  selectedProjectId.value = positiveInt(value)
  selectedModuleId.value = null
  clearProjectData()
  await loadProjectData()
  syncRoute()
}

async function handleModuleSelect(moduleId: number | null) {
  const seq = ++moduleSequence
  selectedModuleId.value = moduleId
  const projectId = selectedProjectId.value
  if (!projectId) return
  await loadCases(projectId)
  if (seq !== moduleSequence || selectedProjectId.value !== projectId) return
  syncRoute()
}

async function handleModuleReset() {
  const seq = ++moduleSequence
  selectedModuleId.value = null
  const projectId = selectedProjectId.value
  if (!projectId) return
  await loadCases(projectId)
  if (seq !== moduleSequence || selectedProjectId.value !== projectId) return
  syncRoute()
}

function selectCase(item: CaseSummaryItem) {
  selectedCaseId.value = item.id
  void loadCaseDetail(item.id)
  syncRoute()
}

async function loadCaseDetail(caseId: number, caseSequence?: number) {
  if (caseSequence !== undefined && caseSequence !== loadSequence) return
  const sequence = ++detailSequence
  if (selectedCaseDetail.value?.id !== caseId) selectedCaseDetail.value = null
  detailLoading.value = true
  try {
    const detail = await caseApi.get(caseId)
    if (sequence === detailSequence && (caseSequence === undefined || caseSequence === loadSequence)) selectedCaseDetail.value = detail
  } catch (error: unknown) {
    if (sequence === detailSequence && (caseSequence === undefined || caseSequence === loadSequence)) message.error(errorMessage(error, t('ui_workbench.detail_failed')))
  } finally {
    if (sequence === detailSequence && (caseSequence === undefined || caseSequence === loadSequence)) detailLoading.value = false
  }
}

function openCreateCase() {
  const targetModuleId = ensureTargetModuleForRestore()
  if (!targetModuleId) {
    message.warning(t('ui_workbench.select_module_first'))
    return
  }
  draftTargetModuleId.value = targetModuleId
  editingCase.value = null
  activeRecordingRecordId.value = null
  initialCaseBrowser.value = undefined
  initialDraftUpdatedAt.value = undefined
  initialCaseName.value = ''
  initialCaseDescription.value = ''
  initialCaseSteps.value = []
  initialCaseAssetIds.value = []
  caseDrawerOpen.value = true
}

function openEditCase() {
  if (!selectedCase.value) return
  editingCase.value = selectedCase.value
  activeRecordingRecordId.value = null
  initialCaseBrowser.value = undefined
  initialDraftUpdatedAt.value = undefined
  initialCaseName.value = ''
  initialCaseDescription.value = ''
  initialCaseSteps.value = []
  initialCaseAssetIds.value = []
  caseDrawerOpen.value = true
}

function openRecorder(mode: RecorderMode) {
  if (!canRecord.value) {
    message.warning(t('ui_workbench.worker_unavailable'))
    return
  }
  recorderMode.value = mode
  recordedDraftSteps.value = []
  recordedAssetCount.value = 0
  recordedAssetIds.value = []
  recorderOpen.value = true
}

function handleRecorded(steps: WebRecordingStep[], assetIds: number[], recordingRecordId?: number | null, browser?: string) {
  recordedDraftSteps.value = steps.map((step) => ({ ...step, params: { ...step.params } }))
  recordedAssetCount.value = assetIds.length
  recordedAssetIds.value = [...assetIds]
  activeRecordingRecordId.value = recordingRecordId ?? null
  const stoppedDraft = localDraftRecord.value?.recordId === activeRecordingRecordId.value
    ? localDraftRecord.value
    : null
  if (selectedProjectId.value && steps.length) {
    localDraftRecord.value = saveLocalRecordingDraft({
      kind: 'web',
      projectId: selectedProjectId.value,
      moduleId: selectedModuleId.value ?? stoppedDraft?.moduleId ?? null,
      recordId: activeRecordingRecordId.value,
      targetUrl: recordingUrl.value || stoppedDraft?.targetUrl,
      browser: browser || stoppedDraft?.browser,
      assetIds,
      steps: recordedDraftSteps.value,
    }, auth.user?.id)
    draftBannerDismissed.value = false
  }
  message.success(t('ui_workbench.recorded_steps', { count: steps.length }))
}

function handleRecorderStopped(recording: WebRecordingItem) {
  const isBaselineCapture = recorderMode.value === 'baseline' || recording.source === 'assets'
  if (!isBaselineCapture) {
    if (selectedProjectId.value && recording.steps?.length) {
      localDraftRecord.value = saveLocalRecordingDraft({
        kind: 'web',
        projectId: selectedProjectId.value,
        moduleId: selectedModuleId.value,
        recordId: recording.recording_record_id ?? null,
        targetUrl: recording.start_url,
        browser: recording.browser,
        assetIds: recording.asset_ids || [],
        steps: recording.steps,
      }, auth.user?.id)
      draftBannerDismissed.value = false
    }
  }
  if (selectedProjectId.value) {
    void loadRecordingRecords(selectedProjectId.value)
  }
}

function handleRecorderClose() {
  recorderOpen.value = false
  if (recorderMode.value !== 'case' || !recordedDraftSteps.value.length) return
  openDraftInCaseDrawer({
    recordId: activeRecordingRecordId.value,
    steps: recordedDraftSteps.value,
    assetIds: recordedAssetIds.value,
    title: t('ui_workbench.recorded_case_prefix'),
    browser: localDraftRecord.value?.browser,
    localUpdatedAt: localDraftRecord.value?.updatedAt,
    moduleId: localDraftRecord.value?.moduleId ?? selectedModuleId.value,
  })
  recordedDraftSteps.value = []
}

function handleScreenshotCaptured(file: File, pageUrl: string) {
  baselineFile.value = file
  baselineName.value = t('ui_workbench.recorded_baseline_prefix')
  baselinePageUrl.value = pageUrl
  baselineThreshold.value = 0.01
  baselinePixelThreshold.value = 10
  baselineModalOpen.value = true
}

async function saveBaseline() {
  if (!selectedProjectId.value || !baselineFile.value || !baselineName.value.trim()) {
    message.warning(t('ui_workbench.baseline_required'))
    return
  }
  baselineSaving.value = true
  try {
    await webVisualApi.uploadBaseline(selectedProjectId.value, {
      name: baselineName.value.trim(),
      page_url: baselinePageUrl.value.trim() || undefined,
      threshold: baselineThreshold.value,
      pixel_threshold: baselinePixelThreshold.value,
      file: baselineFile.value,
    })
    baselineModalOpen.value = false
    baselineFile.value = null
    message.success(t('ui_workbench.baseline_saved'))
    await loadAssets(selectedProjectId.value)
  } catch (error: unknown) {
    message.error(errorMessage(error, t('ui_workbench.baseline_failed')))
  } finally {
    baselineSaving.value = false
  }
}

async function runSelectedCase() {
  if (!selectedCase.value || !selectedProjectId.value || !canRunSelected.value) return
  const selection = { caseId: selectedCase.value.id, projectId: selectedProjectId.value }
  const sequence = ++runSelectionSequence
  pendingRun.value = selection
  runEnvId.value = undefined
  runEnvOptions.value = []
  runModalOpen.value = true
  runEnvLoading.value = true
  try {
    const environments = await environmentApi.list(selection.projectId)
    if (sequence === runSelectionSequence) runEnvOptions.value = buildEnvironmentOptions(environments)
  } catch {
    if (sequence === runSelectionSequence) message.warning(t('case.msg.load_env_failed'))
  } finally {
    if (sequence === runSelectionSequence) runEnvLoading.value = false
  }
}

function cancelRun() {
  runSelectionSequence += 1
  runModalOpen.value = false
  runEnvLoading.value = false
  pendingRun.value = null
}

async function confirmRun() {
  const selection = pendingRun.value
  if (!selection || runLoading.value || runEnvLoading.value || !canModify.value || selection.projectId !== selectedProjectId.value) return
  runLoading.value = true
  try {
    const payload: Parameters<typeof caseApi.run>[1] = buildRunPayload(runEnvId.value)
    if (isClientMode.value) {
      payload.execution_target = webPlaywrightAvailable.value ? webExecutionTarget.value : 'server'
      if (clientInfo.value?.client_id) payload.client_id = clientInfo.value.client_id
    }
    const result = await caseApi.run(selection.caseId, payload)
    cancelRun()
    message.success(t('ui_workbench.run_started'))
    await router.push(buildRunDetailLocation(result.id, selection.projectId))
  } catch (error: unknown) {
    message.error(errorMessage(error, t('ui_workbench.run_failed')))
  } finally {
    runLoading.value = false
  }
}

const canRunSelected = computed(() => Boolean(canModify.value && selectedCase.value?.is_ready_for_execution && !runLoading.value))

function handleCaseDrawerClose() {
  caseDrawerOpen.value = false
  draftTargetModuleId.value = null
  if (selectedProjectId.value) {
    hydrateRecoverableWebDraft(selectedProjectId.value)
    void loadRecordingRecords(selectedProjectId.value)
  }
}

function handleCaseSaved(
  _caseId?: number,
  keepOpen = false,
  consumed?: { recordingRecordId: number | null; localDraftUpdatedAt?: string },
) {
  if (!keepOpen) {
    caseDrawerOpen.value = false
    draftTargetModuleId.value = null
  }
  if (consumed?.localDraftUpdatedAt && selectedProjectId.value) {
    const current = loadLocalRecordingDraft(selectedProjectId.value, 'web', auth.user?.id)
    if (current?.updatedAt === consumed.localDraftUpdatedAt && current.recordId === consumed.recordingRecordId) {
      clearLocalRecordingDraft(selectedProjectId.value, 'web', auth.user?.id)
    }
  }
  recordedAssetCount.value = 0
  recordedAssetIds.value = []
  initialCaseAssetIds.value = []
  initialCaseBrowser.value = undefined
  initialDraftUpdatedAt.value = undefined
  activeRecordingRecordId.value = null
  if (selectedProjectId.value) void loadProjectData()
}

function openAssets(tab?: string) {
  void router.push({ path: '/system/web-assets', query: {
    ...(selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {}),
    ...(tab ? { tab } : {}),
  } })
}

function openRunDetail(runId: number) { void router.push({ name: 'run-detail', params: { runId: String(runId) } }) }
function openRunList() { void router.push({ path: '/runs', query: selectedProjectId.value ? { project_id: String(selectedProjectId.value) } : {} }) }

onMounted(() => {
  void loadProjects()
  if (isClientMode.value) {
    void refreshClientInfo()
  }
})
</script>

<style scoped>
.ui-workbench {
  width: 100%;
  min-width: 0;
  container-type: inline-size;
}
.signal-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.signal-card {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--c-bg-elevated);
}
.signal-label, .signal-note { display: block; }
.signal-label { font-size: 12px; color: var(--c-text-secondary); }
.signal-card strong { display: block; margin: 8px 0; font-size: 26px; line-height: 1.2; }
.signal-note { font-size: 11px; color: var(--c-text-secondary); overflow-wrap: anywhere; }
@container (max-width: 1200px) {
  .studio-grid { grid-template-columns: 210px minmax(0, 1fr) !important; }
  .observe-rail { grid-column: 1 / -1; }
  .browser-launch-bar { grid-template-columns: minmax(0, 1fr) auto auto !important; }
  .browser-launch-copy { grid-column: 1 / -1; }
}
@container (max-width: 760px) {
  .signal-grid, .asset-band-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .studio-grid { grid-template-columns: minmax(0, 1fr) !important; }
  .ui-toolbar, .toolbar-left { flex-wrap: wrap; height: auto; }
  .ui-toolbar { padding: 12px; }
  .console-head { flex-wrap: wrap; }
}
@container (max-width: 480px) {
  .signal-grid, .asset-band-grid, .browser-launch-bar { grid-template-columns: minmax(0, 1fr) !important; }
  .toolbar-status { flex-wrap: wrap; }
}
.ui-workbench { --ui-ink: var(--c-text); --ui-muted: var(--c-text-secondary); --ui-line: var(--c-border); --ui-panel: var(--c-bg-elevated); color: var(--ui-ink); }
.ui-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  row-gap: 8px;
  column-gap: 12px;
  min-height: 48px;
  height: auto;
  padding: 8px 16px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--ui-line);
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
  margin-bottom: 14px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.toolbar-identity {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.toolbar-icon {
  font-size: 16px;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  padding: 5px;
  border-radius: 6px;
}

.toolbar-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
}

.toolbar-sep {
  color: var(--c-text-tertiary);
  font-size: 13px;
}

.project-select-dropdown {
  width: 200px;
}

.toolbar-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--c-text-secondary);
  margin-left: 6px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.toolbar-btn {
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}

.live-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--c-success); }
.live-dot.muted { background: var(--c-warning); }
.studio-grid { display: grid; grid-template-columns: 235px minmax(0, 1fr) 265px; gap: 14px; align-items: start; }.panel { border: 1px solid var(--ui-line); border-radius: var(--radius-lg); background: var(--ui-panel); box-shadow: var(--shadow-xs); }.module-rail, .observe-rail { min-width: 0; padding: 18px; }.panel h2 { margin: 4px 0 6px; font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }.panel-description { margin: 0 0 14px; color: var(--ui-muted); font-size: 11px; line-height: 1.6; }.rail-divider { height: 1px; margin: 16px 0; background: var(--ui-line); }.worker-card { padding: 12px; border: 1px solid var(--c-warning); border-radius: var(--radius-md); background: var(--c-warning-soft); }.worker-card.ready { border-color: var(--c-success); background: var(--c-success-soft); }.worker-card-head { display: flex; align-items: center; gap: 8px; font-size: 12px; }.status-pulse.ready { background: var(--c-success); }.worker-card p { margin: 6px 0 10px; color: var(--ui-muted); font-size: 11px; line-height: 1.5; }.asset-links { display: grid; gap: 4px; }.asset-links button { display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 0; border: 0; background: transparent; color: var(--ui-ink); cursor: pointer; font-size: 11px; text-align: left; }.asset-links button:hover, .asset-links button:focus-visible { color: var(--c-primary); }.asset-links strong { margin-left: auto; font-family: ui-monospace, monospace; font-size: 12px; font-variant-numeric: tabular-nums; }.asset-link-mark { width: 7px; height: 7px; border-radius: 2px; background: var(--c-success); }.asset-link-mark.coral { background: var(--c-primary); }.asset-link-mark.violet { background: var(--c-text-tertiary); }
.browser-console { min-width: 0; padding: 20px; }.console-head, .asset-band-head, .detail-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }.console-head h2 { font-size: 18px; font-weight: 600; }.console-head p { margin: 0; color: var(--ui-muted); font-size: 11px; }.console-actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }.browser-launch-bar { display: flex; gap: 8px; align-items: center; margin: 14px 0 12px; padding: 10px 12px; border: 1px solid var(--ui-line); border-radius: var(--radius-md); background: var(--c-bg-subtle); }.browser-launch-copy { display: flex; align-items: center; gap: 8px; min-width: 0; }.browser-window-dot { flex: 0 0 auto; width: 8px; height: 8px; border-radius: 50%; background: var(--c-primary); margin-right: 4px; }.browser-launch-copy strong, .browser-launch-copy small { display: block; }.browser-launch-copy strong { font-size: 11px; font-weight: 600; }.browser-launch-copy small { margin-top: 2px; color: var(--ui-muted); font-size: 10px; white-space: nowrap; }.recorded-note { display: flex; align-items: center; gap: 8px; margin: 10px 0; padding: 8px 10px; border-radius: var(--radius-sm); background: var(--c-success-soft); color: var(--c-success); font-size: 11px; }.case-list-head { display: flex; justify-content: space-between; margin: 12px 0 6px; color: var(--ui-muted); font-size: 11px; font-weight: 600; }.case-list { display: grid; gap: 6px; max-height: 300px; overflow-y: auto; }.case-row { display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px; border: 1px solid transparent; border-radius: var(--radius-md); background: var(--c-bg-subtle); color: var(--ui-ink); cursor: pointer; text-align: left; transition: border-color .15s ease, background-color .15s ease; }.case-row:hover, .case-row:focus-visible { border-color: var(--c-border-strong); background: var(--c-bg-elevated); }.case-row.selected { border-color: var(--c-primary); background: var(--c-primary-soft); }.case-row-mark { flex: 0 0 auto; width: 4px; height: 28px; border-radius: 2px; background: var(--c-border-strong); }.case-row-mark.active { background: var(--c-primary); }.case-row-main { min-width: 0; flex: 1; }.case-row-main strong, .case-row-main small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.case-row-main strong { font-size: 12px; font-weight: 600; }.case-row-main small { margin-top: 3px; color: var(--ui-muted); font-size: 10px; }.case-row-meta { display: flex; align-items: flex-end; flex-direction: column; gap: 3px; }.case-level { color: var(--ui-muted); font-family: ui-monospace, monospace; font-size: 10px; }.case-detail { margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--ui-line); }.case-code { color: var(--c-primary); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; font-weight: 600; }.detail-head h3 { margin: 4px 0 0; font-size: 16px; font-weight: 600; }.detail-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 10px 0 12px; color: var(--ui-muted); font-size: 11px; }.trace-strip { display: flex; align-items: center; gap: 8px; }.trace-step { display: inline-flex; align-items: center; gap: 6px; color: var(--c-text-tertiary); font-size: 11px; font-weight: 600; white-space: nowrap; }.trace-step b { color: var(--c-text-tertiary); font-family: ui-monospace, monospace; font-size: 10px; }.trace-step.trace-active { color: var(--ui-ink); }.trace-step.trace-active b { color: var(--c-primary); }.trace-line { flex: 1; min-width: 12px; height: 1px; background: var(--c-border); }.detail-trace { margin-bottom: 12px; }.step-preview { padding: 12px 14px; border-radius: var(--radius-md); background: var(--c-bg-subtle); border: 1px solid var(--ui-line); color: var(--ui-ink); }.step-preview-head { display: flex; justify-content: space-between; color: var(--ui-muted); font-size: 11px; }.step-preview-head span { color: var(--c-text-tertiary); font-family: ui-monospace, monospace; }.step-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }.step-chip { display: inline-flex; align-items: center; padding: 4px 8px; border: 1px solid var(--ui-line); border-radius: var(--radius-xs); background: var(--ui-panel); color: var(--ui-ink); font-family: ui-monospace, monospace; font-size: 11px; box-shadow: var(--shadow-xs); }.step-chip b { margin-right: 6px; color: var(--c-primary); font-weight: 600; }.step-chip.more { color: var(--ui-muted); background: var(--c-bg-subtle); }.config-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 12px; }.config-grid div { padding: 10px; border-left: 2px solid var(--c-primary); border-radius: var(--radius-xs); background: var(--c-bg-subtle); color: var(--c-text); }.config-grid span, .config-grid strong { display: block; }.config-grid span { color: var(--ui-muted); font-size: 10px; }.config-grid strong { margin-top: 4px; font-size: 11px; font-weight: 600; }.detail-loading { display: block; margin: 16px auto 0; }
.observe-rail h2 { font-size: 18px; font-weight: 600; }.observe-metric-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 16px; }.observe-metric-row div { padding: 10px; border-radius: var(--radius-md); background: var(--c-bg-subtle); border: 1px solid var(--c-border); color: var(--c-text); }.observe-metric-row strong, .observe-metric-row span { display: block; }.observe-metric-row strong { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }.observe-metric-row span { margin-top: 4px; color: var(--ui-muted); font-size: 10px; }.run-list { display: grid; gap: 4px; margin-top: 8px; }.run-row { display: flex; align-items: center; gap: 8px; width: 100%; padding: 8px 0; border: 0; border-bottom: 1px solid var(--c-border-subtle); background: transparent; color: var(--ui-ink); cursor: pointer; text-align: left; }.run-row:hover, .run-row:focus-visible { color: var(--c-primary); }.run-status-dot { flex: 0 0 auto; width: 7px; height: 7px; border-radius: 50%; background: var(--c-text-tertiary); }.run-status-dot.status-passed { background: var(--c-success); }.run-status-dot.status-failed, .run-status-dot.status-error { background: var(--c-error); }.run-status-dot.status-running { background: var(--c-primary); }.run-row-main { min-width: 0; flex: 1; }.run-row-main strong, .run-row-main small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.run-row-main strong { font-size: 11px; font-weight: 600; }.run-row-main small { margin-top: 2px; color: var(--ui-muted); font-size: 10px; }.run-arrow { color: var(--ui-muted); font-size: 13px; }.observe-all { margin-top: 14px; }
.asset-band { margin-top: 14px; padding: 18px; }.asset-band-head h2 { margin-bottom: 0; }.asset-band-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 14px; }.asset-card { position: relative; min-height: 88px; padding: 14px; overflow: hidden; border: 1px solid var(--ui-line); border-radius: var(--radius-md); background: var(--c-bg-subtle); color: var(--ui-ink); cursor: pointer; text-align: left; transition: border-color .15s ease; }.asset-card:hover, .asset-card:focus-visible { border-color: var(--c-primary); }.asset-card-mint { border-top: 2px solid var(--c-success); }.asset-card-coral { border-top: 2px solid var(--c-primary); }.asset-card-violet { border-top: 2px solid var(--c-border-strong); }.asset-card-note { cursor: default; border-top: 2px solid var(--c-warning); }.asset-card-index { display: block; color: var(--ui-muted); font-family: ui-monospace, monospace; font-size: 10px; }.asset-card strong, .asset-card small { display: block; }.asset-card strong { margin-top: 10px; font-size: 13px; font-weight: 600; }.asset-card small { max-width: 185px; margin-top: 4px; color: var(--ui-muted); font-size: 11px; line-height: 1.4; }.asset-card b { position: absolute; right: 14px; bottom: 12px; font-family: ui-monospace, monospace; font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }.diagnostic-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }.diagnostic-tags :deep(.ant-tag) { margin: 0; font-size: 10px; }
button:focus-visible, a:focus-visible, :deep(.ant-btn:focus-visible), :deep(.ant-select-selector:focus-visible), :deep(input:focus-visible) { outline: 2px solid var(--c-primary); outline-offset: 2px; }
@media (max-width: 1180px) { .studio-grid { grid-template-columns: 210px minmax(0, 1fr); }.observe-rail { grid-column: 1 / -1; }.run-list { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 14px; }.asset-band-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 800px) { .ui-hero { flex-direction: column; padding: 24px 20px; }.hero-controls { width: 100%; flex-basis: auto; }.signal-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }.studio-grid { grid-template-columns: 1fr; }.module-rail, .observe-rail { grid-column: auto; }.browser-launch-bar { grid-template-columns: 1fr; }.config-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }.console-head, .detail-head { flex-direction: column; }.console-actions { justify-content: flex-start; }.run-list { grid-template-columns: 1fr; } }
@media (max-width: 480px) { .signal-grid, .asset-band-grid { grid-template-columns: 1fr; }.browser-console, .module-rail, .observe-rail, .asset-band { padding: 14px; }.ui-hero h1 { font-size: 25px; } }
@media (prefers-reduced-motion: reduce) { .case-row, .asset-card { transition: none; } }
.signal-note { color: var(--c-text-tertiary); }
.recording-draft-alert { margin-bottom: 14px; }
.draft-banner-body { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
.draft-banner-artifacts { display: inline-flex; flex-wrap: wrap; gap: 10px; }
.draft-artifact-link { font-size: 12px; text-decoration: underline; }
.draft-banner-actions { margin-left: auto; }
</style>
