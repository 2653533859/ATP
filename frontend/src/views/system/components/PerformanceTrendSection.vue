<template>
  <div class="insight-grid">
    <section class="insight-panel">
      <div class="insight-heading">
        <h2 class="section-title">{{ t('performance.trend_title') }}</h2>
        <a-select
          :value="trendDays"
          size="small"
          :options="trendWindowOptions"
          :loading="trendLoading"
          :aria-label="t('performance.trend_window')"
          @update:value="handleDaysChange"
        />
      </div>
      <a-spin v-if="trendLoading" :tip="t('performance.trend_loading')" />
      <a-empty v-else-if="!trendHasData" :description="t('performance.trend_empty')" />
      <v-chart v-else class="trend-chart" :option="trendOption" :theme="chartTheme" autoresize />
      <div v-if="trend" class="trend-hint">{{ t('performance.trend_average_hint') }}</div>
    </section>

    <section class="insight-panel">
      <h2 class="section-title">{{ t('performance.compare_title') }}</h2>
      <a-alert
        v-if="compareRows.length < 2"
        type="info"
        show-icon
        :message="t('performance.compare_hint')"
      />
      <a-table
        v-else
        class="embedded-table"
        size="small"
        :columns="compareColumns"
        :data-source="compareRows"
        :pagination="false"
        :scroll="{ x: 'max-content' }"
        row-key="id"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'id'">
            <span class="mono tabular-nums">{{ record.id }}</span>
          </template>
          <template v-else-if="column.key === 'status'">
            <a-tag :color="performanceStatusColor(record.status)">{{ statusLabel(record.status) }}</a-tag>
          </template>
          <template v-else-if="['rps', 'p95', 'p99', 'errorRate', 'duration'].includes(String(column.key))">
            <span class="mono tabular-nums">{{ record[String(column.key)] }}</span>
          </template>
          <template v-else-if="column.key === 'delta'">
            <span class="mono tabular-nums" :class="record.deltaClass">{{ record.delta }}</span>
          </template>
        </template>
      </a-table>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import VChart from 'vue-echarts'
import type { PerformanceTrendItem } from '@/api'
import { useChartTheme } from '@/utils/chartTheme'
import {
  PERFORMANCE_TREND_WINDOWS,
  buildPerformanceTrendOption,
  performanceStatusColor,
} from '@/utils/performanceFormat'
import type { PerformanceCompareRow } from './performanceCenterTypes'

const props = defineProps<{
  trend: PerformanceTrendItem | null
  trendLoading: boolean
  trendDays: number
  compareRows: PerformanceCompareRow[]
}>()

const emit = defineEmits<{
  'update:trendDays': [value: number]
  'change-days': []
}>()

const { t } = useI18n()
const { chartTheme } = useChartTheme()

const trendWindowOptions = computed(() =>
  PERFORMANCE_TREND_WINDOWS.map((days) => ({
    label: t(`performance.trend_window_${days}`),
    value: days,
  })),
)

const compareColumns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 72 },
  { title: t('common.status'), key: 'status', width: 100 },
  { title: t('performance.rps'), dataIndex: 'rps', key: 'rps', width: 90 },
  { title: t('performance.p95'), dataIndex: 'p95', key: 'p95', width: 90 },
  { title: t('performance.p99'), dataIndex: 'p99', key: 'p99', width: 90 },
  { title: t('performance.error_rate'), dataIndex: 'errorRate', key: 'errorRate', width: 100 },
  { title: t('performance.duration'), dataIndex: 'duration', key: 'duration', width: 100 },
  { title: t('performance.delta_vs_base'), key: 'delta' },
])

const trendHasData = computed(() => (props.trend?.run_count || 0) > 0)
const trendOption = computed(() => buildPerformanceTrendOption(props.trend, t))

function statusLabel(status: string) {
  return t(`performance.status.${status}`, status)
}

function handleDaysChange(value: unknown) {
  const days = Number(value)
  if (!Number.isFinite(days)) return
  emit('update:trendDays', days)
  emit('change-days')
}
</script>

<style scoped>
.insight-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(360px, 0.8fr);
  gap: var(--space-4);
  margin-top: var(--space-5);
}

.insight-panel {
  min-width: 0;
  padding: var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
}

.insight-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.section-title {
  margin: 0 0 var(--space-3);
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--c-text);
}

.insight-heading .section-title {
  margin: 0;
}

.trend-chart {
  width: 100%;
  height: 280px;
  border: 1px solid var(--c-border-subtle);
  border-radius: var(--radius-md);
}

.trend-hint {
  margin-top: var(--space-2);
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
}

.delta-good {
  color: var(--c-success);
  font-weight: 600;
}

.delta-bad {
  color: var(--c-error);
  font-weight: 600;
}

.muted {
  color: var(--c-text-tertiary);
}

@media (max-width: 1080px) {
  .insight-grid {
    grid-template-columns: 1fr;
  }
}
</style>
