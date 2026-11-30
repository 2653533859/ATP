import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RunDetail from './RunDetail.vue'

const { createRunWebSocket, defectCreateFromRun, messageError, routerBack, runExportHtml, runExportJunit, runGet, runStop, tracingGetConfig } = vi.hoisted(() => ({
  createRunWebSocket: vi.fn(),
  defectCreateFromRun: vi.fn(),
  messageError: vi.fn(),
  routerBack: vi.fn(),
  runExportHtml: vi.fn(),
  runExportJunit: vi.fn(),
  runGet: vi.fn(),
  runStop: vi.fn(),
  tracingGetConfig: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { runId: '42' } }),
  useRouter: () => ({ back: routerBack }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ Empty: { PRESENTED_IMAGE_SIMPLE: 'empty' }, message: { error: messageError, success: vi.fn() } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: 'engineer' }, fetchMe: vi.fn() }) }))
vi.mock('@/utils/websocket', () => ({ createRunWebSocket }))
vi.mock('@/api', () => ({
  aiHealingExampleApi: { createFromStep: vi.fn() },
  aiHealingPatchApi: { apply: vi.fn(), preview: vi.fn() },
  bugTrackerApi: { createBug: vi.fn(), list: vi.fn().mockResolvedValue([]), linkBug: vi.fn(), refreshStatus: vi.fn() },
  caseApi: { get: vi.fn().mockResolvedValue(null) },
  defectApi: { createFromRun: defectCreateFromRun, list: vi.fn().mockResolvedValue({ items: [], total: 0 }) },
  projectApi: { list: vi.fn().mockResolvedValue([{ id: 1, name: 'Demo', current_user_role: 'editor' }]), getModules: vi.fn().mockResolvedValue([]) },
  runApi: { exportHtml: runExportHtml, exportPdf: vi.fn(), exportJunit: runExportJunit, get: runGet, stop: runStop, generateGif: vi.fn() },
  tracingApi: { getConfig: tracingGetConfig, getTrace: vi.fn() },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

type TestWsMessage = { type: string; status?: string; duration_ms?: number }
let wsMessageHandler: ((message: TestWsMessage) => void) | null = null

function mountRunDetail() {
  return mount(RunDetail, {
    global: {
      stubs: {
        A: passthrough('A'),
        AButton: defineComponent({ name: 'AButton', emits: ['click'], setup: (_p, { slots, emit }) => () => h('button', { onClick: () => emit('click') }, slots.default?.()) }),
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADescriptions: passthrough('ADescriptions'),
        ADescriptionsItem: passthrough('ADescriptionsItem'),
        AEmpty: passthrough('AEmpty'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AImage: passthrough('AImage'),
        AInput: passthrough('AInput'),
        AModal: passthrough('AModal'),
        APopconfirm: defineComponent({ name: 'APopconfirm', emits: ['confirm'], setup: (_p, { slots, emit }) => () => h('div', { 'data-test': 'popconfirm', onClick: () => emit('confirm') }, slots.default?.()) }),
        APageHeader: defineComponent({ name: 'APageHeader', emits: ['back'], setup: (_p, { slots, emit }) => () => h('header', [h('button', { 'data-test': 'back', onClick: () => emit('back') }, 'back'), slots.extra?.(), slots.default?.()]) }),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        AStep: passthrough('AStep'),
        ASteps: passthrough('ASteps'),
        ATable: passthrough('ATable'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        BugOutlined: true,
        BulbOutlined: true,
        CameraOutlined: true,
        FilePdfOutlined: true,
        FileTextOutlined: true,
        LinkOutlined: true,
        LoadingOutlined: true,
        VideoCameraOutlined: true,
        WarningOutlined: true,
        StopOutlined: true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  wsMessageHandler = null
  tracingGetConfig.mockResolvedValue({ jaeger_ui_url: 'http://jaeger' })
  runGet.mockResolvedValue({
    id: 42,
    case_id: 100,
    status: 'failed',
    trace_id: 'trace-1',
    environment: 'staging',
    duration_ms: 123,
    created_at: '2026-07-11T01:00:00Z',
    error_message: 'assertion failed',
    result_summary: {},
    steps: [{ step_index: 0, name: 'assert text', status: 'failed', error_message: 'missing text', screenshot_url: 'https://minio/1.png' }],
  })
  runExportHtml.mockResolvedValue(new Blob(['html']))
  runExportJunit.mockResolvedValue(new Blob(['junit']))
  createRunWebSocket.mockImplementation((_runId: number, onMessage: (message: TestWsMessage) => void) => {
    wsMessageHandler = onMessage
    return { close: vi.fn() }
  })
})

describe('RunDetail mount', () => {
  it('offers stop for a running Android low-code run and reflects the new status', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      case_type: 'android',
      status: 'running',
      created_at: '2026-11-06T01:00:00Z',
      result_summary: {},
      steps: [],
    })
    runStop.mockResolvedValueOnce({ id: 42, status: 'cancelled' })
    const wrapper = mountRunDetail()
    await flushPromises()

    const stop = wrapper.find('[data-testid="run-stop"]')
    expect(stop.exists()).toBe(true)
    await wrapper.find('[data-test="popconfirm"]').trigger('click')
    await flushPromises()

    expect(runStop).toHaveBeenCalledWith(42)
    expect(wrapper.find('[data-testid="run-stop"]').exists()).toBe(false)
  })

  it('hides stop for finished runs and unsupported case types', async () => {
    const wrapper = mountRunDetail()
    await flushPromises()
    expect(wrapper.find('[data-testid="run-stop"]').exists()).toBe(false)

    runGet.mockResolvedValueOnce({ id: 42, case_id: 1, case_type: 'api', status: 'running', created_at: '', result_summary: {}, steps: [] })
    const apiWrapper = mountRunDetail()
    await flushPromises()
    expect(apiWrapper.find('[data-testid="run-stop"]').exists()).toBe(false)
  })

  it('loads tracing config and run detail on mount', async () => {
    const wrapper = mountRunDetail()
    await flushPromises()

    expect(tracingGetConfig).toHaveBeenCalledOnce()
    expect(runGet).toHaveBeenCalledWith(42)
    expect(wrapper.text()).toContain('42')
    expect(wrapper.text()).toContain('assertion failed')
  })

  it('uses router back from page header', async () => {
    const wrapper = mountRunDetail()
    await flushPromises()

    await wrapper.find('[data-test="back"]').trigger('click')

    expect(routerBack).toHaveBeenCalledOnce()
  })

  it('exposes JUnit XML export from the run detail', async () => {
    const wrapper = mountRunDetail()
    await flushPromises()

    const junitButton = wrapper.findAll('button').find((button) => button.text().includes('run.export_junit'))
    expect(junitButton).toBeDefined()
    await junitButton!.trigger('click')
    await flushPromises()

    expect(runExportJunit).toHaveBeenCalledWith(42)
  })

  it('renders Android device matrix child results', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'failed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 321,
      created_at: '2026-07-11T01:00:00Z',
      error_message: 'one device failed',
      result_summary: {
        device_matrix_total: 2,
        device_matrix_passed: 1,
        device_matrix_failed: 1,
        device_matrix_error: 0,
        device_matrix_results: [
          { run_id: 43, index: 0, serial: 'emu-1', status: 'passed', duration_ms: 120, error: null },
          { run_id: 44, index: 1, serial: 'emu-2', status: 'failed', duration_ms: 200, error: 'assertion failed' },
        ],
      },
      steps: [],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.text()).toContain('emu-1')
    expect(wrapper.text()).toContain('emu-2')
    expect(wrapper.text()).toContain('assertion failed')
    expect(wrapper.text()).toContain('run.device_matrix.total')
  })

  it('renders an Android screen recording stored in android artifacts', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 321,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {
        android_artifacts: {
          screen_recording: 'https://minio/android-artifacts/runs/42/screen-recording.mp4',
        },
      },
      steps: [],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.find('video').attributes('src')).toBe('https://minio/android-artifacts/runs/42/screen-recording.mp4')
  })

  it('shows an Android recording warning when the device cannot produce a video', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 321,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {
        android_artifacts: { screen_recording_error: '设备未生成可上传的录屏文件' },
      },
      steps: [],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.find('[role="alert"]').text()).toContain('设备未生成可上传的录屏文件')
  })

  it('refreshes Android artifacts when a live run completes', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'running',
      trace_id: null,
      environment: 'staging',
      duration_ms: null,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {},
      steps: [],
    })
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 321,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {
        android_artifacts: {
          screen_recording: 'https://minio/android-artifacts/runs/42/screen-recording.mp4',
        },
      },
      steps: [],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    wsMessageHandler?.({ type: 'completed', status: 'passed', duration_ms: 321 })
    await flushPromises()

    expect(wrapper.find('video').attributes('src')).toBe('https://minio/android-artifacts/runs/42/screen-recording.mp4')
  })

  it('renders an animated GIF recording when available in result_summary', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 120,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {
        gif_url: 'https://minio/gifs/runs/42/recording.gif',
      },
      steps: [
        { step_index: 0, name: '打开页面', status: 'passed', screenshot_url: 'http://test/step_0.png' },
      ],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    const img = wrapper.find('img.gif-player-img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('src')).toBe('https://minio/gifs/runs/42/recording.gif')
  })

  it('hides resume-recording on script-mode Web steps and previews visual diff_url when present', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      case_type: 'web',
      status: 'failed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 210,
      created_at: '2026-07-11T01:00:00Z',
      error_message: 'mismatch',
      result_summary: {},
      steps: [
        {
          step_index: 0,
          name: 'test_script_case',
          status: 'failed',
          request_data: null,
          response_data: { diff_url: 'http://127.0.0.1:29000/atp/visual-diffs/runs/42/step_0.png' },
        },
      ],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.find('.repair-record-btn').exists()).toBe(false)
    expect(wrapper.html()).toContain('/api/v1/storage/media/visual-diffs/runs/42/step_0.png')
  })

  it('submits valid backend DefectPriority and DefectSeverity values when creating an internal defect', async () => {
    defectCreateFromRun.mockResolvedValueOnce({ defect: { id: 9, title: 'Defect' }, created: true, duplicate_of: null })
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      case_type: 'api',
      status: 'failed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 150,
      created_at: '2026-11-26T06:50:00Z',
      error_message: 'HTTP 500',
      result_summary: {},
      steps: [{ step_index: 0, name: 'Step 1', status: 'failed', error_message: 'timeout' }],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      defectForm: { severity: string; priority: string; title: string; description: string }
      openInternalDefect: () => void
      handleDefectSubmit: () => Promise<void>
    }
    vm.openInternalDefect()
    expect(vm.defectForm.severity).toBe('major')
    expect(vm.defectForm.priority).toBe('P1')
    expect(vm.defectForm.description).toContain('步骤 1 (Step 1)')
    expect(vm.defectForm.description).not.toContain('步骤 0')

    await vm.handleDefectSubmit()
    expect(defectCreateFromRun).toHaveBeenCalledWith('case', 42, expect.objectContaining({
      severity: 'major',
      priority: 'P1',
    }))
    wrapper.unmount()
  })

  it('calls aiHealingExampleApi.createFromStep when promoting an adopted step', async () => {
    const apiMod = await import('@/api')
    vi.mocked(apiMod.aiHealingExampleApi.createFromStep).mockResolvedValue({ id: 7 } as any)
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      case_type: 'api',
      status: 'failed',
      trace_id: null,
      environment: 'staging',
      duration_ms: 150,
      created_at: '2026-11-26T06:50:00Z',
      result_summary: {},
      steps: [{ id: 88, step_index: 0, name: 'Step 1', status: 'failed', healing_status: 'done', healing_feedback: 'adopted', healing_suggestion: 'check url' }],
    })
    const wrapper = mountRunDetail()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.promoteStepToHealingExample({ id: 88 })
    expect(apiMod.aiHealingExampleApi.createFromStep).not.toHaveBeenCalled() // mock user is engineer, requires admin
    wrapper.unmount()
  })

  it('loads distributed trace details in the trace drawer', async () => {
    const apiMod = await import('@/api')
    vi.mocked(apiMod.tracingApi.getTrace).mockResolvedValue({
      trace_id: 'trace-1',
      total_runs: 1,
      case_runs: [{ id: 42, case_id: 100, status: 'passed', duration_ms: 120 }],
      suite_runs: [],
      plan_runs: [],
      distributed_trace: {
        trace_id: 'trace-1',
        root_service: 'atp-backend',
        total_duration_ms: 120,
        span_count: 2,
        service_count: 2,
        services: ['atp-backend', 'auth-service'],
        has_errors: false,
        spans: [
          {
            span_id: 'sp-1',
            service_name: 'atp-backend',
            operation_name: 'POST /runs',
            duration_ms: 120,
            start_time_offset_ms: 0,
            has_error: false,
            children: [
              {
                span_id: 'sp-2',
                parent_span_id: 'sp-1',
                service_name: 'auth-service',
                operation_name: 'POST /oauth/token',
                duration_ms: 35,
                start_time_offset_ms: 20,
                has_error: false,
                children: [],
              },
            ],
          },
        ],
        anomaly_cluster: null,
      },
    } as any)

    const wrapper = mountRunDetail()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.openTraceDrawer()
    await flushPromises()
    expect(apiMod.tracingApi.getTrace).toHaveBeenCalledWith('trace-1')
    expect(vm.traceDrawerOpen).toBe(true)
    expect(vm.traceDetail.total_runs).toBe(1)
    expect(vm.flattenedTraceSpans).toHaveLength(2)
    expect(vm.flattenedTraceSpans[1]).toMatchObject({ depth: 1, span: { span_id: 'sp-2', service_name: 'auth-service' } })
    wrapper.unmount()
  })

  it('links internal defects to their detail query instead of create-from-run form', async () => {
    const apiMod = await import('@/api')
    runGet.mockResolvedValueOnce({
      id: 273,
      project_id: 111,
      case_id: 100,
      status: 'failed',
      created_at: '2026-11-27T07:11:29Z',
      result_summary: {},
      steps: [],
    })
    vi.mocked(apiMod.defectApi.list).mockResolvedValueOnce({
      items: [{ id: 7, project_id: 111, title: 'Sample defect', run_links: [{ id: 1, run_type: 'case', run_id: 273 }] }],
      total: 1,
    } as any)

    const routerLinkStub = defineComponent({
      name: 'RouterLink',
      props: ['to'],
      setup(props, { slots }) {
        return () => h('a', { 'data-to': JSON.stringify(props.to) }, slots.default?.())
      },
    })

    const wrapper = mount(RunDetail, {
      global: {
        stubs: {
          A: passthrough('A'),
          RouterLink: routerLinkStub,
          AButton: passthrough('AButton'),
          ADescriptions: passthrough('ADescriptions'),
          ADescriptionsItem: passthrough('ADescriptionsItem'),
          ASpace: passthrough('ASpace'),
          ASpin: passthrough('ASpin'),
          ATag: passthrough('ATag'),
          APageHeader: passthrough('APageHeader'),
          APopconfirm: passthrough('APopconfirm'),
          ARow: passthrough('ARow'),
          ACol: passthrough('ACol'),
          AEmpty: passthrough('AEmpty'),
          AModal: passthrough('AModal'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          AInput: passthrough('AInput'),
          ATextarea: passthrough('ATextarea'),
          ASelect: passthrough('ASelect'),
          ATable: passthrough('ATable'),
          AImage: passthrough('AImage'),
          ACard: passthrough('ACard'),
          AStep: passthrough('AStep'),
          ASteps: passthrough('ASteps'),
          BugOutlined: true,
          BulbOutlined: true,
          CameraOutlined: true,
          FilePdfOutlined: true,
          FileTextOutlined: true,
          LinkOutlined: true,
          LoadingOutlined: true,
          VideoCameraOutlined: true,
          WarningOutlined: true,
          StopOutlined: true,
        },
      },
    })
    await flushPromises()

    const link = wrapper.findAll('a[data-to]').find((el) => el.text().includes('#7'))
    expect(link).toBeTruthy()
    expect(JSON.parse(link!.attributes('data-to')!)).toEqual({
      name: 'bugs',
      query: { project_id: '111', defect_id: '7' },
    })
    wrapper.unmount()
  })

  it('renders an empty error state when loading a deleted or missing run fails', async () => {
    runGet.mockRejectedValueOnce({ response: { data: { detail: 'Run not found' } } })

    const emptyStub = defineComponent({
      name: 'AEmpty',
      props: ['description'],
      setup(props) {
        return () => h('div', { 'data-test': 'empty-state' }, props.description)
      },
    })

    const wrapper = mount(RunDetail, {
      global: {
        stubs: {
          ...Object.fromEntries([
            'A', 'AButton', 'ACard', 'ACol', 'ADescriptions', 'ADescriptionsItem',
            'AForm', 'AFormItem', 'AImage', 'AInput', 'AModal', 'APopconfirm',
            'APageHeader', 'ARow', 'ASelect', 'ASpace', 'ASpin', 'AStep', 'ASteps',
            'ATable', 'ATag', 'ATextarea',
          ].map((name) => [name, passthrough(name)])),
          AEmpty: emptyStub,
          BugOutlined: true,
          BulbOutlined: true,
          CameraOutlined: true,
          FilePdfOutlined: true,
          FileTextOutlined: true,
          LinkOutlined: true,
          LoadingOutlined: true,
          VideoCameraOutlined: true,
          WarningOutlined: true,
          StopOutlined: true,
        },
      },
    })
    await flushPromises()

    const errEmpty = wrapper.find('[data-test="run-load-error"]')
    expect(errEmpty.exists()).toBe(true)
    expect(errEmpty.text()).toBe('Run not found')
    wrapper.unmount()
  })
})
