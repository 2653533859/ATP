<template>
  <a-modal
    :open="open"
    :title="t('performance.capacity_title')"
    :ok-text="t('performance.capacity_analyze')"
    :cancel-text="t('common.cancel')"
    :confirm-loading="loading"
    @update:open="emit('update:open', $event)"
    @ok="emit('analyze')"
  >
    <a-alert
      type="info"
      show-icon
      :message="t('performance.capacity_hint', { count: selectedCount })"
      class="form-alert"
    />
    <a-form layout="vertical">
      <a-form-item :label="t('performance.capacity_error_rate')">
        <a-input-number
          v-model:value="form.max_error_rate_percent"
          :min="0"
          :max="100"
          :step="0.1"
          class="full-width tabular-nums"
        />
      </a-form-item>
      <a-form-item :label="t('performance.capacity_p95')">
        <a-input-number
          v-model:value="form.max_p95_ms"
          :min="0"
          allow-clear
          class="full-width tabular-nums"
        />
      </a-form-item>
      <a-form-item :label="t('performance.capacity_min_stable')">
        <a-input-number
          v-model:value="form.min_stable_runs"
          :min="1"
          :max="selectedCount || 1"
          class="full-width tabular-nums"
        />
      </a-form-item>
    </a-form>
    <a-alert
      v-if="result"
      :type="result.status === 'ready' ? 'success' : 'warning'"
      show-icon
      :message="t('performance.capacity_result', { load: result.max_stable_load ?? '-' })"
      :description="t('performance.capacity_bottleneck', { value: result.bottleneck || t('performance.capacity_none') })"
    />
  </a-modal>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { PerformanceCapacityAnalysis } from '@/api'
import type { PerformanceCapacityForm } from './performanceCenterTypes'

defineProps<{
  open: boolean
  loading: boolean
  selectedCount: number
  form: PerformanceCapacityForm
  result: PerformanceCapacityAnalysis | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  analyze: []
}>()

const { t } = useI18n()
</script>

<style scoped>
.form-alert {
  margin-bottom: var(--space-4);
}

.full-width {
  width: 100%;
}
</style>
