import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WebRecorderModal from './WebRecorderModal.vue'

const {
  environmentList,
  storageStatesList,
  recordingStart,
  recordingStop,
  recordingGet,
  recordingWorkers,
  recordingInteract,
  recordingDelete,
  messageWarning,
} = vi.hoisted(() => ({
  environmentList: vi.fn().mockResolvedValue([]),
  storageStatesList: vi.fn().mockResolvedValue([]),
  recordingStart: vi.fn(),
  recordingStop: vi.fn(),
  recordingGet: vi.fn(),
  recordingWorkers: vi.fn().mockResolvedValue({
    mode: 'local',
    ready: true,
    workers: [],
    registered_count: 0,
    available_count: 0,
  }),
  recordingInteract: vi.fn().mockResolvedValue({ ok: true }),
  recordingDelete: vi.fn().mockResolvedValue(undefined),
  messageWarning: vi.fn(),
}))

vi.mock('@/api', () => ({
  environmentApi: { list: environmentList },
  webAssetsApi: { listStorageStates: storageStatesList },
  webRecordingApi: {
    workers: recordingWorkers,
    start: recordingStart,
    get: recordingGet,
    screenshot: vi.fn(),
    interact: recordingInteract,
    stop: recordingStop,
    delete: recordingDelete,
  },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => key,
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: {
    warning: messageWarning,
    success: vi.fn(),
    error: vi.fn(),
  },
}))

const Passthrough = {
  template: '<div><slot /></div>',
}

function mountRecorder() {
  return mount(WebRecorderModal, {
    props: {
      open: true,
      projectId: 1,
      autoApply: true,
    },
    global: {
      stubs: Object.fromEntries([
        'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'ATag', 'AButton', 'ARow', 'ACol', 'AAutoComplete', 'ASpace',
      ].map((name) => [name, Passthrough])),
    },
  })
}

describe('WebRecorderModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('does not auto-apply steps when stopping the recording fails', async () => {
    recordingStop.mockRejectedValue(new Error('录制会话不存在'))
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    vm.recordingId = 'recording-1'
    vm.status = 'recording'
    vm.steps = [{ action: 'click', name: 'Click submit', params: {} }]

    await vm.stopRecording()
    await flushPromises()

    expect(recordingStop).toHaveBeenCalledWith('recording-1')
    expect(vm.status).toBe('recording')
    expect(vm.error).toBe('录制会话不存在')
    expect(wrapper.emitted('recorded')).toBeUndefined()
    expect(wrapper.emitted('close')).toBeUndefined()
    wrapper.unmount()
  })

  it('inserts an assertion and ignores a shorter poll snapshot arriving later', async () => {
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    vm.recordingId = 'studio'
    vm.status = 'recording'
    vm.checkValue = '  已提交 '
    const step = { action: 'assert_text', name: '已提交', params: { text: '已提交' } }
    recordingInteract.mockResolvedValueOnce({ ok: true, snapshot: { id: 'studio', status: 'recording', steps: [step] } })
    await vm.insertCheck()
    expect(recordingInteract).toHaveBeenCalledWith('studio', 'insert_assertion', { kind: 'assert_text', value: '已提交' })
    vm.applyRecordingResult({ id: 'studio', status: 'recording', steps: [] })
    expect(vm.steps).toEqual([step])
    expect(vm.checkValue).toBe('')
    wrapper.unmount()
  })

  it('retries transient poll failures without abandoning the live session', async () => {
    vi.useFakeTimers()
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    try {
      vm.recordingId = 'live-session'
      vm.status = 'recording'
      recordingGet.mockRejectedValueOnce(new Error('connection dropped'))
      recordingGet.mockResolvedValueOnce({
        id: 'live-session', status: 'recording', steps: [],
        recorder_mode: 'desktop_local',
      })

      await vm.pollRecording()
      expect(vm.status).toBe('recording')
      expect(vm.pollError).toBe('connection dropped')
      await vi.advanceTimersByTimeAsync(1600)
      expect(recordingGet).toHaveBeenCalledTimes(2)
      expect(vm.pollError).toBe('')
      expect(vm.recordingId).toBe('live-session')
    } finally {
      wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it('uses the original session ID for cleanup when Stop fails while cancelling', async () => {
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    vm.recordingId = 'cannot-stop'
    vm.status = 'recording'
    recordingStop.mockRejectedValueOnce(new Error('connection dropped'))

    await vm.handleClose()

    expect(recordingDelete).toHaveBeenCalledWith('cannot-stop')
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(vm.recordingId).toBeNull()
    wrapper.unmount()
  })

  it('resolves navigation placeholders for resume without modifying the original steps', async () => {
    const replaySteps = ['/login', '/cart'].map(path => ({ action: 'goto', params: { url: `{{web_base_url}}${path}` } }))
    const wrapper = mountRecorder()
    await wrapper.setProps({ initialUrl: replaySteps[0].params.url, replaySteps, initialStorageState: 'member', viewportWidth: 900, viewportHeight: 600 })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.reset()
    await vm.startRecording()
    expect(recordingStart).not.toHaveBeenCalled()
    expect(vm.error).toBe('case.drawer.web.recorder.resume_environment')
    vm.environments = [{ id: 2, web_base_url: 'https://example.com/qa/' }]
    vm.handleRecorderEnvChange(2)
    recordingStart.mockResolvedValueOnce({ id: 'resume', status: 'recording', steps: [], replayed_step_count: 2 })
    await vm.startRecording()
    expect(recordingStart).toHaveBeenCalledWith(expect.objectContaining({
      start_url: 'https://example.com/qa/login', use_storage_state: 'member', viewport_width: 900, viewport_height: 600,
      replay_steps: ['/login', '/cart'].map(path => ({ action: 'goto', params: { url: `https://example.com/qa${path}` } })),
    }))
    expect(replaySteps[0].params.url).toBe('{{web_base_url}}/login')
    wrapper.unmount()
  })

  it('opens the start URL before a prefix without navigation', async () => {
    const wrapper = mountRecorder()
    const click = { action: 'click', params: { selector: '#buy' } }
    await wrapper.setProps({ replaySteps: [click] })
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    recordingStart.mockResolvedValueOnce({ id: 'resume', status: 'recording', steps: [], replayed_step_count: 2 })
    await vm.startRecording()
    expect(recordingStart).toHaveBeenCalledWith(expect.objectContaining({
      replay_steps: [{ action: 'goto', params: { url: 'https://example.com/' } }, click],
    }))
    wrapper.unmount()
  })

  it('rejects a partial resume snapshot from an older recorder', async () => {
    const wrapper = mountRecorder()
    await wrapper.setProps({ replaySteps: [{ action: 'goto' }, { action: 'click' }] })
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    recordingStart.mockResolvedValueOnce({ id: 'partial-session', status: 'recording', steps: [], replayed_step_count: 1 })

    await vm.startRecording()

    expect(recordingDelete).toHaveBeenCalledWith('partial-session')
    expect(vm.status).toBe('error')
    expect(vm.recordingId).toBeNull()
    expect(wrapper.emitted('recorded')).toBeUndefined()
    wrapper.unmount()
  })

  it('passes the selected Playwright browser to the recording API', async () => {
    recordingStart.mockResolvedValue({ id: 'recording-1', status: 'recording', steps: [] })
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    vm.browser = 'firefox'

    await vm.startRecording()
    await flushPromises()

    expect(recordingStart).toHaveBeenCalledWith({
      start_url: 'https://example.com/',
      project_id: 1,
      browser: 'firefox',
      auto_assert: true,
    })
    wrapper.unmount()
  })

  it('allows disabling auto_assert before starting recording and highlights assertion steps', async () => {
    recordingStart.mockResolvedValue({
      id: 'recording-2',
      status: 'recording',
      steps: [
        { action: 'goto', name: '打开 https://example.com/', params: { url: 'https://example.com/' } },
        { action: 'assert_text', name: '断言文本 首页', params: { text: '首页' } },
      ],
    })
    const wrapper = mount(WebRecorderModal, {
      props: {
        open: true,
        projectId: 1,
        autoApply: true,
      },
      global: {
        stubs: {
          ...Object.fromEntries([
            'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'AButton',
          ].map((name) => [name, Passthrough])),
          ATag: {
            props: ['color'],
            template: '<span class="tag-stub" :data-color="color"><slot /></span>',
          },
        },
      },
    })
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    vm.autoAssert = false

    await vm.startRecording()
    await flushPromises()

    expect(recordingStart).toHaveBeenCalledWith({
      start_url: 'https://example.com/',
      project_id: 1,
      browser: 'chromium',
      auto_assert: false,
    })
    const tags = wrapper.findAll('.tag-stub')
    expect(tags.map((item) => item.attributes('data-color'))).toEqual(['blue', 'green'])
    wrapper.unmount()
  })

  it('blocks recording when the remote Worker pool has no capacity', async () => {
    recordingWorkers.mockResolvedValue({
      mode: 'worker',
      ready: false,
      workers: [{ worker_id: 'worker-1', active_sessions: 1, capacity: 1, available: false }],
      registered_count: 1,
      available_count: 0,
    })
    const wrapper = mountRecorder()
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'

    await flushPromises()
    await vm.startRecording()

    expect(recordingStart).not.toHaveBeenCalled()
    expect(messageWarning).toHaveBeenCalledWith('case.drawer.web.recorder.worker_unavailable')
    wrapper.unmount()
  })

  it('forwards recording source, emits stopped on terminal status, and passes recording_record_id on applySteps', async () => {
    recordingStart.mockResolvedValue({
      id: 'recording-3',
      status: 'recording',
      steps: [],
      source: 'workbench',
    })
    recordingStop.mockResolvedValue({
      id: 'recording-3',
      status: 'stopped',
      steps: [{ action: 'click', name: '点击登录', params: { selector: '#login' } }],
      asset_ids: [15],
      recording_record_id: 88,
    })

    const wrapper = mount(WebRecorderModal, {
      props: {
        open: true,
        projectId: 1,
        autoApply: false,
        source: 'workbench',
      },
      global: {
        stubs: Object.fromEntries([
          'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'ATag', 'AButton', 'ACollapse', 'ACollapsePanel',
        ].map((name) => [name, Passthrough])),
      },
    })
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'

    await vm.startRecording()
    await flushPromises()
    expect(recordingStart).toHaveBeenCalledWith(expect.objectContaining({ source: 'workbench' }))

    await vm.stopRecording()
    await flushPromises()
    expect(wrapper.emitted('stopped')?.[0]?.[0]).toMatchObject({ id: 'recording-3', recording_record_id: 88 })

    vm.applySteps()
    expect(wrapper.emitted('recorded')?.[0]).toEqual([
      [{ action: 'click', name: '点击登录', params: { selector: '#login' } }],
      [15],
      88,
      'chromium',
    ])
    wrapper.unmount()
  })

  it('keeps captured steps and evidence visible after stopping and stops active session on unmount', async () => {
    recordingStart.mockResolvedValue({
      id: 'recording-4',
      status: 'recording',
      start_url: 'https://example.com/',
      current_url: 'https://example.com/',
      steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.com/' } }],
    })
    recordingStop.mockResolvedValue({
      id: 'recording-4',
      status: 'stopped',
      start_url: 'https://example.com/',
      current_url: 'https://example.com/done',
      steps: [{ action: 'click', name: '点击提交', params: { selector: '#submit' } }],
      artifacts: {
        trace: { kind: 'trace', filename: 'trace.zip', content_type: 'application/zip', size: 12, url: '/api/v1/storage/media/traces/recordings/1/trace.zip' },
      },
      network_events: [{ type: 'request', method: 'GET', url: 'https://example.com/done' }],
    })

    const wrapper = mount(WebRecorderModal, {
      props: { open: true, projectId: 1, autoApply: false },
      global: {
        stubs: Object.fromEntries([
          'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'ATag', 'AButton', 'ACollapse', 'ACollapsePanel',
        ].map((name) => [name, Passthrough])),
      },
    })
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    await vm.startRecording()
    await flushPromises()

    vm.navInputUrl = 'docs.example.com'
    await vm.handleNavigate()
    await flushPromises()
    expect(recordingInteract).toHaveBeenCalledWith('recording-4', 'goto', { url: 'https://docs.example.com/' })

    await vm.stopRecording()
    await flushPromises()
    expect(vm.active).toBe(false)
    expect(wrapper.find('.cloud-steps-pane').exists()).toBe(true)
    expect(wrapper.find('.recording-evidence').exists()).toBe(true)
    expect(wrapper.html()).toContain('点击提交')

    // Unmounting while an active session exists should clean up via delete API
    vm.status = 'recording'
    vm.recordingId = 'recording-live'
    wrapper.unmount()
    expect(recordingDelete).toHaveBeenCalledWith('recording-live')
  })

  it('cleans up errored recording session when modal closes', async () => {
    const wrapper = mount(WebRecorderModal, {
      props: { open: true, projectId: 1, autoApply: false },
      global: {
        stubs: Object.fromEntries([
          'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'ATag', 'AButton', 'ACollapse', 'ACollapsePanel',
        ].map((name) => [name, Passthrough])),
      },
    })
    const vm = wrapper.vm as any
    vm.status = 'error'
    vm.recordingId = 'recording-err-1'

    await wrapper.setProps({ open: false })
    await flushPromises()
    expect(recordingDelete).toHaveBeenCalledWith('recording-err-1')
    wrapper.unmount()
  })

  it('allows switching between local desktop Chromium and server recorder when in client mode', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'win-rec-1',
      web_playwright_available: true,
    })
    recordingWorkers.mockResolvedValueOnce({
      mode: 'desktop_local',
      ready: true,
      local_available: true,
      remote_ready: true,
      workers: [{ worker_id: 'win-rec-1', active_sessions: 0, capacity: 2, available: true }],
      registered_count: 1,
      available_count: 1,
    })
    recordingStart.mockResolvedValue({ id: 'local-1', status: 'recording', steps: [], recorder_mode: 'desktop_local' })

    const wrapper = mountRecorder()
    await flushPromises()

    expect(wrapper.find('[data-testid="web-recorder-target-select"]').exists()).toBe(true)
    const vm = wrapper.vm as any
    vm.startUrl = 'https://example.com'
    await vm.startRecording()
    expect(recordingStart).toHaveBeenLastCalledWith(
      expect.objectContaining({ start_url: 'https://example.com/', browser: 'chromium' }),
      { recorderTarget: 'auto' },
    )
    await flushPromises()
    expect(wrapper.find('.desktop-popup-panel').exists()).toBe(true)

    vm.status = 'stopped'
    vm.recordingId = null
    vm.recorderTarget = 'server'
    await vm.startRecording()
    expect(recordingStart).toHaveBeenLastCalledWith(
      expect.objectContaining({ start_url: 'https://example.com/', browser: 'chromium' }),
      { recorderTarget: 'server' },
    )

    resetClientInfoState()
    wrapper.unmount()
  })

  it('fills startUrl from environment, forwards storage_state options, and parameterizes goto URLs', async () => {
    recordingWorkers.mockResolvedValueOnce({
      mode: 'local',
      ready: true,
      workers: [],
      registered_count: 0,
      available_count: 0,
    })
    environmentList.mockResolvedValueOnce([
      { id: 5, name: 'QA', project_id: 1, base_url: 'https://api-qa.example.com', web_base_url: 'https://web-qa.example.com' },
    ])
    storageStatesList.mockResolvedValueOnce([{ name: 'admin_login', size: 120, object_name: 'storage-states/projects/1/admin_login.json' }])
    recordingStart.mockResolvedValueOnce({
      id: 'rec-env-1',
      status: 'recording',
      start_url: 'https://web-qa.example.com/login',
      steps: [],
    })
    recordingStop.mockResolvedValueOnce({
      id: 'rec-env-1',
      status: 'stopped',
      steps: [
        { action: 'goto', name: '打开登录页', params: { url: 'https://web-qa.example.com/login' } },
        { action: 'click', name: '点击登录', params: { selector: '#btn' } },
      ],
      asset_ids: [],
    })

    const wrapper = mountRecorder()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.handleRecorderEnvChange(5)
    vm.selectedEnvId = 5
    expect(vm.startUrl).toBe('https://web-qa.example.com')

    vm.useStorageState = 'admin_login'
    vm.saveStorageState = 'next_admin'
    await vm.startRecording()
    expect(recordingStart).toHaveBeenCalledWith(
      expect.objectContaining({
        start_url: 'https://web-qa.example.com/',
        use_storage_state: 'admin_login',
        save_storage_state: 'next_admin',
      }),
    )

    await vm.stopRecording()
    await flushPromises()
    const emittedSteps = wrapper.emitted('recorded')?.[0]?.[0] as Array<{ action: string; params: Record<string, unknown> }>
    expect(emittedSteps[0].params.url).toBe('{{web_base_url}}/login')
    wrapper.unmount()
  })

  it('preserves pathname and query on env switch for concrete initialUrl and replaces repeated base placeholders', async () => {
    environmentList.mockResolvedValueOnce([
      { id: 8, name: 'Stage', project_id: 1, base_url: 'https://api-stg.example.com', web_base_url: 'https://web-stg.example.com' },
    ])
    const wrapper = mount(WebRecorderModal, {
      props: {
        open: true,
        projectId: 1,
        initialUrl: 'https://old.example.com/checkout/pay?from=cart',
      },
      global: {
        stubs: Object.fromEntries([
          'AModal', 'AForm', 'AFormItem', 'AInput', 'ASelect', 'ASelectOption', 'ASwitch', 'AAlert', 'AEmpty', 'AList', 'AListItem', 'AButton', 'ATag',
        ].map((name) => [name, Passthrough])),
      },
    })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.handleRecorderEnvChange(8)
    expect(vm.startUrl).toBe('https://web-stg.example.com/checkout/pay?from=cart')
    const resolved = vm.resolveRecordingUrl('{{web_base_url}}/login?next={{web_base_url}}/home')
    expect(resolved).toBe('https://web-stg.example.com/login?next=https://web-stg.example.com/home')
    wrapper.unmount()
  })
})
