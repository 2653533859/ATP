<template>
  <aside class="scenario-rail">
    <div class="panel-head">
      <div>
        <div class="panel-kicker">{{ t('performance_workbench.library_kicker') }}</div>
        <h2>{{ t('performance_workbench.library_title') }}</h2>
      </div>
      <a-button
        size="small"
        :aria-label="t('performance_workbench.quick_create')"
        :title="t('performance_workbench.quick_create')"
        :disabled="!canModify"
        @click="emit('create')"
      >
        <PlusOutlined />
      </a-button>
    </div>
    <p class="panel-description">{{ t('performance_workbench.library_description') }}</p>
    <div v-if="tests.length" class="scenario-list">
      <button
        v-for="test in tests"
        :key="test.id"
        type="button"
        class="scenario-row"
        :class="{ selected: test.id === selectedTestId }"
        @click="emit('select', test.id)"
      >
        <span class="scenario-mark" :class="`executor-${test.executor}`" />
        <span class="scenario-row-main">
          <strong>{{ test.name }}</strong>
          <small class="mono">{{ test.executor }} · {{ test.script_object_name }}</small>
          <span class="scenario-row-meta">
            <a-tag v-if="test.baseline_run_id" color="blue">{{ t('performance.baseline_set') }}</a-tag>
            <span class="tabular-nums">{{ formatPerformanceDate(test.updated_at, '—') }}</span>
          </span>
        </span>
      </button>
    </div>
    <a-empty v-else :description="t('performance.empty_tests')" />
    <div class="panel-footer-actions">
      <a-button type="link" size="small" @click="emit('openConsole')">
        {{ t('performance_workbench.open_full_library') }} ↗
      </a-button>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { PlusOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import type { PerformanceTestItem } from '@/api'
import { formatPerformanceDate } from '@/utils/performanceFormat'

defineProps<{
  tests: PerformanceTestItem[]
  selectedTestId: number | null
  canModify: boolean
}>()

const emit = defineEmits<{
  select: [id: number]
  create: []
  openConsole: []
}>()

const { t } = useI18n()
</script>

<style scoped>
.scenario-rail {
  min-width: 0;
  border-right: 1px solid var(--c-border);
  padding-right: 16px;
}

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

.panel-kicker {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-tertiary);
}

.panel-description {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--c-text-secondary);
}

.scenario-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 480px;
  overflow-y: auto;
  margin-top: 10px;
}

.scenario-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  padding: 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--c-text);
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--duration-fast) var(--ease-standard),
    background-color var(--duration-fast) var(--ease-standard);
}

.scenario-row:hover {
  background: var(--c-bg-subtle);
  border-color: var(--c-border);
}

.scenario-row.selected {
  border-color: var(--c-primary-border-hover);
  background: var(--c-primary-soft);
}

.scenario-row-main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.scenario-row-main strong {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.scenario-row-main small {
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scenario-row-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.scenario-mark {
  width: 3px;
  height: 28px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--c-primary);
}

.executor-locust {
  background: var(--c-info);
}

.executor-grpc {
  background: var(--c-ai);
}

.executor-jmeter {
  background: var(--c-warning);
}

.panel-footer-actions {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--c-border-subtle);
}

.mono {
  font-family: var(--font-mono);
}

:deep(.ant-btn:focus-visible),
.scenario-row:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@container business (max-width: 800px) {
  .scenario-rail {
    border-right: 0;
    border-bottom: 1px solid var(--c-border);
    padding: 0 0 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .scenario-row {
    transition: none;
  }
}
</style>
