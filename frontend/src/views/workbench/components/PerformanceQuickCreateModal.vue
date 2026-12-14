<template>
  <a-drawer
    :open="open"
    :title="t('performance_workbench.quick_create_title')"
    width="520px"
    @close="emit('update:open', false)"
  >
    <a-form layout="vertical">
      <a-form-item :label="t('performance.name')" required>
        <a-input
          :value="form.name"
          :placeholder="t('performance.name_placeholder')"
          @update:value="(val: string) => updateField('name', val)"
        />
      </a-form-item>
      <a-form-item :label="t('performance.executor')" required>
        <a-select
          :value="form.executor"
          :options="executorOptions"
          @update:value="(val: unknown) => updateField('executor', typeof val === 'string' ? val : 'k6')"
        />
      </a-form-item>
      <a-form-item :label="t('performance.script_object_name')" required>
        <a-input
          :value="form.script_object_name"
          class="mono"
          :placeholder="t('performance.script_placeholder')"
          @update:value="(val: string) => updateField('script_object_name', val)"
        />
      </a-form-item>
      <a-form-item :label="t('performance.default_options')">
        <PerformanceOptionsEditor
          :value="form.optionsText"
          :executor="form.executor"
          compact
          :rows="8"
          @update:value="(val: string) => updateField('optionsText', val)"
        />
      </a-form-item>
      <a-alert type="info" show-icon :message="t('performance_workbench.quick_create_hint')" />
    </a-form>
    <template #footer>
      <a-space>
        <a-button @click="emit('openConsole')">{{ t('performance_workbench.advanced_config') }}</a-button>
        <a-button type="primary" :loading="loading" @click="emit('save')">{{ t('common.save') }}</a-button>
      </a-space>
    </template>
  </a-drawer>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import PerformanceOptionsEditor from '@/components/common/PerformanceOptionsEditor.vue'

export interface QuickCreateFormState {
  name: string
  executor: string
  script_object_name: string
  optionsText: string
}

const props = defineProps<{
  open: boolean
  loading: boolean
  form: QuickCreateFormState
  executorOptions: Array<{ label: string; value: string; disabled?: boolean }>
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'update:form': [value: QuickCreateFormState]
  save: []
  openConsole: []
}>()

const { t } = useI18n()

function updateField<K extends keyof QuickCreateFormState>(key: K, value: QuickCreateFormState[K]) {
  emit('update:form', { ...props.form, [key]: value })
}
</script>

<style scoped>
.mono {
  font-family: var(--font-mono);
}
</style>
