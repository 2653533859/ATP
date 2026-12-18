import { defineComponent, h, reactive } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { Statistic } from 'ant-design-vue'
import PerformanceCenterView from './PerformanceCenterView.vue'
import PerformanceTestEditorDrawer from './components/PerformanceTestEditorDrawer.vue'

const {
  projectList,
  environmentList,
  datasetList,
  executorList,
  testList,
  runList,
  trend,
  triggerRun,
  testCreate,
  testDelete,
  runDelete,
  listScripts,
  deleteScript,
  nodeList,
  nodeCreate,
  nodeUpdate,
  nodeDelete,
  defectList,
  defectCreate,
  getMetrics,
  routeQuery,
  routerPush,
  routerReplace,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  environmentList: vi.fn(),
  datasetList: vi.fn(),
  executorList: vi.fn(),
  testList: vi.fn(),
  runList: vi.fn(),
  trend: vi.fn(),
  triggerRun: vi.fn(),
  testCreate: vi.fn(),
  testDelete: vi.fn(),
  runDelete: vi.fn(),
  listScripts: vi.fn().mockResolvedValue([]),
  deleteScript: vi.fn(),
  nodeList: vi.fn(),
  nodeCreate: vi.fn(),
  nodeUpdate: vi.fn(),
  nodeDelete: vi.fn(),
  defectList: vi.fn(),
  defectCreate: vi.fn(),
  getMetrics: vi.fn(),
  routeQuery: {} as Record<string, string>,
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  environmentApi: { list: environmentList },
  datasetApi: { list: datasetList },
  performanceApi: {
    listExecutors: executorList,
    listNodes: nodeList,
    listTests: testList,
    listRuns: runList,
    listScripts,
    deleteScript,
    getTrend: trend,
    triggerRun,
    createTest: testCreate,
    deleteTest: testDelete,
    deleteRun: runDelete,
    createNode: nodeCreate,
    updateNode: nodeUpdate,
    deleteNode: nodeDelete,
    getMetrics,
    getBaselineComparison: vi.fn(),
  },
  defectApi: {
    list: defectList,
    createFromRun: defectCreate,
  },
}))

const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => key,
  }),
}))

vi.mock('ant-design-vue', async () => {
  const actual = await vi.importActual<typeof import('ant-design-vue')>('ant-design-vue')
  return {
    ...actual,
    message: {
      error: messageError,
      success: messageSuccess,
      warning: messageWarning,
    },
  }
})

vi.mock('vue-echarts', () => ({
  default: defineComponent({
    setup: (_props, { slots }) => () => h('div', slots.default?.()),
  }),
}))

vi.mock('@/utils/chartTheme', () => ({
  useChartTheme: () => ({ chartTheme: 'atp-light' }),
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', [slots.default?.(), slots.footer?.()]),
})

function mountPage() {
  return mount(PerformanceCenterView, {
    global: {
      stubs: Object.fromEntries([
        'ABadge', 'AAlert', 'AButton', 'ACard', 'ACol', 'ADrawer', 'AEmpty', 'AForm', 'AFormItem',
        'AInput', 'AInputNumber', 'AModal', 'APopconfirm', 'AProgress', 'ARadioButton', 'ARadioGroup',
        'ARow', 'ASelect', 'ASpace', 'ASpaceCompact', 'ASpin', 'AStatistic', 'ASwitch', 'ATable', 'ATag',
        'ATextarea', 'ATooltip', 'AUpload', 'ADescriptions', 'ADescriptionsItem', 'KvEditor',
      ].map((name) => [name, passthrough])),
    },
  })
}

describe('PerformanceCenterView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    delete reactiveRouteQuery.project_id
    projectList.mockResolvedValue([{ id: 1, name: 'Demo', owner_id: 1 }])
    environmentList.mockResolvedValue([])
    datasetList.mockResolvedValue([])
    executorList.mockResolvedValue([
      {
        name: 'k6', label: 'k6', ready: true, script_extensions: ['.js'],
        supports_visual: true, supports_dataset: true, supports_http: true, supports_grpc: false, description: 'k6',
      },
      {
        name: 'jmeter', label: 'JMeter', ready: true, script_extensions: ['.jmx'],
        supports_visual: false, supports_dataset: false, supports_http: true, supports_grpc: false, description: 'JMeter',
      },
    ])
    testList.mockResolvedValue([])
    runList.mockResolvedValue([])
    trend.mockResolvedValue({
      project_id: 1,
      days: 30,
      from_at: '2026-07-26T00:00:00Z',
      to_at: '2026-08-24T12:00:00Z',
      run_count: 0,
      success_count: 0,
      failed_count: 0,
      cancelled_count: 0,
      active_count: 0,
      other_count: 0,
      avg_rps: null,
      avg_p95_ms: null,
      avg_p99_ms: null,
      avg_error_rate: null,
      max_p95_ms: null,
      points: [],
    })
    triggerRun.mockResolvedValue({ id: 10 })
    testCreate.mockResolvedValue({ id: 2 })
    nodeList.mockResolvedValue([])
    nodeCreate.mockResolvedValue({ id: 1 })
    nodeUpdate.mockResolvedValue({ id: 1 })
    nodeDelete.mockResolvedValue(undefined)
    defectList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
    defectCreate.mockResolvedValue({ created: true, duplicate_of: null, defect: { id: 11, title: 'Load failure' } })
    getMetrics.mockResolvedValue([])
  })

  it('accepts JMeter when switching the performance executor', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.handleExecutorChange('jmeter')

    expect(vm.testForm.executor).toBe('jmeter')
    expect(vm.testForm.mode).toBe('script')
    expect(vm.selectedExecutor.name).toBe('jmeter')
    expect(vm.scriptAccept).toBe('.jmx')
    wrapper.unmount()
  })

  it('populates the gRPC options template when switching executor via the editor drawer', async () => {
    executorList.mockResolvedValueOnce([
      {
        name: 'k6', label: 'k6', ready: true, script_extensions: ['.js'],
        supports_visual: true, supports_dataset: true, supports_http: true, supports_grpc: false, description: 'k6',
      },
      {
        name: 'grpc', label: 'gRPC', ready: true, script_extensions: ['.proto'],
        supports_visual: false, supports_dataset: false, supports_http: false, supports_grpc: true, description: 'gRPC',
      },
    ])
    const selectStub = defineComponent({
      emits: ['change', 'update:value'],
      setup: (_props, { emit, slots }) => () => h('div', [
        h('button', {
          'data-test': 'select-grpc',
          onClick: () => {
            emit('update:value', 'grpc')
            emit('change', 'grpc')
          },
        }, 'grpc'),
        slots.default?.(),
      ]),
    })
    const wrapper = mount(PerformanceCenterView, {
      global: {
        stubs: {
          ...Object.fromEntries([
            'ABadge', 'AAlert', 'AButton', 'ACard', 'ACol', 'ADrawer', 'AEmpty', 'AForm', 'AFormItem',
            'AInput', 'AInputNumber', 'AModal', 'APopconfirm', 'AProgress', 'ARadioButton', 'ARadioGroup',
            'ARow', 'ASpace', 'ASpaceCompact', 'ASpin', 'AStatistic', 'ASwitch', 'ATable', 'ATag',
            'ATextarea', 'ATooltip', 'AUpload', 'ADescriptions', 'ADescriptionsItem', 'KvEditor',
          ].map((name) => [name, passthrough])),
          ASelect: selectStub,
        },
      },
    })
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openCreate()
    await flushPromises()

    const drawer = wrapper.findComponent(PerformanceTestEditorDrawer)
    expect(drawer.exists()).toBe(true)
    await drawer.find('[data-test="select-grpc"]').trigger('click')
    await flushPromises()

    expect(vm.testForm.executor).toBe('grpc')
    expect(vm.testForm.mode).toBe('script')
    expect(JSON.parse(vm.testForm.defaultOptionsText)).toMatchObject({
      target: 'localhost:50051',
      service: 'package.Service',
      method: 'Method',
    })
    wrapper.unmount()
  })

  it('honors the project query when opened from a project-scoped workbench', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: 'Demo', owner_id: 1 },
      { id: 2, name: 'Second', owner_id: 1 },
    ])
    window.history.replaceState({}, '', '/system/performance?project_id=2')

    const wrapper = mountPage()
    await flushPromises()

    expect(testList).toHaveBeenCalledWith(2)
    expect(runList).toHaveBeenCalledWith(2)
    window.history.replaceState({}, '', '/')
    wrapper.unmount()
  })

  it('loads a bounded server-side trend instead of deriving it from the run list', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(trend).toHaveBeenCalledWith(1, 30)
    const vm = wrapper.vm as any
    vm.trendDays = 7
    await vm.loadTrend()

    expect(trend).toHaveBeenLastCalledWith(1, 7)
    wrapper.unmount()
  })

  it('creates an internal defect from a failed performance run and exposes the run filter', async () => {
    const failedRun = {
      id: 10,
      performance_test_id: 2,
      project_id: 1,
      status: 'failed',
      summary: { rps: 1, p95_ms: 200, p99_ms: 300, error_rate: 0.5 },
      options_snapshot: {},
      progress_percent: 100,
      created_at: '2026-08-25T10:00:00Z',
      updated_at: '2026-08-25T10:01:00Z',
    }
    runList.mockResolvedValue([failedRun])
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    await vm.openRunDetail(failedRun)
    expect(defectList).toHaveBeenCalledWith({ run_type: 'performance', run_id: 10, page: 1, page_size: 20 })
    expect(vm.canCreateInternalDefect(failedRun)).toBe(true)

    await vm.createInternalDefect()
    expect(defectCreate).toHaveBeenCalledWith('performance', 10)
    expect(messageSuccess).toHaveBeenCalledWith('performance.msg.defect_created')
    vm.openInternalDefects()
    expect(routerPush).toHaveBeenCalledWith({
      name: 'bugs',
      query: { project_id: '1', run_type: 'performance', run_id: '10', view: 'linked' },
    })
    wrapper.unmount()
  })

  it('does not expose defect creation for a successful performance run', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.canCreateInternalDefect({ status: 'success' })).toBe(false)
    expect(vm.canCreateInternalDefect({ status: 'running' })).toBe(false)
    wrapper.unmount()
  })

  it('ignores a stale trend response after the project changes', async () => {
    let resolveFirst: ((value: unknown) => void) | undefined
    let resolveSecond: ((value: unknown) => void) | undefined
    const payload = (projectId: number) => ({
      project_id: projectId,
      days: 30,
      from_at: '',
      to_at: '',
      run_count: 0,
      success_count: 0,
      failed_count: 0,
      cancelled_count: 0,
      active_count: 0,
      other_count: 0,
      avg_rps: null,
      avg_p95_ms: null,
      avg_p99_ms: null,
      avg_error_rate: null,
      max_p95_ms: null,
      points: [],
    })
    trend.mockReset()
    trend
      .mockReturnValueOnce(new Promise((resolve) => { resolveFirst = resolve }))
      .mockReturnValueOnce(new Promise((resolve) => { resolveSecond = resolve }))

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(trend).toHaveBeenCalledWith(1, 30)

    vm.projectId = 2
    const latestLoad = vm.loadTrend()
    resolveFirst?.(payload(1))
    await flushPromises()
    expect(vm.trend).toBeNull()

    resolveSecond?.(payload(2))
    await latestLoad
    expect(vm.trend.project_id).toBe(2)
    wrapper.unmount()
  })

  it('saves Prometheus target metrics together with the performance definition', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openCreate()
    vm.testForm.mode = 'script'
    vm.testForm.executor = 'locust'
    vm.testForm.name = 'Prometheus smoke'
    vm.testForm.script_object_name = 'performance/scripts/prometheus-smoke.py'
    vm.testForm.targetMetrics.enabled = true
    vm.testForm.targetMetrics.prometheus_url = 'http://127.0.0.1:9090'
    vm.testForm.targetMetrics.queries = [
      { name: 'backend_up', query: 'up{job="atp-backend"}' },
      { name: 'request_count', query: 'sum(http_requests_total)' },
    ]

    await vm.saveTest()

    expect(testCreate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 1,
      name: 'Prometheus smoke',
      default_options: expect.objectContaining({
        target_metrics: {
          prometheus_url: 'http://127.0.0.1:9090',
          timeout_seconds: 2,
          queries: {
            backend_up: 'up{job="atp-backend"}',
            request_count: 'sum(http_requests_total)',
          },
        },
      }),
    }))
    wrapper.unmount()
  })

  it('rejects an unsafe Prometheus URL before saving', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openCreate()
    vm.testForm.mode = 'script'
    vm.testForm.executor = 'locust'
    vm.testForm.name = 'Invalid Prometheus'
    vm.testForm.script_object_name = 'performance/scripts/invalid.py'
    vm.testForm.targetMetrics.enabled = true
    vm.testForm.targetMetrics.prometheus_url = 'file:///tmp/prometheus'
    vm.testForm.targetMetrics.queries = [{ name: 'up', query: 'up' }]

    await vm.saveTest()

    expect(testCreate).not.toHaveBeenCalled()
    expect(messageWarning).toHaveBeenCalledWith('performance.msg.prometheus_url_invalid')
    wrapper.unmount()
  })

  it('registers a node with executor capabilities, limits, and an egress allowlist', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openNodeCreate()
    vm.nodeForm.node_id = 'perf-win-01'
    vm.nodeForm.name = 'Windows load node'
    vm.nodeForm.queue_name = 'performance-win'
    vm.nodeForm.executors = ['k6', 'jmeter']
    vm.nodeForm.max_vus = 100
    vm.nodeForm.max_concurrency = 2
    vm.nodeForm.egress_allowlist = 'api.example.com\n api.example.com, metrics.example.com '

    await vm.saveNode()

    expect(nodeCreate).toHaveBeenCalledWith({
      node_id: 'perf-win-01',
      name: 'Windows load node',
      queue_name: 'performance-win',
      enabled: true,
      capabilities: { executors: ['k6', 'jmeter'] },
      max_vus: 100,
      max_concurrency: 2,
      egress_allowlist: ['api.example.com', 'metrics.example.com'],
    })
    expect(messageSuccess).toHaveBeenCalledWith('performance.msg.node_create_success')
    expect(vm.nodeEditorOpen).toBe(false)
    wrapper.unmount()
  })

  it('shows the node diagnostic when a worker queue does not match', async () => {
    nodeList.mockResolvedValue([{
      id: 1,
      node_id: 'perf-win-01',
      name: 'Windows load node',
      queue_name: 'performance.worker-a',
      status: 'offline',
      enabled: true,
      labels: { managed_by: 'worker_env' },
      capabilities: { executors: ['k6'] },
      max_vus: 100,
      max_concurrency: 2,
      egress_allowlist: [],
      last_heartbeat_at: '2026-08-12T08:00:00Z',
      last_error: 'Worker 队列与节点配置不一致',
      created_at: '2026-08-12T08:00:00Z',
      updated_at: '2026-08-12T08:00:00Z',
    }])

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.node-error').text()).toContain('Worker 队列与节点配置不一致')
    wrapper.unmount()
  })

  it('disables nodes that do not support the selected executor before submission', async () => {
    nodeList.mockResolvedValue([
      {
        id: 1,
        node_id: 'k6-node',
        name: 'k6 node',
        queue_name: 'performance.k6',
        status: 'online',
        enabled: true,
        labels: {},
        capabilities: { executors: ['k6'] },
        max_vus: null,
        max_concurrency: null,
        egress_allowlist: [],
        last_heartbeat_at: '2026-08-12T08:00:00Z',
        last_error: null,
        created_at: '2026-08-12T08:00:00Z',
        updated_at: '2026-08-12T08:00:00Z',
      },
      {
        id: 2,
        node_id: 'jmeter-node',
        name: 'JMeter node',
        queue_name: 'performance.jmeter',
        status: 'online',
        enabled: true,
        labels: {},
        capabilities: { executors: ['jmeter'] },
        max_vus: null,
        max_concurrency: null,
        egress_allowlist: [],
        last_heartbeat_at: '2026-08-12T08:00:00Z',
        last_error: null,
        created_at: '2026-08-12T08:00:00Z',
        updated_at: '2026-08-12T08:00:00Z',
      },
    ])

    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openRun({ id: 3, executor: 'jmeter' })

    expect(vm.runNodeOptions).toEqual([
      expect.objectContaining({ value: 1, disabled: true }),
      expect.objectContaining({ value: 2, disabled: false }),
    ])
    expect(vm.runNodeOptions[0].label).toContain('performance.node_executor_unavailable')
    wrapper.unmount()
  })

  it('sends a stable idempotency key for a manual run submission', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openRun({ id: 3 })
    await vm.triggerRun()

    expect(triggerRun).toHaveBeenCalledWith(3, expect.objectContaining({
      idempotency_key: expect.any(String),
    }))
    expect(vm.runForm.idempotency_key).toBeTruthy()
    wrapper.unmount()
  })

  it('surfaces backend run validation details', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.openRun({ id: 3 })
    triggerRun.mockRejectedValueOnce('性能节点容量不足')

    await vm.triggerRun()

    expect(messageError).toHaveBeenCalledWith('性能节点容量不足')
    wrapper.unmount()
  })

  it('renders save action button in the test editor drawer footer and submits saveTest', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      editorOpen: boolean
      testForm: { name: string; mode: string; executor: string; script_object_name: string }
    }
    vm.editorOpen = true
    vm.testForm.name = '压测场景 A'
    vm.testForm.mode = 'script'
    vm.testForm.executor = 'k6'
    vm.testForm.script_object_name = 'scripts/demo.js'
    testCreate.mockResolvedValueOnce({ id: 99, name: '压测场景 A' })
    await flushPromises()

    const saveBtn = wrapper.find('[data-test="performance-save-btn"]')
    expect(saveBtn.exists()).toBe(true)
    await saveBtn.trigger('click')
    await flushPromises()

    expect(testCreate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 1,
      name: '压测场景 A',
      script_object_name: 'scripts/demo.js',
    }))
    wrapper.unmount()
  })

  it('supports deleting tests, runs, and managing uploaded scripts', async () => {
    listScripts.mockResolvedValue([{ object_name: 'performance/scripts/smoke.js', filename: 'smoke.js', size: 512, last_modified: '2026-11-26T00:00:00Z' }])
    testDelete.mockResolvedValue(undefined)
    runDelete.mockResolvedValue(undefined)
    deleteScript.mockResolvedValue(undefined)
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as any
    await vm.openScriptManager()
    expect(listScripts).toHaveBeenCalledWith(1)
    expect(vm.scripts).toHaveLength(1)

    await vm.deleteUploadedScript('performance/scripts/smoke.js')
    expect(deleteScript).toHaveBeenCalledWith(1, 'performance/scripts/smoke.js')

    await vm.deleteTest({ id: 3 })
    expect(testDelete).toHaveBeenCalledWith(3)

    await vm.deleteRun({ id: 9, status: 'success' })
    expect(runDelete).toHaveBeenCalledWith(9)
    expect(messageSuccess).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('prevents read-only viewer role from deleting tests, runs, or scripts', async () => {
    const { createPinia, setActivePinia } = await import('pinia')
    const { useAuthStore } = await import('@/stores/auth')
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.user = { id: 99, username: 'viewer1', email: 'v@example.com', role: 'viewer', is_active: true }

    const wrapper = mount(PerformanceCenterView, {
      global: {
        plugins: [pinia],
        stubs: {
          AButton: true,
          ASelect: true,
          ASpace: true,
          ASpin: true,
          AEmpty: true,
          ATable: true,
          ATag: true,
          ATooltip: true,
          APopconfirm: true,
          AStatistic: true,
          AAlert: true,
          AModal: true,
          ADrawer: true,
          AForm: true,
          AFormItem: true,
          AInput: true,
          AInputNumber: true,
          ARadioGroup: true,
          ARadioButton: true,
          AUpload: true,
          AProgress: true,
          KvEditor: true,
          PerformanceOptionsEditor: true,
          PerformanceNodePanel: true,
          VChart: true,
        },
      },
    })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.canModify).toBe(false)
    await vm.deleteTest({ id: 3 })
    await vm.deleteRun({ id: 9, status: 'success' })
    await vm.deleteUploadedScript('scripts/demo.js')
    expect(testDelete).not.toHaveBeenCalled()
    expect(runDelete).not.toHaveBeenCalled()
    expect(deleteScript).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('renders dash instead of zero for missing run metrics and shows baseline verdict summary', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.statisticMetric(null)).toBe('-')
    expect(vm.statisticMetric(undefined)).toBe('-')
    expect(vm.statisticMetric(0)).toBe(0)
    expect(vm.statisticPercent(null)).toBe('-')
    expect(vm.statisticPercent(0)).toBe(0)

    expect(vm.baselineComparisonAlertType({ baseline_run_id: 43, run_id: 45, metrics: [], verdict: 'insufficient_data' })).toBe('warning')
    expect(vm.baselineComparisonSummary({
      baseline_run_id: 43,
      run_id: 45,
      metrics: [],
      verdict: 'insufficient_data',
      summary_verdict: '核心性能指标缺失，数据不足，无法判定是否回归',
    })).toBe('核心性能指标缺失，数据不足，无法判定是否回归')
    wrapper.unmount()
  })

  it('renders "-" instead of "-0" via real ant-design-vue Statistic when run metrics are null, and keeps zero values', async () => {
    const { createPinia, setActivePinia } = await import('pinia')
    const pinia = createPinia()
    setActivePinia(pinia)

    runList.mockResolvedValue([
      {
        id: 48,
        project_id: 1,
        performance_test_id: 13,
        status: 'success',
        progress_percent: 100,
        duration_ms: 120,
        summary: { rps: null, p95_ms: null, p99_ms: null, error_rate: null },
      },
      {
        id: 49,
        project_id: 1,
        performance_test_id: 13,
        status: 'success',
        progress_percent: 100,
        duration_ms: 200,
        summary: { rps: 0, p95_ms: 0, p99_ms: 0, error_rate: 0 },
      },
    ])

    const tableBodyRenderer = defineComponent({
      props: {
        dataSource: { type: Array, default: () => [] },
        columns: { type: Array, default: () => [] },
      },
      setup(props, { slots }) {
        return () => h(
          'div',
          { 'data-test': 'perf-runs-table' },
          (props.dataSource as any[]).map((record) =>
            h(
              'div',
              { 'data-run-id': String(record.id) },
              (props.columns as any[]).map((column) => slots.bodyCell?.({ column, record })),
            ),
          ),
        )
      },
    })

    const wrapper = mount(PerformanceCenterView, {
      global: {
        plugins: [pinia],
        stubs: {
          ...Object.fromEntries([
            'ABadge', 'AAlert', 'AButton', 'ACard', 'ACol', 'ADrawer', 'AEmpty', 'AForm', 'AFormItem',
            'AInput', 'AInputNumber', 'AModal', 'APopconfirm', 'AProgress', 'ARadioButton', 'ARadioGroup',
            'ARow', 'ASelect', 'ASpace', 'ASpaceCompact', 'ASpin', 'ASwitch', 'ATag',
            'ATextarea', 'ATooltip', 'AUpload', 'ADescriptions', 'ADescriptionsItem', 'KvEditor',
          ].map((name) => [name, passthrough])),
          ATable: tableBodyRenderer,
          AStatistic: Statistic,
        },
      },
    })
    await flushPromises()

    const rowMissing = wrapper.find('[data-run-id="48"]')
    expect(rowMissing.exists()).toBe(true)
    const missingTexts = rowMissing.findAll('.ant-statistic-content').map((el) => el.text().trim())
    expect(missingTexts).toEqual(['-', '-', '-'])
    expect(rowMissing.text()).not.toContain('-0')

    const rowZero = wrapper.find('[data-run-id="49"]')
    expect(rowZero.exists()).toBe(true)
    const zeroTexts = rowZero.findAll('.ant-statistic-content').map((el) => el.text().trim())
    expect(zeroTexts).toEqual(['0.00', '0ms', '0.00%'])

    wrapper.unmount()
  })

  it('promotes execution records above tests table and caps run comparison selection to 4 runs', async () => {
    runList.mockResolvedValue([1, 2, 3, 4, 5].map((id) => ({
      id,
      project_id: 1,
      performance_test_id: 10,
      status: 'success',
      progress_percent: 100,
      duration_ms: 1000,
      options_snapshot: {},
      summary: { rps: 10 + id, p95_ms: 100 + id * 10, p99_ms: 200, error_rate: 0 },
      created_at: '2026-08-25T10:00:00Z',
      updated_at: '2026-08-25T10:01:00Z',
    })))

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const html = wrapper.html()
    expect(html.indexOf('performance.runs_title')).toBeGreaterThan(-1)
    expect(html.indexOf('performance.runs_title')).toBeLessThan(html.lastIndexOf('records-table'))
    expect(html.indexOf('performance.runs_title')).toBeLessThan(html.indexOf('performance.trend_title'))

    vm.runRowSelection.onChange([1, 2, 3, 4, 5])
    expect(vm.selectedRunIds).toEqual([2, 3, 4, 5])
    expect(vm.compareRows).toHaveLength(4)
    wrapper.unmount()
  })

  it('guards openRunDetail against project switch and reports loadProjects errors', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    let resolveMetrics!: (val: unknown) => void
    getMetrics.mockImplementationOnce(() => new Promise((r) => { resolveMetrics = r }))

    const detailPromise = vm.openRunDetail({
      id: 77,
      project_id: 1,
      performance_test_id: 10,
      status: 'success',
      progress_percent: 100,
    })
    vm.projectId = 2
    await vm.handleProjectChange()
    resolveMetrics([])
    await detailPromise
    expect(vm.detailOpen).toBe(false)

    projectList.mockRejectedValueOnce(new Error('projects failed'))
    await vm.loadProjects()
    expect(messageError).toHaveBeenCalledWith('projects failed')
    wrapper.unmount()
  })

  it('disables horizontal scroll on empty runs table and renders explicit definitions section title', async () => {
    const scrollTracker = defineComponent({
      name: 'ATable',
      props: ['scroll', 'dataSource'],
      setup(props, { slots }) {
        return () => h('div', {
          class: 'table-scroll-probe',
          'data-has-scroll': props.scroll ? 'yes' : 'no',
        }, [slots.default?.()])
      },
    })

    const mountWithProbe = () => mount(PerformanceCenterView, {
      global: {
        stubs: {
          ...Object.fromEntries([
            'ABadge', 'AAlert', 'AButton', 'ACard', 'ACol', 'ADrawer', 'AEmpty', 'AForm', 'AFormItem',
            'AInput', 'AInputNumber', 'AModal', 'APopconfirm', 'AProgress', 'ARadioButton', 'ARadioGroup',
            'ARow', 'ASelect', 'ASpace', 'ASpaceCompact', 'ASpin', 'AStatistic', 'ASwitch', 'ATag',
            'ATextarea', 'ATooltip', 'AUpload', 'ADescriptions', 'ADescriptionsItem', 'KvEditor',
          ].map((name) => [name, passthrough])),
          ATable: scrollTracker,
        },
      },
    })

    runList.mockResolvedValueOnce([])
    const emptyWrapper = mountWithProbe()
    await flushPromises()
    const runsTableEmpty = emptyWrapper.findAll('.table-scroll-probe')[0]
    expect(runsTableEmpty.attributes('data-has-scroll')).toBe('no')
    expect(emptyWrapper.find('[data-test="perf-tests-title"]').text()).toBe('压测定义')
    emptyWrapper.unmount()

    runList.mockResolvedValueOnce([{
      id: 91,
      project_id: 1,
      performance_test_id: 10,
      status: 'success',
      progress_percent: 100,
      duration_ms: 1000,
      options_snapshot: {},
      summary: { rps: 12, p95_ms: 90, p99_ms: 140, error_rate: 0 },
      created_at: '2026-08-25T10:00:00Z',
      updated_at: '2026-08-25T10:01:00Z',
    }])
    const populatedWrapper = mountWithProbe()
    await flushPromises()
    const runsTablePopulated = populatedWrapper.findAll('.table-scroll-probe')[0]
    expect(runsTablePopulated.attributes('data-has-scroll')).toBe('yes')
    populatedWrapper.unmount()
  })

  it('reacts to top-bar route.query.project_id changes without an in-page project selector and shows empty guidance when cleared', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: 'Demo', owner_id: 1 },
      { id: 2, name: 'Second', owner_id: 1 },
    ])
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.project-select').exists()).toBe(false)
    expect(wrapper.find('[aria-label="performance.select_project"]').exists()).toBe(false)
    expect(testList).toHaveBeenCalledWith(1)

    reactiveRouteQuery.project_id = '2'
    await flushPromises()
    expect(testList).toHaveBeenCalledWith(2)
    expect(runList).toHaveBeenCalledWith(2)
    expect(trend).toHaveBeenCalledWith(2, 30)

    reactiveRouteQuery.project_id = ''
    await flushPromises()
    expect((wrapper.vm as any).projectId).toBeNull()
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    wrapper.unmount()
  })
})
