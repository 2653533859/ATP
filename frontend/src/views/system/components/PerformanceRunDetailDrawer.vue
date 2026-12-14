<template>
  <a-drawer
    :open="open"
    :title="t('performance.run_detail')"
    :width="720"
    @update:open="emit('update:open', $event)"
  >
    <template v-if="run">
      <div class="detail-toolbar">
        <div class="threshold-gate" :class="`threshold-gate-${thresholdGate.status}`">
          <div class="threshold-gate-label">{{ t('performance.threshold_gate') }}</div>
          <strong>{{ thresholdGateLabel }}</strong>
          <span>{{ thresholdGateSummary }}</span>
        </div>
        <a-space wrap>
          <a-button
            v-if="canCreateDefect"
            size="small"
            danger
            :loading="creatingDefect"
            @click="emit('create-defect')"
          >
            <template #icon><BugOutlined /></template>
            {{ t('performance.create_internal_defect') }}
          </a-button>
          <a-button v-if="internalDefects.length" size="small" type="link" @click="emit('open-defects')">
            {{ t('performance.internal_defects', { count: internalDefects.length }) }}
          </a-button>
          <a-button size="small" :loading="exportingFormat === 'json'" @click="emit('export-json', run)">
            <template #icon><DownloadOutlined /></template>
            {{ t('performance.export_json') }}
          </a-button>
          <a-button size="small" :loading="exportingFormat === 'csv'" @click="emit('export-csv', run)">
            <template #icon><DownloadOutlined /></template>
            {{ t('performance.export_csv') }}
          </a-button>
        </a-space>
      </div>

      <a-descriptions :column="2" bordered size="small">
        <a-descriptions-item label="ID">
          <span class="mono tabular-nums">{{ run.id }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('common.status')">
          <a-tag :color="performanceStatusColor(run.status)">{{ statusLabel(run.status) }}</a-tag>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.node')">
          {{ run.performance_node_id ? (nodeName || `#${run.performance_node_id}`) : t('performance.no_node') }}
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.rps')">
          <span class="mono tabular-nums">{{ displayPerformanceMetric(run.summary.rps) }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.p95')">
          <span class="mono tabular-nums">{{ displayPerformanceMetric(run.summary.p95_ms, 'ms') }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.p99')">
          <span class="mono tabular-nums">{{ displayPerformanceMetric(run.summary.p99_ms, 'ms') }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.error_rate')">
          <span class="mono tabular-nums">{{ displayPerformancePercent(run.summary.error_rate) }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.duration')">
          <span class="mono tabular-nums">{{ formatPerformanceDuration(run.duration_ms) }}</span>
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.progress')">
          <a-progress :percent="performanceProgressPercent(run)" size="small" :status="progressStatus(run)" />
        </a-descriptions-item>
        <a-descriptions-item :label="t('performance.raw_result')">
          <a-space v-if="run.raw_result_object_name">
            <span class="mono">{{ run.raw_result_object_name }}</span>
            <a-button type="link" size="small" @click="emit('open-raw', run)">
              <template #icon><DownloadOutlined /></template>
              {{ t('performance.open_raw_result') }}
            </a-button>
          </a-space>
          <span v-else>-</span>
        </a-descriptions-item>
      </a-descriptions>

      <div v-if="run.error_message" class="detail-block">
        <a-alert type="error" :message="run.error_message" show-icon />
      </div>

      <div v-if="internalDefects.length" class="detail-block">
        <div class="section-label">{{ t('performance.internal_defects') }}</div>
        <a-space wrap>
          <a-tag v-for="defect in internalDefects" :key="defect.id" color="purple" class="tabular-nums">
            #{{ defect.id }} · {{ defect.title }}
          </a-tag>
        </a-space>
      </div>

      <div class="detail-block">
        <div class="section-label">{{ t('performance.thresholds') }}</div>
        <a-empty v-if="thresholdRows.length === 0" :description="t('performance.no_thresholds')" />
        <a-table
          v-else
          :columns="thresholdColumns"
          :data-source="thresholdRows"
          :pagination="false"
          size="small"
          row-key="key"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'ok'">
              <a-tag :color="record.ok ? 'success' : 'error'">
                {{ record.ok ? t('performance.threshold_passed') : t('performance.threshold_failed') }}
              </a-tag>
            </template>
          </template>
        </a-table>
      </div>

      <div v-if="baselineComparison" class="detail-block">
        <div class="section-label">{{ t('performance.baseline_comparison') }}</div>
        <a-alert
          v-if="baselineSummary"
          :type="baselineAlertType"
          show-icon
          :message="baselineSummary"
          class="baseline-alert"
        />
        <a-table
          :columns="baselineColumns"
          :data-source="baselineComparison.metrics"
          :pagination="false"
          size="small"
          :scroll="{ x: 'max-content' }"
          row-key="metric"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'baseline' || column.key === 'current'">
              <span class="mono tabular-nums">{{ formatBaselineMetric(record.metric, record[column.key]) }}</span>
            </template>
            <template v-else-if="column.key === 'direction'">
              <a-tag :color="baselineDirectionColor(record.direction)">
                {{ t(`performance.baseline_direction_${record.direction}`) }}
              </a-tag>
            </template>
            <template v-else-if="column.key === 'delta'">
              <span class="mono tabular-nums">{{ formatBaselineDelta(record.delta_percent) }}</span>
            </template>
          </template>
        </a-table>
      </div>

      <div class="detail-block">
        <div class="resource-toolbar">
          <div class="section-label">{{ t('performance.resource_timeline') }}</div>
          <a-space size="small" wrap>
            <a-select
              :value="metricSource"
              size="small"
              :options="metricSourceOptions"
              :placeholder="t('performance.select_metric_source')"
              class="metric-source-select"
              @change="handleMetricSourceChange"
            />
            <a-select
              :value="resourceMetric"
              size="small"
              :options="resourceMetricOptions"
              :placeholder="t('performance.select_resource_metric')"
              class="resource-metric-select"
              @update:value="emit('update:resourceMetric', String($event || ''))"
            />
          </a-space>
        </div>
        <a-empty v-if="metricSamples.length === 0" :description="t('performance.no_resource_metrics')" />
        <v-chart v-else class="resource-chart" :option="resourceTimelineOption" :theme="chartTheme" autoresize />
      </div>

      <div class="detail-block">
        <div class="section-label">{{ t('performance.summary_json') }}</div>
        <pre class="json-preview">{{ JSON.stringify(run.summary, null, 2) }}</pre>
      </div>
      <div class="detail-block">
        <div class="section-label">{{ t('performance.options_snapshot') }}</div>
        <pre class="json-preview">{{ JSON.stringify(run.options_snapshot, null, 2) }}</pre>
      </div>
    </template>
  </a-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { BugOutlined, DownloadOutlined } from '@ant-design/icons-vue'
import VChart from 'vue-echarts'
import type { EChartsOption } from 'echarts'
import type {
  DefectItem,
  PerformanceBaselineComparisonItem,
  PerformanceMetricSampleItem,
  PerformanceRunItem,
} from '@/api'
import { useChartTheme } from '@/utils/chartTheme'
import {
  displayPerformanceMetric,
  displayPerformancePercent,
  formatBaselineDelta,
  formatPerformanceDate,
  formatPerformanceDuration,
  isFiniteNumber,
  performanceProgressPercent,
  performanceStatusColor,
} from '@/utils/performanceFormat'
import { getPerformanceThresholdGate, getPerformanceThresholdRows } from '@/utils/performanceReport'

const RESOURCE_METRIC_KEYS = [
  'cpu_percent',
  'memory_percent',
  'postgres_connections',
  'postgres_cache_hit_percent',
  'redis_connected_clients',
  'redis_ops_per_second',
  'minio_probe_ms',
  'minio_object_count',
  'minio_total_bytes',
]

const props = defineProps<{
  open: boolean
  run: PerformanceRunItem | null
  nodeName: string
  canCreateDefect: boolean
  creatingDefect: boolean
  internalDefects: DefectItem[]
  exportingFormat: 'json' | 'csv' | null
  baselineComparison: PerformanceBaselineComparisonItem | null
  baselineAlertType: 'success' | 'warning' | 'error'
  baselineSummary: string
  metricSamples: PerformanceMetricSampleItem[]
  metricSource: string
  resourceMetric: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'update:metricSource': [value: string]
  'update:resourceMetric': [value: string]
  'create-defect': []
  'open-defects': []
  'export-json': [run: PerformanceRunItem]
  'export-csv': [run: PerformanceRunItem]
  'open-raw': [run: PerformanceRunItem]
}>()

const { t } = useI18n()
const { chartTheme } = useChartTheme()

const thresholdColumns = computed(() => [
  { title: t('performance.threshold_metric'), dataIndex: 'metric', key: 'metric' },
  { title: t('performance.threshold_rule'), dataIndex: 'rule', key: 'rule' },
  { title: t('performance.threshold_status'), key: 'ok', width: 120 },
])

const baselineColumns = computed(() => [
  { title: t('performance.baseline_metric'), dataIndex: 'metric', key: 'metric' },
  { title: t('performance.baseline_value'), dataIndex: 'baseline', key: 'baseline' },
  { title: t('performance.current_value'), dataIndex: 'current', key: 'current' },
  { title: t('performance.baseline_delta'), key: 'delta' },
  { title: t('performance.baseline_direction'), key: 'direction' },
])

const thresholdRows = computed(() => getPerformanceThresholdRows(props.run?.summary))
const thresholdGate = computed(() => getPerformanceThresholdGate(props.run?.summary))
const thresholdGateLabel = computed(() => t(`performance.threshold_gate_${thresholdGate.value.status}`))
const thresholdGateSummary = computed(() => t('performance.threshold_gate_summary', {
  passed: thresholdGate.value.passed,
  total: thresholdGate.value.total,
}))

const metricSourceOptions = computed(() => {
  const sources = [...new Set(props.metricSamples.map((sample) => sample.source).filter(Boolean))]
  return sources.map((source) => ({ label: metricSourceLabel(source), value: source }))
})

const metricSamplesForSource = computed(() =>
  props.metricSamples.filter((sample) => sample.source === props.metricSource),
)

const resourceMetricOptions = computed(() => {
  const keys = [...new Set(metricSamplesForSource.value.flatMap((sample) => Object.keys(sample.metrics)))]
  return keys.map((key) => ({ label: metricLabel(key), value: key }))
})

const resourceTimelineOption = computed<EChartsOption>(() => {
  const labels = metricSamplesForSource.value.map((sample) => formatPerformanceDate(sample.captured_at))
  return {
    tooltip: { trigger: 'axis' },
    grid: { top: 24, right: 18, bottom: 42, left: 58 },
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'value', name: metricLabel(props.resourceMetric) },
    series: [{
      name: metricLabel(props.resourceMetric),
      type: 'line',
      smooth: true,
      connectNulls: false,
      data: metricSamplesForSource.value.map((sample) => sample.metrics[props.resourceMetric] ?? null),
    }],
  }
})

function statusLabel(status: string) {
  return t(`performance.status.${status}`, status)
}

function progressStatus(record: PerformanceRunItem) {
  return record.status === 'cancelling' ? 'exception' : 'active'
}

function metricSourceLabel(source: string) {
  if (source === 'performance-worker') return t('performance.metric_source_worker')
  if (source === 'target-service-prometheus') return t('performance.metric_source_prometheus')
  if (source === 'atp-platform') return t('performance.metric_source_platform')
  return source
}

function metricLabel(key: string) {
  return RESOURCE_METRIC_KEYS.includes(key) ? t(`performance.resource_metric_${key}`) : key
}

function handleMetricSourceChange(value: unknown) {
  const nextSource = String(value || '')
  emit('update:metricSource', nextSource)
  const keys = [
    ...new Set(
      props.metricSamples
        .filter((sample) => sample.source === nextSource)
        .flatMap((sample) => Object.keys(sample.metrics)),
    ),
  ]
  emit('update:resourceMetric', keys[0] || '')
}

function formatBaselineMetric(metric: string, value: unknown) {
  if (!isFiniteNumber(value)) return '-'
  if (metric === 'error_rate') return `${(value * 100).toFixed(2)}%`
  if (metric === 'p95_ms' || metric === 'p99_ms') return `${value.toFixed(2)}ms`
  return value.toFixed(2)
}

function baselineDirectionColor(direction: string) {
  return direction === 'improvement' ? 'success' : direction === 'regression' ? 'error' : 'default'
}
</script>

<style scoped>
.detail-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-4);
}

.threshold-gate {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.threshold-gate-label {
  color: var(--c-text-secondary);
  font-size: 12px;
}

.threshold-gate span {
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.threshold-gate-passed {
  border-color: var(--c-success);
  background: var(--c-success-soft);
  color: var(--c-success);
}

.threshold-gate-failed {
  border-color: var(--c-error);
  background: var(--c-error-soft);
  color: var(--c-error);
}

.detail-block {
  margin-top: var(--space-4);
}

.section-label {
  margin-bottom: var(--space-2);
  color: var(--c-text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.baseline-alert {
  margin-bottom: var(--space-3);
}

.resource-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-2);
}

.metric-source-select {
  min-width: 180px;
}

.resource-metric-select {
  min-width: 220px;
}

.resource-chart {
  height: 240px;
}

.json-preview {
  max-height: 280px;
  margin: 0;
  padding: var(--space-3);
  overflow: auto;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  color: var(--c-text);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-word;
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 720px) {
  .detail-toolbar,
  .resource-toolbar {
    align-items: stretch;
    flex-direction: column;
  }

  .threshold-gate {
    flex-wrap: wrap;
  }
}
</style>
