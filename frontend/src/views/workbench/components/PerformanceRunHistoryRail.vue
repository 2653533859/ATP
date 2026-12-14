<template>
  <aside class="observe-rail">
    <div class="panel-head">
      <div>
        <div class="panel-kicker">{{ t('performance_workbench.observe_kicker') }}</div>
        <h2>{{ t('performance_workbench.observe_title') }}</h2>
      </div>
      <span class="observe-live" :class="{ on: activeRunCount > 0 }">
        <i />{{ activeRunCount ? t('performance_workbench.live') : t('performance_workbench.idle') }}
      </span>
    </div>
    <p class="panel-description">{{ t('performance_workbench.observe_description') }}</p>

    <div v-if="runs.length" class="run-list">
      <button
        v-for="run in runs.slice(0, 7)"
        :key="run.id"
        type="button"
        class="run-row"
        :class="{ selected: run.id === selectedRunId }"
        @click="emit('selectRun', run.id)"
      >
        <span class="run-status-dot" :class="`status-${run.status}`" />
        <span class="run-row-main">
          <strong>#{{ run.id }} · {{ testName(run.performance_test_id) }}</strong>
          <small>{{ runStatusLabel(run.status) }} · {{ formatPerformanceDate(run.created_at, '—') }}</small>
        </span>
        <span class="run-progress-label tabular-nums">{{ performanceProgressPercent(run) }}%</span>
      </button>
    </div>
    <a-empty v-else :description="t('performance.empty_runs')" />

    <div class="panel-footer-actions">
      <a-button type="link" size="small" @click="emit('openRuns')">
        {{ t('performance_workbench.open_reports') }} ↗
      </a-button>
    </div>

    <div class="rail-divider" />

    <div class="context-block">
      <div class="context-block-head">
        <span>{{ t('performance_workbench.baseline_context') }}</span>
        <a-tag v-if="selectedTest?.baseline_run_id" color="blue">{{ t('performance.baseline_set') }}</a-tag>
      </div>
      <strong class="mono">
        {{ selectedTest?.baseline_run_id ? `#${selectedTest.baseline_run_id}` : t('performance_workbench.no_baseline') }}
      </strong>
      <small>
        {{ baselineComparison ? t('performance_workbench.baseline_loaded') : t('performance_workbench.baseline_hint') }}
      </small>
      <a-button
        v-if="selectedRun?.status === 'success'"
        size="small"
        type="primary"
        ghost
        :disabled="!canModify"
        @click="emit('setBaseline')"
      >
        {{ t('performance.set_baseline') }}
      </a-button>
    </div>

    <div v-if="baselineComparison" class="baseline-list">
      <div v-for="metric in baselineComparison.metrics.slice(0, 4)" :key="metric.metric" class="baseline-row">
        <span>{{ metric.metric }}</span>
        <strong class="tabular-nums" :class="`direction-${metric.direction}`">
          {{ formatBaselineDelta(metric.delta_percent, '—') }}
        </strong>
      </div>
    </div>

    <div class="rail-divider" />

    <div class="context-block">
      <div class="context-block-head">
        <span>{{ t('performance.nodes') }}</span>
        <span class="count-pill tabular-nums">{{ onlineNodeCount }} {{ t('performance_workbench.online') }}</span>
      </div>
      <div v-if="nodes.length" class="mini-node-list">
        <div v-for="node in nodes.slice(0, 4)" :key="node.id" class="mini-node-row">
          <span class="node-dot" :class="`node-${node.status}`" />
          <span>
            <strong>{{ node.name }}</strong>
            <small class="mono">{{ formatNodeExecutors(node) }} · {{ node.queue_name }}</small>
          </span>
        </div>
      </div>
      <a-empty v-else :description="t('performance.no_nodes')" />
      <a-button type="link" size="small" @click="emit('openConsole')">
        {{ t('performance_workbench.manage_nodes') }} ↗
      </a-button>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type {
  PerformanceBaselineComparisonItem,
  PerformanceNodeItem,
  PerformanceRunItem,
  PerformanceTestItem,
} from '@/api'
import {
  formatBaselineDelta,
  formatNodeExecutors,
  formatPerformanceDate,
  performanceProgressPercent,
} from '@/utils/performanceFormat'

const props = defineProps<{
  runs: PerformanceRunItem[]
  tests: PerformanceTestItem[]
  nodes: PerformanceNodeItem[]
  selectedTest: PerformanceTestItem | null
  selectedRun: PerformanceRunItem | null
  selectedRunId: number | null
  activeRunCount: number
  onlineNodeCount: number
  baselineComparison: PerformanceBaselineComparisonItem | null
  canModify: boolean
}>()

const emit = defineEmits<{
  selectRun: [id: number]
  setBaseline: []
  openRuns: []
  openConsole: []
}>()

const { t } = useI18n()

function testName(id: number) {
  return props.tests.find((item) => item.id === id)?.name || `#${id}`
}

function runStatusLabel(status: string) {
  return t(`performance.status.${status}`, status)
}
</script>

<style scoped>
.observe-rail {
  min-width: 0;
  border-left: 1px solid var(--c-border);
  padding-left: 16px;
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

.run-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 480px;
  overflow-y: auto;
  margin-top: 10px;
}

.run-row {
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

.run-row:hover {
  background: var(--c-bg-subtle);
  border-color: var(--c-border);
}

.run-row.selected {
  border-color: var(--c-primary-border-hover);
  background: var(--c-primary-soft);
}

.run-row-main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.run-row-main strong {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.run-row-main small {
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.panel-footer-actions {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--c-border-subtle);
}

.rail-divider {
  margin: 16px 0;
  border-top: 1px solid var(--c-border);
}

.mono {
  font-family: var(--font-mono);
}

.count-pill,
.observe-live {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text-secondary);
}

.observe-live i {
  width: 6px;
  height: 6px;
  border-radius: var(--radius-full);
  background: var(--c-text-tertiary);
}

.observe-live.on {
  border-color: transparent;
  background: var(--c-primary-soft);
  color: var(--c-primary);
}

.observe-live.on i {
  background: var(--c-primary);
}

.run-status-dot,
.node-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--c-text-tertiary);
}

.status-success,
.node-online {
  background: var(--c-success);
}

.status-running,
.status-cancelling,
.status-stopping {
  background: var(--c-primary);
}

.status-failed,
.status-error,
.node-offline {
  background: var(--c-error);
}

.run-progress-label {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text-secondary);
}

.context-block {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.context-block small {
  font-size: 12px;
  color: var(--c-text-secondary);
  line-height: 1.5;
}

.context-block-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  width: 100%;
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-secondary);
}

.baseline-list {
  width: 100%;
  margin-top: 8px;
}

.baseline-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 5px 0;
  border-bottom: 1px solid var(--c-border-subtle);
  font-size: 12px;
}

.direction-regression {
  color: var(--c-error);
}

.direction-improvement {
  color: var(--c-success);
}

.mini-node-list {
  width: 100%;
}

.mini-node-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
}

.mini-node-row strong,
.mini-node-row small {
  display: block;
  font-size: 12px;
}

.mini-node-row small {
  color: var(--c-text-secondary);
}

:deep(.ant-btn:focus-visible),
.run-row:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@container business (max-width: 1120px) {
  .observe-rail {
    grid-column: 1 / -1;
    border-left: 0;
    border-top: 1px solid var(--c-border);
    padding: 18px 0 0;
  }

  .run-list {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px 14px;
  }
}

@container business (max-width: 800px) {
  .run-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 480px) {
  .run-list {
    grid-template-columns: 1fr;
  }
}

@media (prefers-reduced-motion: reduce) {
  .run-row {
    transition: none;
  }
}
</style>
