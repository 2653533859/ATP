<template>
  <a-modal
    :open="open"
    :title="t('performance.run_title')"
    :ok-text="t('performance.run')"
    :cancel-text="t('common.cancel')"
    :confirm-loading="loading"
    @update:open="emit('update:open', $event)"
    @ok="emit('confirm')"
  >
    <a-form layout="vertical">
      <a-form-item :label="t('performance.environment')">
        <a-select
          v-model:value="form.environment_id"
          :options="environmentOptions"
          allow-clear
          :placeholder="t('performance.no_environment')"
        />
        <div class="field-hint">{{ t('performance.environment_hint') }}</div>
      </a-form-item>
      <a-form-item :label="t('performance.dispatch_mode')">
        <a-radio-group v-model:value="form.dispatch">
          <a-radio-button value="celery">Celery</a-radio-button>
          <a-radio-button value="ha">{{ t('performance.ha_pool') }}</a-radio-button>
          <a-radio-button value="kubernetes">Kubernetes Job</a-radio-button>
        </a-radio-group>
      </a-form-item>
      <a-form-item v-if="form.dispatch !== 'kubernetes'" :label="t('performance.node')">
        <a-select
          v-model:value="form.performance_node_ids"
          :options="nodeOptions"
          allow-clear
          mode="multiple"
          show-search
          option-filter-prop="label"
          :placeholder="t('performance.no_node')"
        />
        <div class="field-hint">{{ t(form.dispatch === 'ha' ? 'performance.ha_hint' : 'performance.node_selector_hint') }}</div>
      </a-form-item>
      <a-form-item v-if="form.dispatch !== 'celery'" :label="t('performance.shard_count')">
        <a-input-number v-model:value="form.shards" :min="1" :max="form.dispatch === 'ha' ? 31 : 32" :precision="0" />
      </a-form-item>
      <a-form-item>
        <a-checkbox v-model:checked="form.circuit_breaker">{{ t('performance.auto_breaker') }}</a-checkbox>
        <div v-if="form.circuit_breaker" class="field-hint">{{ t('performance.breaker_hint') }}</div>
      </a-form-item>
      <a-alert
        v-if="target?.dataset_id"
        type="info"
        show-icon
        :message="t('performance.dataset_bound', { value: datasetLabel || `#${target.dataset_id}` })"
        class="form-alert"
      />
      <a-form-item :label="t('performance.run_options')">
        <PerformanceOptionsEditor
          v-model:value="form.optionsText"
          :executor="target?.executor"
          compact
          :rows="7"
        />
      </a-form-item>
    </a-form>
  </a-modal>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { PerformanceTestItem } from '@/api'
import PerformanceOptionsEditor from '@/components/common/PerformanceOptionsEditor.vue'
import type { PerformanceRunForm, SelectOption } from './performanceCenterTypes'

defineProps<{
  open: boolean
  loading: boolean
  target: PerformanceTestItem | null
  form: PerformanceRunForm
  environmentOptions: SelectOption<number>[]
  nodeOptions: SelectOption<number>[]
  datasetLabel: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  confirm: []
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
</style>
