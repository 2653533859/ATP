<template>
  <section class="launch-section">
    <div class="panel-head launch-head">
      <div>
        <div class="panel-kicker">{{ t('performance_workbench.launch_kicker') }}</div>
        <h2>{{ selectedTest?.name || t('performance_workbench.launch_title') }}</h2>
        <p>{{ selectedTest ? selectedTest.description || t('performance_workbench.no_description') : t('performance_workbench.launch_description') }}</p>
      </div>
      <div class="launch-badge mono">{{ selectedTest?.executor || '—' }}</div>
    </div>

    <div v-if="selectedTest" class="selection-card">
      <div class="selection-title">
        <div>
          <span class="selection-kicker">{{ t('performance_workbench.selected_scenario') }}</span>
          <strong>{{ selectedTest.name }}</strong>
        </div>
        <a-tag :color="selectedTest.baseline_run_id ? 'blue' : 'default'">
          {{ selectedTest.baseline_run_id ? t('performance.baseline_set') : t('performance_workbench.no_baseline') }}
        </a-tag>
      </div>
      <div class="selection-meta">
        <span>{{ t('performance.executor') }}: <b class="mono">{{ selectedTest.executor }}</b></span>
        <span v-if="selectedTest.dataset_id" class="tabular-nums">{{ t('performance.dataset') }} #{{ selectedTest.dataset_id }}</span>
        <span v-if="selectedTest.schedule_enabled">{{ t('performance.schedule_enabled') }}</span>
        <span class="mono">{{ selectedTest.script_object_name }}</span>
      </div>
    </div>
    <a-empty v-else :description="t('performance_workbench.select_scenario')" />

    <div class="launch-form" :class="{ disabled: !selectedTest }">
      <div class="launch-form-grid">
        <div>
          <label>{{ t('performance_workbench.environment_label') }}</label>
          <a-select
            :value="environmentId"
            allow-clear
            :options="environmentOptions"
            :disabled="!selectedTest"
            :placeholder="t('performance.no_environment')"
            @update:value="(val: unknown) => emit('update:environmentId', typeof val === 'number' ? val : undefined)"
          />
          <small>{{ t('performance.environment_hint') }}</small>
        </div>
        <div>
          <label>{{ t('performance_workbench.node_label') }}</label>
          <a-select
            :value="nodeIds"
            mode="multiple"
            allow-clear
            :options="nodeOptions"
            :disabled="!selectedTest"
            :placeholder="t('performance.no_node')"
            @update:value="(val: unknown) => emit('update:nodeIds', Array.isArray(val) ? val.map(Number).filter(Number.isFinite) : [])"
          />
          <small>{{ t('performance.node_selector_hint') }}</small>
        </div>
      </div>
      <label>{{ t('performance.run_options') }}</label>
      <PerformanceOptionsEditor
        :value="optionsText"
        :executor="selectedTest?.executor"
        compact
        :rows="4"
        :disabled="!selectedTest"
        @update:value="(val: string) => emit('update:optionsText', val)"
      />
      <div class="launch-actions">
        <a-button type="primary" :disabled="!canLaunch" :loading="launching" @click="emit('launch')">
          <PlayCircleOutlined /> {{ t('performance_workbench.launch_run') }}
        </a-button>
        <a-button :disabled="!selectedTest || !canModify" @click="emit('openConsole')">
          {{ t('performance_workbench.advanced_config') }}
        </a-button>
        <a-button type="link" @click="emit('openConsole')">
          {{ t('performance_workbench.capacity_link') }}
        </a-button>
      </div>
      <p class="launch-note">
        <SafetyCertificateOutlined />
        {{ canLaunch ? t('performance_workbench.launch_note') : t('performance_workbench.launch_unavailable') }}
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { PlayCircleOutlined, SafetyCertificateOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import type { PerformanceTestItem } from '@/api'
import PerformanceOptionsEditor from '@/components/common/PerformanceOptionsEditor.vue'

defineProps<{
  selectedTest: PerformanceTestItem | null
  environmentId: number | undefined
  nodeIds: number[]
  optionsText: string
  environmentOptions: Array<{ label: string; value: number }>
  nodeOptions: Array<{ label: string; value: number; disabled: boolean }>
  canModify: boolean
  canLaunch: boolean
  launching: boolean
}>()

const emit = defineEmits<{
  'update:environmentId': [value: number | undefined]
  'update:nodeIds': [value: number[]]
  'update:optionsText': [value: string]
  launch: []
  openConsole: []
}>()

const { t } = useI18n()
</script>

<style scoped>
.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.panel-head > div {
  min-width: 0;
}

h2 {
  margin: 2px 0 4px;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: -0.015em;
  color: var(--c-text);
  overflow-wrap: anywhere;
}

.panel-kicker,
.selection-kicker {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-tertiary);
}

.launch-head p {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--c-text-secondary);
}

.launch-badge {
  font-size: 12px;
  padding: 3px 9px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  color: var(--c-text-secondary);
}

.selection-card {
  padding: 12px 14px;
  margin-bottom: 16px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
}

.selection-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.selection-title strong {
  display: block;
  margin-top: 3px;
  font-size: 14px;
  font-weight: 600;
}

.selection-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow-wrap: anywhere;
}

.launch-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}

.launch-form label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-secondary);
}

.launch-form-grid :deep(.ant-select) {
  width: 100%;
}

.launch-form-grid small {
  display: block;
  margin-top: 5px;
  font-size: 12px;
  color: var(--c-text-tertiary);
  line-height: 1.5;
}

.launch-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.launch-note {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--c-text-tertiary);
}

.mono {
  font-family: var(--font-mono);
}

:deep(.ant-btn:focus-visible) {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@media (max-width: 480px) {
  .launch-form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
