import { computed } from 'vue'
import { registerTheme, use } from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useThemeStore } from '@/stores/theme'

// 全站图表 echarts 模块注册的唯一出口（tree-shaking 白名单）。
// 视图导入 useChartTheme 即完成注册，不再各自 use([...])，避免漏注册组件导致图表静默渲染失败。
use([CanvasRenderer, LineChart, BarChart, PieChart, TitleComponent, TooltipComponent, GridComponent, LegendComponent])

export const ATP_CHART_LIGHT = 'atp-light'
export const ATP_CHART_DARK = 'atp-dark'

// 调色板：暮光靛紫主色 + 清晰中性阶与克制低饱和语义色
const LIGHT_PALETTE = ['#5746d9', '#64748b', '#08795e', '#995507', '#c13252', '#505671', '#096e96', '#94a3b8']
const DARK_PALETTE = ['#a99aff', '#b6b9d1', '#4ed7ad', '#f8bc67', '#ff8195', '#999fbc', '#63ccf2', '#505671']

interface ThemeColors {
  palette: string[]
  axis: string
  label: string
  split: string
  legend: string
  tooltipBg: string
  tooltipBorder: string
  tooltipText: string
}

function buildTheme(c: ThemeColors) {
  const axisCommon = {
    axisLine: { lineStyle: { color: c.axis } },
    axisTick: { lineStyle: { color: c.axis } },
    axisLabel: { color: c.label, fontFamily: "'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace", fontSize: 12 },
    splitLine: { lineStyle: { color: c.split } },
  }
  return {
    color: c.palette,
    backgroundColor: 'transparent',
    textStyle: { color: c.label },
    title: { textStyle: { color: c.legend } },
    categoryAxis: axisCommon,
    valueAxis: axisCommon,
    logAxis: axisCommon,
    timeAxis: axisCommon,
    legend: { textStyle: { color: c.legend } },
    tooltip: {
      backgroundColor: c.tooltipBg,
      borderColor: c.tooltipBorder,
      textStyle: { color: c.tooltipText },
    },
  }
}

let registered = false

/** 注册 atp-light / atp-dark 两套 echarts 主题（幂等）。全量 echarts 与 echarts/core 共享注册表。 */
export function ensureChartThemes() {
  if (registered) return
  registerTheme(
    ATP_CHART_LIGHT,
    buildTheme({
      palette: LIGHT_PALETTE,
      axis: '#e2e6ef',
      label: '#686e86',
      split: '#f1f5f9',
      legend: '#505671',
      tooltipBg: '#ffffff',
      tooltipBorder: '#e2e6ef',
      tooltipText: '#191c33',
    }),
  )
  registerTheme(
    ATP_CHART_DARK,
    buildTheme({
      palette: DARK_PALETTE,
      axis: '#2a303f',
      label: '#b6b9d1',
      split: '#212438',
      legend: '#b6b9d1',
      tooltipBg: '#191b2c',
      tooltipBorder: '#252a36',
      tooltipText: '#f4f6fb',
    }),
  )
  registered = true
}

ensureChartThemes()

/** 返回随全局主题切换的 echarts 主题名，供 v-chart :theme 或 echarts.init 使用。 */
export function useChartTheme() {
  const themeStore = useThemeStore()
  const chartTheme = computed(() => (themeStore.mode === 'dark' ? ATP_CHART_DARK : ATP_CHART_LIGHT))
  return { chartTheme }
}
