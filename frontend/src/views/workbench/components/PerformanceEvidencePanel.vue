<template>
  <section class="evidence-section">
    <div class="panel-head">
      <div>
        <div class="panel-kicker">{{ t('performance_workbench.evidence_kicker') }}</div>
        <h2>{{ selectedRun ? `#${selectedRun.id} · ${selectedTestName}` : t('performance_workbench.evidence_title') }}</h2>
      </div>
      <a-space>
        <a-button
          v-if="selectedRun && isActivePerformanceStatus(selectedRun.status)"
          size="small"
          danger
          :disabled="!canModify"
          :loading="stopping"
          @click="emit('stop')"
        >
          <StopOutlined /> {{ t('performance.stop') }}
        </a-button>
        <a-button
          v-if="selectedRun"
          size="small"
          :aria-label="t('common.refresh')"
          :title="t('common.refresh')"
          :loading="evidenceLoading"
          @click="emit('refresh')"
        >
          <ReloadOutlined />
        </a-button>
      </a-space>
    </div>

    <a-empty v-if="!selectedRun" :description="t('performance_workbench.select_run_hint')" />
    <template v-else>
      <div class="evidence-status-row">
        <div class="run-state-card" :class="`state-${selectedRun.status}`">
          <span class="run-status-dot" :class="`status-${selectedRun.status}`" />
          <strong>{{ runStatusLabel(selectedRun.status) }}</strong>
          <small class="tabular-nums">{{ t('performance.progress') }} {{ performanceProgressPercent(selectedRun) }}%</small>
        </div>
        <div class="gate-card" :class="`gate-${gateStatus}`">
          <span>{{ t('performance.threshold_gate') }}</span>
          <strong>{{ gateLabel }}</strong>
          <small>{{ gateSummary }}</small>
        </div>
        <div class="evidence-actions">
          <a-button size="small" :loading="exporting === 'json'" @click="emit('export', 'json')">
            {{ t('performance.export_json') }}
          </a-button>
          <a-button size="small" :loading="exporting === 'csv'" @click="emit('export', 'csv')">
            {{ t('performance.export_csv') }}
          </a-button>
        </div>
      </div>

      <div class="metric-grid">
        <div>
          <span>{{ t('performance.rps') }}</span>
          <strong class="tabular-nums">{{ displayPerformanceMetric(selectedRun.summary?.rps, '', '—') }}</strong>
          <small>{{ t('performance_workbench.metric_throughput') }}</small>
        </div>
        <div>
          <span>{{ t('performance.p95') }}</span>
          <strong class="tabular-nums">{{ displayPerformanceMetric(selectedRun.summary?.p95_ms, 'ms', '—') }}</strong>
          <small>{{ t('performance_workbench.metric_latency') }}</small>
        </div>
        <div>
          <span>{{ t('performance.p99') }}</span>
          <strong class="tabular-nums">{{ displayPerformanceMetric(selectedRun.summary?.p99_ms, 'ms', '—') }}</strong>
          <small>{{ t('performance_workbench.metric_tail') }}</small>
        </div>
        <div>
          <span>{{ t('performance.error_rate') }}</span>
          <strong class="tabular-nums">{{ displayPerformancePercent(selectedRun.summary?.error_rate, '—') }}</strong>
          <small class="tabular-nums">{{ formatPerformanceDuration(selectedRun.duration_ms, '—') }}</small>
        </div>
      </div>

      <div v-if="selectedRun.error_message" class="run-error">
        <a-alert type="error" show-icon :message="selectedRun.error_message" />
      </div>

      <div class="resource-head">
        <div>
          <div class="section-label">{{ t('performance.resource_timeline') }}</div>
          <span class="field-hint">{{ t('performance_workbench.resource_hint') }}</span>
        </div>
        <a-space size="small">
          <a-select
            v-model:value="metricSource"
            size="small"
            :options="metricSourceOptions"
            :placeholder="t('performance.select_metric_source')"
            @change="handleMetricSourceChange"
          />
          <a-select
            v-model:value="resourceMetric"
            size="small"
            :options="resourceMetricOptions"
            :placeholder="t('performance.select_resource_metric')"
          />
        </a-space>
      </div>

      <a-empty v-if="!metricSamplesForSource.length" :description="t('performance.no_resource_metrics')" />
      <v-chart v-else class="resource-chart" :option="resourceTimelineOption" :theme="chartTheme" autoresize />

      <div class="evidence-foot">
        <span class="tabular-nums">{{ t('performance_workbench.samples_count', { count: metricSamples.length }) }}</span>
        <a-button type="link" size="small" @click="emit('openConsole')">
          {{ t('performance_workbench.open_full_detail') }} ↗
        </a-button>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ReloadOutlined, StopOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import VChart from 'vue-echarts'
import type { EChartsOption } from 'echarts'
import type { PerformanceMetricSampleItem, PerformanceRunItem } from '@/api'
import {
  displayPerformanceMetric,
  displayPerformancePercent,
  formatPerformanceDate,
  formatPerformanceDuration,
  isActivePerformanceStatus,
  performanceProgressPercent,
} from '@/utils/performanceFormat'

const props = defineProps<{
  selectedRun: PerformanceRunItem | null
  selectedTestName: string
  gate: { status: string; passed: number; total: number } | null
  metricSamples: PerformanceMetricSampleItem[]
  evidenceLoading: boolean
  stopping: boolean
  exporting: 'json' | 'csv' | null
  canModify: boolean
  chartTheme: string
}>()

const emit = defineEmits<{
  stop: []
  refresh: []
  export: [format: 'json' | 'csv']
  openConsole: []
}>()

const { t } = useI18n()

const metricSource = ref('performance-worker')
const resourceMetric = ref('cpu_percent')

const metricSamplesForSource = computed(() =>
  props.metricSamples.filter((item) => item.source === metricSource.value),
)
const metricSourceOptions = computed(() =>
  [...new Set(props.metricSamples.map((item) => item.source).filter(Boolean))].map((source) => ({
    label: metricSourceLabel(source),
    value: source,
  })),
)
const resourceMetricOptions = computed(() =>
  [...new Set(metricSamplesForSource.value.flatMap((item) => Object.keys(item.metrics)))].map((key) => ({
    label: metricLabel(key),
    value: key,
  })),
)

watch(
  () => props.metricSamples,
  () => {
    if (!metricSourceOptions.value.some((item) => item.value === metricSource.value)) {
      metricSource.value = metricSourceOptions.value[0]?.value || 'performance-worker'
    }
    if (!resourceMetricOptions.value.some((item) => item.value === resourceMetric.value)) {
      resourceMetric.value = resourceMetricOptions.value[0]?.value || 'cpu_percent'
    }
  },
  { immediate: true },
)

function handleMetricSourceChange() {
  if (!resourceMetricOptions.value.some((item) => item.value === resourceMetric.value)) {
    resourceMetric.value = resourceMetricOptions.value[0]?.value || 'cpu_percent'
  }
}

const gateStatus = computed(() => props.gate?.status || 'pending')
const gateLabel = computed(() => {
  if (!props.gate || props.gate.status === 'pending') return t('performance_workbench.gate_loading')
  return t(`performance.threshold_gate_${props.gate.status}`)
})
const gateSummary = computed(() =>
  props.gate
    ? t('performance.threshold_gate_summary', { passed: props.gate.passed, total: props.gate.total })
    : t('performance_workbench.gate_hint'),
)

const resourceTimelineOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { top: 22, right: 18, bottom: 38, left: 55 },
  xAxis: {
    type: 'category',
    data: metricSamplesForSource.value.map((item) => formatPerformanceDate(item.captured_at, '—')),
  },
  yAxis: { type: 'value', name: metricLabel(resourceMetric.value) },
  series: [
    {
      name: metricLabel(resourceMetric.value),
      type: 'line',
      smooth: true,
      showSymbol: false,
      data: metricSamplesForSource.value.map((item) => item.metrics[resourceMetric.value] ?? null),
    },
  ],
}))

function runStatusLabel(status: string) {
  return t(`performance.status.${status}`, status)
}

function metricSourceLabel(source: string) {
  if (source === 'performance-worker') return t('performance.metric_source_worker')
  if (source === 'target-service-prometheus') return t('performance.metric_source_prometheus')
  if (source === 'atp-platform') return t('performance.metric_source_platform')
  return source
}

function metricLabel(key: string) {
  return t(`performance.resource_metric_${key}`, key)
}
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
.section-label {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-tertiary);
}

.field-hint {
  display: block;
  margin-top: 5px;
  font-size: 12px;
  color: var(--c-text-tertiary);
  line-height: 1.5;
}

.evidence-status-row {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 10px;
  margin-bottom: 14px;
}

.run-state-card,
.gate-card {
  padding: 12px 14px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
}

.gate-card.gate-passed {
  border-color: var(--c-border);
  border-left: 3px solid var(--c-success);
}

.gate-card.gate-failed {
  border-color: var(--c-border);
  border-left: 3px solid var(--c-error);
}

.run-state-card strong {
  margin-left: 8px;
}

.run-state-card small,
.gate-card small {
  display: block;
  margin-top: 6px;
  font-size: 12px;
  color: var(--c-text-secondary);
}

.gate-card strong {
  display: block;
  margin-top: 4px;
}

.gate-card > span {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.run-status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--c-text-tertiary);
}

.status-success {
  background: var(--c-success);
}

.status-running,
.status-cancelling,
.status-stopping {
  background: var(--c-primary);
}

.status-failed,
.status-error {
  background: var(--c-error);
}

.evidence-actions {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.metric-grid > div {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
}

.metric-grid span,
.metric-grid small {
  color: var(--c-text-secondary);
  font-size: 12px;
}

.metric-grid strong {
  font-family: var(--font-mono);
  font-size: 20px;
  font-weight: 600;
  color: var(--c-text);
  overflow-wrap: anywhere;
}

.run-error {
  margin-bottom: 14px;
}

.resource-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--c-border);
}

.resource-chart {
  height: 260px;
  width: 100%;
}

.evidence-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
  color: var(--c-text-secondary);
  font-size: 12px;
}

:deep(.ant-btn:focus-visible) {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@container business (max-width: 800px) {
  .metric-grid,
  .evidence-status-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .evidence-actions {
    grid-column: 1 / -1;
    flex-direction: row;
  }
}

@media (max-width: 480px) {
  .metric-grid,
  .evidence-status-row {
    grid-template-columns: 1fr;
  }

  .resource-head {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
