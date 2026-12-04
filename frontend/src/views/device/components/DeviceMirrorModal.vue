<template>
  <a-modal
    v-model:open="visible"
    :width="mirrorModalWidth"
    centered
    :footer="null"
    :destroy-on-close="true"
    :mask-closable="false"
    :keyboard="false"
    class="device-mirror-dialog"
    @cancel="handleClose"
  >
    <template #title>
      <div class="mirror-modal-header">
        <div class="header-device-info">
          <MobileOutlined class="device-icon" />
          <span class="device-title-text">{{ title }}</span>
          <a-tag :color="deviceStatusMeta.color" class="header-status-tag">
            {{ deviceStatusMeta.label }}
          </a-tag>
        </div>
      </div>
    </template>

    <DeviceMirrorStage
      ref="stageRef"
      :open="visible"
      :device="device"
      :project-id="projectId"
      :can-modify="canModify"
      :recordable="recordable"
      :lease-token="leaseToken"
      modal-hosted
      @update:open="(val) => emit('update:open', val)"
      @close="emit('close')"
      @recorded="(steps) => emit('recorded', steps)"
      @draft-captured="(steps, dev) => emit('draft-captured', steps, dev)"
      @layout-change="(p) => (stageLayout = p)"
    />
  </a-modal>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { MobileOutlined } from '@ant-design/icons-vue'
import type { DeviceItem } from '@/api'
import type { AndroidRecordedStepDraft } from '@/utils/androidRecording'
import DeviceMirrorStage from './DeviceMirrorStage.vue'

const props = withDefaults(
  defineProps<{
    open: boolean
    device: DeviceItem | null
    projectId?: number | null
    canModify?: boolean
    recordable?: boolean
    leaseToken?: string | null
  }>(),
  {
    canModify: true,
    recordable: false,
  },
)

const emit = defineEmits<{
  (e: 'update:open', val: boolean): void
  (e: 'close'): void
  (e: 'recorded', steps: AndroidRecordedStepDraft[]): void
  (e: 'draft-captured', steps: AndroidRecordedStepDraft[], device: DeviceItem | null): void
}>()

const { t } = useI18n()
const stageRef = ref<InstanceType<typeof DeviceMirrorStage> | null>(null)
const stageLayout = ref<{ rightPanelOpen: boolean; isLandscape: boolean; scaleMode: 'auto' | 'large' | 'max' }>({
  rightPanelOpen: true,
  isLandscape: false,
  scaleMode: 'large',
})

const visible = computed({
  get: () => props.open,
  set: (val: boolean) => emit('update:open', val),
})

const title = computed(() => {
  const d = props.device
  if (!d) return t('device.mirror_modal.title_fallback')
  const model = (d.model || d.name || '').trim()
  const brand = (d.brand || '').trim()
  const brandModel = model.toLowerCase().startsWith(brand.toLowerCase()) ? model : `${brand} ${model}`.trim()
  return t('device.mirror_title', { name: brandModel || d.serial })
})

const deviceStatusMeta = computed(() => {
  const status = props.device?.status
  if (status === 'online') return { label: t('device.statuses.online'), color: 'success' }
  if (status === 'busy') return { label: t('device.statuses.busy'), color: 'processing' }
  if (status === 'offline') return { label: t('device.statuses.offline'), color: 'default' }
  return { label: status ?? t('device.statuses.offline'), color: 'default' }
})

const mirrorModalWidth = computed(() => {
  const { rightPanelOpen, isLandscape, scaleMode } = stageLayout.value
  if (rightPanelOpen) {
    if (isLandscape) return scaleMode === 'max' ? 'min(97vw, 1480px)' : 'min(95vw, 1320px)'
    return scaleMode === 'max' ? 'min(96vw, 1260px)' : 'min(94vw, 1120px)'
  }
  if (isLandscape) {
    if (scaleMode === 'max') return 'min(96vw, 1440px)'
    if (scaleMode === 'large') return 'min(92vw, 1160px)'
    return 'min(88vw, 920px)'
  }
  if (scaleMode === 'max') return 'min(94vw, 760px)'
  if (scaleMode === 'large') return 'min(90vw, 620px)'
  return 'min(88vw, 500px)'
})

function handleClose() {
  stageRef.value?.handleClose()
}

defineExpose({
  refreshMirror: () => stageRef.value?.refreshMirror(),
  retryScreenshot: () => stageRef.value?.retryScreenshot(),
  startRecording: () => stageRef.value?.startRecording(),
  finishRecording: () => stageRef.value?.finishRecording(),
  discardRecording: () => stageRef.value?.discardRecording(),
  getCanvasCoords: (e: MouseEvent) => stageRef.value?.getCanvasCoords(e),
  captureCurrentMirrorDataUrl: () => stageRef.value?.captureCurrentMirrorDataUrl(),
  openCropModal: () => stageRef.value?.openCropModal(),
  handleReconnectStream: () => stageRef.value?.handleReconnectStream(),
  sendKeyEvent: (keycode: number | string) => stageRef.value?.sendKeyEvent(keycode),
  handleHoverToggle: (checked: unknown) => stageRef.value?.handleHoverToggle(checked),
  insertWaitStep: () => stageRef.value?.insertWaitStep(),
  moveRecordedStep: (index: number, delta: -1 | 1) => stageRef.value?.moveRecordedStep(index, delta),
  removeRecordedStep: (index: number) => stageRef.value?.removeRecordedStep(index),
  onCanvasMouseDown: (e: MouseEvent) => stageRef.value?.onCanvasMouseDown(e),
  onWindowMouseUp: (e: MouseEvent) => stageRef.value?.onWindowMouseUp(e),
  closeScrcpyStream: () => stageRef.value?.closeScrcpyStream(),
  startMirrorPolling: () => stageRef.value?.startMirrorPolling(),
  get hasControlLease() {
    return stageRef.value?.hasControlLease ?? false
  },
  get realResolution() {
    return stageRef.value?.realResolution ?? { w: 0, h: 0 }
  },
  get isScrcpyLive() {
    return stageRef.value?.isScrcpyLive ?? false
  },
  set isScrcpyLive(val: boolean) {
    if (stageRef.value) stageRef.value.isScrcpyLive = val
  },
  get hierarchyNodes() {
    return stageRef.value?.hierarchyNodes ?? []
  },
  get transportMetricsOpen() {
    return stageRef.value?.transportMetricsOpen ?? false
  },
  get rightPanelOpen() {
    return stageRef.value?.rightPanelOpen ?? true
  },
  get rightTab() {
    return stageRef.value?.rightTab ?? 'inspector'
  },
  get lockedNode() {
    return stageRef.value?.lockedNode ?? null
  },
  get recordedSteps() {
    return stageRef.value?.recordedSteps ?? []
  },
  get autoAssert() {
    return stageRef.value?.autoAssert ?? true
  },
  set autoAssert(val: boolean) {
    if (stageRef.value) stageRef.value.autoAssert = val
  },
  get cropModalContext() {
    return stageRef.value?.cropModalContext ?? null
  },
  get previewMode() {
    return stageRef.value?.previewMode ?? 'live'
  },
  set previewMode(val: 'live' | 'static') {
    if (stageRef.value) stageRef.value.previewMode = val
  },
  get isRemoteClientOnly() {
    return stageRef.value?.isRemoteClientOnly ?? false
  },
})
</script>

<style scoped>
.mirror-modal-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-right: 32px;
}
.header-device-info {
  display: flex;
  align-items: center;
  gap: 8px;
}
.device-icon {
  font-size: 16px;
  color: var(--c-primary);
}
.device-title-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--c-text);
}
.header-status-tag {
  margin: 0;
  font-size: 11px;
  border-radius: 999px;
  padding: 0 8px;
  line-height: 18px;
}
</style>
