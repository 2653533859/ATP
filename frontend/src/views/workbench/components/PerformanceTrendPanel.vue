<template>
  <section class="trend-panel" :class="{ 'is-compact': !trendHasData || trendLoading || Boolean(error) }" data-test="trend-panel">
    <div class="panel-head">
      <div>
        <div class="panel-kicker">{{ t('performance.trend_title') }}</div>
        <h2>{{ t('performance.trend_title') }}</h2>
        <p v-if="trendHasData && !error" class="panel-description">{{ t('performance.trend_average_hint') }}</p>
      </div>
      <a-select
        :value="trendDays"
        size="small"
        data-test="trend-period-select"
        :options="trendWindowOptions"
        :loading="trendLoading"
        :aria-label="t('performance.trend_window')"
        @update:value="(val: unknown) => emit('update:trendDays', normalizeTrendDays(val))"
        @change="(val: unknown) => emit('change', normalizeTrendDays(val))"
      />
    </div>
    <div v-if="trendLoading" class="trend-state trend-state-loading" data-test="trend-loading">
      <a-spin size="small" />
      <span>{{ t('performance.trend_loading') }}</span>
    </div>
    <div v-else-if="error" class="trend-state trend-state-error" role="alert" data-test="trend-error">
      <span class="trend-error-text">{{ error }}</span>
      <a-button size="small" data-test="trend-retry-btn" @click="emit('retry')">
        {{ retryLabel }}
      </a-button>
    </div>
    <div v-else-if="!trendHasData" class="trend-empty-line" data-test="trend-empty">
      <span class="trend-empty-dot" aria-hidden="true" />
      <span>{{ t('performance.trend_empty') }}</span>
    </div>
    <v-chart v-else class="trend-chart" data-test="trend-chart" :option="trendOption" :theme="chartTheme" autoresize />
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import VChart from 'vue-echarts'
import type { PerformanceTrendItem } from '@/api'
import { PERFORMANCE_TREND_WINDOWS, buildPerformanceTrendOption } from '@/utils/performanceFormat'

const props = defineProps<{
  trend: PerformanceTrendItem | null
  trendDays: number
  trendLoading: boolean
  error?: string
  chartTheme: string
}>()

const emit = defineEmits<{
  'update:trendDays': [value: number]
  change: [value: number]
  retry: []
}>()

const { t, locale } = useI18n()
const isEn = computed(() => locale?.value === 'en-US')
const retryLabel = computed(() => (isEn.value ? 'Retry' : '重试'))

const trendWindowOptions = computed(() =>
  PERFORMANCE_TREND_WINDOWS.map((days) => ({
    label: t(`performance.trend_window_${days}`),
    value: days,
  })),
)

const trendHasData = computed(() => (props.trend?.run_count || 0) > 0 && (props.trend?.points?.length || 0) > 0)
const trendOption = computed(() => buildPerformanceTrendOption(props.trend, t))

function normalizeTrendDays(val: unknown): number {
  const parsed = typeof val === 'number' ? val : Number(val)
  return PERFORMANCE_TREND_WINDOWS.includes(parsed as (typeof PERFORMANCE_TREND_WINDOWS)[number]) ? parsed : 30
}
</script>

<style scoped>
.trend-panel {
  margin-top: var(--space-6);
  padding: 18px 20px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
}

.trend-panel.is-compact {
  padding: var(--space-3) var(--space-4);
}

.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: var(--space-3);
}

.trend-panel.is-compact .panel-head {
  align-items: center;
  margin-bottom: var(--space-2);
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

.trend-state {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  font-size: 13px;
  line-height: 1.5;
}

.trend-state-loading {
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
}

.trend-state-error {
  justify-content: space-between;
  flex-wrap: wrap;
  background: var(--c-error-soft);
  border: 1px solid var(--c-border);
  color: var(--c-error);
}

.trend-error-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

.trend-empty-line {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  font-size: 13px;
  line-height: 1.5;
}

.trend-empty-dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--c-text-tertiary);
}

.trend-chart {
  width: 100%;
  height: 240px;
  margin-top: 8px;
}
</style>
