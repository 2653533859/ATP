<template>
  <a-alert
    :message="t('case_form.ios.hint')"
    :description="t('case_form.ios.steps_hint')"
    type="info"
    show-icon
    style="margin-top: var(--space-4)"
  />
  <a-row :gutter="12" style="margin-top: var(--space-4)">
    <a-col :span="12">
      <a-form-item :label="t('case_form.ios.appium_server_url')">
        <a-input v-model:value="config.appium_server_url" placeholder="http://mac-worker:4723" />
      </a-form-item>
    </a-col>
    <a-col :span="12">
      <a-form-item :label="t('case_form.ios.udid')">
        <a-input v-model:value="config.udid" placeholder="00008110-..." />
      </a-form-item>
    </a-col>
  </a-row>
  <a-row :gutter="12">
    <a-col :span="8"><a-form-item :label="t('case_form.ios.device_name')"><a-input v-model:value="config.device_name" /></a-form-item></a-col>
    <a-col :span="8"><a-form-item :label="t('case_form.ios.platform_version')"><a-input v-model:value="config.platform_version" /></a-form-item></a-col>
    <a-col :span="8"><a-form-item :label="t('case_form.ios.bundle_id')"><a-input v-model:value="config.bundle_id" /></a-form-item></a-col>
  </a-row>
  <a-form-item v-if="isClientMode" :label="t('case_form.ios.record')">
    <a-button :disabled="!config.udid.trim()" :loading="loading" @click="captureFrame">
      {{ t('case_form.ios.capture_frame') }}
    </a-button>
    <a-alert v-if="error" type="warning" show-icon :message="error" />
    <template v-if="frame">
      <p>{{ t('case_form.ios.record_hint') }}</p>
      <img
        class="ios-frame" :src="`data:image/png;base64,${frame.png}`" :alt="t('case_form.ios.record')"
        draggable="false" @pointerdown="begin" @pointerup="finish" @pointercancel="start = undefined"
      />
    </template>
  </a-form-item>
  <a-form-item :label="t('case_form.ios.steps_label')">
    <a-textarea v-model:value="config.steps_text" :rows="12" :placeholder="t('case_form.ios.steps_placeholder')" />
  </a-form-item>
  <a-space>
    <a-checkbox v-model:checked="config.record_video">{{ t('case_form.ios.record_video') }}</a-checkbox>
    <a-checkbox v-model:checked="config.capture_screenshot">{{ t('case_form.ios.capture_screenshot') }}</a-checkbox>
  </a-space>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { iosApi } from '@/api'
import { useClientApp } from '@/composables/useClientApp'
import type { IosForm } from './protocolForms'

const props = defineProps<{ config: IosForm }>()
const { t } = useI18n()
const { isClientMode } = useClientApp()
const loading = ref(false)
const error = ref('')
const frame = ref<Awaited<ReturnType<typeof iosApi.recordingFrame>>>()
const start = ref<{ x: number; y: number }>()
let generation = 0

watch(() => props.config.udid, () => {
  generation++
  frame.value = undefined
  start.value = undefined
  loading.value = false
  error.value = ''
})

async function captureFrame() {
  const request = ++generation
  loading.value = true
  error.value = ''
  frame.value = undefined
  start.value = undefined
  try {
    const snapshot = await iosApi.recordingFrame(props.config.udid.trim())
    if (request === generation) frame.value = snapshot
  } catch {
    if (request === generation) error.value = t('case_form.ios.frame_error')
  } finally {
    if (request === generation) loading.value = false
  }
}

function point(event: PointerEvent) {
  const image = event.currentTarget as HTMLImageElement
  const rect = image.getBoundingClientRect()
  if (!frame.value || !rect.width || !rect.height) return
  const x = Math.floor((event.clientX - rect.left) * frame.value.width / rect.width)
  const y = Math.floor((event.clientY - rect.top) * frame.value.height / rect.height)
  if (x >= 0 && x < frame.value.width && y >= 0 && y < frame.value.height) return { x, y }
}

function begin(event: PointerEvent) {
  if (event.button !== 0 || !event.isPrimary) return
  start.value = point(event)
  if (start.value) (event.currentTarget as HTMLImageElement).setPointerCapture(event.pointerId)
}

function finish(event: PointerEvent) {
  if (!event.isPrimary) return
  const from = start.value
  const to = point(event)
  start.value = undefined
  if (!from || !to || !frame.value) return
  const { x, y } = from
  const control = frame.value.controls.filter(c => x >= c.x && x < c.x + c.width && y >= c.y && y < c.y + c.height)
    .sort((a, b) => a.width * a.height - b.width * b.height)[0]
  try {
    const steps = JSON.parse(props.config.steps_text.trim() || '[]')
    if (!Array.isArray(steps)) throw new Error()
    if (Math.hypot(to.x - x, to.y - y) > 8) {
      steps.push({ action: 'swipe', name: t('case_form.ios.swipe'), params: { x, y, to_x: to.x, to_y: to.y, duration_ms: 300 } })
    } else if (control) {
      steps.push({ action: 'click', name: control.name, params: { strategy: 'accessibility_id', value: control.name } })
    } else {
      steps.push({ action: 'tap', name: `${t('case_form.ios.tap')} (${x}, ${y})`, params: from })
    }
    props.config.steps_text = JSON.stringify(steps, null, 2)
    error.value = ''
  } catch {
    error.value = t('case_form.ios.steps_invalid')
  }
}
</script>

<style scoped>
.ios-frame {
  display: block;
  max-width: 100%;
  max-height: 50vh;
  cursor: crosshair;
  touch-action: none;
  border-radius: var(--radius-md);
}
</style>
