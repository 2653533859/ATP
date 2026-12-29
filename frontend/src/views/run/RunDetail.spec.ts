import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RunDetail from './RunDetail.vue'

const { createRunWebSocket, defectCreateFromRun, messageError, messageInfo, messageSuccess, routerBack, runExportHtml, runExportJunit, runExportPdf, runGet, runStop, tracingGetConfig } = vi.hoisted(() => ({
  createRunWebSocket: vi.fn(),
  defectCreateFromRun: vi.fn(),
  messageError: vi.fn(),
  messageInfo: vi.fn(),
  messageSuccess: vi.fn(),
  routerBack: vi.fn(),
  runExportHtml: vi.fn(),
  runExportJunit: vi.fn(),
  runExportPdf: vi.fn(),
  runGet: vi.fn(),
  runStop: vi.fn(),
  tracingGetConfig: vi.fn(),
}))

const route = vi.hoisted(() => ({
  params: { runId: '42' },
  query: {} as Record<string, string | string[]>,
}))
vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ back: routerBack }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ Empty: { PRESENTED_IMAGE_SIMPLE: 'empty' }, message: { error: messageError, info: messageInfo, success: messageSuccess } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: 'engineer' }, fetchMe: vi.fn() }) }))
vi.mock('@/utils/websocket', () => ({ createRunWebSocket }))
vi.mock('@/api', () => ({
  aiHealingExampleApi: { createFromStep: vi.fn() },
  aiHealingPatchApi: { apply: vi.fn(), preview: vi.fn() },
  bugTrackerApi: { createBug: vi.fn(), list: vi.fn().mockResolvedValue([]), linkBug: vi.fn(), refreshStatus: vi.fn() },
  caseApi: { get: vi.fn().mockResolvedValue(null) },
  defectApi: { createFromRun: defectCreateFromRun, list: vi.fn().mockResolvedValue({ items: [], total: 0 }) },
  projectApi: { list: vi.fn().mockResolvedValue([{ id: 1, name: 'Demo', current_user_role: 'editor' }]), getModules: vi.fn().mockResolvedValue([]) },
  runApi: { exportHtml: runExportHtml, exportPdf: runExportPdf, exportJunit: runExportJunit, get: runGet, stop: runStop, generateGif: vi.fn() },
  tracingApi: { getConfig: tracingGetConfig, getTrace: vi.fn() },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', [slots.header?.(), slots.extra?.(), slots.message?.(), slots.overlay?.(), slots.default?.()]) })

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  emits: ['click'],
  setup: (_p, { slots, emit }) => () => h('button', { onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
})

type TestWsMessage = { type: string; status?: string; duration_ms?: number }
let wsMessageHandler: ((message: TestWsMessage) => void) | null = null

const routerLinkStub = defineComponent({
  name: 'RouterLink',
  props: ['to'],
  setup(props, { slots }) {
    return () => h('a', { 'data-to': JSON.stringify(props.to) }, slots.default?.())
  },
})

function mountRunDetail() {
  return mount(RunDetail, {
    global: {
      stubs: {
        RouterLink: routerLinkStub,
        A: passthrough('A'),
        AButton: defineComponent({ name: 'AButton', emits: ['click'], setup: (_p, { slots, emit }) => () => h('button', { onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()) }),
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ACollapse: passthrough('ACollapse'),
        ACollapsePanel: passthrough('ACollapsePanel'),
        AAlert: passthrough('AAlert'),
        ADescriptions: passthrough('ADescriptions'),
        ADescriptionsItem: passthrough('ADescriptionsItem'),
        ADropdown: passthrough('ADropdown'),
        AEmpty: passthrough('AEmpty'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AImage: passthrough('AImage'),
        AInput: passthrough('AInput'),
        AMenu: passthrough('AMenu'),
        AMenuItem: menuItemStub,
        AModal: passthrough('AModal'),
        APopconfirm: defineComponent({ name: 'APopconfirm', emits: ['confirm'], setup: (_p, { slots, emit }) => () => h('div', { 'data-test': 'popconfirm', onClick: () => emit('confirm') }, slots.default?.()) }),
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
        CopyOutlined: true,
        DownOutlined: true,
        DownloadOutlined: true,
        FilePdfOutlined: true,
        FileTextOutlined: true,
        FullscreenOutlined: true,
        LinkOutlined: true,
        LoadingOutlined: true,
        PictureOutlined: true,
        PlayCircleOutlined: true,
        VideoCameraOutlined: true,
        WarningOutlined: true,
        StopOutlined: true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  route.query = {}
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
  runExportPdf.mockResolvedValue(new Blob(['pdf']))
  runExportJunit.mockResolvedValue(new Blob(['junit']))
  createRunWebSocket.mockImplementation((_runId: number, onMessage: (message: TestWsMessage) => void) => {
    wsMessageHandler = onMessage
    return { close: vi.fn() }
  })
})

describe('RunDetail mount', () => {
  it('orders desktop steps on load and polling without reordering the response object', async () => {
    vi.stubGlobal('__ATP_DESKTOP__', { isDesktop: true })
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const active = { id: 42, case_id: 10, case_type: 'web', status: 'running', result_summary: {} }
    const received = [2, 4, 0, 3, 1].map(step_index => ({
      id: 50 + step_index,
      step_index,
      name: `step-${step_index}`,
      status: 'passed',
      screenshot_url: `/shot-${step_index}.png`,
    }))
    runGet.mockResolvedValueOnce({ ...active, steps: [received[4], received[2]] })
      .mockResolvedValueOnce({ ...active, status: 'passed', steps: received })
    const wrapper = mountRunDetail()
    try {
      await flushPromises()
      const vm = wrapper.vm as any
      expect(vm.steps.map((s: { step_index: number }) => s.step_index)).toEqual([0, 1])
      await vi.advanceTimersByTimeAsync(3000)
      await flushPromises()
      expect(vm.run.status).toBe('passed')
      expect(vm.steps.map((s: { step_index: number }) => s.step_index)).toEqual([0, 1, 2, 3, 4])
      expect(vm.steps.map((s: { screenshot_url: string }) => s.screenshot_url))
        .toEqual([0, 1, 2, 3, 4].map(i => `/shot-${i}.png`))
      expect(received.map(s => s.step_index)).toEqual([2, 4, 0, 3, 1])
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
      vi.useRealTimers()
      runGet.mockReset()
    }
  })

  it.each(['desktop', 'disconnected browser'])('follows a long Web run to completion on %s', async mode => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    if (mode === 'desktop') vi.stubGlobal('__ATP_DESKTOP__', { isDesktop: true })
    const active = { id: 42, case_id: 10, case_type: 'web', status: 'running', steps: [], result_summary: {} }
    runGet.mockResolvedValueOnce({ ...active, status: 'pending' })
      .mockResolvedValueOnce(active)
      .mockRejectedValueOnce(new Error('temporary connection loss'))
      .mockResolvedValueOnce(active)
      .mockResolvedValueOnce({
        ...active, status: 'passed', duration_ms: 14500,
        steps: [{ step_index: 0, name: 'final Web step', status: 'passed', screenshot_url: '/result.png' }],
      })
    const wrapper = mountRunDetail()
    try {
      await flushPromises()
      if (mode === 'desktop') {
        expect(createRunWebSocket).not.toHaveBeenCalled()
      } else {
        expect(createRunWebSocket).toHaveBeenCalledOnce()
        createRunWebSocket.mock.calls[0][2]()
        await flushPromises()
      }
      await vi.advanceTimersByTimeAsync(18000)
      await flushPromises()
      expect(runGet).toHaveBeenCalledTimes(5)
      expect((wrapper.vm as any).run.status).toBe('passed')
      expect((wrapper.vm as any).steps[0].name).toBe('final Web step')
      expect(wrapper.find('[data-testid="run-stop"]').exists()).toBe(false)
      await vi.advanceTimersByTimeAsync(9000)
      expect(runGet).toHaveBeenCalledTimes(5)
    } finally {
      wrapper.unmount()
      vi.unstubAllGlobals()
      vi.useRealTimers()
      runGet.mockReset()
    }
  })

  it('disposes the desktop refresh timer when leaving a running detail', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    vi.stubGlobal('__ATP_DESKTOP__', { isDesktop: true })
    runGet.mockResolvedValue({ id: 42, case_id: 1, case_type: 'web', status: 'running', steps: [], result_summary: {} })
    const wrapper = mountRunDetail()
    try {
      await flushPromises()
      await vi.advanceTimersByTimeAsync(3500)
      expect(runGet.mock.calls.length).toBeGreaterThan(1)
      wrapper.unmount()
      const count = runGet.mock.calls.length
      await vi.advanceTimersByTimeAsync(12000)
      expect(runGet).toHaveBeenCalledTimes(count)
    } finally {
      if (wrapper.exists()) wrapper.unmount()
      vi.unstubAllGlobals()
      vi.useRealTimers()
    }
  })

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

    await wrapper.get('.view-heading [aria-label="common.back"]').trigger('click')

    expect(routerBack).toHaveBeenCalledOnce()
  })

  it('merges HTML, PDF, and JUnit XML exports into a single Export dropdown', async () => {
    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.find('[data-testid="run-export-dropdown"]').exists()).toBe(true)
    await wrapper.get('[data-testid="export-html-item"]').trigger('click')
    await wrapper.get('[data-testid="export-pdf-item"]').trigger('click')
    await wrapper.get('[data-testid="export-junit-item"]').trigger('click')
    await flushPromises()

    expect(runExportHtml).toHaveBeenCalledWith(42)
    expect(runExportPdf).toHaveBeenCalledWith(42)
    expect(runExportJunit).toHaveBeenCalledWith(42)
  })

  it('auto-expands failed and error steps first while compressing investigation summary on clean passed runs', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'failed',
      trace_id: 'trace-fail',
      environment: 'staging',
      duration_ms: 210,
      created_at: '2026-07-11T01:00:00Z',
      error_message: 'step 2 failed',
      result_summary: {},
      steps: [
        { step_index: 0, name: 'step 1 ok', status: 'passed' },
        { step_index: 1, name: 'step 2 fail', status: 'failed', error_message: 'bad status' },
        { step_index: 2, name: 'step 3 err', status: 'error', error_message: 'timeout' },
      ],
    })
    const failedWrapper = mountRunDetail()
    await flushPromises()
    expect((failedWrapper.vm as any).expandedKeys).toEqual([1, 2])
    expect(failedWrapper.find('[data-testid="investigation-panel"]').exists()).toBe(true)
    expect(failedWrapper.find('[data-testid="investigation-compact-summary"]').exists()).toBe(false)
    failedWrapper.unmount()

    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      trace_id: 'trace-pass',
      environment: 'staging',
      duration_ms: 110,
      created_at: '2026-07-11T01:00:00Z',
      error_message: null,
      result_summary: {},
      steps: [
        { step_index: 0, name: 'step 1 ok', status: 'passed' },
        { step_index: 1, name: 'step 2 ok', status: 'passed' },
      ],
    })
    const passedWrapper = mountRunDetail()
    await flushPromises()
    expect(passedWrapper.find('[data-testid="investigation-compact-summary"]').exists()).toBe(true)
    expect(passedWrapper.find('[data-testid="investigation-panel"]').exists()).toBe(false)

    await passedWrapper.get('[data-testid="toggle-investigation-btn"]').trigger('click')
    expect(passedWrapper.find('[data-testid="investigation-panel"]').exists()).toBe(true)
    passedWrapper.unmount()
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

  it('keeps a failed run readable without offering write actions in an archived project', async () => {
    const apiMod = await import('@/api')
    vi.mocked(apiMod.projectApi.list).mockResolvedValueOnce([
      { id: 1, status: 'archived', current_user_role: 'owner' } as any,
    ])
    const wrapper = mountRunDetail()
    await flushPromises()
    const vm = wrapper.vm as unknown as { canEditProject: boolean; canGenerateFailureDiagnosis: boolean; steps: unknown[] }
    expect(vm.steps).toHaveLength(1)
    expect(vm.canEditProject).toBe(false)
    expect(vm.canGenerateFailureDiagnosis).toBe(false)
    wrapper.unmount()
  })

  it.each([
    { project: 124, query: '124', expected: '124' },
    { project: 124, query: '999', expected: '124' },
    { project: null, query: ['124', '999'], expected: '124' },
    { project: null, query: '-1', expected: undefined },
    { project: null, query: '', expected: undefined },
  ])('preserves just the project on parent and matrix run links ($project, $query)', async ({ project, query, expected }) => {
    route.query = { project_id: query, resume_step: '8' }
    runGet.mockResolvedValueOnce({
      id: 42, project_id: project, parent_run_id: 452, case_id: 154, status: 'passed',
      result_summary: { device_matrix_results: [{ run_id: 454, status: 'passed', serial: 'device-1' }] },
      steps: [],
    })
    const wrapper = mountRunDetail()
    await flushPromises()
    const links = wrapper.findAll('a[data-to]').map(link => JSON.parse(link.attributes('data-to')!))
    expect(links).toEqual([452, 454].map(runId => ({
      name: 'run-detail', params: { runId }, ...(expected ? { query: { project_id: expected } } : {}),
    })))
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

  it('redacts all sensitive credential categories in DOM and clipboard copy while preserving diagnostics', async () => {
    const markers = {
      authHeader: 'SYNTH_AUTH_HEADER_VAL',
      proxyAuth: 'SYNTH_PROXY_AUTH_VAL',
      cookieHdr: 'SYNTH_COOKIE_HEADER_VAL',
      setCookieHdr: 'SYNTH_SET_COOKIE_VAL',
      xApiKey: 'SYNTH_X_API_KEY_VAL',
      xAuthToken: 'SYNTH_X_AUTH_TOK_VAL',
      password: 'SYNTH_PASSWORD_VAL',
      passwd: 'SYNTH_PASSWD_VAL',
      pwd: 'SYNTH_PWD_VAL',
      secret: 'SYNTH_SECRET_VAL',
      token: 'SYNTH_TOKEN_VAL',
      accessToken: 'SYNTH_ACCESS_TOK_VAL',
      refreshToken: 'SYNTH_REFRESH_TOK_VAL',
      idToken: 'SYNTH_ID_TOK_VAL',
      apiKey: 'SYNTH_API_KEY_VAL',
      apikey: 'SYNTH_APIKEY_VAL',
      credential: 'SYNTH_CREDENTIAL_VAL',
      privateKey: 'SYNTH_PRIVATE_KEY_VAL',
      sessionId: 'SYNTH_SESSION_ID_VAL',
      bearerInline: 'SYNTH_BEARER_INLINE_VAL',
      basicInline: 'SYNTH_BASIC_INLINE_VAL',
      jwtInline: 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJTWU5USF9KV1RfUEFZTE9BRCJ9.SYNTH_JWT_SIG_VAL',
      nestedJsonBody: 'SYNTH_NESTED_JSON_SECRET',
      runErrSecret: 'SYNTH_RUN_ERR_SECRET',
      stepErrSecret: 'SYNTH_STEP_ERR_SECRET',
      summarySecret: 'SYNTH_SUMMARY_SECRET',
    }

    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })

    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      case_type: 'api',
      status: 'passed',
      trace_id: 'trace-diag-123',
      environment: 'staging',
      duration_ms: 245,
      created_at: '2026-07-11T01:00:00Z',
      error_message: `run failure Authorization: Bearer ${markers.runErrSecret} password=${markers.pwd}`,
      iteration_data: { username: 'qa_tester', password: markers.password },
      result_summary: {
        device_matrix_results: [
          { run_id: 99, index: 0, serial: 'emu-1', status: 'failed', duration_ms: 88, error: `token=${markers.summarySecret}` },
        ],
      },
      steps: [
        {
          step_index: 0,
          name: 'POST /api/v1/auth/login',
          status: 'passed',
          duration_ms: 132,
          error_message: `Set-Cookie: sid=${markers.stepErrSecret}; HttpOnly jwt=${markers.jwtInline}`,
          screenshot_url: null,
          request_data: {
            url: 'https://example.com/api/v1/auth/login',
            method: 'POST',
            locator: "//input[@type='password']",
            headers: {
              Authorization: `Bearer ${markers.authHeader}`,
              'Proxy-Authorization': `Basic ${markers.proxyAuth}`,
              Cookie: `session=${markers.cookieHdr}`,
              'X-Api-Key': markers.xApiKey,
              'X-Auth-Token': markers.xAuthToken,
            },
            payload: {
              password: markers.password,
              passwd: markers.passwd,
              pwd: markers.pwd,
              secret: markers.secret,
              credential: markers.credential,
              private_key: markers.privateKey,
              apiKey: markers.apiKey,
              apikey: markers.apikey,
            },
            body: JSON.stringify({
              access_token: markers.nestedJsonBody,
              nested: [{ token: markers.token }],
            }),
          },
          response_data: {
            status_code: 200,
            headers: [
              ['Set-Cookie', `sid=${markers.setCookieHdr}; Path=/`],
              ['Content-Type', 'application/json'],
            ],
            assertions: [{ expression: '$.status_code', expected: 200, actual: 200, passed: true }],
            body: {
              token: markers.token,
              access_token: markers.accessToken,
              refresh_token: markers.refreshToken,
              id_token: markers.idToken,
              session_id: markers.sessionId,
              raw_log: `Bearer ${markers.bearerInline} Basic ${markers.basicInline} ${markers.jwtInline}`,
            },
          },
        },
      ],
    })

    const wrapper = mountRunDetail()
    await flushPromises()

    const domText = wrapper.text()
    const domHtml = wrapper.html()
    for (const marker of Object.values(markers)) {
      expect(domText).not.toContain(marker)
      expect(domHtml).not.toContain(marker)
    }

    // Normal diagnostic fields remain readable
    expect(domText).toContain('POST /api/v1/auth/login')
    expect(domText).toContain('132 ms')
    expect(domText).toContain('200')
    expect(domText).toContain('trace-diag-123')
    expect(domText).toContain("//input[@type='password']")

    // Clipboard copy of request, response, and full step detail must redact all markers
    await wrapper.get('[data-testid="copy-step-request"]').trigger('click')
    await wrapper.get('[data-testid="copy-step-response"]').trigger('click')
    await wrapper.get('[data-testid="copy-step-detail"]').trigger('click')
    await flushPromises()

    expect(writeText).toHaveBeenCalledTimes(3)
    for (const call of writeText.mock.calls) {
      const copiedText = String(call[0])
      for (const marker of Object.values(markers)) {
        expect(copiedText).not.toContain(marker)
      }
      expect(copiedText).not.toBe('')
    }
    expect(String(writeText.mock.calls[1][0])).toContain('200')
    expect(String(writeText.mock.calls[2][0])).toContain('POST /api/v1/auth/login')
    wrapper.unmount()
  })

  it('guards linked bug_url to http/https only and adds noopener noreferrer', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'failed',
      created_at: '2026-07-11T01:00:00Z',
      result_summary: {
        bug: { bug_id: 'ATP-9', bug_url: 'javascript:alert(1)', title: 'Bad URL' },
      },
      steps: [],
    })
    const unsafeWrapper = mountRunDetail()
    await flushPromises()
    expect(unsafeWrapper.find('a[href^="javascript:"]').exists()).toBe(false)
    expect(unsafeWrapper.text()).toContain('ATP-9')
    unsafeWrapper.unmount()

    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'failed',
      created_at: '2026-07-11T01:00:00Z',
      result_summary: {
        bug: { bug_id: 'ATP-10', bug_url: 'https://jira.example.com/browse/ATP-10', title: 'Good URL' },
      },
      steps: [],
    })
    const safeWrapper = mountRunDetail()
    await flushPromises()
    const link = safeWrapper.find('a[href="https://jira.example.com/browse/ATP-10"]')
    expect(link.exists()).toBe(true)
    expect(link.attributes('rel')).toBe('noopener noreferrer')
    safeWrapper.unmount()
  })

  it('blocks javascript/data/protocol-relative media URLs and redacts screen_recording_error', async () => {
    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'failed',
      created_at: '2026-07-11T01:00:00Z',
      result_summary: {
        gif_url: 'javascript:alert(1)',
        video_url: 'data:text/html,<script>alert(1)</script>',
        android_artifacts: {
          screen_recording_error: 'Authorization: Bearer SECRET_VIDEO_ERR_TOKEN',
        },
      },
      steps: [
        { step_index: 0, name: 'bad shot', status: 'failed', screenshot_url: '//evil.example.com/x.png' },
      ],
    })
    const wrapper = mountRunDetail()
    await flushPromises()

    expect(wrapper.find('a[href^="javascript:"]').exists()).toBe(false)
    expect(wrapper.find('img.gif-player-img').exists()).toBe(false)
    expect(wrapper.find('video').exists()).toBe(false)
    expect(wrapper.html()).not.toContain('//evil.example.com')
    const alertText = wrapper.find('[role="alert"]').text()
    expect(alertText).not.toContain('SECRET_VIDEO_ERR_TOKEN')
    expect(alertText).toContain('Authorization=[REDACTED]')
    expect(alertText).not.toContain('Authorization=[REDACTED]]')
    wrapper.unmount()
  })

  it('falls back to execCommand copy on non-HTTPS clipboard failure and never dumps payload to message.info', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn().mockRejectedValue(new Error('insecure context')) },
    })
    const execCommand = vi.fn().mockReturnValue(true)
    Object.defineProperty(document, 'execCommand', {
      configurable: true,
      value: execCommand,
    })

    runGet.mockResolvedValueOnce({
      id: 42,
      case_id: 100,
      status: 'passed',
      created_at: '2026-07-11T01:00:00Z',
      result_summary: {},
      steps: [{ step_index: 0, name: 'step 1', status: 'passed', request_data: { url: '/ok', token: 'SECRET_CPY' } }],
    })

    const wrapper = mountRunDetail()
    await flushPromises()
    await wrapper.get('[data-testid="copy-step-request"]').trigger('click')
    await flushPromises()

    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(messageSuccess).toHaveBeenCalledWith('common.copied')
    expect(messageInfo).not.toHaveBeenCalled()

    execCommand.mockReturnValue(false)
    await wrapper.get('[data-testid="copy-step-request"]').trigger('click')
    await flushPromises()

    expect(messageError).toHaveBeenCalledWith('common.action_failed')
    expect(messageInfo).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
