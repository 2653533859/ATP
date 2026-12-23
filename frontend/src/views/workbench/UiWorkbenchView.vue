<template>
  <div class="graphite-page ui-workbench">
    <header class="view-heading">
      <h1>{{ t('ui_workbench.title') }}</h1>
      <div class="view-actions">
        <a-button :loading="loading" @click="refreshWorkbench">
          <ReloadOutlined /> {{ t('common.refresh') }}
        </a-button>
        <a-button v-if="selectedProjectId" @click="historyDrawerOpen = true">
          <HistoryOutlined />
          {{
            webDraftCount
              ? t('recording_history.open_button_with_count', { count: webDraftCount })
              : t('recording_history.open_button')
          }}
        </a-button>
        <a-button @click="() => openAssets()">
          <SettingOutlined /> {{ t('ui_workbench.asset_management') }}
        </a-button>
        <a-button v-if="selectedProjectId" type="primary" :disabled="!canModify || !Object.keys(moduleNameMap).length" @click="openCreateCase">
          <PlusOutlined /> {{ t('ui_workbench.new_case') }}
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

      <section class="browser-launch-bar view-actions">
        <a-tooltip :title="workerHint">
          <span class="record-state" :data-status="workerReady ? 'passed' : 'pending'">{{ workerLabel }}</span>
        </a-tooltip>
        <a-input
          v-model:value="recordingUrl"
          class="start-url"
          :placeholder="t('ui_workbench.url_placeholder')"
          allow-clear
          @blur="normalizeLaunchUrl"
        >
          <template #prefix><GlobalOutlined /></template>
        </a-input>
        <a-button :disabled="!canRecord" @click="openRecorder('case')"><VideoCameraOutlined /> {{ t('case.studio.record_new') }}</a-button>
        <a-button :disabled="!canRecord" @click="openRecorder('baseline')"><EyeOutlined /> {{ t('ui_workbench.capture_baseline') }}</a-button>
      </section>
      <div v-if="recordedAssetCount" class="recorded-note">
        <CheckCircleOutlined /> {{ t('ui_workbench.recorded_assets', { count: recordedAssetCount }) }}
      </div>

      <section class="studio-grid" :class="{ 'is-observe-collapsed': observeRailCollapsed }">
        <aside class="module-rail">
          <ModuleTree
            :key="selectedProjectId"
            :project-id="selectedProjectId"
            module-type="web"
            show-reset
            :reset-disabled="!selectedModuleId"
            :editable="canModify"
            @select="handleModuleSelect"
            @reset="handleModuleReset"
          />

          <div class="rail-divider" />
          <div class="asset-links">
            <button type="button" @click="openAssets('elements')">{{ t('ui_workbench.element_assets') }}<strong>{{ elements.length }}</strong></button>
            <button type="button" @click="openAssets('page_objects')">{{ t('ui_workbench.page_objects') }}<strong>{{ pageObjects.length }}</strong></button>
            <button type="button" @click="openAssets('visual_baselines')">{{ t('ui_workbench.visual_baselines') }}<strong>{{ baselines.length }}</strong></button>
          </div>
        </aside>

        <main class="browser-console">
          <div class="console-head">
            <h2>{{ selectedModuleId ? t('ui_workbench.selected_module', { name: selectedModuleName }) : t('ui_workbench.all_cases') }}</h2>
            <small>{{ t('ui_workbench.signals.ready_cases') }} {{ readyCaseCount }} / {{ webCases.length }}</small>
            <a-input-search
              v-model:value="keyword"
              class="case-search"
              allow-clear
              :placeholder="t('case.search_placeholder')"
              @search="searchCases"
            />
          </div>
          <div v-if="webCases.length" class="case-list">
            <table>
              <thead>
                <tr>
                  <th>{{ t('case.columns.case') }}</th>
                  <th>{{ t('case.list.level') }}</th>
                  <th>{{ t('case.filters.status') }}</th>
                  <th>{{ t('case.columns.action') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in webCases" :key="item.id" :class="{ selected: item.id === selectedCaseId }">
                  <td>
                    <button type="button" class="case-row" :aria-pressed="item.id === selectedCaseId" @click="selectCase(item)">
                      <strong>{{ item.name }}</strong>
                      <small>{{ item.case_code }} · {{ moduleNameMap[item.module_id] || t('ui_workbench.module_fallback', { id: item.module_id }) }}</small>
                    </button>
                  </td>
                  <td>{{ item.priority }} · {{ t('case.levels.' + item.case_level) }}</td>
                  <td><span class="record-state" :data-status="item.is_ready_for_execution ? 'passed' : 'pending'">
                    {{ t(item.is_ready_for_execution ? 'case.studio.ready' : 'case.studio.missing') }}
                  </span></td>
                  <td>
                    <a-button type="link" size="small" :disabled="!canModify" @click="selectCase(item); openEditCase()">{{ t('case.actions.edit') }}</a-button>
                    <a-button type="link" size="small" :disabled="!canModify || !item.is_ready_for_execution || runLoading" @click="selectCase(item); runSelectedCase()">{{ t('ui_workbench.run_case') }}</a-button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="case-empty-state">
            <a-empty :description="t('ui_workbench.empty_cases')">
              <a-button v-if="keyword.trim()" size="small" data-test="clear-case-search-btn" @click="clearCaseSearch">
                {{ t('common.reset') }}
              </a-button>
            </a-empty>
          </div>

          <section v-if="selectedCase" class="case-detail">
            <div class="detail-head">
              <div>
                <span class="case-code">{{ selectedCase.case_code }}</span>
                <h3>{{ selectedCase.name }}</h3>
              </div>
              <a-space wrap>
                <a-select
                  v-if="isClientMode"
                  v-model:value="webExecutionTarget"
                  size="small"
                  style="min-width: 196px"
                  data-testid="web-execution-target-select"
                  :options="webExecutionTargetOptions"
                />
                <a-button size="small" @click="router.push({ name: 'case-detail', params: { caseId: selectedCase.id } })"><EyeOutlined /> {{ t('common.view_detail') }}</a-button>
              </a-space>
            </div>
            <div class="detail-meta">
              <span>{{ moduleNameMap[selectedCase.module_id] || selectedModuleName || t('ui_workbench.module_fallback', { id: selectedCase.module_id }) }}</span>
              <span>{{ t(`case.levels.${selectedCase.case_level}`) }}</span>
              <span>{{ selectedConfig.browser || 'chromium' }}</span>
              <span>{{ selectedConfig.headless === false ? t('ui_workbench.headed') : t('ui_workbench.headless') }}</span>
            </div>
            <div class="step-preview">
              <div class="step-preview-head"><strong>{{ t('ui_workbench.step_preview') }}</strong><span>{{ t('ui_workbench.step_count', { count: selectedSteps.length }) }}</span></div>
              <div v-if="selectedSteps.length" class="step-chips">
                <span v-for="(step, index) in selectedSteps.slice(0, 8)" :key="`${step.action}-${index}`" class="step-chip"><b>{{ index + 1 }}</b>{{ step.action }}</span>
                <span v-if="selectedSteps.length > 8" class="step-chip more">+{{ selectedSteps.length - 8 }}</span>
              </div>
              <span v-else class="muted-text">{{ t('ui_workbench.no_steps') }}</span>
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

        <aside class="observe-rail panel" :class="{ 'is-collapsed': observeRailCollapsed }">
          <div class="observe-rail-head">
            <h2 v-if="!observeRailCollapsed">{{ t('ui_workbench.observe_title') }}</h2>
            <a-tooltip :title="observeRailToggleLabel">
              <a-button
                size="small"
                type="text"
                class="observe-toggle-btn"
                data-test="toggle-observe-rail"
                :aria-label="observeRailToggleLabel"
                :aria-expanded="!observeRailCollapsed"
                @click="toggleObserveRail"
              >
                <RightOutlined v-if="!observeRailCollapsed" />
                <LeftOutlined v-else />
                <span class="observe-toggle-text">{{ observeRailToggleShortLabel }}</span>
              </a-button>
            </a-tooltip>
          </div>
          <template v-if="!observeRailCollapsed">
            <div class="observe-metric-row">
              <div :title="t('ui_workbench.signals.recent_runs', { count: recentRuns.length })">
                <strong>{{ recentRuns.length ? recentPassRate + '%' : '—' }}</strong><span>{{ t('ui_workbench.signals.recent_pass_rate') }}</span>
              </div>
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
          </template>
          <div v-else class="observe-collapsed-summary">
            <span class="observe-collapsed-title">{{ t('ui_workbench.observe_title') }}</span>
            <span v-if="recentRuns.length" class="observe-collapsed-badge tabular-nums">{{ recentRuns.length }}</span>
          </div>
        </aside>
      </section>

      <div class="diagnostic-tags">
        <span>{{ t('ui_workbench.signals.web_assets') }} {{ assetCount }}</span>
        <span :class="{ warning: failedAssetCount }">
          {{ failedAssetCount ? t('ui_workbench.asset_failures', { count: failedAssetCount }) : t('ui_workbench.assets_healthy') }}
        </span>
        <span>{{ t('ui_workbench.trace_network') }}</span>
      </div>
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
      :initial-url="recordingUrl"
      :allow-run="canModify && !runLoading"
      :recorder-unavailable="!workerReady"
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
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import {
  CheckCircleOutlined,
  EyeOutlined,
  GlobalOutlined,
  HistoryOutlined,
  LeftOutlined,
  PlusOutlined,
  ReloadOutlined,
  RightOutlined,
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
import { normalizeHttpUrlInput } from '@/utils/urlNormalize'
import { buildEnvironmentOptions, buildRunDetailLocation, buildRunPayload } from '@/utils/caseExecution'
import { filterCompatibleModuleTree } from '@/utils/moduleTree'
import { useAuthStore } from '@/stores/auth'
import { useClientApp } from '@/composables/useClientApp'

type SelectOption<T extends string | number> = { label: string; value: T }
type RecorderMode = 'case' | 'baseline'

const { locale, t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { clientInfo, isClientMode, webPlaywrightAvailable, refreshClientInfo } = useClientApp()
const OBSERVE_RAIL_COLLAPSED_STORAGE_KEY = 'atp:ui-workbench:observe-rail-collapsed:v1'

function readObserveRailCollapsed(): boolean {
  try {
    return localStorage.getItem(OBSERVE_RAIL_COLLAPSED_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

const observeRailCollapsed = ref(readObserveRailCollapsed())
const isEnglishLocale = computed(() => String(locale?.value || '').toLowerCase().startsWith('en'))
const observeRailToggleLabel = computed(() => {
  if (observeRailCollapsed.value) {
    return isEnglishLocale.value ? 'Expand run observatory' : '展开运行观察'
  }
  return isEnglishLocale.value ? 'Collapse run observatory' : '收起运行观察'
})
const observeRailToggleShortLabel = computed(() => {
  if (observeRailCollapsed.value) {
    return isEnglishLocale.value ? 'Expand' : '展开'
  }
  return isEnglishLocale.value ? 'Collapse' : '收起'
})

function toggleObserveRail() {
  observeRailCollapsed.value = !observeRailCollapsed.value
  try {
    localStorage.setItem(OBSERVE_RAIL_COLLAPSED_STORAGE_KEY, String(observeRailCollapsed.value))
  } catch {
    // 忽略浏览器本地存储受限异常
  }
}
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

const selectedProject = computed(() => projects.value.find((item) => item.id === selectedProjectId.value))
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

function normalizeLaunchUrl() {
  const next = normalizeHttpUrlInput(recordingUrl.value)
  if (next !== recordingUrl.value) {
    recordingUrl.value = next
  }
}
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
  return router.replace({ query: {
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

let modulesLoadSeq = 0

async function loadModules(projectId: number) {
  const seq = ++modulesLoadSeq
  try {
    const fullTree = await projectApi.getModules(projectId)
    if (seq !== modulesLoadSeq || selectedProjectId.value !== projectId) return
    const tree = filterCompatibleModuleTree(Array.isArray(fullTree) ? fullTree : [], 'web')
    moduleTree.value = tree
    moduleNameMap.value = flattenModules(tree)
    if (selectedModuleId.value && !moduleNameMap.value[selectedModuleId.value]) selectedModuleId.value = null
  } catch {
    if (seq !== modulesLoadSeq || selectedProjectId.value !== projectId) return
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

let unmounted = false
onBeforeUnmount(() => { unmounted = true })

// 主布局按项目重新挂载工作台，先同步地址，避免异步加载结束后销毁已打开的编辑器。
async function enterProject() {
  const projectId = selectedProjectId.value
  if (positiveInt(route.query.project_id) !== projectId) await syncRoute()
  if (!unmounted && selectedProjectId.value === projectId) await loadProjectData()
}

async function loadProjects() {
  try {
    const result = await projectApi.list()
    if (unmounted) return
    projects.value = result
    const requestedProjectId = positiveInt(route.query.project_id)
    if (requestedProjectId && projects.value.some((item) => item.id === requestedProjectId)) {
      selectedProjectId.value = requestedProjectId
    } else if (!selectedProjectId.value || !projects.value.some((item) => item.id === selectedProjectId.value)) {
      selectedProjectId.value = projects.value[0]?.id ?? null
    }
    await enterProject()
  } catch (error: unknown) {
    message.error(errorMessage(error, t('ui_workbench.load_failed')))
  }
}

async function refreshWorkbench() { await loadProjects() }

async function applyProjectChange(nextProjectId: number | null) {
  keyword.value = ''
  recordingUrl.value = ''
  selectedProjectId.value = nextProjectId
  selectedModuleId.value = null
  clearProjectData()
  if (positiveInt(route.query.module_id)) {
    await syncRoute()
  }
  if (!unmounted && selectedProjectId.value === nextProjectId) {
    await loadProjectData()
  }
}

watch(
  () => route.query.project_id,
  (rawProjectId) => {
    const nextProjectId = positiveInt(rawProjectId)
    if (nextProjectId === selectedProjectId.value) return
    void applyProjectChange(nextProjectId)
  },
)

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

function searchCases() {
  if (selectedProjectId.value) void loadCases(selectedProjectId.value)
}

function clearCaseSearch() {
  keyword.value = ''
  if (selectedProjectId.value) void loadCases(selectedProjectId.value)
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
  if (!canModify.value) return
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
  if (!canModify.value || !selectedCase.value) return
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
  normalizeLaunchUrl()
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
  await openRunDialog({ caseId: selectedCase.value.id, projectId: selectedProjectId.value })
}

async function openRunDialog(selection: { caseId: number; projectId: number }) {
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

async function handleCaseSaved(
  caseId?: number,
  keepOpen = false,
  consumed?: { recordingRecordId: number | null; localDraftUpdatedAt?: string },
  runProjectId?: number,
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
  if (!selectedProjectId.value) return
  if (caseId) selectedCaseId.value = caseId
  const sequence = runSelectionSequence
  const current = () => !unmounted && sequence === runSelectionSequence && runProjectId === selectedProjectId.value
  await loadProjectData()
  if (!caseId || !runProjectId || !current() || !canModify.value || runLoading.value) return
  try {
    // 改名或换模块后，当前筛选不一定包含刚保存的用例。
    const saved = webCases.value.find(item => item.id === caseId) ?? await caseApi.get(caseId)
    if (!current() || !canModify.value || runLoading.value) return
    if (saved.id !== caseId || saved.case_type !== 'web' || !saved.is_ready_for_execution) {
      message.warning(t('case.studio.run_blocked'))
      return
    }
    await openRunDialog({ caseId, projectId: runProjectId })
  } catch (error) {
    if (current()) message.error(errorMessage(error, t('case.studio.run_blocked')))
  }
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
.browser-launch-bar {
  padding: 10px 14px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
  box-shadow: var(--shadow-xs);
  margin-bottom: 18px;
}
.browser-launch-bar .record-state, .recorded-note { font-size: 13px; color: var(--c-text-secondary); }
.worker-alert, .readonly-alert, .recorded-note { margin-bottom: 14px; }
.start-url { flex: 1 1 260px; }
.studio-grid {
  display: grid;
  grid-template-columns: clamp(196px, 18cqi, 260px) minmax(0, 1fr) clamp(220px, 22cqi, 300px);
  gap: clamp(14px, 1.5cqi, 20px);
  align-items: start;
}
.studio-grid.is-observe-collapsed {
  grid-template-columns: clamp(196px, 18cqi, 260px) minmax(0, 1fr) 44px;
}
.studio-grid > * { min-width: 0; }
.module-rail {
  display: flex;
  flex-direction: column;
  position: sticky;
  top: 56px;
  height: clamp(320px, calc(100dvh - 340px), 440px);
  overflow: hidden;
  border-right: 1px solid var(--c-border);
  padding-right: 14px;
}
.module-rail :deep(.module-tree) { flex: 1; min-height: 0; height: auto; }
.rail-divider { flex-shrink: 0; border-top: 1px solid var(--c-border); margin: 12px 0; }
.asset-links { flex-shrink: 0; }
.asset-links, .run-list { display: grid; }
.asset-links button, .case-row, .run-row {
  border: 0;
  cursor: pointer;
  background: transparent;
  text-align: left;
  color: var(--c-text);
  font-size: 13px;
}
.asset-links button { padding: 8px 4px; display: flex; justify-content: space-between; }
.asset-links button:hover, .run-row:hover, .case-row:hover, .case-row[aria-pressed=true] { color: var(--c-primary); }
.asset-links strong { font-weight: 500; }
h2, h3 { font-size: 16px; font-weight: 600; margin: 0; overflow-wrap: anywhere; }
.console-head, .detail-head, .detail-meta, .diagnostic-tags, .step-preview-head, .step-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}
.console-head { margin-bottom: 14px; }
.case-search { margin-left: auto; width: clamp(180px, 22cqi, 240px); }
.case-list { overflow: auto; max-height: 46dvh; }
.case-empty-state {
  padding: var(--space-5) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
}
table { width: 100%; min-width: 520px; border-collapse: collapse; }
td, th { padding: 10px; font-size: 13px; border-bottom: 1px solid var(--c-border-subtle); }
th { text-align: left; color: var(--c-text-secondary); background: var(--c-bg-subtle); position: sticky; top: 0; z-index: 1; font-size: 12px; font-weight: 500; }
td:not(:first-child) { white-space: nowrap; width: 1%; }
td:last-child, th:last-child { text-align: right; }
td .ant-btn { padding-inline: 4px; font-size: 13px; }
.case-row { padding: 0; width: 100%; overflow-wrap: anywhere; }
.case-row strong, .run-row strong { display: block; font-weight: 500; }
tr.selected { background: var(--c-primary-soft); }
tbody tr:hover { background: var(--c-bg-subtle); }
.case-code, small, .detail-meta, .step-preview-head span, .diagnostic-tags, .config-grid span, .panel-kicker {
  color: var(--c-text-secondary);
  font-size: 12px;
}
.case-detail {
  margin-top: 18px;
  padding: 16px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
}
.detail-head { justify-content: space-between; }
.detail-meta { margin: 8px 0 12px; }
.step-preview { padding-block: 12px; border-block: 1px solid var(--c-border-subtle); font-size: 13px; }
.step-preview-head { margin-bottom: 8px; }
.step-chip {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: var(--radius-xs);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  font: 12px var(--font-mono);
}
.step-chip b { color: var(--c-primary); font-weight: 600; margin-right: 6px; }
.config-grid, .observe-metric-row { display: grid; gap: 10px; margin: 14px 0; }
.config-grid { grid-template-columns: repeat(auto-fit, minmax(108px, 1fr)); }
.config-grid strong { display: block; font-weight: 500; font-size: 13px; }
.observe-rail { border-left: 1px solid var(--c-border); padding-left: 16px; }
.observe-rail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.observe-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  color: var(--c-text-secondary);
  padding-inline: var(--space-2);
  flex-shrink: 0;
}
.observe-rail.is-collapsed {
  padding: var(--space-2) var(--space-1);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
}
.observe-rail.is-collapsed .observe-toggle-btn {
  padding-inline: var(--space-1);
}
.observe-rail.is-collapsed .observe-toggle-text {
  display: none;
}
.observe-collapsed-summary {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  writing-mode: vertical-rl;
  text-orientation: mixed;
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 500;
  padding-block: var(--space-1);
}
.observe-collapsed-badge {
  writing-mode: horizontal-tb;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding-inline: 5px;
  border-radius: var(--radius-full);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  color: var(--c-text);
  font-size: 11px;
}
.observe-metric-row {
  grid-template-columns: repeat(3, 1fr);
  padding: 10px;
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border-subtle);
}
.observe-metric-row strong { display: block; font-weight: 600; font-size: 17px; }
.observe-metric-row span { font-size: 12px; color: var(--c-text-secondary); }
.run-row { display: flex; gap: 8px; align-items: center; padding: 10px 0; border-bottom: 1px solid var(--c-border-subtle); overflow-wrap: anywhere; }
.run-row-main { flex: 1; min-width: 0; }
.run-status-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--c-text-tertiary); }
.status-passed { background: var(--c-success); }
.status-failed, .status-error { background: var(--c-error); }
.observe-all { margin-top: 14px; }
.diagnostic-tags { border-top: 1px solid var(--c-border); margin-top: 22px; padding-top: 14px; }
.warning { color: var(--c-warning); }
@container business (max-width: 1100px) {
  .studio-grid,
  .studio-grid.is-observe-collapsed {
    grid-template-columns: clamp(196px, 26cqi, 240px) minmax(0, 1fr);
  }
  .observe-rail { grid-column: 1 / -1; padding: 16px 0; border: 0; border-top: 1px solid var(--c-border); }
  .observe-rail.is-collapsed {
    padding: var(--space-2) var(--space-3);
    flex-direction: row-reverse;
    justify-content: space-between;
    align-items: center;
  }
  .observe-rail.is-collapsed .observe-toggle-text { display: inline; }
  .observe-rail.is-collapsed .observe-collapsed-summary {
    writing-mode: horizontal-tb;
    flex-direction: row;
  }
  .run-list { grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
}
@container business (max-width: 800px) {
  .studio-grid,
  .studio-grid.is-observe-collapsed {
    grid-template-columns: minmax(0, 1fr);
  }
  .module-rail {
    position: static;
    height: auto;
    min-height: 0;
    max-height: 280px;
    overflow: hidden;
    border: 0;
    padding: 0;
  }
  .case-search { width: 100%; }
}
.recording-draft-alert { margin-bottom: 14px; }
.draft-banner-body { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
.draft-banner-artifacts { display: inline-flex; flex-wrap: wrap; gap: 10px; }
.draft-artifact-link { font-size: 12px; text-decoration: underline; }
.draft-banner-actions { margin-left: auto; }
</style>
