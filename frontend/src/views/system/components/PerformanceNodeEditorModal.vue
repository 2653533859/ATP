<template>
  <a-modal
    :open="open"
    :title="editing ? t('performance.node_edit_title') : t('performance.node_register_title')"
    :ok-text="t('common.save')"
    :cancel-text="t('common.cancel')"
    :confirm-loading="saving"
    @update:open="emit('update:open', $event)"
    @ok="emit('save')"
  >
    <a-alert
      type="info"
      show-icon
      :message="t('performance.node_register_hint')"
      class="form-alert"
    />
    <a-form layout="vertical">
      <a-row :gutter="12">
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_id')" required>
            <a-input
              v-model:value="form.node_id"
              class="mono tabular-nums"
              :disabled="!!editing"
              :placeholder="t('performance.node_id_placeholder')"
            />
          </a-form-item>
        </a-col>
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_name')" required>
            <a-input v-model:value="form.name" :placeholder="t('performance.node_name_placeholder')" />
          </a-form-item>
        </a-col>
      </a-row>
      <a-row :gutter="12">
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_queue')">
            <a-input v-model:value="form.queue_name" class="mono" placeholder="performance" />
          </a-form-item>
        </a-col>
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_enabled')">
            <a-switch v-model:checked="form.enabled" />
          </a-form-item>
        </a-col>
      </a-row>
      <a-form-item :label="t('performance.node_executors')" required>
        <a-select
          v-model:value="form.executors"
          mode="multiple"
          :options="executorOptions"
          :placeholder="t('performance.node_executors_placeholder')"
        />
        <div class="field-hint">{{ t('performance.node_executors_hint') }}</div>
      </a-form-item>
      <a-row :gutter="12">
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_max_vus')">
            <a-input-number v-model:value="form.max_vus" :min="1" allow-clear class="full-width tabular-nums" />
          </a-form-item>
        </a-col>
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.node_max_concurrency')">
            <a-input-number v-model:value="form.max_concurrency" :min="1" allow-clear class="full-width tabular-nums" />
          </a-form-item>
        </a-col>
      </a-row>
      <a-form-item :label="t('performance.node_allowlist')">
        <a-textarea
          v-model:value="form.egress_allowlist"
          :rows="3"
          class="mono"
          :placeholder="t('performance.node_allowlist_placeholder')"
        />
        <div class="field-hint">{{ t('performance.node_allowlist_hint') }}</div>
      </a-form-item>
    </a-form>
  </a-modal>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { PerformanceNodeItem } from '@/api'
import type { PerformanceNodeForm, SelectOption } from './performanceCenterTypes'

defineProps<{
  open: boolean
  editing: PerformanceNodeItem | null
  saving: boolean
  form: PerformanceNodeForm
  executorOptions: SelectOption<string>[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  save: []
}>()

const { t } = useI18n()
</script>

<style scoped>
.form-alert {
  margin-bottom: var(--space-4);
}

.field-hint {
  margin-top: var(--space-1);
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.45;
}

.mono {
  font-family: var(--font-mono);
}

.full-width {
  width: 100%;
}
</style>
