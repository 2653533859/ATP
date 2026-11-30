<template>
  <a-modal
    :open="open"
    :title="t('device.mirror_modal.crop_image_capture')"
    width="560px"
    :confirm-loading="submitting"
    :ok-button-props="{ disabled: !selection }"
    :ok-text="t('case.android_editor.crop_confirm')"
    :cancel-text="t('case.android_editor.crop_cancel')"
    @ok="confirmCrop"
    @cancel="closeModal"
  >
    <p class="crop-tip">{{ t('case.android_editor.crop_image_hint') }}</p>
    <div
      ref="stageRef"
      class="crop-stage"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerCancel"
    >
      <a-spin v-if="loadingScreen" />
      <img
        v-else-if="previewUrl"
        ref="imgRef"
        :src="previewUrl"
        alt="crop-source"
        class="crop-img"
        draggable="false"
        @load="handleImgLoad"
      />
      <div v-if="selectionStyle" class="crop-box" :style="selectionStyle"></div>
    </div>
  </a-modal>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { deviceApi } from '@/api'
import { extractApiError } from '@/utils/apiError'
import {
  blobToBase64,
  buildQuickImageClickStep,
  expandBoundsForImageCrop,
  type CropSelectionBox,
  type UiNodeBounds,
} from '@/utils/androidCanvasHelpers'
import type { AndroidRecordedStepDraft } from '@/utils/androidRecording'

const MIN_TEMPLATE_SIDE = 12

const props = defineProps<{
  open: boolean
  deviceId: number | null
  projectId?: number | null
  initialPoint?: { x: number; y: number } | null
  initialBounds?: UiNodeBounds | null
  initialImageDataUrl?: string | null
}>()

const emit = defineEmits<{
  (e: 'update:open', val: boolean): void
  (e: 'cropped', step: AndroidRecordedStepDraft): void
}>()

const { t } = useI18n()
const stageRef = ref<HTMLElement | null>(null)
const imgRef = ref<HTMLImageElement | null>(null)
const previewUrl = ref<string | null>(null)
const previewIsObjectUrl = ref(false)
const rawBase64 = ref('')
const loadingScreen = ref(false)
const submitting = ref(false)
const selection = ref<CropSelectionBox | null>(null)
const dragging = ref(false)
const dragStart = ref<{ x: number; y: number } | null>(null)
const previousSelection = ref<CropSelectionBox | null>(null)
const layoutTick = ref(0)
let screenLoadSeq = 0

function clearPreviewUrl() {
  if (previewUrl.value && previewIsObjectUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
  }
  previewUrl.value = null
  previewIsObjectUrl.value = false
}

function closeModal() {
  screenLoadSeq += 1
  dragging.value = false
  dragStart.value = null
  previousSelection.value = null
  selection.value = null
  rawBase64.value = ''
  clearPreviewUrl()
  emit('update:open', false)
}

function handleImgLoad() {
  layoutTick.value += 1
  initDefaultBox()
}

function initDefaultBox() {
  const img = imgRef.value
  if (!img) return
  if (props.initialPoint || props.initialBounds) {
    selection.value = expandBoundsForImageCrop(
      props.initialBounds,
      img.naturalWidth || 1080,
      img.naturalHeight || 1920,
      props.initialPoint,
    )
  }
}

async function loadLosslessScreenshot() {
  if (!props.deviceId) return
  const seq = ++screenLoadSeq
  selection.value = null
  clearPreviewUrl()
  if (props.initialImageDataUrl && props.initialImageDataUrl.startsWith('data:image/')) {
    const commaIdx = props.initialImageDataUrl.indexOf(',')
    rawBase64.value = commaIdx >= 0 ? props.initialImageDataUrl.slice(commaIdx + 1) : ''
    previewUrl.value = props.initialImageDataUrl
    previewIsObjectUrl.value = false
    return
  }
  loadingScreen.value = true
  try {
    const blob = await deviceApi.screenshot(props.deviceId, { format: 'png' })
    const b64 = await blobToBase64(blob)
    if (seq !== screenLoadSeq || !props.open) return
    rawBase64.value = b64
    previewUrl.value = URL.createObjectURL(blob)
    previewIsObjectUrl.value = true
  } catch {
    if (seq === screenLoadSeq) {
      message.error(t('case.android_editor.visual_refresh_failed'))
      closeModal()
    }
  } finally {
    if (seq === screenLoadSeq) {
      loadingScreen.value = false
    }
  }
}

function eventToNaturalPoint(event: PointerEvent) {
  const img = imgRef.value
  if (!img) return null
  const rect = img.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return null
  const natW = img.naturalWidth || 1
  const natH = img.naturalHeight || 1
  const x = Math.round(((event.clientX - rect.left) / rect.width) * natW)
  const y = Math.round(((event.clientY - rect.top) / rect.height) * natH)
  return {
    x: Math.max(0, Math.min(natW, x)),
    y: Math.max(0, Math.min(natH, y)),
  }
}

function onPointerDown(event: PointerEvent) {
  const pt = eventToNaturalPoint(event)
  const img = imgRef.value
  if (!pt || !img) return
  ;(event.currentTarget as HTMLElement)?.setPointerCapture?.(event.pointerId)
  previousSelection.value = selection.value
  dragging.value = true
  dragStart.value = pt
  const natW = img.naturalWidth || 1
  const natH = img.naturalHeight || 1
  selection.value = {
    x1: Math.min(pt.x, Math.max(0, natW - 1)),
    y1: Math.min(pt.y, Math.max(0, natH - 1)),
    x2: Math.min(natW, pt.x + 1),
    y2: Math.min(natH, pt.y + 1),
  }
}

function onPointerMove(event: PointerEvent) {
  if (!dragging.value || !dragStart.value) return
  const pt = eventToNaturalPoint(event)
  if (!pt) return
  selection.value = {
    x1: Math.min(dragStart.value.x, pt.x),
    y1: Math.min(dragStart.value.y, pt.y),
    x2: Math.max(dragStart.value.x, pt.x),
    y2: Math.max(dragStart.value.y, pt.y),
  }
}

function onPointerUp(event: PointerEvent) {
  ;(event.currentTarget as HTMLElement)?.releasePointerCapture?.(event.pointerId)
  if (!dragging.value || !dragStart.value) return
  dragging.value = false
  const pt = eventToNaturalPoint(event) || dragStart.value
  const box = {
    x1: Math.min(dragStart.value.x, pt.x),
    y1: Math.min(dragStart.value.y, pt.y),
    x2: Math.max(dragStart.value.x, pt.x),
    y2: Math.max(dragStart.value.y, pt.y),
  }
  dragStart.value = null
  if (box.x2 - box.x1 >= MIN_TEMPLATE_SIDE && box.y2 - box.y1 >= MIN_TEMPLATE_SIDE) {
    selection.value = box
  } else {
    selection.value = previousSelection.value
  }
  previousSelection.value = null
}

function onPointerCancel(event: PointerEvent) {
  ;(event.currentTarget as HTMLElement)?.releasePointerCapture?.(event.pointerId)
  dragging.value = false
  dragStart.value = null
  selection.value = previousSelection.value
  previousSelection.value = null
}

const selectionStyle = computed(() => {
  void layoutTick.value
  const box = selection.value
  const img = imgRef.value
  const stage = stageRef.value
  if (!box || !img || !stage) return null
  const imgRect = img.getBoundingClientRect()
  const stageRect = stage.getBoundingClientRect()
  if (!img.naturalWidth || !img.naturalHeight || !imgRect.width || !imgRect.height) return null
  const sx = imgRect.width / img.naturalWidth
  const sy = imgRect.height / img.naturalHeight
  return {
    left: `${imgRect.left - stageRect.left + box.x1 * sx}px`,
    top: `${imgRect.top - stageRect.top + box.y1 * sy}px`,
    width: `${Math.max(4, (box.x2 - box.x1) * sx)}px`,
    height: `${Math.max(4, (box.y2 - box.y1) * sy)}px`,
  }
})

async function confirmCrop() {
  if (!selection.value || !rawBase64.value || typeof deviceApi.cropVisualTemplate !== 'function') return
  if (selection.value.x2 - selection.value.x1 < MIN_TEMPLATE_SIDE || selection.value.y2 - selection.value.y1 < MIN_TEMPLATE_SIDE) {
    message.warning(t('case.android_editor.crop_too_small'))
    return
  }
  if (!props.projectId) {
    message.warning(t('case.android_editor.crop_project_required'))
    return
  }
  submitting.value = true
  try {
    const meta = await deviceApi.cropVisualTemplate({
      project_id: props.projectId,
      screenshot_base64: rawBase64.value,
      x1: selection.value.x1,
      y1: selection.value.y1,
      x2: selection.value.x2,
      y2: selection.value.y2,
      ...(props.initialPoint ? { click_x: props.initialPoint.x, click_y: props.initialPoint.y } : {}),
    })
    if (meta?.quality_ok === false) {
      message.warning(t('case.android_editor.crop_quality_warn'))
      return
    }
    emit('cropped', buildQuickImageClickStep(meta, t('case.android_editor.quick_image_step_name')))
    message.success(t('case.android_editor.crop_success'))
    closeModal()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('case.android_editor.crop_failed')))
  } finally {
    submitting.value = false
  }
}

watch(
  () => [props.open, props.deviceId] as const,
  ([opened, devId]) => {
    if (opened && devId) {
      void loadLosslessScreenshot()
    } else if (!opened) {
      screenLoadSeq += 1
      loadingScreen.value = false
      submitting.value = false
      dragging.value = false
      dragStart.value = null
      previousSelection.value = null
      selection.value = null
      rawBase64.value = ''
      clearPreviewUrl()
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  screenLoadSeq += 1
  clearPreviewUrl()
})
</script>

<style scoped>
.crop-tip {
  margin: 0 0 8px;
  font-size: 12px;
  color: var(--c-text-secondary);
}

.crop-stage {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 260px;
  max-height: 60vh;
  background: #111;
  border-radius: 8px;
  overflow: hidden;
  cursor: crosshair;
  user-select: none;
  touch-action: none;
}

.crop-img {
  max-width: 100%;
  max-height: 60vh;
  object-fit: contain;
}

.crop-box {
  position: absolute;
  border: 2px solid #1677ff;
  background: rgba(22, 119, 255, 0.2);
  pointer-events: none;
}
</style>
