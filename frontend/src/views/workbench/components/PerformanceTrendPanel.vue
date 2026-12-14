<template>
  <section class="trend-panel">
    <div class="panel-head">
      <div>
        <div class="panel-kicker">{{ t('performance.trend_title') }}</div>
        <h2>{{ t('performance.trend_title') }}</h2>
        <p class="panel-description">{{ t('performance.trend_average_hint') }}</p>
      </div>
      <a-select
        :value="trendDays"
        size="small"
        :options="trendWindowOptions"
        :loading="trendLoading"
        :aria-label="t('performance.trend_window')"
        @update:value="(val: unknown) => emit('update:trendDays', typeof val === 'number' ? val : Number(val) || 30)"
        @change="(val: unknown) => emit('change', typeof val === 'number' ? val : Number(val) || 30)"
      />
    </div>
    <a-spin v-if="trendLoading" :tip="t('performance.trend_loading')" />
    <a-empty v-else-if="!trendHasData" :description="t('performance.trend_empty')" />
    <v-chart v-else class="trend-chart" :option="trendOption" :theme="chartTheme" autoresize />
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
  chartTheme: string
}>()

const emit = defineEmits<{
  'update:trendDays': [value: number]
  change: [value: number]
}>()

const { t } = useI18n()

const trendWindowOptions = computed(() =>
  PERFORMANCE_TREND_WINDOWS.map((days) => ({
    label: t(`performance.trend_window_${days}`),
    value: days,
  })),
)

const trendHasData = computed(() => (props.trend?.run_count || 0) > 0)
const trendOption = computed(() => buildPerformanceTrendOption(props.trend, t))
</script>

<style scoped>
.trend-panel {
  margin-top: 24px;
  padding: 18px 20px;
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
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

.trend-chart {
  width: 100%;
  height: 240px;
  margin-top: 8px;
}
</style>
