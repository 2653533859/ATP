<template>
  <a-modal
    :open="open"
    :title="t('case.drawer.web.recorder.title')"
    :width="active ? 1160 : 680"
    :footer="null"
    :mask-closable="false"
    :closable="!checking"
    :keyboard="!checking"
    class="web-recorder-modal"
    @cancel="handleClose"
  >
    <a-alert
      v-if="props.replaySteps && props.replaySteps.length && !active"
      type="info"
      show-icon
      class="resume-mode-banner"
      :message="t('case.drawer.web.recorder.resume_mode_title')"
      :description="t('case.drawer.web.recorder.resume_mode_desc', { count: props.replaySteps.length })"
      style="margin-bottom: 16px"
    />

    <!-- 未启动录制时的配置表单 -->
    <a-form v-if="!active" layout="vertical">
      <a-form-item v-if="recorderEnvironmentOptions.length" label="快速选择测试环境地址">
        <a-space direction="vertical" style="width: 100%" :size="6">
          <a-select
            v-model:value="selectedEnvId"
            :options="recorderEnvironmentOptions"
            allow-clear
            placeholder="选择环境后自动填入对应 Web 测试地址"
            :disabled="active || starting"
            style="width: 100%"
            data-testid="web-recorder-env-select"
            @change="handleRecorderEnvChange"
          />
          <label v-if="selectedEnvId" style="display: inline-flex; align-items: center; gap: 8px; font-size: 12px; color: var(--c-text-secondary)">
            <a-switch v-model:checked="parameterizeBaseUrl" size="small" :disabled="active || starting" />
            <span>录制完成后自动将起始域名替换为 <code>{{ webBaseUrlSyntax }}</code></span>
          </label>
        </a-space>
      </a-form-item>
      <a-form-item :label="t('case.drawer.web.recorder.start_url')" required>
        <a-input
          v-model:value="startUrl"
          :disabled="active || starting"
          :placeholder="t('case.drawer.web.recorder.start_url_placeholder')"
          @blur="normalizeStartUrlInput"
          @press-enter="startRecording"
        />
      </a-form-item>
      <a-form-item :label="t('case.drawer.web.recorder.browser')">
        <a-select v-model:value="browser" :disabled="active || starting" style="width: 100%">
          <a-select-option value="chromium">Chromium</a-select-option>
          <a-select-option value="firefox">Firefox</a-select-option>
          <a-select-option value="webkit">WebKit</a-select-option>
        </a-select>
        <div class="form-hint">{{ t('case.drawer.web.recorder.browser_hint') }}</div>
      </a-form-item>
      <a-row v-if="props.projectId && !props.showCapture" :gutter="12">
        <a-col :span="12">
          <a-form-item label="复用已有登录态（可选）">
            <a-select
              v-model:value="useStorageState"
              :options="storageStateOptions"
              allow-clear
              placeholder="选择已保存的浏览器登录态"
              :disabled="active || starting"
              style="width: 100%"
              data-testid="web-recorder-use-storage-select"
            />
          </a-form-item>
        </a-col>
        <a-col :span="12">
          <a-form-item label="录制结束保存登录态（可选）">
            <a-auto-complete
              v-model:value="saveStorageState"
              :options="storageStateOptions"
              allow-clear
              placeholder="输入登录态名称（如 admin）"
              :disabled="active || starting"
              style="width: 100%"
              data-testid="web-recorder-save-storage-input"
            />
          </a-form-item>
        </a-col>
      </a-row>
      <a-form-item v-if="isClientMode" label="录制节点">
        <a-select
          v-model:value="recorderTarget"
          :disabled="active || starting"
          style="width: 100%"
          data-testid="web-recorder-target-select"
        >
          <a-select-option value="auto">
            {{ webPlaywrightAvailable ? '桌面本机 (内置 Chromium，不可用自动切服务端)' : '自动切换服务端 (本机未检测到 Chromium)' }}
          </a-select-option>
          <a-select-option value="server">服务端录制节点</a-select-option>
        </a-select>
      </a-form-item>
      <a-form-item v-if="!props.showCapture" :label="t('case.drawer.web.recorder.auto_assert')">
        <div class="auto-assert-row">
          <a-switch v-model:checked="autoAssert" :disabled="active || starting" />
          <span class="form-hint auto-assert-hint">{{ t('case.drawer.web.recorder.auto_assert_hint') }}</span>
        </div>
      </a-form-item>
    </a-form>

    <a-alert
      v-if="!active && workerStatusError"
      type="warning"
      show-icon
      :message="t('case.drawer.web.recorder.worker_status_error')"
      :description="workerStatusError"
      style="margin-bottom: 16px"
    />
    <a-alert
      v-else-if="!active && workerStatus"
      :type="workerUnavailable ? 'error' : 'success'"
      show-icon
      :message="workerStatusMessage"
      :description="workerStatusDescription"
      style="margin-bottom: 16px"
    />
    <div v-if="!active && (workerStatus || workerStatusError)" class="worker-status-actions">
      <a-button type="link" size="small" :loading="workerStatusLoading" @click="loadWorkerStatus">
        {{ t('case.drawer.web.recorder.refresh_worker_status') }}
      </a-button>
    </div>

    <!-- 录制中及录制结束后的双栏/步骤结果展示 -->
    <div
      v-if="active || steps.length || evidenceArtifacts.length || evidence?.artifact_error"
      :class="active ? 'cloud-recorder-layout' : 'post-recorder-results'"
    >
      <!-- 左侧：云端虚拟浏览器视窗（仅会话活跃时显示） -->
      <div v-if="active" class="cloud-viewport-pane">
        <!-- 浏览器地址栏导航 -->
        <div class="browser-navbar">
          <a-button-group size="small">
            <a-button :title="t('case.drawer.web.recorder.browser_back')" @click="handleSendKey('Alt+ArrowLeft')">
              <ArrowLeftOutlined />
            </a-button>
            <a-button :title="t('case.drawer.web.recorder.browser_reload')" @click="handleInteract('reload')">
              <ReloadOutlined />
            </a-button>
          </a-button-group>
          <a-input
            v-model:value="navInputUrl"
            size="small"
            class="browser-url-bar"
            placeholder="http://..."
            @focus="navInputFocused = true"
            @blur="navInputFocused = false"
            @press-enter="handleNavigate"
          >
            <template #prefix>
              <CompassOutlined style="color: var(--c-text-tertiary)" />
            </template>
            <template #suffix>
              <span class="live-dot" :title="t('case.drawer.web.recorder.click_hint')"></span>
            </template>
          </a-input>
          <a-button size="small" type="primary" @click="handleNavigate">{{ t('case.drawer.web.recorder.navigate_go') }}</a-button>
        </div>

        <!-- 本地弹出真实 Chromium 窗口提示 / 云端交互视口画布 -->
        <div
          v-if="isDesktopLocalPopup"
          class="viewport-screen-wrap desktop-popup-panel"
        >
          <div class="desktop-popup-guide">
            <DesktopOutlined class="desktop-popup-icon" />
            <h3>已弹出本地 Chromium 浏览器窗口</h3>
            <p>
              请在弹出的真实浏览器窗口中直接操作目标页面（点击、输入、登录、跳转），每一步操作都会实时同步到右侧步骤列表；
              直接关闭弹出浏览器窗口或点击下方「结束录制」即可完成并生成步骤。
            </p>
            <a-space size="small" wrap>
              <a-button size="small" @click="refreshFrame">截取当前页面预览</a-button>
              <a-button size="small" @click="handleInteract('reload')">刷新页面</a-button>
            </a-space>
          </div>
          <img
            v-if="frameUrl"
            :src="frameUrl"
            class="desktop-preview-thumb"
            alt="Desktop Browser Preview"
            draggable="false"
          />
        </div>
        <div
          v-else
          ref="viewportRef"
          tabindex="0"
          class="viewport-screen-wrap"
          :title="t('case.drawer.web.recorder.click_hint')"
          @click="handleCanvasClick"
          @wheel.prevent="handleCanvasWheel"
          @keydown="handleViewportKeydown"
          @compositionend="handleViewportCompositionEnd"
          @paste="handleViewportPaste"
        >
          <img
            v-if="frameUrl"
            ref="frameImgRef"
            :src="frameUrl"
            class="viewport-frame-img"
            alt="Cloud Browser Live View"
            draggable="false"
          />
          <div v-else class="viewport-loading-state">
            <a-spin :tip="t('case.drawer.web.recorder.starting')" />
          </div>
          <div class="viewport-crosshair-badge">
            <DesktopOutlined /> {{ t('case.drawer.web.recorder.cloud_viewport_title') }}
          </div>
        </div>

        <!-- 键盘打字与功能按键条 -->
        <div class="viewport-keyboard-bar">
          <div class="input-send-box">
            <a-input
              v-model:value="inputText"
              size="small"
              :placeholder="t('case.drawer.web.recorder.input_placeholder')"
              @press-enter="handleSendInput"
            >
              <template #addonAfter>
                <a-button type="link" size="small" style="height: 22px; padding: 0 4px" @click="handleSendInput">
                  <SendOutlined /> {{ t('case.drawer.web.recorder.send_text') }}
                </a-button>
              </template>
            </a-input>
          </div>
          <a-space size="small" wrap class="quick-keys-row">
            <a-button size="small" @click="handleSendKey('Enter')">{{ t('case.drawer.web.recorder.key_enter') }}</a-button>
            <a-button size="small" @click="handleSendKey('Tab')">{{ t('case.drawer.web.recorder.key_tab') }}</a-button>
            <a-button size="small" @click="handleSendKey('Backspace')">{{ t('case.drawer.web.recorder.key_backspace') }}</a-button>
            <a-button size="small" @click="handleSendKey('Escape')">{{ t('case.drawer.web.recorder.key_esc') }}</a-button>
          </a-space>
        </div>
      </div>

      <!-- 右侧（停止后全宽展示）：捕获步骤列表与录制证据 -->
      <div ref="stepsPane" class="cloud-steps-pane">
        <div class="steps-pane-header">
          <span class="steps-pane-title">{{ t('case.drawer.web.recorder.captured_steps_title', { count: steps.length }) }}</span>
          <span class="cloud-status-badge" :class="{ done: !active }">
            {{ active ? t('case.drawer.web.recorder.capturing_badge') : t('case.drawer.web.recorder.captured_done_badge') }}
          </span>
        </div>

        <form v-if="status === 'recording' && !props.showCapture" class="insert-check" @submit.prevent="insertCheck">
          <a-select v-model:value="checkKind" :aria-label="t('case.editing.insert')">
            <a-select-option value="assert_text">{{ t('case.editing.text') }}</a-select-option>
            <a-select-option value="assert_visible">{{ t('case.editing.visible') }}</a-select-option>
          </a-select>
          <a-input v-model:value="checkValue" :maxlength="1024" :placeholder="t('case.editing.expected')" />
          <a-button html-type="submit" :loading="checking" :disabled="!checkValue.trim() || stopping" data-testid="insert-recording-check">
            {{ t('case.editing.insert') }}
          </a-button>
        </form>
        <a-empty v-if="!steps.length" :description="t('case.drawer.web.recorder.no_steps')" style="margin: 40px 0" />

        <a-list v-if="steps.length" size="small" bordered class="cloud-steps-list">
          <a-list-item v-for="(step, index) in steps" :key="`${step.action}-${index}`">
            <div class="recorded-step-row">
              <span class="recorded-step-index">#{{ index + 1 }}</span>
              <a-tag :color="isAssertionAction(step.action) ? 'green' : 'blue'">{{ actionLabel(step.action) }}</a-tag>
              <span class="recorded-step-name" :title="step.name">{{ step.name }}</span>
            </div>
          </a-list-item>
        </a-list>

        <section v-if="evidenceArtifacts.length || evidence?.artifact_error" class="recording-evidence">
          <div v-if="evidenceArtifacts.length" class="evidence-links">
            <a
              v-for="artifact in evidenceArtifacts"
              :key="artifact.kind"
              :href="safeArtifactUrl(artifact.url) ?? undefined"
              target="_blank"
              rel="noreferrer"
            >
              {{ artifactLabel(artifact.kind) }}
            </a>
          </div>
          <a-collapse v-if="evidenceEventCount" size="small" class="evidence-collapse">
            <a-collapse-panel key="events" :header="t('case.drawer.web.recorder.evidence_events', { count: evidenceEventCount })">
              <pre class="evidence-preview">{{ formatEvidence(evidence?.network_events?.slice(-8)) }}</pre>
            </a-collapse-panel>
          </a-collapse>
        </section>
      </div>
    </div>

    <!-- 异常提示 -->
    <a-alert
      v-if="error || pollError"
      :type="error ? 'error' : 'warning'"
      show-icon
      :message="t('case.drawer.web.recorder.error')"
      :description="error || pollError"
      style="margin: 16px 0 0"
    />

    <!-- 底部操作按钮 -->
    <div class="recorder-actions" :class="{ 'in-session': active }">
      <a-button v-if="!active" type="primary" :loading="starting" :disabled="workerUnavailable" @click="startRecording">
        {{ t('case.drawer.web.recorder.start') }}
      </a-button>
      <a-button v-if="active && showCapture" type="primary" :loading="capturing" @click="captureScreenshot">
        {{ t('case.drawer.web.recorder.capture') }}
      </a-button>
      <a-button v-if="active && !showCapture" danger :loading="stopping" :disabled="checking" @click="() => stopRecording()">
        {{ t('case.drawer.web.recorder.stop') }}
      </a-button>
      <a-button
        v-if="steps.length && !active && !showCapture"
        :loading="suggestingAssertions"
        @click="openAssertionSuggest"
      >
        <BulbOutlined /> {{ t('case.drawer.web.recorder.ai_assert_btn') }}
      </a-button>
      <a-button v-if="steps.length && !active" type="primary" @click="applySteps">
        {{ t('case.drawer.web.recorder.import') }}
      </a-button>
      <a-button v-if="!active" @click="handleClose">
        {{ t('common.cancel') }}
      </a-button>
    </div>

    <WebAssertionSuggestModal
      :open="suggestModalOpen"
      :loading="suggestingAssertions"
      :source="suggestSource"
      :suggestions="suggestedAssertions"
      @close="suggestModalOpen = false"
      @apply="handleApplySuggestedAssertions"
    />
  </a-modal>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import {
  ArrowLeftOutlined,
  ReloadOutlined,
  CompassOutlined,
  DesktopOutlined,
  SendOutlined,
  BulbOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import WebAssertionSuggestModal from './WebAssertionSuggestModal.vue'
import { useClientApp } from '@/composables/useClientApp'
import { extractApiError } from '@/utils/apiError'
import { safeArtifactUrl } from '@/utils/recordingDraft'
import { normalizeHttpUrlInput } from '@/utils/urlNormalize'
import { normalizeRecordingUrl, recordingErrorMessage } from '@/utils/webRecording'
import {
  caseApi,
  environmentApi,
  webAssetsApi,
  webRecordingApi,
  type EnvironmentItem,
  type WebAssertionSuggestionItem,
  type WebRecordingItem,
  type WebRecordingSource,
  type WebRecordingStatus,
  type WebRecordingStep,
  type WebRecordingWorkersResponse,
  type WebStorageStateItem,
} from '@/api'

const props = defineProps<{
  open: boolean
  initialUrl?: string
  initialBrowser?: 'chromium' | 'firefox' | 'webkit'
  initialStorageState?: string
  viewportWidth?: number
  viewportHeight?: number
  projectId?: number | null
  showCapture?: boolean
  autoApply?: boolean
  replaySteps?: Array<Record<string, unknown>>
  resumeTargetIndex?: number | null
  source?: WebRecordingSource
}>()
const emit = defineEmits<{
  close: []
  recorded: [steps: WebRecordingStep[], assetIds: number[], recordingRecordId?: number | null, browser?: WebRecordingItem['browser']]
  stopped: [recording: WebRecordingItem]
  captured: [file: File, pageUrl: string]
}>()
const { t } = useI18n()
const { isClientMode, webPlaywrightAvailable } = useClientApp()

const startUrl = ref('')
const browser = ref<'chromium' | 'firefox' | 'webkit'>('chromium')
const recorderTarget = ref<'auto' | 'server'>('auto')
const autoAssert = ref(true)
const checking = ref(false)
const checkKind = ref<'assert_text' | 'assert_visible'>('assert_text')
const checkValue = ref('')

async function insertCheck() {
  const id = recordingId.value
  const epoch = sessionEpoch
  const value = checkValue.value.trim()
  if (!value || !id || status.value !== 'recording' || checking.value || stopping.value) return
  checking.value = true
  try {
    const result = await webRecordingApi.interact(id, 'insert_assertion', { kind: checkKind.value, value })
    if (epoch !== sessionEpoch || unmounted || id !== recordingId.value) return
    if (!result.ok) throw new Error(t('case.drawer.web.recorder.error'))
    if (result.snapshot) applyRecordingResult(result.snapshot)
    if (value === checkValue.value.trim()) checkValue.value = ''
    message.success(t('case.editing.inserted'))
  } catch (err) {
    if (epoch === sessionEpoch && !unmounted) message.error(recordingErrorMessage(err, t('case.drawer.web.recorder.error')))
  } finally {
    if (epoch === sessionEpoch && !unmounted) {
      checking.value = false
    }
  }
}
const environments = ref<EnvironmentItem[]>([])
const storageStates = ref<WebStorageStateItem[]>([])
const selectedEnvId = ref<number | undefined>(undefined)
const parameterizeBaseUrl = ref(true)
const useStorageState = ref<string | undefined>(undefined)
const saveStorageState = ref<string>('')
const webBaseUrlSyntax = '{{web_base_url}}'
const recorderEnvironmentOptions = computed(() =>
  environments.value
    .filter((env) => Boolean((env.web_base_url || env.base_url || '').trim()))
    .map((env) => {
      const target = (env.web_base_url || env.base_url || '').trim()
      return { label: `${env.name} (${target})`, value: env.id }
    }),
)
const storageStateOptions = computed(() =>
  storageStates.value.map((item) => ({ label: item.name, value: item.name })),
)
const recordingId = ref<string | null>(null)
const recordingRecordId = ref<number | null>(null)
const status = ref<WebRecordingStatus>('stopped')
const steps = ref<WebRecordingStep[]>([])
const assetIds = ref<number[]>([])
const currentUrl = ref('')
const evidence = ref<import('@/api').WebRecordingItem | null>(null)
const error = ref('')
const pollError = ref('')
let consecutivePollFailures = 0
const starting = ref(false)
const stopping = ref(false)
const capturing = ref(false)
const workerStatus = ref<WebRecordingWorkersResponse | null>(null)
const workerStatusError = ref('')
const workerStatusLoading = ref(false)
let pollTimer: ReturnType<typeof setTimeout> | null = null
let frameTimer: ReturnType<typeof setTimeout> | null = null
let sessionEpoch = 0
let unmounted = false

const frameUrl = ref('')
const frameLoading = ref(false)
const navInputUrl = ref('')
const navInputFocused = ref(false)
const inputText = ref('')
const viewportRef = ref<HTMLElement | null>(null)
const frameImgRef = ref<HTMLImageElement | null>(null)
let lastFrameBlobUrl = ''

function scheduleFrame(delayMs = 220) {
  if (frameTimer) {
    clearTimeout(frameTimer)
    frameTimer = null
  }
  if (unmounted || !recordingId.value || !active.value) return
  frameTimer = setTimeout(() => {
    frameTimer = null
    void refreshFrame()
  }, delayMs)
}

async function refreshFrame() {
  if (unmounted || !recordingId.value || !active.value || frameLoading.value) return
  const epoch = sessionEpoch
  const targetRecordingId = recordingId.value
  frameLoading.value = true
  try {
    const blob = await webRecordingApi.screenshot(targetRecordingId)
    const newUrl = URL.createObjectURL(blob)
    if (unmounted || epoch !== sessionEpoch || !active.value) {
      URL.revokeObjectURL(newUrl)
      return
    }
    if (lastFrameBlobUrl) {
      URL.revokeObjectURL(lastFrameBlobUrl)
    }
    lastFrameBlobUrl = newUrl
    frameUrl.value = newUrl
  } catch {
    // 忽略单次截图错误
  } finally {
    frameLoading.value = false
  }
}

async function handleInteract(action: string, params: Record<string, unknown> = {}) {
  if (unmounted || !recordingId.value || !active.value || stopping.value) return
  const epoch = sessionEpoch
  try {
    const res = await webRecordingApi.interact(recordingId.value, action, params)
    if (unmounted || epoch !== sessionEpoch || !active.value) return
    if (res?.snapshot) {
      applyRecordingResult(res.snapshot)
    }
    scheduleFrame(220)
  } catch (err: unknown) {
    if (unmounted || epoch !== sessionEpoch) return
    message.warning(extractApiError(err, t('case.drawer.web.recorder.interact_failed')))
  }
}

function handleCanvasClick(e: MouseEvent) {
  viewportRef.value?.focus()
  const targetEl = frameImgRef.value ?? (e.currentTarget as HTMLElement)
  const rect = targetEl.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  const scaleX = 1280 / rect.width
  const scaleY = 720 / rect.height
  const rawX = (e.clientX - rect.left) * scaleX
  const rawY = (e.clientY - rect.top) * scaleY
  if (rawX < 0 || rawY < 0 || rawX > 1280 || rawY > 720) return
  const x = Math.round(rawX)
  const y = Math.round(rawY)
  void handleInteract('click', { x, y, button: 'left' })
}

function handleCanvasWheel(e: WheelEvent) {
  void handleInteract('scroll', { delta_x: e.deltaX, delta_y: e.deltaY })
}

const FORWARD_KEYS = new Set([
  'Enter',
  'Backspace',
  'Tab',
  'Escape',
  'Delete',
  'ArrowLeft',
  'ArrowRight',
  'ArrowUp',
  'ArrowDown',
  'Home',
  'End',
])

function handleViewportKeydown(e: KeyboardEvent) {
  if (!active.value || e.isComposing) return
  // 允许 Ctrl/Cmd+V 触发 paste 事件
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'v') return
  if (FORWARD_KEYS.has(e.key)) {
    e.preventDefault()
    e.stopPropagation()
    void handleInteract('press', { key: e.key })
    return
  }
  if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.length === 1) {
    e.preventDefault()
    e.stopPropagation()
    void handleInteract('type', { text: e.key })
  }
}

function handleViewportCompositionEnd(e: CompositionEvent) {
  if (!active.value) return
  if (e.data) {
    void handleInteract('type', { text: e.data })
  }
}

function handleViewportPaste(e: ClipboardEvent) {
  if (!active.value) return
  const text = e.clipboardData?.getData('text')
  if (text) {
    e.preventDefault()
    void handleInteract('type', { text })
  }
}

function handleSendInput() {
  const text = inputText.value
  if (!text) return
  void handleInteract('type', { text })
  inputText.value = ''
}

function handleSendKey(key: string) {
  void handleInteract('press', { key })
}

function handleNavigate() {
  const raw = navInputUrl.value.trim()
  if (!raw) return
  let url = raw
  try {
    url = normalizeRecordingUrl(raw)
  } catch {
    message.warning(t('case.drawer.web.recorder.start_url_invalid'))
    return
  }
  navInputUrl.value = url
  void handleInteract('goto', { url })
}

const recordingSource = computed<WebRecordingSource | undefined>(() => {
  if (props.source) return props.source
  if (props.replaySteps?.length) return 'resume'
  return undefined
})
const active = computed(() => status.value === 'starting' || status.value === 'recording' || status.value === 'stopping')
const stepsPane = ref<HTMLElement>()
watch(() => steps.value.length, (count, previous) => {
  if (!active.value || count <= previous) return
  const list = stepsPane.value?.querySelector<HTMLElement>('.cloud-steps-list')
  if (list) list.scrollTop = list.scrollHeight
}, { flush: 'post' })

const isDesktopLocalPopup = computed(() => evidence.value?.recorder_mode === 'desktop_local')
const workerUnavailable = computed(() => {
  const state = workerStatus.value
  if (!state) return false
  const needsServer = isClientMode.value && (recorderTarget.value === 'server' || browser.value !== 'chromium' || !webPlaywrightAvailable.value)
  if (needsServer && state.remote_ready != null) return !state.remote_ready
  return state.mode === 'worker' && !state.ready
})
const workerStatusMessage = computed(() => {
  if (!workerStatus.value) return ''
  if (workerStatus.value.mode !== 'worker' && !workerUnavailable.value) return t('case.drawer.web.recorder.worker_local_ready')
  if (workerStatus.value.mode === 'desktop_local') {
    return t('case.drawer.web.recorder.worker_unavailable')
  }
  if (workerStatus.value.ready) {
    return t('case.drawer.web.recorder.worker_ready', {
      registered: workerStatus.value.registered_count,
      available: workerStatus.value.available_count,
    })
  }
  if (workerStatus.value.registered_count) {
    return t('case.drawer.web.recorder.worker_full', { registered: workerStatus.value.registered_count })
  }
  return t('case.drawer.web.recorder.worker_missing')
})
const workerStatusDescription = computed(() => {
  if (!workerStatus.value) return ''
  return workerStatus.value.mode === 'worker'
    ? t('case.drawer.web.recorder.worker_status_hint')
    : t('case.drawer.web.recorder.worker_local_hint')
})
const evidenceArtifacts = computed(() => Object.values(evidence.value?.artifacts ?? {}))
const evidenceEventCount = computed(() =>
  (evidence.value?.network_events?.length ?? 0) +
  (evidence.value?.console_messages?.length ?? 0) +
  (evidence.value?.page_errors?.length ?? 0),
)

function reset() {
  sessionEpoch += 1
  clearPoll()
  navInputFocused.value = false
  let initial = props.initialUrl ?? ''
  if (!initial && props.replaySteps && props.replaySteps.length) {
    const firstGoto = props.replaySteps.find((s) => s.action === 'goto' || (s.params as Record<string, unknown> | undefined)?.url)
    if (firstGoto) {
      initial = String((firstGoto.params as Record<string, unknown> | undefined)?.url || '')
    }
  }
  startUrl.value = initial
  browser.value = props.initialBrowser || 'chromium'
  autoAssert.value = true
  selectedEnvId.value = undefined
  parameterizeBaseUrl.value = true
  useStorageState.value = props.initialStorageState
  saveStorageState.value = ''
  recordingId.value = null
  recordingRecordId.value = null
  status.value = 'stopped'
  steps.value = []
  pollError.value = ''
  consecutivePollFailures = 0
  assetIds.value = []
  currentUrl.value = ''
  evidence.value = null
  error.value = ''
  starting.value = false
  stopping.value = false
  capturing.value = false
  checking.value = false
  checkValue.value = ''
  workerStatus.value = null
  workerStatusError.value = ''
  workerStatusLoading.value = false
  if (lastFrameBlobUrl) {
    URL.revokeObjectURL(lastFrameBlobUrl)
    lastFrameBlobUrl = ''
  }
  frameUrl.value = ''
  navInputUrl.value = ''
  inputText.value = ''
  suggestModalOpen.value = false
  suggestingAssertions.value = false
  suggestedAssertions.value = []
  suggestSource.value = 'heuristic'
}

const suggestModalOpen = ref(false)
const suggestingAssertions = ref(false)
const suggestedAssertions = ref<WebAssertionSuggestionItem[]>([])
const suggestSource = ref<'llm' | 'heuristic'>('heuristic')

async function openAssertionSuggest() {
  if (!steps.value.length) return
  suggestModalOpen.value = true
  suggestingAssertions.value = true
  suggestedAssertions.value = []
  try {
    const res = await caseApi.suggestWebAssertions({
      project_id: props.projectId ?? undefined,
      start_url: startUrl.value.trim(),
      current_url: currentUrl.value || startUrl.value.trim(),
      page_title: evidence.value?.page_title || '',
      dom_summary: evidence.value?.dom_summary || '',
      steps: steps.value.map((s) => ({
        action: s.action,
        name: s.name,
        params: { ...(s.params || {}) },
      })),
    })
    suggestedAssertions.value = res.assertions || []
    suggestSource.value = res.source || 'heuristic'
  } catch (e: unknown) {
    message.error(recordingErrorMessage(e, t('case.drawer.web.recorder.error')))
    suggestModalOpen.value = false
  } finally {
    suggestingAssertions.value = false
  }
}

function handleApplySuggestedAssertions(picked: WebAssertionSuggestionItem[]) {
  const appended: WebRecordingStep[] = picked.map((item) => ({
    action: item.action,
    name: item.name,
    params: { ...(item.params || {}) },
  }))
  steps.value = [...steps.value, ...appended]
  suggestModalOpen.value = false
  message.success(t('case.drawer.web.recorder.ai_assert_applied', { count: appended.length }))
}

function clearPoll() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
  if (frameTimer) {
    clearTimeout(frameTimer)
    frameTimer = null
  }
}

function actionLabel(action: string) {
  return t(`case.lowcode_editor.actions.${action}`, action)
}

function isAssertionAction(action: string) {
  return action.startsWith('assert_')
}

function artifactLabel(kind: string) {
  return t(`case.drawer.web.recorder.artifacts.${kind}`, kind)
}

function formatEvidence(value: unknown) {
  return JSON.stringify(value ?? [], null, 2)
}

function applyRecordingResult(result: WebRecordingItem) {
  const previousStatus = status.value
  status.value = result.status
  // 屏幕交互和定时轮询可能乱序返回，不能让旧快照覆盖新插入的断言。
  if (result.status !== 'recording' || (result.steps?.length ?? 0) >= steps.value.length) {
    steps.value = result.steps ?? []
  }
  assetIds.value = result.asset_ids ?? assetIds.value
  currentUrl.value = result.current_url ?? currentUrl.value
  if (result.current_url && !navInputFocused.value) {
    navInputUrl.value = result.current_url
  } else if (currentUrl.value && !navInputUrl.value) {
    navInputUrl.value = currentUrl.value
  }
  if (result.recording_record_id !== undefined) {
    recordingRecordId.value = result.recording_record_id ?? null
  }
  evidence.value = result
  if (result.error) error.value = result.error
  if (
    previousStatus !== result.status &&
    (result.status === 'stopped' || result.status === 'error')
  ) {
    if (result.saved_storage_state && typeof message?.success === 'function') {
      message.success(`已保存登录态：${result.saved_storage_state}`)
    }
    emit('stopped', result)
  }
}

async function loadWorkerStatus() {
  const epoch = sessionEpoch
  workerStatusLoading.value = true
  workerStatusError.value = ''
  try {
    const res = await webRecordingApi.workers()
    if (unmounted || epoch !== sessionEpoch) return
    workerStatus.value = res
  } catch (e: unknown) {
    if (unmounted || epoch !== sessionEpoch) return
    workerStatus.value = null
    workerStatusError.value = recordingErrorMessage(e, t('case.drawer.web.recorder.error'))
  } finally {
    if (!unmounted) {
      workerStatusLoading.value = false
    }
  }
}

async function startRecording() {
  if (starting.value || active.value) return
  if (!startUrl.value.trim()) {
    message.warning(t('case.drawer.web.recorder.start_url_required'))
    return
  }
  if (!props.projectId) {
    message.warning(t('web_assets.select_project_hint'))
    return
  }
  if (workerUnavailable.value) {
    message.warning(t('case.drawer.web.recorder.worker_unavailable'))
    return
  }
  const epoch = ++sessionEpoch
  starting.value = true
  error.value = ''
  steps.value = []
  checkValue.value = ''
  try {
    startUrl.value = resolveRecordingUrl(startUrl.value)
    const replaySteps = props.replaySteps?.map((step, index) => {
      if (step.action !== 'goto') return step
      const params = step.params as Record<string, unknown> | undefined
      const url = index === 0 ? startUrl.value : resolveRecordingUrl(String(params?.url || ''))
      return { ...step, params: { ...params, url } }
    })
    if (replaySteps?.length && replaySteps[0].action !== 'goto') {
      replaySteps.unshift({ action: 'goto', params: { url: startUrl.value } })
    }
    const useState = useStorageState.value?.trim()
    const saveState = saveStorageState.value.trim()
    const payload = {
      start_url: startUrl.value.trim(),
      project_id: props.projectId,
      browser: browser.value,
      replay_steps: replaySteps,
      ...(props.viewportWidth ? { viewport_width: props.viewportWidth } : {}),
      ...(props.viewportHeight ? { viewport_height: props.viewportHeight } : {}),
      ...(props.showCapture ? {} : { auto_assert: autoAssert.value }),
      ...(recordingSource.value ? { source: recordingSource.value } : {}),
      ...(useState ? { use_storage_state: useState } : {}),
      ...(saveState ? { save_storage_state: saveState } : {}),
    }
    const result = isClientMode.value
      ? await webRecordingApi.start(payload, {
          recorderTarget: webPlaywrightAvailable.value ? recorderTarget.value : 'server',
        })
      : await webRecordingApi.start(payload)
    if (unmounted || epoch !== sessionEpoch) {
      void webRecordingApi.delete(result.id).catch(() => {})
      return
    }
    const replayTotal = payload.replay_steps?.length ?? 0
    const completed = result.replayed_step_count ?? 0
    if (replayTotal && completed !== replayTotal) {
      await webRecordingApi.delete(result.id).catch(() => {})
      throw new Error(result.error || t('case.drawer.web.recorder.resume_incomplete', { completed, total: replayTotal }))
    }
    recordingId.value = result.id
    assetIds.value = []
    applyRecordingResult(result)
    currentUrl.value = result.current_url ?? result.start_url
    navInputUrl.value = currentUrl.value
    schedulePoll()
    if (!isDesktopLocalPopup.value) {
      scheduleFrame(400)
    }
  } catch (e: unknown) {
    if (unmounted || epoch !== sessionEpoch) return
    error.value = recordingErrorMessage(e, t('case.drawer.web.recorder.error'))
    status.value = 'error'
  } finally {
    if (!unmounted) {
      starting.value = false
    }
  }
}

function schedulePoll() {
  if (pollTimer) clearTimeout(pollTimer)
  if (unmounted || !recordingId.value || !active.value) return
  const delay = 800 * 2 ** Math.min(consecutivePollFailures, 3)
  pollTimer = setTimeout(() => {
    pollTimer = null
    void pollRecording()
  }, delay)
}

async function pollRecording() {
  if (unmounted || !recordingId.value || !active.value) return
  const epoch = sessionEpoch
  try {
    const result = await webRecordingApi.get(recordingId.value)
    if (unmounted || epoch !== sessionEpoch || !active.value) return
    consecutivePollFailures = 0
    pollError.value = ''
    applyRecordingResult(result)
    if (active.value && !isDesktopLocalPopup.value) void refreshFrame()
    schedulePoll()
  } catch (e: unknown) {
    if (unmounted || epoch !== sessionEpoch || !active.value) return
    consecutivePollFailures += 1
    pollError.value = recordingErrorMessage(e, t('case.drawer.web.recorder.error'))
    schedulePoll()
  }
}

async function stopRecording(closeAfter = false) {
  if (stopping.value || checking.value) return
  if (!recordingId.value) {
    if (closeAfter) emit('close')
    return
  }
  const targetId = recordingId.value
  const epoch = ++sessionEpoch
  clearPoll()
  stopping.value = true
  error.value = ''
  try {
    const result = await webRecordingApi.stop(targetId)
    if (unmounted || epoch !== sessionEpoch) return
    pollError.value = ''
    applyRecordingResult(result)
    if (active.value) {
      schedulePoll()
      return
    }
    if (closeAfter || (props.autoApply && result.status === 'stopped' && !steps.value.length)) {
      reset()
      emit('close')
    } else if (props.autoApply && result.status === 'stopped') {
      applySteps()
    }
  } catch (e: unknown) {
    if (unmounted || epoch !== sessionEpoch) return
    error.value = recordingErrorMessage(e, t('case.drawer.web.recorder.error'))
    if (closeAfter) {
      await webRecordingApi.delete(targetId).catch(() => {})
      if (unmounted || epoch !== sessionEpoch) return
      reset()
      emit('close')
    } else {
      schedulePoll()
    }
  } finally {
    if (!unmounted && epoch === sessionEpoch) stopping.value = false
  }
}

async function captureScreenshot() {
  if (unmounted || !recordingId.value) return
  const epoch = sessionEpoch
  capturing.value = true
  error.value = ''
  try {
    const blob = await webRecordingApi.screenshot(recordingId.value)
    if (unmounted || epoch !== sessionEpoch) return
    const file = new File([blob], `web-baseline-${Date.now()}.png`, { type: 'image/png' })
    emit('captured', file, currentUrl.value || startUrl.value)
    await stopRecording(true)
  } catch (e: unknown) {
    if (unmounted || epoch !== sessionEpoch) return
    error.value = recordingErrorMessage(e, t('case.drawer.web.recorder.error'))
  } finally {
    if (!unmounted) {
      capturing.value = false
    }
  }
}

async function loadRecorderPresets() {
  const epoch = sessionEpoch
  const projectId = props.projectId
  if (!projectId) {
    environments.value = []
    storageStates.value = []
    return
  }
  try {
    const listEnvs = environmentApi?.list
    if (typeof listEnvs === 'function') {
      const envList = await listEnvs(projectId)
      if (epoch !== sessionEpoch || projectId !== props.projectId || unmounted) return
      environments.value = envList
    }
  } catch {
    if (epoch !== sessionEpoch || projectId !== props.projectId || unmounted) return
    environments.value = []
  }
  try {
    const listStates = webAssetsApi?.listStorageStates
    if (typeof listStates === 'function') {
      const stateList = await listStates(projectId)
      if (epoch !== sessionEpoch || projectId !== props.projectId || unmounted) return
      storageStates.value = stateList
    }
  } catch {
    if (epoch !== sessionEpoch || projectId !== props.projectId || unmounted) return
    storageStates.value = []
  }
}

const selectedEnvironmentBase = computed(() => {
  const chosen = environments.value.find((env) => env.id === selectedEnvId.value)
  return (chosen?.web_base_url || chosen?.base_url || '').trim().replace(/\/+$/, '')
})

function normalizeStartUrlInput() {
  const next = normalizeHttpUrlInput(startUrl.value)
  if (next !== startUrl.value) {
    startUrl.value = next
  }
}

function resolveRecordingUrl(raw: string) {
  const base = selectedEnvironmentBase.value
  if (raw.includes(webBaseUrlSyntax) && !base) {
    throw new Error(t('case.drawer.web.recorder.resume_environment'))
  }
  try {
    return normalizeRecordingUrl(raw.split(webBaseUrlSyntax).join(base))
  } catch {
    throw new Error(t('case.drawer.web.recorder.start_url_invalid'))
  }
}

function handleRecorderEnvChange(envId: unknown) {
  selectedEnvId.value = typeof envId === 'number' ? envId : undefined
  const target = selectedEnvironmentBase.value
  if (!target) return
  if (props.initialUrl?.includes(webBaseUrlSyntax)) {
    startUrl.value = props.initialUrl.split(webBaseUrlSyntax).join(target)
    return
  }
  const currentUrl = (startUrl.value || props.initialUrl || '').trim()
  if (currentUrl) {
    try {
      const targetOrigin = new URL(target).origin
      const existing = new URL(currentUrl)
      startUrl.value = `${targetOrigin}${existing.pathname}${existing.search}${existing.hash}`
      return
    } catch {
      if (currentUrl.startsWith('/')) {
        startUrl.value = `${target}${currentUrl}`
        return
      }
    }
  }
  startUrl.value = target
}

function rewriteGotoWithEnvBase(rawSteps: WebRecordingStep[]): WebRecordingStep[] {
  const basePrefix = selectedEnvironmentBase.value
  if (!parameterizeBaseUrl.value || !basePrefix) {
    return rawSteps.map((step) => ({ ...step, params: { ...step.params } }))
  }
  return rawSteps.map((step) => {
    const params = { ...step.params }
    if (step.action === 'goto' && typeof params.url === 'string') {
      const url = params.url.trim()
      if (url === basePrefix || url === `${basePrefix}/`) {
        params.url = '{{web_base_url}}/'
      } else if (url.startsWith(`${basePrefix}/`)) {
        params.url = `{{web_base_url}}${url.slice(basePrefix.length)}`
      }
    }
    return { ...step, params }
  })
}

function applySteps() {
  if (!steps.value.length) return
  emit(
    'recorded',
    rewriteGotoWithEnvBase(steps.value),
    [...assetIds.value],
    recordingRecordId.value,
    evidence.value?.browser ?? browser.value,
  )
  reset()
  emit('close')
}

async function handleClose() {
  if (active.value) {
    await stopRecording(true)
    return
  }
  if (recordingId.value && status.value !== 'stopped') {
    void webRecordingApi.delete(recordingId.value).catch(() => {})
  }
  reset()
  emit('close')
}

watch(() => props.open, (open, wasOpen) => {
  if (open) {
    reset()
    void loadWorkerStatus()
    void loadRecorderPresets()
    return
  }
  if (wasOpen || recordingId.value) {
    sessionEpoch += 1
    clearPoll()
    if (recordingId.value && status.value !== 'stopped') {
      void webRecordingApi.delete(recordingId.value).catch(() => {})
    }
    reset()
  }
}, { immediate: true })

onBeforeUnmount(() => {
  unmounted = true
  sessionEpoch += 1
  clearPoll()
  if (recordingId.value && status.value !== 'stopped') {
    void webRecordingApi.delete(recordingId.value).catch(() => {})
  }
  if (lastFrameBlobUrl) {
    URL.revokeObjectURL(lastFrameBlobUrl)
    lastFrameBlobUrl = ''
  }
})
</script>

<style scoped>
.insert-check { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
.insert-check .ant-input { flex: 1 1 160px; }
.recorder-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}

.step-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recording-evidence {
  margin-top: 16px;
}

.evidence-links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin: 10px 2px;
}

.evidence-collapse {
  margin-top: 8px;
}

.evidence-preview {
  max-height: 180px;
  margin: 0;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}

.form-hint {
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.5;
  margin-top: 4px;
}

.auto-assert-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.auto-assert-hint {
  margin-top: 0;
}

.worker-status-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: -12px;
  margin-bottom: 8px;
}

/* 云端交互双栏控制台 */
.cloud-recorder-layout {
  display: flex;
  gap: 16px;
  min-height: 480px;
}

.cloud-viewport-pane {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md, 8px);
  overflow: hidden;
}

.browser-navbar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--c-bg-subtle);
  border-bottom: 1px solid var(--c-border-subtle);
}

.browser-url-bar {
  flex: 1;
  font-family: var(--font-mono);
}

.live-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-success);
  box-shadow: none;
}

.viewport-screen-wrap {
  position: relative;
  flex: 1;
  aspect-ratio: 16 / 9;
  background: var(--c-bezel);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  cursor: crosshair;
  user-select: none;
  outline: none;
}

.viewport-screen-wrap:focus {
  box-shadow: inset 0 0 0 2px var(--c-primary);
}

.viewport-frame-img {
  width: 100%;
  height: 100%;
  object-fit: fill;
  pointer-events: none;
}

.viewport-loading-state {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
}

.viewport-crosshair-badge {
  position: absolute;
  top: 8px;
  left: 10px;
  background: rgba(15, 23, 42, 0.75);
  color: #e2e8f0;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11px;
  pointer-events: none;
  backdrop-filter: blur(4px);
}

.viewport-keyboard-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  background: var(--c-bg-subtle);
  border-top: 1px solid var(--c-border-subtle);
  flex-wrap: wrap;
}

.input-send-box {
  flex: 1;
  min-width: 220px;
}

.quick-keys-row {
  flex: none;
}

.cloud-steps-pane {
  width: 340px;
  flex: none;
  display: flex;
  flex-direction: column;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md, 8px);
  padding: 12px;
}

.steps-pane-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--c-border-subtle);
}

.steps-pane-title {
  font-weight: 600;
  font-size: 13px;
  color: var(--c-text);
}

.cloud-status-badge {
  font-size: 12px;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  padding: 1px 6px;
}

.cloud-steps-list {
  flex: 1;
  max-height: 460px;
  overflow-y: auto;
}

.recorded-step-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.recorded-step-index {
  font-size: 12px;
  color: var(--c-text-tertiary);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.recorded-step-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}

.recorder-actions.in-session {
  border-top: 1px solid var(--c-border-subtle);
  padding-top: 12px;
}

.post-recorder-results {
  margin-top: 12px;
}

.post-recorder-results .cloud-steps-pane {
  width: 100%;
}

.cloud-status-badge.done {
  color: var(--c-success);
  background: var(--c-success-soft);
  border-color: var(--c-border);
}

.desktop-popup-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  padding: 24px;
  min-height: 360px;
  background: var(--c-bg-body);
  text-align: center;
}

.desktop-popup-guide {
  max-width: 460px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.desktop-popup-icon {
  font-size: 32px;
  color: var(--c-primary);
}

.desktop-popup-guide h3 {
  margin: 0;
  font-size: 16px;
  color: var(--c-text);
}

.desktop-popup-guide p {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--c-text-secondary);
}

.desktop-preview-thumb {
  max-width: 100%;
  max-height: 220px;
  border-radius: 8px;
  border: 1px solid var(--c-border);
  object-fit: contain;
}

@media (max-width: 900px) {
  .cloud-recorder-layout { flex-direction: column; min-height: 0; }
  .cloud-steps-pane { width: 100%; min-width: 0; }
  .cloud-steps-list { max-height: 216px; }
  .cloud-viewport-pane { flex: none; }
  .viewport-screen-wrap { flex: none; width: 100%; }
  .desktop-popup-panel { aspect-ratio: auto; min-height: 0; padding: 12px; }
  .browser-url-bar, .input-send-box { min-width: 0; }
  .quick-keys-row { max-width: 100%; }
  .steps-pane-header { flex-wrap: wrap; gap: 4px; }
}
</style>
