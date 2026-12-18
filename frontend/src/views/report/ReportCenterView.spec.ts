import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ReportCenterView from './ReportCenterView.vue'

const { projectList, reportOverview, reportCompare, exportCsv, routerReplace, routerPush, messageError, messageSuccess } = vi.hoisted(() => ({
  projectList: vi.fn(),
  reportOverview: vi.fn(),
  reportCompare: vi.fn(),
  exportCsv: vi.fn(),
  routerReplace: vi.fn(),
  routerPush: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
}))
const reactiveRoute = reactive({ query: {} as Record<string, unknown> })

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string, params?: Record<string, unknown>) => params ? `${key}:${JSON.stringify(params)}` : key }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ replace: routerReplace, push: routerPush }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess },
}))
vi.mock('@/utils/chartTheme', () => ({ useChartTheme: () => ({ chartTheme: ref('atp-light') }) }))
vi.mock('vue-echarts', () => ({
  default: { name: 'VChart', render: () => null },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  reportApi: { overview: reportOverview, compare: reportCompare },
  statisticsApi: { exportCsv },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { attrs, slots, emit }) => () => h(
    'button',
    { ...attrs, disabled: props.disabled, onClick: () => emit('click') },
    slots.default?.(),
  ),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_props, { slots }) => () => h('div', [slots.default?.(), slots.overlay?.()]),
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  emits: ['click'],
  setup: (_props, { attrs, slots, emit }) => () => h(
    'button',
    { ...attrs, onClick: () => emit('click') },
    slots.default?.(),
  ),
})

const OVERVIEW = {
  project_id: 1,
  days: 30,
  total_cases: 10,
  executed_cases: 7,
  coverage_rate: 70,
  total_runs: 8,
  passed_runs: 6,
  failed_runs: 1,
  error_runs: 1,
  pass_rate: 75,
  avg_duration_ms: 1250,
  open_defects: 1,
  defect_health_rate: 90,
  quality_score: 76,
  trend: [{ date: '2026-08-24', total: 8, passed: 6, failed: 1, error: 1, pass_rate: 75, avg_duration_ms: 1250 }],
  case_type_stats: [{ case_type: 'api', total_runs: 8, passed_runs: 6, failed_runs: 1, error_runs: 1, pass_rate: 75 }],
  recent_runs: [
    { id: 44, project_id: 1, case_id: 9, case_name: '登录用例', case_type: 'api', status: 'passed', duration_ms: 1200, created_at: '2026-08-24T12:00:00Z' },
    { id: 43, project_id: 1, case_id: 9, case_name: '登录用例', case_type: 'api', status: 'failed', duration_ms: 1600, created_at: '2026-08-23T12:00:00Z' },
  ],
}

const selectStub = defineComponent({
  name: 'ASelect',
  props: ['value', 'options', 'ariaLabel'],
  emits: ['update:value', 'change'],
  setup: (props, { attrs }) => () =>
    h('div', { ...attrs, 'data-value': String(props.value ?? '') }),
})

const stubs = {
  AAlert: defineComponent({
    name: 'AAlert',
    props: ['message', 'description', 'type'],
    setup: (props, { slots }) => () => h('div', [props.message, props.description, slots.action?.(), slots.default?.()]),
  }),
  AButton: buttonStub,
  ACard: passthrough('ACard'),
  ADropdown: dropdownStub,
  AEmpty: defineComponent({
    name: 'AEmpty',
    props: ['description'],
    setup: (props, { slots }) => () => h('div', [props.description, slots.default?.()]),
  }),
  AMenu: passthrough('AMenu'),
  AMenuItem: menuItemStub,
  ASelect: selectStub,
  ASpin: passthrough('ASpin'),
  ATable: passthrough('ATable'),
  ATag: passthrough('ATag'),
  DownOutlined: true,
  VChart: passthrough('VChart'),
}

const mountedWrappers: Array<ReturnType<typeof mount>> = []
function mountView() {
  const wrapper = mount(ReportCenterView, { global: { stubs } })
  mountedWrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  window.sessionStorage.removeItem('atp.reportCenter.days.v1')
  reactiveRoute.query = {}
  projectList.mockResolvedValue([{ id: 1, name: '核心项目' }])
  reportOverview.mockResolvedValue(OVERVIEW)
  reportCompare.mockResolvedValue({
    project_id: 1,
    baseline: { ...OVERVIEW.recent_runs[1], total_steps: 4, passed_steps: 4, failed_steps: 0, error_steps: 0 },
    current: { ...OVERVIEW.recent_runs[0], total_steps: 4, passed_steps: 3, failed_steps: 1, error_steps: 0 },
    metrics: [{ key: 'failed_steps', label: '失败步骤', baseline: 0, current: 1, delta: 1, unit: '步' }],
    has_regression: true,
    step_summary: { regressed: 1, fixed: 0, still_failing: 0, unchanged: 3, added: 0, removed: 0 },
    step_diffs: [
      {
        step_order: 1,
        step_name: '点击登录',
        change: 'regressed',
        name_changed: false,
        duration_delta_ms: 250,
        base: { step_index: 1, step_name: '点击登录', status: 'passed', duration_ms: 200 },
        current: { step_index: 1, step_name: '点击登录', status: 'failed', duration_ms: 450, error_message: 'Timeout' },
      },
    ],
  })
  exportCsv.mockResolvedValue(new Blob(['csv']))
})

afterEach(() => {
  while (mountedWrappers.length) {
    mountedWrappers.pop()?.unmount()
  }
})

describe('ReportCenterView', () => {
  it('restores project and period from the report deep link', async () => {
    projectList.mockResolvedValueOnce([{ id: 1, name: '核心项目' }, { id: 3, name: '深度链接项目' }])
    reactiveRoute.query = { project_id: '3', days: '90' }
    const wrapper = mountView()
    await flushPromises()

    expect(reportOverview).toHaveBeenCalledWith({ project_id: 3, days: 90, recent_limit: 20 })
    expect((wrapper.vm as any).projectId).toBe(3)
    expect((wrapper.vm as any).days).toBe(90)
    wrapper.unmount()
  })

  it('loads the project-scoped report and prepares two recent runs for comparison', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(reportOverview).toHaveBeenCalledWith({ project_id: undefined, days: 30, recent_limit: 20 })
    expect((wrapper.vm as any).overview.quality_score).toBe(76)
    expect((wrapper.vm as any).baselineRunId).toBe(43)
    expect((wrapper.vm as any).currentRunId).toBe(44)
    expect(wrapper.text()).toContain('report_center.title')
    expect(wrapper.text()).toContain('report_center.protocol.title')
    const vm = wrapper.vm as any
    vm.days = 7
    await nextTick()
    expect(routerReplace).toHaveBeenCalledWith({ query: { days: '7' } })
    wrapper.unmount()
  })

  it('compares selected runs and reports export failures', async () => {
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.compareRuns()
    expect(reportCompare).toHaveBeenCalledWith({ baseline_run_id: 43, current_run_id: 44 })
    expect(vm.comparison.has_regression).toBe(true)
    expect(vm.stepDiffSummaryTags.length).toBeGreaterThan(0)
    expect(wrapper.text()).toContain('report_center.compare.step_diff_title')

    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:report')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    exportCsv.mockRejectedValueOnce(new Error('export unavailable'))
    await vm.exportTrend()
    expect(messageError).toHaveBeenCalledWith('report_center.export_failed')
    createObjectURL.mockRestore()
    revokeObjectURL.mockRestore()
    wrapper.unmount()
  })

  it('selects a comparable pair when the newest runs belong to different cases', async () => {
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      recent_runs: [
        { ...OVERVIEW.recent_runs[0], id: 60, case_id: 10 },
        { ...OVERVIEW.recent_runs[1], id: 59, case_id: 9 },
        { ...OVERVIEW.recent_runs[1], id: 58, case_id: 9 },
      ],
    })
    const wrapper = mountView()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.baselineRunId).toBe(58)
    expect(vm.currentRunId).toBe(59)
    expect(vm.canCompare).toBe(true)
    vm.baselineRunId = 60
    vm.syncCurrentRun()
    expect(vm.currentRunId).toBeUndefined()
    vm.currentRunId = 59
    vm.syncBaselineRun()
    expect(vm.baselineRunId).toBe(58)

    vm.projectId = 1
    vm.openRun(44)
    expect(routerPush).toHaveBeenCalledWith({
      name: 'run-detail',
      params: { runId: 44 },
      query: { project_id: '1' },
    })

    // delta === 0 renders delta-neutral and changing run clears stale comparison
    expect(vm.metricDeltaClass({ key: 'duration_ms', delta: 0 })).toBe('delta-neutral')
    expect(vm.metricDeltaClass({ key: 'failed_steps', delta: 2 })).toBe('delta-bad')
    vm.comparison = { has_regression: true }
    vm.syncCurrentRun()
    expect(vm.comparison).toBeNull()
    wrapper.unmount()
  })

  it('shows neutral loading placeholders without risk verdicts while fetching', async () => {
    let resolveOverview!: (val: typeof OVERVIEW) => void
    reportOverview.mockImplementationOnce(() => new Promise((resolve) => {
      resolveOverview = resolve
    }))

    const wrapper = mountView()
    await nextTick()
    const vm = wrapper.vm as any
    expect(vm.reportState).toBe('loading')
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).toContain('—')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('—')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('—')
    expect(wrapper.text()).not.toContain('report_center.score.risk')

    await flushPromises()
    expect(reportOverview).toHaveBeenCalledTimes(1)
    expect(vm.reportState).toBe('loading')

    resolveOverview(OVERVIEW)
    await flushPromises()
    expect(vm.reportState).toBe('valid_value')
    wrapper.unmount()
  })

  it('displays em-dash for pass rate, coverage, and quality score when there are 0 cases and 0 runs', async () => {
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      total_cases: 0,
      executed_cases: 0,
      coverage_rate: 0,
      total_runs: 0,
      passed_runs: 0,
      failed_runs: 0,
      error_runs: 0,
      pass_rate: 0,
      avg_duration_ms: null,
      open_defects: 0,
      defect_health_rate: 100,
      quality_score: 0,
      trend: [],
      case_type_stats: [],
      recent_runs: [],
    })

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.reportState).toBe('empty_sample')
    expect(wrapper.find('[data-test="report-empty-sample-banner"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).toContain('—')
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).not.toContain('/ 100')
    expect(wrapper.find('[data-test="quality-label"]').text()).toContain('待执行')
    expect(wrapper.text()).not.toContain('report_center.score.risk')
    expect(wrapper.text()).not.toContain('存在风险')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('—')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('—')
    expect(wrapper.find('[data-test="metric-pass-rate"] .has-errors').exists()).toBe(false)
    expect(wrapper.find('.trend-card').exists()).toBe(false)
    expect(wrapper.find('.protocol-card').exists()).toBe(false)
    // Merged compact notice sits below metric-strip
    const html = wrapper.html()
    expect(html.indexOf('metric-strip')).toBeLessThan(html.indexOf('report-empty-sample-banner'))
    wrapper.unmount()
  })

  it('displays 0.0% coverage and em-dash pass rate/score when N cases exist with 0 runs', async () => {
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      total_cases: 12,
      executed_cases: 0,
      coverage_rate: 0,
      total_runs: 0,
      passed_runs: 0,
      failed_runs: 0,
      error_runs: 0,
      pass_rate: 0,
      avg_duration_ms: null,
      open_defects: 0,
      defect_health_rate: 100,
      quality_score: 0,
      trend: [{ date: '2026-08-24', total: 0, passed: 0, failed: 0, error: 0, pass_rate: 0, avg_duration_ms: null }],
      case_type_stats: [],
      recent_runs: [],
    })

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.reportState).toBe('empty_sample')
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).toContain('—')
    expect(wrapper.find('[data-test="quality-label"]').text()).toContain('待执行')
    expect(wrapper.text()).not.toContain('report_center.score.risk')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('0.0%')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('0 / 12')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('—')
    expect(wrapper.find('.trend-card').exists()).toBe(false)
    expect(wrapper.find('.protocol-card').exists()).toBe(false)
    wrapper.unmount()
  })

  it('displays true 0.0% pass rate and risk assessment when completed runs all failed', async () => {
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      total_cases: 10,
      executed_cases: 2,
      coverage_rate: 20,
      total_runs: 5,
      passed_runs: 0,
      failed_runs: 4,
      error_runs: 1,
      pass_rate: 0,
      avg_duration_ms: 950,
      open_defects: 0,
      defect_health_rate: 100,
      quality_score: 20,
      trend: [{ date: '2026-08-24', total: 5, passed: 0, failed: 4, error: 1, pass_rate: 0, avg_duration_ms: 950 }],
      case_type_stats: [{ case_type: 'api', total_runs: 5, passed_runs: 0, failed_runs: 4, error_runs: 1, pass_rate: 0 }],
    })

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.reportState).toBe('valid_value')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('0.0%')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).not.toContain('—')
    expect(wrapper.find('[data-test="metric-pass-rate"] .has-errors').text()).toContain('5')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('20.0%')
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).toContain('20.0')
    expect(wrapper.find('[data-test="quality-label"]').text()).toBe('report_center.score.risk')
    wrapper.unmount()
  })

  it('renders mixed run metrics accurately and omits pass rate line points on zero-run trend days', async () => {
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      trend: [
        { date: '2026-08-23', total: 0, passed: 0, failed: 0, error: 0, pass_rate: 0, avg_duration_ms: null },
        { date: '2026-08-24', total: 8, passed: 6, failed: 1, error: 1, pass_rate: 75, avg_duration_ms: 1250 },
      ],
    })

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.reportState).toBe('valid_value')
    expect(wrapper.find('[data-test="metric-quality-score"]').text()).toContain('76.0')
    expect(wrapper.find('[data-test="quality-label"]').text()).toBe('report_center.score.good')
    expect(wrapper.find('[data-test="metric-coverage"]').text()).toContain('70.0%')
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('75.0%')
    expect(vm.trendOption.series[1].data).toEqual([null, 75])
    wrapper.unmount()
  })

  it('shows error state without fake zeros on load failure and recovers via retry', async () => {
    reportOverview.mockRejectedValueOnce(new Error('network timeout'))

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.reportState).toBe('error')
    expect(wrapper.find('[data-test="report-error-alert"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="report-error-state"]')).toHaveLength(1)
    expect(wrapper.find('.metric-strip').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('report_center.score.risk')

    reportOverview.mockResolvedValueOnce(OVERVIEW)
    await wrapper.find('[data-test="report-error-retry-btn"]').trigger('click')
    await flushPromises()

    expect(reportOverview).toHaveBeenCalledTimes(2)
    expect(vm.reportState).toBe('valid_value')
    expect(wrapper.find('[data-test="report-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="metric-pass-rate"]').text()).toContain('75.0%')
    wrapper.unmount()
  })

  it('discards stale in-flight compareRuns results when loadReport runs on project switch', async () => {
    let resolveCompare!: (val: unknown) => void
    reportCompare.mockImplementationOnce(() => new Promise((resolve) => {
      resolveCompare = resolve
    }))

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    const comparePromise = vm.compareRuns()
    expect(vm.compareLoading).toBe(true)

    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 2, recent_runs: [] })
    vm.projectId = 2
    await flushPromises()

    expect(vm.compareLoading).toBe(false)
    resolveCompare({
      project_id: 1,
      baseline: OVERVIEW.recent_runs[1],
      current: OVERVIEW.recent_runs[0],
      metrics: [],
      has_regression: true,
    })
    await comparePromise
    await flushPromises()

    expect(vm.comparison).toBeNull()
    expect(vm.compareError).toBe('')
    expect(vm.compareLoading).toBe(false)
    wrapper.unmount()
  })

  it('streamlines cross-page quick links into a compact dropdown preserving project_id', async () => {
    projectList.mockResolvedValueOnce([{ id: 1, name: '核心项目' }, { id: 7, name: '关联项目' }])
    reactiveRoute.query = { project_id: '7' }
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.find('[data-test="report-quick-links-btn"]').text()).toContain('report_center.quick_links')
    await wrapper.find('[data-test="quick-link-cases"]').trigger('click')
    await wrapper.find('[data-test="quick-link-suites"]').trigger('click')
    await wrapper.find('[data-test="quick-link-plans"]').trigger('click')

    expect(routerPush).toHaveBeenNthCalledWith(1, { path: '/cases', query: { project_id: '7' } })
    expect(routerPush).toHaveBeenNthCalledWith(2, { path: '/suites', query: { project_id: '7' } })
    expect(routerPush).toHaveBeenNthCalledWith(3, { path: '/plans', query: { project_id: '7' } })
    wrapper.unmount()
  })

  it('R05: blocks overview query when URL project_id is inaccessible, supports reset CTA, and avoids redundant reload on null vs undefined', async () => {
    projectList.mockResolvedValueOnce([{ id: 1, name: '核心项目' }, { id: 2, name: '二号项目' }])
    reactiveRoute.query = { project_id: '999' }
    reportOverview.mockResolvedValue({ ...OVERVIEW, project_id: null })

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.projectId).toBeUndefined()
    expect(reportOverview).not.toHaveBeenCalled()
    const invalidCard = wrapper.find('[data-test="report-invalid-project-state"]')
    expect(invalidCard.exists()).toBe(true)
    expect(invalidCard.text()).toContain('不可访问或不存在，请重新选择')

    // Reset CTA clears project_id and loads All Projects report
    await wrapper.find('[data-test="report-reset-all-projects-btn"]').trigger('click')
    await flushPromises()
    expect(routerReplace).toHaveBeenCalledWith({ query: {} })
    expect(reportOverview).toHaveBeenCalledTimes(1)
    expect(reportOverview).toHaveBeenCalledWith({ project_id: undefined, days: 30, recent_limit: 20 })

    // Switching project via route query reloads report
    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 2 })
    reactiveRoute.query = { project_id: '2' }
    await flushPromises()
    expect(vm.projectId).toBe(2)
    expect(reportOverview).toHaveBeenCalledWith({ project_id: 2, days: 30, recent_limit: 20 })

    // Clearing project_id back to undefined matches overview.project_id === null without extra reload when overview already has null
    reportOverview.mockClear()
    vm.overview.project_id = null
    vm.projectId = undefined
    await flushPromises()
    expect(reportOverview).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('R05: shows project load error with retry button and never widens to all projects when projectApi.list fails', async () => {
    projectList.mockRejectedValueOnce(new Error('projects unavailable'))
    reactiveRoute.query = { project_id: '3' }

    const wrapper = mountView()
    await flushPromises()

    expect(reportOverview).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="report-projects-error-state"]').exists()).toBe(true)

    projectList.mockResolvedValueOnce([{ id: 3, name: '恢复项目' }])
    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 3 })
    await wrapper.find('[data-test="report-projects-retry-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="report-projects-error-state"]').exists()).toBe(false)
    expect(reportOverview).toHaveBeenCalledTimes(1)
    expect(reportOverview).toHaveBeenCalledWith({ project_id: 3, days: 30, recent_limit: 20 })
    wrapper.unmount()
  })

  it('R01/R04: waits for loadProjects before firing first overview request and aligns export parameters with route scope', async () => {
    let resolveProjects!: (val: Array<{ id: number; name: string }>) => void
    projectList.mockImplementationOnce(() => new Promise((resolve) => {
      resolveProjects = resolve
    }))
    reactiveRoute.query = { project_id: '2', days: '7' }

    const wrapper = mountView()
    await nextTick()
    expect(reportOverview).not.toHaveBeenCalled()

    resolveProjects([{ id: 1, name: '项目 A' }, { id: 2, name: '项目 B' }])
    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 2, days: 7 })
    await flushPromises()

    expect(reportOverview).toHaveBeenCalledTimes(1)
    expect(reportOverview).toHaveBeenCalledWith({ project_id: 2, days: 7, recent_limit: 20 })
    // P2-01: no redundant in-page project select; read-only scope pill displays active project
    expect(wrapper.find('.project-select').exists()).toBe(false)
    expect(wrapper.find('[data-test="report-scope-indicator"]').text()).toContain('项目 B')

    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:report')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    await (wrapper.vm as any).exportTrend()
    expect(exportCsv).toHaveBeenCalledWith({
      chart: 'pass_rate_trend',
      project_id: 2,
      days: 7,
      aggregate: 'daily',
    })
    createObjectURL.mockRestore()
    revokeObjectURL.mockRestore()
    wrapper.unmount()
  })

  it('R06 & P2-02: collapses empty charts below metrics at 7d, expands to 30d restoring charts, and preserves project & period across remount', async () => {
    projectList.mockResolvedValue([{ id: 1, name: '核心项目' }, { id: 2, name: '新数字人管理后台' }])
    reactiveRoute.query = { project_id: '2' }
    const first = mountView()
    await flushPromises()
    const vm = first.vm as any
    reportOverview.mockResolvedValueOnce({
      ...OVERVIEW,
      project_id: 2,
      days: 7,
      total_cases: 6,
      executed_cases: 0,
      coverage_rate: 0,
      total_runs: 0,
      passed_runs: 0,
      failed_runs: 0,
      error_runs: 0,
      pass_rate: 0,
      trend: [],
      case_type_stats: [],
      recent_runs: [],
    })
    vm.days = 7
    await flushPromises()

    expect(window.sessionStorage.getItem('atp.reportCenter.days.v1')).toBe('7')
    expect(first.find('.trend-card').exists()).toBe(false)
    expect(first.find('.protocol-card').exists()).toBe(false)
    const expandBtn = first.find('[data-test="expand-to-30-days-btn"]')
    expect(expandBtn.exists()).toBe(true)
    expect(expandBtn.text()).toContain('查看近 30 天')

    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 2, days: 30 })
    await expandBtn.trigger('click')
    await flushPromises()
    expect(vm.days).toBe(30)
    expect(reportOverview).toHaveBeenLastCalledWith({ project_id: 2, days: 30, recent_limit: 20 })
    expect(first.find('.trend-card').exists()).toBe(true)
    expect(first.find('.protocol-card').exists()).toBe(true)
    first.unmount()

    // Returning from platform pages with project_id=2 and without query.days restores persisted period (e.g. 30)
    window.sessionStorage.setItem('atp.reportCenter.days.v1', '30')
    reactiveRoute.query = { project_id: '2' }
    reportOverview.mockResolvedValueOnce({ ...OVERVIEW, project_id: 2, days: 30 })
    const restored = mountView()
    await flushPromises()
    expect((restored.vm as any).projectId).toBe(2)
    expect((restored.vm as any).days).toBe(30)
    expect(reportOverview).toHaveBeenLastCalledWith({ project_id: 2, days: 30, recent_limit: 20 })
    restored.unmount()
  })
})
