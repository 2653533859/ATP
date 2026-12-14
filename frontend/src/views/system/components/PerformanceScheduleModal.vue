<template>
  <a-modal
    :open="open"
    :title="t('performance.schedule_title')"
    :ok-text="t('common.save')"
    :cancel-text="t('common.cancel')"
    :confirm-loading="saving"
    @update:open="emit('update:open', $event)"
    @ok="emit('save')"
  >
    <a-form layout="vertical">
      <a-form-item :label="t('performance.schedule_enabled_label')">
        <a-switch v-model:checked="form.enabled" />
      </a-form-item>
      <a-form-item :label="t('performance.cron_expression')" :required="form.enabled">
        <a-input v-model:value="form.cron_expression" placeholder="0 30 9 * * 1-5" class="mono tabular-nums" />
        <div class="field-hint">{{ t('performance.cron_hint') }}</div>
      </a-form-item>
      <a-row :gutter="12">
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.schedule_timezone')">
            <a-input v-model:value="form.timezone" placeholder="Asia/Shanghai" class="mono" />
          </a-form-item>
        </a-col>
        <a-col :xs="24" :sm="12">
          <a-form-item :label="t('performance.environment')">
            <a-select
              v-model:value="form.environment_id"
              :options="environmentOptions"
              allow-clear
              :placeholder="t('performance.no_environment')"
            />
          </a-form-item>
        </a-col>
      </a-row>
      <a-form-item :label="t('performance.node')">
        <a-select
          v-model:value="form.performance_node_id"
          :options="nodeOptions"
          allow-clear
          show-search
          option-filter-prop="label"
          :placeholder="t('performance.no_node')"
        />
        <div class="field-hint">{{ t('performance.node_selector_hint') }}</div>
      </a-form-item>
      <a-form-item :label="t('performance.schedule_options')">
        <PerformanceOptionsEditor
          v-model:value="form.optionsText"
          :executor="target?.executor"
          compact
          :rows="5"
        />
      </a-form-item>
      <a-alert
        v-if="nextRunLabel"
        type="info"
        show-icon
        :message="t('performance.next_run_at', { value: nextRunLabel })"
      />
    </a-form>
  </a-modal>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { PerformanceTestItem } from '@/api'
import PerformanceOptionsEditor from '@/components/common/PerformanceOptionsEditor.vue'
import type { PerformanceScheduleForm, SelectOption } from './performanceCenterTypes'

defineProps<{
  open: boolean
  saving: boolean
  target: PerformanceTestItem | null
  form: PerformanceScheduleForm
  environmentOptions: SelectOption<number>[]
  nodeOptions: SelectOption<number>[]
  nextRunLabel: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  save: []
}>()

const { t } = useI18n()
</script>

<style scoped>
.field-hint {
  margin-top: var(--space-1);
  color: var(--c-text-tertiary);
  font-size: 12px;
  line-height: 1.45;
}

.mono {
  font-family: var(--font-mono);
}
</style>
