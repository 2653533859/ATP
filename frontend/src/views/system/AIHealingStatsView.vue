<template>
  <div class="page-shell ai-healing-page">
    <header class="page-header healing-stats-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-heading">
          <h2 class="toolbar-title">AI 自愈统计</h2>
          <a-tag color="purple" data-test="platform-scope-tag">全平台统计</a-tag>
        </div>
        <p class="toolbar-desc">自愈采纳与回归验证按全平台跨项目聚合；生成漏斗支持按项目对照查看。</p>
      </div>
      <div class="toolbar-right">
        <a-space wrap>
          <a-select v-model:value="days" size="small" class="days-select" :options="dayOptions" @change="loadStats" />
          <a-button size="small" :loading="loading" @click="loadStats">刷新</a-button>
        </a-space>
      </div>
    </header>

    <a-alert
      v-if="loadError"
      type="error"
      show-icon
      :message="loadError"
      class="load-alert"
      data-test="healing-stats-error"
    />

    <a-spin :spinning="loading">
      <section class="healing-kpi-grid" data-test="core-healing-kpis" aria-label="自愈核心指标">
        <div class="kpi-card" data-test="kpi-feedback-count">
          <div class="kpi-label-row">
            <span class="kpi-label">反馈量</span>
            <span class="scope-badge">全平台</span>
          </div>
          <div class="kpi-num tabular-nums">{{ stats.total_feedback_count }}</div>
          <div class="kpi-sub">累计自愈建议反馈总数</div>
        </div>

        <div class="kpi-card" data-test="kpi-adopted-rate">
          <div class="kpi-label-row">
            <span class="kpi-label">采纳率</span>
            <span class="scope-badge">全平台</span>
          </div>
          <div class="kpi-num tabular-nums" :class="{ 'is-success': stats.total_feedback_count > 0 && stats.adopted_rate > 0 }">
            {{ adoptedRateDisplay }}
          </div>
          <div class="kpi-sub">{{ adoptedRateSubtext }}</div>
        </div>

        <div class="kpi-card" data-test="kpi-regression-count">
          <div class="kpi-label-row">
            <span class="kpi-label">回归量</span>
            <span class="scope-badge">全平台</span>
          </div>
          <div class="kpi-num tabular-nums">{{ stats.production_feedback.regression_triggered_count }}</div>
          <div class="kpi-sub">触发自愈回归验证次数</div>
        </div>

        <div class="kpi-card" data-test="kpi-regression-pass-rate">
          <div class="kpi-label-row">
            <span class="kpi-label">回归通过率</span>
            <span class="scope-badge">全平台</span>
          </div>
          <div
            class="kpi-num tabular-nums"
            :class="{ 'is-success': stats.production_feedback.regression_triggered_count > 0 && stats.production_feedback.regression_success_rate > 0 }"
          >
            {{ regressionPassRateDisplay }}
          </div>
          <div class="kpi-sub">{{ regressionRateSubtext }}</div>
        </div>
      </section>

      <div class="secondary-toggle-bar">
        <span class="secondary-toggle-hint">补充明细、用例生成漏斗、趋势图与错误特征 Top 10 默认收起，按需展开查看。</span>
        <a-button
          size="small"
          data-test="toggle-secondary-panels"
          :aria-expanded="detailsExpanded"
          @click="detailsExpanded = !detailsExpanded"
        >
          {{ detailsExpanded ? '收起趋势与明细' : '展开趋势与明细' }}
        </a-button>
      </div>

      <div v-if="detailsExpanded" class="secondary-panels" data-test="secondary-panels">
        <div class="healing-kpi-grid secondary-kpi-grid">
          <div class="kpi-card">
            <div class="kpi-label">已采纳自愈（全平台）</div>
            <div class="kpi-num tabular-nums is-primary">{{ stats.adopted_count }}</div>
            <div class="kpi-sub">已闭环自动修复</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">高质量示例（全平台）</div>
            <div class="kpi-num tabular-nums">{{ stats.high_quality_example_count }}</div>
            <div class="kpi-sub">经验知识库沉淀</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">回归通过数（全平台）</div>
            <div class="kpi-num tabular-nums is-success">{{ stats.production_feedback.regression_success_count }}</div>
            <div class="kpi-sub">自愈后稳定运行</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">最近聚合时间</div>
            <div class="kpi-num kpi-num-sm tabular-nums">{{ formatAggregateTime(stats.production_feedback.latest_feedback_aggregated_at) }}</div>
            <div class="kpi-sub">指标定时刷新</div>
          </div>
        </div>

        <a-card class="section" data-test="funnel-section">
          <template #title>
            <div class="card-title-row">
              <span>AI 用例生成漏斗</span>
              <a-tag :color="funnelProjectId ? 'blue' : 'purple'" data-test="funnel-scope-tag">
                {{ funnelProjectId ? `项目级 · ${selectedFunnelProjectName}` : '全平台' }}
              </a-tag>
            </div>
          </template>
          <template #extra>
            <a-select
              v-model:value="funnelProjectId"
              allow-clear
              size="small"
              class="project-scope-select"
              placeholder="全平台（全部项目）"
              :options="projectOptions"
              @change="loadFunnelStats"
            />
          </template>
          <a-row :gutter="[16, 16]">
            <a-col :xs="12" :md="6">
              <a-statistic title="生成会话" :value="funnelStats.generated_sessions" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic title="生成草稿" :value="funnelStats.generated_drafts" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic title="已保存草稿" :value="funnelStats.saved_drafts" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic title="保存率" :value="funnelSaveRateDisplay" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic title="生成失败" :value="funnelStats.failed_generations" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic title="告警数" :value="funnelStats.warning_count" />
            </a-col>
            <a-col :xs="12" :md="6">
              <a-statistic
                title="漏斗刷新"
                :value="formatAggregateTime(funnelStats.latest_event_at)"
                :formatter="() => formatAggregateTime(funnelStats.latest_event_at)"
              />
            </a-col>
          </a-row>
        </a-card>

        <a-row :gutter="[16, 16]" class="section">
          <a-col :xs="24" :lg="12">
            <a-card title="按用例类型（全平台）">
              <v-chart class="chart" :option="caseTypeOption" :theme="chartTheme" autoresize />
            </a-card>
          </a-col>
          <a-col :xs="24" :lg="12">
            <a-card title="最近趋势（全平台）">
              <v-chart class="chart" :option="trendOption" :theme="chartTheme" autoresize />
            </a-card>
          </a-col>
        </a-row>

        <a-card class="section" title="错误特征 Top 10（全平台）">
          <a-table
            :data-source="stats.top_error_fingerprints"
            :columns="columns"
            :pagination="false"
            row-key="error_fingerprint"
            :locale="{ emptyText: '暂无错误特征数据' }"
          >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'case_type'">
                <a-tag color="blue">{{ record.case_type }}</a-tag>
              </template>
              <template v-else-if="column.key === 'adopted_rate'">
                <a-progress v-if="record.total_count > 0" :percent="record.adopted_rate" size="small" />
                <span v-else class="muted-cell">—</span>
              </template>
            </template>
          </a-table>
        </a-card>
      </div>
    </a-spin>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import VChart from 'vue-echarts'
import { message } from 'ant-design-vue'
import { aiCaseGenerationApi, aiHealingStatsApi, projectApi, type AICaseFunnelStats, type AIHealingStats, type ProjectItem } from '@/api'
import { useChartTheme } from '@/utils/chartTheme'
import { formatLocalDateTime } from '@/utils/dateTime'

const { chartTheme } = useChartTheme()
const loading = ref(false)
const loadError = ref('')
const days = ref(30)
let statsLoadSeq = 0
let funnelLoadSeq = 0
const detailsExpanded = ref(false)
const projects = ref<ProjectItem[]>([])
const funnelProjectId = ref<number | undefined>(undefined)
const stats = ref<AIHealingStats>({
  total_feedback_count: 0,
  adopted_count: 0,
  rejected_count: 0,
  adopted_rate: 0,
  high_quality_example_count: 0,
  by_case_type: [],
  top_error_fingerprints: [],
  recent_trend: [],
  production_feedback: {
    regression_triggered_count: 0,
    regression_success_count: 0,
    regression_success_rate: 0,
    latest_feedback_aggregated_at: null,
  },
})
const funnelStats = ref<AICaseFunnelStats>({
  generated_sessions: 0,
  generated_drafts: 0,
  saved_drafts: 0,
  failed_generations: 0,
  warning_count: 0,
  save_rate: 0,
  latest_event_at: null,
})

const dayOptions = [
  { label: '7 天', value: 7 },
  { label: '30 天', value: 30 },
  { label: '90 天', value: 90 },
]

const columns = [
  { title: '错误特征', dataIndex: 'error_fingerprint', key: 'error_fingerprint', ellipsis: true },
  { title: '类型', key: 'case_type', width: 100 },
  { title: '反馈数', dataIndex: 'total_count', key: 'total_count', width: 90 },
  { title: '采纳', dataIndex: 'adopted_count', key: 'adopted_count', width: 80 },
  { title: '拒绝', dataIndex: 'rejected_count', key: 'rejected_count', width: 80 },
  { title: '采纳率', key: 'adopted_rate', width: 180 },
]

const projectOptions = computed(() => projects.value.map((project) => ({ label: project.name, value: project.id })))
const selectedFunnelProjectName = computed(() => projects.value.find((project) => project.id === funnelProjectId.value)?.name ?? '')

const adoptedRateDisplay = computed(() => {
  if (stats.value.total_feedback_count <= 0) return '—'
  return `${Number(stats.value.adopted_rate ?? 0).toFixed(1)}%`
})

const adoptedRateSubtext = computed(() => {
  const total = stats.value.total_feedback_count
  if (total <= 0) return '暂无反馈样本'
  return `已采纳 ${stats.value.adopted_count} / ${total} 条`
})

const regressionPassRateDisplay = computed(() => {
  const triggered = stats.value.production_feedback.regression_triggered_count
  if (triggered <= 0) return '—'
  return `${Number(stats.value.production_feedback.regression_success_rate ?? 0).toFixed(1)}%`
})

const regressionRateSubtext = computed(() => {
  const triggered = stats.value.production_feedback.regression_triggered_count
  if (triggered <= 0) return '暂无回归样本'
  return `通过 ${stats.value.production_feedback.regression_success_count} / ${triggered} 次`
})

const funnelSaveRateDisplay = computed(() => {
  if (funnelStats.value.generated_drafts <= 0) return '—'
  return `${Number(funnelStats.value.save_rate ?? 0).toFixed(1)}%`
})

const caseTypeOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: stats.value.by_case_type.map((item) => item.case_type) },
  yAxis: { type: 'value', max: 100 },
  series: [
    {
      type: 'bar',
      data: stats.value.by_case_type.map((item) => item.adopted_rate),
    },
  ],
}))

const trendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { data: ['反馈数', '采纳率'] },
  xAxis: { type: 'category', data: stats.value.recent_trend.map((item) => item.date) },
  yAxis: [
    { type: 'value', name: '反馈数' },
    { type: 'value', name: '采纳率', max: 100 },
  ],
  series: [
    { name: '反馈数', type: 'bar', data: stats.value.recent_trend.map((item) => item.total_count) },
    { name: '采纳率', type: 'line', yAxisIndex: 1, data: stats.value.recent_trend.map((item) => item.adopted_rate) },
  ],
}))

async function loadFunnelStats() {
  const seq = ++funnelLoadSeq
  const targetDays = days.value
  const targetProjectId = funnelProjectId.value
  try {
    const result = await aiCaseGenerationApi.getFunnelStats({
      days: targetDays,
      project_id: targetProjectId,
    })
    if (seq !== funnelLoadSeq || days.value !== targetDays || funnelProjectId.value !== targetProjectId) return
    funnelStats.value = result
  } catch (error) {
    if (seq !== funnelLoadSeq || days.value !== targetDays || funnelProjectId.value !== targetProjectId) return
    message.error(error instanceof Error ? error.message : '加载生成漏斗失败')
  }
}

async function loadStats() {
  const seq = ++statsLoadSeq
  const funnelSeq = ++funnelLoadSeq
  const targetDays = days.value
  const targetProjectId = funnelProjectId.value
  loading.value = true
  loadError.value = ''
  try {
    const [healingStats, funnel, projectList] = await Promise.all([
      aiHealingStatsApi.getStats({ days: targetDays }),
      aiCaseGenerationApi.getFunnelStats({ days: targetDays, project_id: targetProjectId }),
      projectApi.list().catch(() => []),
    ])
    if (seq !== statsLoadSeq) return
    stats.value = healingStats
    if (funnelSeq === funnelLoadSeq && funnelProjectId.value === targetProjectId) {
      funnelStats.value = funnel
    }
    projects.value = projectList
  } catch (error) {
    if (seq !== statsLoadSeq) return
    const errMsg = error instanceof Error ? error.message : '加载失败'
    loadError.value = errMsg
    message.error(errMsg)
  } finally {
    if (seq === statsLoadSeq) {
      loading.value = false
    }
  }
}

function formatAggregateTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

onMounted(loadStats)
</script>

<style scoped>
.healing-stats-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  margin-bottom: var(--space-4);
}
.toolbar-left {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}
.toolbar-heading {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.toolbar-left .toolbar-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
  letter-spacing: -0.02em;
}
.toolbar-desc {
  margin: 0;
  font-size: 12px;
  color: var(--c-text-secondary);
}
.days-select {
  width: 120px;
}
.project-scope-select {
  width: 180px;
}
.healing-kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);
}
.kpi-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
  padding: var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.kpi-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.kpi-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-secondary);
}
.scope-badge {
  padding: 1px 6px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-tertiary);
  font-size: 11px;
  white-space: nowrap;
}
.kpi-num {
  font-family: var(--font-mono);
  font-size: 24px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--c-text);
}
.kpi-num.kpi-num-sm {
  font-size: 15px;
  margin-top: var(--space-1);
}
.kpi-num.is-success {
  color: var(--c-success);
}
.kpi-num.is-primary {
  color: var(--c-primary);
}
.kpi-sub {
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.secondary-toggle-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  margin-top: var(--space-4);
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
}
.secondary-toggle-hint {
  font-size: 12px;
  color: var(--c-text-secondary);
}
.secondary-panels {
  margin-top: var(--space-4);
}
.secondary-kpi-grid {
  margin-bottom: var(--space-4);
}
.card-title-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.muted-cell {
  color: var(--c-text-tertiary);
}
@media (max-width: 900px) {
  .healing-kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 480px) {
  .healing-kpi-grid {
    grid-template-columns: 1fr;
  }
}
.section {
  margin-top: var(--space-4);
}
.load-alert {
  margin-bottom: var(--space-4);
}
.chart {
  height: 320px;
}
</style>
