import { defineComponent, h, reactive, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PerformanceWorkbenchView from './PerformanceWorkbenchView.vue'

const {
  authUserRole,
  baselineComparison,
  environmentList,
  executorList,
  exportRunCsv,
  exportRunJson,
  gate,
  metricList,
  nodeList,
  projectList,
  routeQuery,
  routerReplace,
  runList,
  setBaseline,
  stopRun,
  trend,
  testCreate,
  testList,
  triggerRun,
} = vi.hoisted(() => ({
  authUserRole: { value: 'admin' },
  baselineComparison: vi.fn(),
  environmentList: vi.fn(),
  executorList: vi.fn(),
  exportRunCsv: vi.fn(),
  exportRunJson: vi.fn(),
  gate: vi.fn(),
  metricList: vi.fn(),
  nodeList: vi.fn(),
  projectList: vi.fn(),
  routeQuery: { project_id: '1' } as Record<string, string>,
  routerReplace: vi.fn(),
  runList: vi.fn(),
  setBaseline: vi.fn(),
  stopRun: vi.fn(),
  trend: vi.fn(),
  testCreate: vi.fn(),
  testList: vi.fn(),
  triggerRun: vi.fn(),
}))

const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: vi.fn(), replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: authUserRole.value } }),
}))
vi.mock('@/utils/chartTheme', () => ({
  useChartTheme: () => ({ chartTheme: 'atp-light' }),
}))
vi.mock('vue-echarts', () => ({
  default: defineComponent({ setup: (_props, { slots }) => () => h('div', slots.default?.()) }),
}))
vi.mock('@ant-design/icons-vue', () => ({
  DownOutlined: true,
  LineChartOutlined: true,
  MinusCircleOutlined: true,
  PlayCircleOutlined: true,
  PlusOutlined: true,
  ReloadOutlined: true,
  SafetyCertificateOutlined: true,
  SettingOutlined: true,
  StopOutlined: true,
  ThunderboltOutlined: true,
}))
vi.mock('@/api', () => ({
  datasetApi: { list: vi.fn() },
  environmentApi: { list: environmentList },
  performanceApi: {
    listTests: testList,
    listRuns: runList,
    getTrend: trend,
    listNodes: nodeList,
    listExecutors: executorList,
    getGate: gate,
    getBaselineComparison: baselineComparison,
    getMetrics: metricList,
    exportRunJson,
    exportRunCsv,
    triggerRun,
    stopRun,
    setBaseline,
    createTest: testCreate,
  },
  projectApi: { list: projectList },
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const globalStubs = Object.fromEntries([
  'AAlert', 'AAutoComplete', 'AButton', 'ACol', 'ADrawer', 'ADropdown', 'AEmpty', 'AForm', 'AFormItem',
  'AInput', 'AInputNumber', 'AMenu', 'AMenuItem', 'ARow', 'ASelect', 'ASpin', 'ASpace', 'ATag', 'ATextarea',
].map((name) => [name, passthrough]))

const testItem = {
  id: 101,
  project_id: 1,
  name: '首页稳定性',
  description: '核心首页负载',
  executor: 'k6',
  script_object_name: 'performance/homepage.js',
  default_options: { vus: 10, duration: '30s' },
  baseline_run_id: 200,
  schedule_enabled: false,
  schedule_timezone: 'Asia/Shanghai',
  schedule_options: {},
  created_at: '2026-08-24T08:00:00Z',
  updated_at: '2026-08-24T09:00:00Z',
}

const runItem = {
  id: 200,
  performance_test_id: 101,
  project_id: 1,
  environment_id: 8,
  performance_node_id: 3,
  status: 'success',
  progress_percent: 100,
  options_snapshot: {},
  summary: { rps: 42.5, p95_ms: 180, p99_ms: 260, error_rate: 0.01 },
  duration_ms: 30000,
  created_at: '2026-08-24T10:00:00Z',
  updated_at: '2026-08-24T10:01:00Z',
}

function mountWorkbench(extraStubs: Record<string, true> = {}) {
  return mount(PerformanceWorkbenchView, { global: { stubs: { ...globalStubs, ...extraStubs } } })
}

beforeEach(() => {
  vi.clearAllMocks()
  authUserRole.value = 'admin'
  reactiveRouteQuery.project_id = '1'
  delete reactiveRouteQuery.run_id
  delete reactiveRouteQuery.test_id
  projectList.mockResolvedValue([{ id: 1, name: '核心项目', owner_id: 1, current_user_role: 'owner' }])
  testList.mockResolvedValue([testItem])
  runList.mockResolvedValue([runItem])
  trend.mockResolvedValue({
    project_id: 1,
    days: 30,
    from_at: '2026-07-26T00:00:00Z',
    to_at: '2026-08-24T10:00:00Z',
    run_count: 1,
    success_count: 1,
    failed_count: 0,
    cancelled_count: 0,
    active_count: 0,
    other_count: 0,
    avg_rps: 42.5,
    avg_p95_ms: 180,
    avg_p99_ms: 260,
    avg_error_rate: 0.01,
    max_p95_ms: 180,
    points: [{
      date: '2026-08-24', run_count: 1, success_count: 1, failed_count: 0, cancelled_count: 0,
      active_count: 0, other_count: 0, avg_rps: 42.5, avg_p95_ms: 180, avg_p99_ms: 260,
      avg_error_rate: 0.01, max_p95_ms: 180,
    }],
  })
  environmentList.mockResolvedValue([{ id: 8, name: '测试环境', project_id: 1 }])
  nodeList.mockResolvedValue([{
    id: 3,
    node_id: 'perf-win-01',
    name: 'Windows 压测节点',
    queue_name: 'performance',
    status: 'online',
    enabled: true,
    capabilities: { executors: ['k6'] },
    max_vus: 100,
    max_concurrency: 2,
    egress_allowlist: [],
    created_at: '',
    updated_at: '',
  }])
  executorList.mockResolvedValue([{ name: 'k6', label: 'k6', ready: true, description: 'k6', script_extensions: ['.js'] }])
  gate.mockResolvedValue({ status: 'passed', passed: 2, total: 2 })
  baselineComparison.mockResolvedValue({ baseline_run_id: 199, run_id: 200, metrics: [{ metric: 'p95_ms', preferred_direction: 'lower', baseline: 170, current: 180, delta: 10, delta_percent: 5.88, direction: 'regression' }] })
  metricList.mockResolvedValue([{ id: 1, run_id: 200, captured_at: '2026-08-24T10:00:00Z', node_id: 'perf-win-01', source: 'performance-worker', metrics: { cpu_percent: 55 }, errors: [] }])
  triggerRun.mockResolvedValue({ ...runItem, id: 201, status: 'pending', progress_percent: 0 })
  stopRun.mockResolvedValue({ ...runItem, status: 'cancelling' })
  setBaseline.mockResolvedValue({ ...testItem, baseline_run_id: 200 })
  testCreate.mockResolvedValue({ ...testItem, id: 102 })
  routerReplace.mockResolvedValue(undefined)
})

describe('PerformanceWorkbenchView', () => {
  it('loads project-scoped scenarios, nodes, runs, and run evidence', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(testList).toHaveBeenCalledWith(1)
    expect(runList).toHaveBeenCalledWith(1)
    expect(trend).toHaveBeenCalledWith(1, 30)
    expect(nodeList).toHaveBeenCalled()
    expect(vm.tests).toHaveLength(1)
    expect(vm.selectedTestId).toBe(101)
    expect(vm.selectedRunId).toBe(200)
    expect(gate).toHaveBeenCalledWith(200)
    expect(metricList).toHaveBeenCalledWith(200)
    expect(vm.metricSamples).toHaveLength(1)
    wrapper.unmount()
  })

  it('launches the selected scenario with environment, nodes, options, and idempotency', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.launchEnvironmentId = 8
    vm.launchNodeIds = [3]
    vm.launchOptionsText = '{"vus": 20}'

    await vm.launchRun()

    expect(triggerRun).toHaveBeenCalledWith(101, expect.objectContaining({
      environment_id: 8,
      performance_node_ids: [3],
      idempotency_key: expect.any(String),
      options: { vus: 20 },
    }))
    expect(vm.selectedRunId).toBe(201)
    wrapper.unmount()
  })

  it('selects a performance run requested by a defect evidence link', async () => {
    reactiveRouteQuery.run_id = '201'
    runList.mockResolvedValueOnce([runItem, { ...runItem, id: 201, status: 'failed' }])
    const wrapper = mountWorkbench()
    await flushPromises()

    expect((wrapper.vm as any).selectedRunId).toBe(201)
    expect(gate).toHaveBeenCalledWith(201)
    expect(metricList).toHaveBeenCalledWith(201)
    wrapper.unmount()
  })

  it('reacts to top-bar route.query.project_id switches and clears state when cleared without an in-page selector', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: '核心项目', owner_id: 1, current_user_role: 'owner' },
      { id: 2, name: '扩展项目', owner_id: 1, current_user_role: 'owner' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(wrapper.find('.project-select-dropdown').exists()).toBe(false)
    expect(wrapper.find('.project-pill-tag').exists()).toBe(false)

    testList.mockResolvedValueOnce([{ ...testItem, id: 109, project_id: 2, name: '项目二压测' }])
    runList.mockResolvedValueOnce([{ ...runItem, id: 209, project_id: 2, performance_test_id: 109 }])
    reactiveRouteQuery.project_id = '2'
    await flushPromises()

    expect(vm.selectedProjectId).toBe(2)
    expect(testList).toHaveBeenCalledWith(2)
    expect(runList).toHaveBeenCalledWith(2)
    expect(trend).toHaveBeenCalledWith(2, 30)

    reactiveRouteQuery.project_id = ''
    await flushPromises()

    expect(vm.selectedProjectId).toBeNull()
    expect(vm.tests).toHaveLength(0)
    expect(vm.runs).toHaveLength(0)
    expect(vm.nodes).toHaveLength(0)
    expect(vm.selectedRunId).toBeNull()
    expect(vm.trendLoading).toBe(false)
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    wrapper.unmount()
  })

  it('keeps scenarios visible when support APIs fail but blocks launch without executor readiness', async () => {
    nodeList.mockRejectedValueOnce(new Error('node endpoint unavailable'))
    executorList.mockRejectedValueOnce(new Error('executor endpoint unavailable'))

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.tests).toHaveLength(1)
    expect(vm.runs).toHaveLength(1)
    expect(vm.loadError).toBe('performance_workbench.load_warning')
    expect(vm.canLaunch).toBe(false)
    wrapper.unmount()
  })

  it('displays zero metrics cleanly instead of fallback dashes', async () => {
    runList.mockResolvedValueOnce([{
      ...runItem,
      duration_ms: 0,
      summary: { rps: 0, p95_ms: 0, p99_ms: 0, error_rate: 0 },
    }])

    const wrapper = mountWorkbench()
    await flushPromises()

    const metricTexts = wrapper.findAll('.metric-grid strong').map((node) => node.text())
    expect(metricTexts).toEqual(['0.00', '0.00ms', '0.00ms', '0.00%'])
    expect(wrapper.find('.metric-grid small.tabular-nums').text()).toBe('0ms')
    wrapper.unmount()
  })

  it('blocks mutations such as quick create, stop, and baseline for viewer role', async () => {
    authUserRole.value = 'viewer'
    projectList.mockResolvedValueOnce([{ id: 1, name: '核心项目', owner_id: 1, current_user_role: 'viewer' }])
    runList.mockResolvedValueOnce([{ ...runItem, status: 'running', progress_percent: 40 }])

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.canModify).toBe(false)
    expect(vm.canLaunch).toBe(false)

    vm.openQuickCreate()
    expect(vm.quickCreateOpen).toBe(false)

    await vm.stopSelectedRun()
    await vm.setSelectedBaseline()
    expect(stopRun).not.toHaveBeenCalled()
    expect(setBaseline).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('creates a scenario via quick create and selects it', async () => {
    const wrapper = mountWorkbench({ PerformanceOptionsEditor: true })
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openQuickCreate()
    expect(vm.quickCreateOpen).toBe(true)
    vm.quickForm = { ...vm.quickForm, name: '下单压测', script_object_name: 'performance/order.js' }
    testList.mockResolvedValueOnce([testItem, { ...testItem, id: 102, name: '下单压测' }])

    await vm.saveQuickCreate()

    expect(testCreate).toHaveBeenCalledWith({
      project_id: 1,
      name: '下单压测',
      executor: 'k6',
      script_object_name: 'performance/order.js',
      default_options: { env: { TARGET_URL: 'https://example.test' } },
    })
    expect(vm.quickCreateOpen).toBe(false)
    wrapper.unmount()
  })

  it('keeps the original run id and revokes the object URL if selection changes while exporting', async () => {
    let resolveBlob: ((blob: Blob) => void) | undefined
    exportRunJson.mockImplementationOnce(() => new Promise<Blob>((resolve) => {
      resolveBlob = resolve
    }))
    const createObjectURLSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:perf-200')
    const revokeObjectURLSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    const exportPromise = vm.exportReport('json')
    vm.selectedRunId = null
    resolveBlob?.(new Blob(['{}'], { type: 'application/json' }))
    await exportPromise

    expect(exportRunJson).toHaveBeenCalledWith(200)
    expect(clickSpy).toHaveBeenCalledTimes(1)
    expect(revokeObjectURLSpy).toHaveBeenCalledWith('blob:perf-200')

    createObjectURLSpy.mockRestore()
    revokeObjectURLSpy.mockRestore()
    clickSpy.mockRestore()
    wrapper.unmount()
  })

  it('shows a creation guide instead of a disabled parameter form when zero scenarios exist', async () => {
    testList.mockResolvedValueOnce([])

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.tests).toHaveLength(0)
    expect(wrapper.find('.empty-scenarios-guide').exists()).toBe(true)
    expect(wrapper.find('.launch-form').exists()).toBe(false)
    wrapper.unmount()
  })

  it('selects a performance test requested by route query test_id before syncRoute clears it', async () => {
    reactiveRouteQuery.test_id = '102'
    testList.mockResolvedValueOnce([testItem, { ...testItem, id: 102, name: '下单压测' }])

    const wrapper = mountWorkbench()
    await flushPromises()

    expect((wrapper.vm as any).selectedTestId).toBe(102)
    expect(routerReplace).toHaveBeenCalledWith({ query: { project_id: '1' } })
    wrapper.unmount()
  })

  it('displays em-dash for pass rate when completed runs is 0, 0% when all failed, and actual percentage otherwise', async () => {
    runList.mockResolvedValueOnce([{ ...runItem, id: 201, status: 'running' }])
    const emptyWrapper = mountWorkbench()
    await flushPromises()
    expect(emptyWrapper.find('[data-test="perf-pass-rate-signal"] strong').text()).toBe('—')
    emptyWrapper.unmount()

    runList.mockResolvedValueOnce([
      { ...runItem, id: 202, status: 'failed' },
      { ...runItem, id: 203, status: 'cancelled' },
    ])
    const failedWrapper = mountWorkbench()
    await flushPromises()
    expect(failedWrapper.find('[data-test="perf-pass-rate-signal"] strong').text()).toBe('0%')
    failedWrapper.unmount()

    runList.mockResolvedValueOnce([
      { ...runItem, id: 204, status: 'success' },
      { ...runItem, id: 205, status: 'failed' },
    ])
    const partialWrapper = mountWorkbench()
    await flushPromises()
    expect(partialWrapper.find('[data-test="perf-pass-rate-signal"] strong').text()).toBe('50%')
    partialWrapper.unmount()
  })
})
