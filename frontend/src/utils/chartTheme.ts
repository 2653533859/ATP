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

// 调色板：Vercel Geist 主题色系 + 清晰中性阶与语义色
const LIGHT_PALETTE = ['#0761d1', '#666666', '#16794f', '#ab570a', '#c50000', '#7928ca', '#0070f3', '#8f8f8f']
const DARK_PALETTE = ['#52a8ff', '#a1a1a1', '#46c88a', '#f5a623', '#ff6166', '#bf7af0', '#50e3c2', '#666666']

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
      axis: '#ebebeb',
      label: '#666666',
      split: '#f2f2f2',
      legend: '#4d4d4d',
      tooltipBg: '#ffffff',
      tooltipBorder: '#ebebeb',
      tooltipText: '#171717',
    }),
  )
  registerTheme(
    ATP_CHART_DARK,
    buildTheme({
      palette: DARK_PALETTE,
      axis: '#2a2a2a',
      label: '#a1a1a1',
      split: '#1c1c1c',
      legend: '#a1a1a1',
      tooltipBg: '#141414',
      tooltipBorder: '#2a2a2a',
      tooltipText: '#ededed',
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
