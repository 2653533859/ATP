import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AndroidAgentPanel from './AndroidAgentPanel.vue'

const {
  compileDraft,
  completeSession,
  control,
  createSession,
  events,
  getReplay,
  getSession,
  listModels,
  listSessionDrafts,
  manualAction,
  publishDraft,
  replayPreview,
  startReplay,
  startSession,
  updateDraft,
  messageSuccess,
  messageInfo,
  runSession,
  devicePackages,
  refreshPackages,
  packageHistory,
} = vi.hoisted(() => ({
  compileDraft: vi.fn(),
  completeSession: vi.fn(),
  control: vi.fn(),
  createSession: vi.fn(),
  events: vi.fn(),
  getReplay: vi.fn(),
  getSession: vi.fn(),
  listModels: vi.fn(),
  listSessionDrafts: vi.fn(),
  manualAction: vi.fn(),
  publishDraft: vi.fn(),
  replayPreview: vi.fn(),
  startReplay: vi.fn(),
  startSession: vi.fn(),
  updateDraft: vi.fn(),
  messageSuccess: vi.fn(),
  messageInfo: vi.fn(),
  runSession: vi.fn(),
  devicePackages: vi.fn(),
  refreshPackages: vi.fn(),
  packageHistory: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string, params?: Record<string, unknown>) =>
    params ? key + ':' + JSON.stringify(params) : key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { success: messageSuccess, error: vi.fn(), warning: vi.fn(), info: messageInfo },
}))
vi.mock('@/api', () => ({
  androidAgentApi: {
    compileDraft,
    completeSession,
    control,
    createSession,
    events,
    getReplay,
    getSession,
    listModels,
    listSessionDrafts,
    manualAction,
    publishDraft,
    replayPreview,
    runSession,
    startReplay,
    startSession,
    updateDraft,
  },
  deviceApi: { packages: devicePackages, refreshPackages, packageHistory },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const globalStubs = {
  AAlert: defineComponent({
    name: 'AAlert',
    props: ['message', 'type'],
    setup: (props, { slots }) => () => h('div', { class: 'a-alert-stub', 'data-type': props.type }, [props.message, slots.default?.()]),
  }),
  AButton: defineComponent({
    name: 'AButton',
    props: ['disabled', 'loading', 'danger', 'type'],
    emits: ['click'],
    setup: (props, { slots, emit }) => () =>
      h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
  }),
  ACheckbox: defineComponent({
    name: 'ACheckbox',
    props: ['checked'],
    emits: ['update:checked'],
    setup: (props, { slots, emit }) => () =>
      h(
        'label',
        {},
        [h('input', { type: 'checkbox', checked: props.checked, onChange: (e: Event) => emit('update:checked', (e.target as HTMLInputElement).checked) }), slots.default?.()],
      ),
  }),
  AInput: passthrough('AInput'),
  AAutoComplete: passthrough('AAutoComplete'),
  ATextarea: passthrough('ATextarea'),
  APopover: defineComponent({
    name: 'APopover',
    props: ['open'],
    emits: ['open-change'],
    setup: (props, { slots }) => () => h('div', [slots.default?.(), props.open ? slots.content?.() : null]),
  }),
  AInputNumber: passthrough('AInputNumber'),
  ASelect: defineComponent({
    name: 'ASelect',
    props: ['options', 'value', 'placeholder', 'size', 'loading'],
    emits: ['update:value'],
    setup: (props, { emit }) => () =>
      h(
        'select',
        {
          class: 'a-select-stub',
          onChange: (e: Event) => emit('update:value', Number((e.target as HTMLSelectElement).value)),
        },
        (props.options ?? []).map((option: { value: number; label: string }) =>
          h('option', { value: option.value }, option.label),
        ),
      ),
  }),
  ATag: passthrough('ATag'),
}

const sessionFixture = {
  id: 11,
  project_id: 1,
  device_id: 5,
  created_by: 1,
  title: '搜索商品',
  goal: '搜索商品并打开详情',
  expected_outcome: '详情页商品名称等于 测试商品',
  package_name: 'com.example.shop',
  llm_config_id: null,
  status: 'running',
  controller: 'agent',
  version: 3,
  control_epoch: 0,
  lease_token: 'token',
  budget_max_steps: 30,
  budget_max_calls: 40,
  steps_count: 4,
  model_calls_count: 5,
  total_tokens: 1200,
  error_code: null,
  context_values: {},
  started_at: '2026-11-11T02:00:00Z',
  finished_at: null,
  created_at: '2026-11-11T01:59:00Z',
  updated_at: '2026-11-11T02:01:00Z',
}

enableAutoUnmount(afterEach)

beforeEach(() => {
  vi.clearAllMocks()
  createSession.mockResolvedValue(sessionFixture)
  startSession.mockResolvedValue({ ...sessionFixture, status: 'running' })
  getSession.mockResolvedValue(sessionFixture)
  events.mockResolvedValue({ items: [{ id: 1, session_id: 11, seq: 1, event_type: 'session_created', payload: {}, artifact_refs: [], created_at: '2026-11-11T01:59:00Z' }], next_seq: 1, has_more: false })
  control.mockResolvedValue({ session_id: 11, status: 'paused', controller: 'agent', control_epoch: 1, version: 4, message: 'ok' })
  compileDraft.mockResolvedValue({
    id: 3,
    project_id: 1,
    session_id: 11,
    version: 1,
    schema_version: 1,
    status: 'replayable',
    content_hash: 'a'.repeat(64),
    steps: [
      { action: 'start_app', params: { package_name: 'com.example.shop' } },
      { action: 'input', params: { resource_id: 'com.example.shop:id/search' } },
    ],
    assertions: [{ type: 'element_visible', resource_id: 'com.example.shop:id/stock' }],
    preconditions: [],
    variables: ['keyword'],
    blocking_issues: [],
    source_map: {},
    environment_snapshot: {},
    published_case_id: null,
    created_at: '2026-11-11T02:02:00Z',
  })
  replayPreview.mockResolvedValue({
    draft_id: 3,
    draft_version: 1,
    content_hash: 'a'.repeat(64),
    ready: true,
    frozen_snapshot: {},
    items: [{ code: 'DRAFT_READY', status: 'pass', message: 'ok' }],
  })
  startReplay.mockResolvedValue({ replay: { id: 9, draft_id: 3, draft_version: 1, status: 'queued', case_id: 100, run_id: 200 }, case_id: 100, run_id: 200, frozen_snapshot: {} })
  runSession.mockResolvedValue({ status: 'needs_review', reason: 'cannot_progress', steps: 2, model_calls: 3, tokens: 90 })
  publishDraft.mockResolvedValue({ draft_id: 3, draft_version: 1, case_id: 100, verified_replay_id: 9, published: true, idempotent_replay: false })
  devicePackages.mockResolvedValue({
    device_id: 5,
    serial: 'emulator-5554',
    current_package: null,
    current_activity: null,
    packages: [],
    read_at: null,
    stale: true,
    source: null,
  })
  refreshPackages.mockResolvedValue({ status: 'queued', device_id: 5, serial: 'emulator-5554' })
  packageHistory.mockResolvedValue([])
  listModels.mockResolvedValue([])
  completeSession.mockResolvedValue({ ...sessionFixture, status: 'completed' })
  manualAction.mockResolvedValue({ command_id: 71, session_id: 11, seq: 6, control_epoch: 1, action: 'tap', status: 'succeeded', idempotency_key: 'm-1' })
  listSessionDrafts.mockResolvedValue([])
  updateDraft.mockResolvedValue({
    id: 4,
    project_id: 1,
    session_id: 11,
    version: 2,
    schema_version: 1,
    status: 'replayable',
    content_hash: 'b'.repeat(64),
    steps: [{ action: 'start_app', params: { package_name: 'com.example.shop' } }],
    assertions: [{ type: 'element_visible', resource_id: 'com.example.shop:id/updated' }],
    preconditions: [],
    variables: ['keyword'],
    blocking_issues: [],
    source_map: {},
    environment_snapshot: {},
    published_case_id: null,
    created_at: '2026-11-11T02:05:00Z',
  })
  getReplay.mockResolvedValue({ id: 9, draft_id: 3, draft_version: 1, status: 'passed', case_id: 100, run_id: 200 })
})

function mountPanel(overrides: Record<string, unknown> = {}) {
  return mount(AndroidAgentPanel, {
    props: {
      projectId: 1,
      devices: [{ id: 5, serial: 'emulator-5554', name: 'Pixel 6', status: 'online' }],
      modules: [{ id: 1, name: '默认模块' }],
      canModify: true,
      ...overrides,
    },
    global: { stubs: globalStubs },
  })
}

describe('AndroidAgentPanel', () => {
  it('会话切换或修改断言时要求重新确认终态', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'paused' }
    wrapper.vm.completeAssertions = [{ type: 'element_visible', resource_id: 'com.example:id/first' }]
    wrapper.vm.completeConfirmed = true
    wrapper.vm.completeAssertions[0].resource_id = 'com.example:id/changed'
    expect(wrapper.vm.completeConfirmed).toBe(false)
    wrapper.vm.completeConfirmed = true
    wrapper.vm.session = { ...sessionFixture, id: 12, status: 'paused' }
    expect(wrapper.vm.completeConfirmed).toBe(false)
    expect(wrapper.vm.completeAssertions).toEqual([{ type: 'element_visible', resource_id: '' }])
  })

  it('人工指令请求失败后重试相同操作沿用幂等键', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'paused', controller: 'manual' }
    wrapper.vm.manualActionType = 'tap'
    wrapper.vm.manualResourceId = 'com.example.shop:id/search'
    manualAction.mockRejectedValueOnce('network error')
    await wrapper.vm.submitManualAction()
    await wrapper.vm.submitManualAction()
    const first = manualAction.mock.calls[0][2] as { idempotency_key: string }
    const second = manualAction.mock.calls[1][2] as { idempotency_key: string }
    expect(first.idempotency_key).toBe(second.idempotency_key)
  })
  it.each([undefined, 'worker-a', 'client:desktop-a'])('创建会话后展示状态、用量与轨迹事件 %s', async (worker_id) => {
    const wrapper = mountPanel({ devices: [{ id: 5, serial: 'emulator-5554', status: 'online', worker_id }] })
    wrapper.vm.formDeviceId = 5
    wrapper.vm.formPackage = 'com.example.shop'
    wrapper.vm.formGoal = '搜索商品'
    wrapper.vm.formOutcome = '详情页可见'
    await flushPromises()

    await wrapper.vm.createSession()
    await flushPromises()

    expect(createSession).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ device_id: 5, package_name: 'com.example.shop', goal: '搜索商品' }),
      expect.stringContaining('agent-session-'),
    )
    expect(events).toHaveBeenCalledWith(1, 11, 0, 200)
    expect(wrapper.text()).toContain('android_agent.steps_used')
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(1)
  })

  it('选择设备后读取该设备已安装包名并回填当前前台应用', async () => {
    devicePackages.mockResolvedValue({
      device_id: 5,
      serial: 'emulator-5554',
      current_package: 'com.hopesen.aiphytraining',
      current_activity: '.view.list.ExaminationListActivity',
      packages: ['com.hopesen.aiphytraining', 'com.mgtv.tv'],
      read_at: '2026-11-12T09:30:00Z',
      stale: false,
      source: 'refresh',
    })
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    await flushPromises()

    expect(devicePackages).toHaveBeenCalledWith(5)
    expect(refreshPackages).not.toHaveBeenCalled()
    expect(wrapper.vm.formPackage).toBe('com.hopesen.aiphytraining')
    expect(wrapper.vm.devicePackages).toEqual(['com.hopesen.aiphytraining', 'com.mgtv.tv'])
    expect(wrapper.text()).toContain('android_agent.foreground_hint')
    expect(wrapper.text()).toContain('android_agent.read_at')
  })

  it('已手动填写包名时读取设备包名不覆盖用户输入', async () => {
    devicePackages.mockResolvedValue({
      device_id: 5,
      serial: 'emulator-5554',
      current_package: 'com.hopesen.aiphytraining',
      current_activity: '.MainActivity',
      packages: ['com.hopesen.aiphytraining'],
      read_at: '2026-11-12T09:30:00Z',
      stale: false,
      source: 'refresh',
    })
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    wrapper.vm.formPackage = 'com.example.custom'
    await flushPromises()

    await wrapper.vm.loadDevicePackages(true)
    await flushPromises()

    expect(wrapper.vm.formPackage).toBe('com.example.custom')
  })

  it('没有快照时异步触发刷新并轮询到读取结果', async () => {
    vi.useFakeTimers()
    devicePackages
      .mockResolvedValueOnce({
        device_id: 5,
        serial: 'emulator-5554',
        current_package: null,
        current_activity: null,
        packages: [],
        read_at: null,
        stale: true,
        source: null,
      })
      .mockResolvedValueOnce({
        device_id: 5,
        serial: 'emulator-5554',
        current_package: 'com.hopesen.aiphytraining',
        current_activity: '.MainActivity',
        packages: ['com.hopesen.aiphytraining'],
        read_at: '2026-11-12T09:40:00Z',
        stale: false,
        source: 'refresh',
      })
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    await flushPromises()

    expect(refreshPackages).toHaveBeenCalledWith(5)

    await vi.advanceTimersByTimeAsync(900)
    await flushPromises()

    expect(wrapper.vm.formPackage).toBe('com.hopesen.aiphytraining')
    expect(wrapper.vm.packageReadAt).toBe('2026-11-12T09:40:00Z')
    vi.useRealTimers()
  })

  it('历史记录可回看并应用旧快照', async () => {
    const historyItem = {
      id: 9,
      device_id: 5,
      serial: 'emulator-5554',
      current_package: 'com.mgtv.tv',
      current_activity: '.MainActivity',
      packages: ['com.mgtv.tv', 'com.android.chrome'],
      source: 'refresh',
      triggered_by: 1,
      read_at: '2026-11-12T08:00:00Z',
    }
    packageHistory.mockResolvedValue([historyItem])
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    await flushPromises()

    await wrapper.vm.openPackageHistory()
    expect(packageHistory).toHaveBeenCalledWith(5, 8)
    expect(wrapper.vm.packageHistory).toEqual([historyItem])

    wrapper.vm.applyHistory(historyItem)
    expect(wrapper.vm.formPackage).toBe('com.mgtv.tv')
    expect(wrapper.vm.devicePackages).toEqual(['com.mgtv.tv', 'com.android.chrome'])
  })

  it('暂停请求携带当前版本号，用于服务端乐观并发校验', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = sessionFixture
    await flushPromises()

    await wrapper.vm.control('pause')
    await flushPromises()

    expect(control).toHaveBeenCalledWith(1, 11, 'pause', 3)
    expect(wrapper.vm.session?.status).toBe('paused')
  })

  it('草稿阻断项可见，且阻断时不可发起回放', async () => {
    compileDraft.mockResolvedValue({
      ...(await compileDraft()),
      status: 'blocked',
      blocking_issues: [{ code: 'session_not_completed', message: '会话未成功结束' }],
    })
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'failed' }
    await flushPromises()

    await wrapper.vm.compileDraft()
    await flushPromises()

    expect(wrapper.text()).toContain('session_not_completed')
    expect(wrapper.vm.canStartReplay).toBe(false)
    expect(wrapper.vm.canPublish).toBe(false)
  })

  it('确认初始状态并选择模块后才发起独立回放', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'completed' }
    await flushPromises()
    await wrapper.vm.compileDraft()
    await flushPromises()

    expect(wrapper.vm.canStartReplay).toBe(false)
    wrapper.vm.replayStateConfirmed = true
    wrapper.vm.replayModuleId = 1
    await flushPromises()
    expect(wrapper.vm.canStartReplay).toBe(true)

    await wrapper.vm.startReplay()
    await flushPromises()
    expect(startReplay).toHaveBeenCalledWith(
      1,
      3,
      expect.objectContaining({
        initial_state_confirmed: true,
        module_id: 1,
        idempotency_key: expect.stringMatching(/^agent-replay-3-1-/),
      }),
    )
    expect(messageSuccess).toHaveBeenCalled()
  })

  it('保存正式用例后回显用例编号', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'completed' }
    await flushPromises()
    await wrapper.vm.compileDraft()
    await flushPromises()

    await wrapper.vm.publishDraft()
    await flushPromises()

    expect(publishDraft).toHaveBeenCalledWith(1, 3, 'agent-publish-3-1')
    expect(wrapper.vm.publishedCaseId).toBe(100)
  })

  it('设备被占用时展示可读提示而不是原始异常', async () => {
    createSession.mockRejectedValue({ response: { data: { detail: 'Device lease unavailable: device_busy' } } })
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    wrapper.vm.formPackage = 'com.example.shop'
    wrapper.vm.formGoal = 'g'
    wrapper.vm.formOutcome = 'o'
    await flushPromises()

    await wrapper.vm.createSession()
    await flushPromises()

    expect(wrapper.vm.errorMessage).toBe('android_agent.error_device_busy')
  })
})

describe('AndroidAgentPanel loop', () => {
  it('只有 running 会话可以驱动模型循环', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'paused' }
    await flushPromises()
    expect(wrapper.vm.canRunLoop).toBe(false)

    wrapper.vm.session = { ...sessionFixture, status: 'running' }
    await flushPromises()
    expect(wrapper.vm.canRunLoop).toBe(true)
  })

  it('执行一轮后回显收敛结果并刷新会话', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = sessionFixture
    await flushPromises()

    await wrapper.vm.runLoop()
    await flushPromises()

    expect(runSession).toHaveBeenCalledWith(1, 11)
    expect(messageInfo).toHaveBeenCalled()
    expect(getSession).toHaveBeenCalledWith(1, 11)
  })

  it('加载视觉模型并支持 APK 快捷填充、标题与运行变量创建会话', async () => {
    listModels.mockResolvedValueOnce([
      { id: 8, name: 'GPT-4o Vision', provider: 'openai', model_name: 'gpt-4o', enabled: true, supports_vision: true },
    ])
    const wrapper = mountPanel({
      apks: [{ id: 1, filename: 'shop.apk', package_name: 'com.example.quick', version_name: '1.0' }],
    })
    await flushPromises()

    expect(wrapper.vm.formLlmConfigId).toBe(8)
    expect(wrapper.text()).toContain('android_agent.sensitive_hint')

    await wrapper.find('.apk-quick-chip').trigger('click')
    expect(wrapper.vm.formPackage).toBe('com.example.quick')

    wrapper.vm.formTitle = '自定义任务'
    wrapper.vm.formDeviceId = 5
    wrapper.vm.formGoal = '登录'
    wrapper.vm.formOutcome = '进入首页'
    wrapper.vm.formVars = [{ key: 'keyword', value: 'sunny' }, { key: '  ', value: 'skip' }]
    await wrapper.vm.createSession()
    await flushPromises()

    expect(createSession).toHaveBeenCalledWith(
      1,
      expect.objectContaining({
        title: '自定义任务',
        llm_config_id: 8,
        package_name: 'com.example.quick',
        context_values: { keyword: 'sunny' },
      }),
      expect.stringContaining('agent-session-'),
    )
  })

  it('开关停用返回 android_agent_disabled 时显示停用横幅并锁定创建与恢复', async () => {
    createSession.mockRejectedValueOnce('android_agent_disabled: Android Agent 功能已停用')
    const wrapper = mountPanel()
    wrapper.vm.formDeviceId = 5
    wrapper.vm.formPackage = 'com.example.shop'
    wrapper.vm.formGoal = 'g'
    wrapper.vm.formOutcome = 'o'

    await wrapper.vm.createSession()
    await flushPromises()

    expect(wrapper.vm.agentDisabled).toBe(true)
    expect(wrapper.vm.errorMessage).toBe('android_agent.error_disabled')
    expect(wrapper.text()).toContain('android_agent.disabled_notice')
    wrapper.vm.session = { ...sessionFixture, status: 'running' }
    await flushPromises()
    expect(wrapper.vm.canRunLoop).toBe(false)
  })

  it('人工接管状态下渲染单步控制台并提交 manualAction', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'paused', controller: 'manual' }
    await flushPromises()

    expect(wrapper.find('[data-testid="agent-manual-console"]').exists()).toBe(true)
    wrapper.vm.manualActionType = 'input'
    wrapper.vm.manualResourceId = 'com.example.shop:id/search'
    wrapper.vm.manualValue = '手机'

    await wrapper.vm.submitManualAction()
    await flushPromises()

    expect(manualAction).toHaveBeenCalledWith(
      1,
      11,
      expect.objectContaining({
        action: 'input',
        params: { resource_id: 'com.example.shop:id/search', text: '手机' },
      }),
    )
    expect(messageSuccess).toHaveBeenCalled()
  })

  it('人工确认终态断言后可收敛会话为 completed 并加载草稿', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'paused', controller: 'agent' }
    await flushPromises()

    wrapper.vm.showCompleteForm = true
    wrapper.vm.completeAssertions = [{ type: 'element_visible', resource_id: 'com.example.shop:id/stock' }]
    wrapper.vm.completeConfirmed = true
    wrapper.vm.completeSummary = '已到货详情页'

    await wrapper.vm.completeSession()
    await flushPromises()

    expect(completeSession).toHaveBeenCalledWith(1, 11, {
      terminal_assertion_confirmed: true,
      terminal_assertions: [{ type: 'element_visible', resource_id: 'com.example.shop:id/stock' }],
      summary: '已到货详情页',
    })
    expect(wrapper.vm.session?.status).toBe('completed')
    expect(wrapper.vm.showCompleteForm).toBe(false)
  })

  it('支持编辑草稿断言升版、刷新回放状态并展示结果跳转按钮', async () => {
    const wrapper = mountPanel()
    wrapper.vm.session = { ...sessionFixture, status: 'completed' }
    await wrapper.vm.compileDraft()
    await flushPromises()

    wrapper.vm.startEditDraft()
    wrapper.vm.editAssertions = [{ type: 'element_visible', resource_id: 'com.example.shop:id/updated' }]
    await wrapper.vm.saveDraftEdits()
    await flushPromises()

    expect(updateDraft).toHaveBeenCalledWith(1, 3, {
      expected_version: 1,
      assertions: [{ type: 'element_visible', resource_id: 'com.example.shop:id/updated' }],
    })
    expect(wrapper.vm.draft?.version).toBe(2)

    wrapper.vm.replayStateConfirmed = true
    wrapper.vm.replayModuleId = 1
    await wrapper.vm.startReplay()
    await wrapper.vm.refreshReplayStatus()
    await flushPromises()

    expect(getReplay).toHaveBeenCalledWith(1, 9)
    expect(wrapper.vm.latestReplay?.status).toBe('passed')
    expect(wrapper.text()).toContain('android_agent.open_replay_run')

    await wrapper.vm.publishDraft()
    await flushPromises()
    expect(wrapper.text()).toContain('android_agent.open_published_case')
  })

  it('事件按 next_seq / has_more 增量追加，切换会话时重置游标与列表', async () => {
    const eventAt = (seq: number, sessionId = 11) => ({
      id: seq, session_id: sessionId, seq, event_type: 'step', payload: {}, artifact_refs: [], created_at: '2026-11-11T02:00:00Z',
    })
    events
      .mockResolvedValueOnce({ items: [eventAt(1), eventAt(2)], next_seq: 2, has_more: true })
      .mockResolvedValueOnce({ items: [eventAt(3)], next_seq: 3, has_more: false })
      .mockResolvedValueOnce({ items: [eventAt(4)], next_seq: 4, has_more: false })
      .mockResolvedValueOnce({ items: [], next_seq: 4, has_more: false })
      .mockResolvedValueOnce({ items: [eventAt(1, 12)], next_seq: 1, has_more: false })
    const wrapper = mountPanel()
    wrapper.vm.session = sessionFixture
    await flushPromises()

    await wrapper.vm.refreshAll()
    await flushPromises()
    // has_more 为真时继续翻页，游标取上一页的 next_seq
    expect(events.mock.calls.map((call) => call.slice(0, 4))).toEqual([[1, 11, 0, 200], [1, 11, 2, 200]])
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(3)

    await wrapper.vm.refreshAll()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 11, 3, 200)
    expect(wrapper.findAll('.agent-event-row').map((row) => row.attributes('data-seq'))).toEqual(['1', '2', '3', '4'])

    // 没有新事件时列表保持不变
    await wrapper.vm.refreshAll()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 11, 4, 200)
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(4)

    wrapper.vm.session = { ...sessionFixture, id: 12 }
    await flushPromises()
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(0)
    getSession.mockResolvedValue({ ...sessionFixture, id: 12 })
    await wrapper.vm.refreshAll()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 12, 0, 200)
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(1)
  })

  it('刷新在途时切换会话，过期的会话与事件结果被丢弃', async () => {
    let resolveSession: (value: unknown) => void = () => {}
    getSession.mockReturnValueOnce(new Promise((resolve) => { resolveSession = resolve }))
    const wrapper = mountPanel()
    wrapper.vm.session = sessionFixture
    await flushPromises()

    const pendingSession = wrapper.vm.refreshAll()
    await flushPromises()
    expect(getSession).toHaveBeenCalledWith(1, 11)
    wrapper.vm.session = { ...sessionFixture, id: 12, status: 'paused' }
    resolveSession({ ...sessionFixture, status: 'failed' })
    await pendingSession
    await flushPromises()

    expect(wrapper.vm.session?.id).toBe(12)
    expect(wrapper.vm.session?.status).toBe('paused')
    expect(events).not.toHaveBeenCalled()

    // 事件请求在途时切换会话：旧会话的事件不能写进新会话的列表
    let resolveEvents: (value: unknown) => void = () => {}
    getSession.mockResolvedValueOnce({ ...sessionFixture, id: 12, status: 'paused' })
    events.mockReturnValueOnce(new Promise((resolve) => { resolveEvents = resolve }))
    const pendingEvents = wrapper.vm.refreshAll()
    await flushPromises()
    expect(events).toHaveBeenCalledWith(1, 12, 0, 200)
    wrapper.vm.session = { ...sessionFixture, id: 13 }
    resolveEvents({
      items: [{ id: 7, session_id: 12, seq: 7, event_type: 'step', payload: {}, artifact_refs: [], created_at: '2026-11-11T02:00:00Z' }],
      next_seq: 7,
      has_more: false,
    })
    await pendingEvents
    await flushPromises()

    expect(wrapper.vm.session?.id).toBe(13)
    expect(wrapper.findAll('.agent-event-row')).toHaveLength(0)
  })

  it('轮询失败不抛未处理拒绝，标签页隐藏时暂停，会话进入终态后停止', async () => {
    vi.useFakeTimers()
    let visibility: DocumentVisibilityState = 'visible'
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility })
    try {
      const wrapper = mountPanel()
      wrapper.vm.formDeviceId = 5
      wrapper.vm.formPackage = 'com.example.shop'
      wrapper.vm.formGoal = '搜索商品'
      wrapper.vm.formOutcome = '详情页可见'
      await wrapper.vm.createSession()
      await flushPromises()
      expect(getSession).not.toHaveBeenCalled()

      // 后端不可用：本轮静默失败，下一轮照常重试
      getSession.mockRejectedValueOnce(new Error('backend down'))
      await vi.advanceTimersByTimeAsync(3000)
      expect(getSession).toHaveBeenCalledTimes(1)
      await vi.advanceTimersByTimeAsync(3000)
      expect(getSession).toHaveBeenCalledTimes(2)

      visibility = 'hidden'
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(9000)
      expect(getSession).toHaveBeenCalledTimes(2)

      // 重新可见时立即补一次；拿到终态后不再轮询
      getSession.mockResolvedValue({ ...sessionFixture, status: 'completed' })
      visibility = 'visible'
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(0)
      expect(getSession).toHaveBeenCalledTimes(3)
      expect(wrapper.vm.session?.status).toBe('completed')
      await vi.advanceTimersByTimeAsync(12000)
      expect(getSession).toHaveBeenCalledTimes(3)
    } finally {
      delete (document as unknown as Record<string, unknown>).visibilityState
      vi.useRealTimers()
    }
  })

  it.each(['error', 'cancelled', 'skipped', 'dispatch_failed'])(
    '回放进入终态 %s 后停止轮询、刷新草稿并按失败类提示',
    async (terminalStatus) => {
      vi.useFakeTimers()
      try {
        getReplay
          .mockResolvedValueOnce({ id: 9, draft_id: 3, draft_version: 1, status: 'running', case_id: 100, run_id: 200 })
          .mockResolvedValue({ id: 9, draft_id: 3, draft_version: 1, status: terminalStatus, case_id: 100, run_id: 200 })
        const wrapper = mountPanel()
        wrapper.vm.session = { ...sessionFixture, status: 'completed' }
        await wrapper.vm.compileDraft()
        wrapper.vm.replayStateConfirmed = true
        wrapper.vm.replayModuleId = 1
        await wrapper.vm.startReplay()
        await flushPromises()
        listSessionDrafts.mockClear()

        // 会话已是终态：只轮询回放，不再拉会话
        await vi.advanceTimersByTimeAsync(3000)
        expect(getReplay).toHaveBeenCalledTimes(1)
        expect(wrapper.vm.latestReplay?.status).toBe('running')
        expect(listSessionDrafts).not.toHaveBeenCalled()

        await vi.advanceTimersByTimeAsync(3000)
        expect(getReplay).toHaveBeenCalledTimes(2)
        expect(wrapper.vm.latestReplay?.status).toBe(terminalStatus)
        expect(listSessionDrafts).toHaveBeenCalledWith(1, 11)
        expect(wrapper.find('.agent-replay-hint').text()).toBe(`android_agent.replay_status_hint.${terminalStatus}`)

        await vi.advanceTimersByTimeAsync(12000)
        expect(getReplay).toHaveBeenCalledTimes(2)
        expect(getSession).not.toHaveBeenCalled()
      } finally {
        vi.useRealTimers()
      }
    },
  )

  it('会话终态后编辑草稿、发起回放与保存用例会补拉新写入的事件', async () => {
    const eventAt = (seq: number, eventType: string) => ({
      id: seq, session_id: 11, seq, event_type: eventType, payload: {}, artifact_refs: [], created_at: '2026-11-11T02:00:00Z',
    })
    const wrapper = mountPanel()
    // 会话已是终态：轮询不再拉会话与事件，只能靠各操作自己补拉
    wrapper.vm.session = { ...sessionFixture, status: 'completed' }
    await wrapper.vm.compileDraft()
    await flushPromises()
    expect(wrapper.findAll('.agent-event-row').map((row) => row.attributes('data-seq'))).toEqual(['1'])

    events.mockResolvedValueOnce({ items: [eventAt(2, 'draft_edited')], next_seq: 2, has_more: false })
    wrapper.vm.startEditDraft()
    wrapper.vm.editAssertions = [{ type: 'element_visible', resource_id: 'com.example.shop:id/updated' }]
    await wrapper.vm.saveDraftEdits()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 11, 1, 200)

    events.mockResolvedValueOnce({ items: [eventAt(3, 'replay_queued')], next_seq: 3, has_more: false })
    wrapper.vm.replayStateConfirmed = true
    wrapper.vm.replayModuleId = 1
    await wrapper.vm.startReplay()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 11, 2, 200)

    events.mockResolvedValueOnce({ items: [eventAt(4, 'draft_published')], next_seq: 4, has_more: false })
    await wrapper.vm.publishDraft()
    await flushPromises()
    expect(events).toHaveBeenLastCalledWith(1, 11, 3, 200)
    expect(wrapper.findAll('.agent-event-row').map((row) => row.attributes('data-seq'))).toEqual(['1', '2', '3', '4'])

    // 事件补拉失败不影响操作本身的结果
    events.mockRejectedValueOnce(new Error('backend down'))
    await wrapper.vm.publishDraft()
    await flushPromises()
    expect(wrapper.vm.publishedCaseId).toBe(100)
    expect(wrapper.vm.errorMessage).toBe('')
  })

  it('默认折叠 AI 探索预算编辑器并始终展示预算限制、超限提示和当前模型，支持按需展开收起', async () => {
    listModels.mockResolvedValueOnce([
      { id: 8, name: 'GPT-4o Vision', provider: 'openai', model_name: 'gpt-4o', enabled: true, supports_vision: true },
    ])
    const wrapper = mountPanel()
    await flushPromises()

    const toggleBtn = wrapper.find('[data-testid="toggle-budget-editor"]')
    const summaryStrip = wrapper.find('[data-testid="agent-budget-summary"]')
    const editorBody = wrapper.find('[data-testid="agent-budget-editor"]')
    const limitsEl = wrapper.find('[data-testid="agent-budget-limits"]')
    const warningEl = wrapper.find('[data-testid="agent-budget-warning"]')
    const modelEl = wrapper.find('[data-testid="agent-budget-model"]')

    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(editorBody.attributes('style')).toContain('display: none')
    expect(summaryStrip.exists()).toBe(true)
    expect(limitsEl.text()).toContain('30 / 100')
    expect(limitsEl.text()).toContain('40 / 120')
    expect(warningEl.text()).toContain('达到任一预算即停止')
    expect(warningEl.classes()).not.toContain('is-warning')
    expect(modelEl.text()).toContain('GPT-4o Vision (gpt-4o)')

    // 展开预算编辑器后仍保留摘要条
    await toggleBtn.trigger('click')
    await flushPromises()
    expect(toggleBtn.attributes('aria-expanded')).toBe('true')
    expect(editorBody.attributes('style') || '').not.toContain('display: none')
    expect(summaryStrip.exists()).toBe(true)

    const vm = wrapper.vm as unknown as { formMaxSteps: number; formLlmConfigId: number | undefined }

    // 修改预算超过硬上限时高亮超限警告
    vm.formMaxSteps = 120
    await flushPromises()
    expect(limitsEl.text()).toContain('120 / 100')
    expect(warningEl.classes()).toContain('is-warning')
    expect(warningEl.text()).toContain('超限提示')

    // 再次收起并清空模型时，摘要仍显示未选择模型与限制
    vm.formMaxSteps = 30
    vm.formLlmConfigId = undefined
    await toggleBtn.trigger('click')
    await flushPromises()
    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(editorBody.attributes('style')).toContain('display: none')
    expect(modelEl.text()).toContain('未选择模型')
    expect(limitsEl.text()).toContain('30 / 100')
  })

  it('[P3-02 A01] merges intro and empty-session guidance into one banner, keeps goal/outcome visible, and renders compact empty vars with sticky footer', async () => {
    const wrapper = mountPanel()
    await flushPromises()

    // Single merged onboarding banner; separate header description hidden when 0 sessions
    expect(wrapper.find('[data-testid="agent-onboarding-banner"]').exists()).toBe(true)
    expect(wrapper.find('.agent-description').exists()).toBe(false)

    // Goal & Success criteria remain visible together
    expect(wrapper.find('#agent-goal-input').exists()).toBe(true)
    expect(wrapper.find('#agent-outcome-input').exists()).toBe(true)

    // 0 variables renders ONLY compact add button (no variables card/list)
    const varsSection = wrapper.find('[data-testid="agent-vars-section"]')
    expect(varsSection.classes()).toContain('is-empty')
    expect(varsSection.find('[data-testid="add-var-btn"]').exists()).toBe(true)
    expect(varsSection.find('[data-testid="agent-vars-list"]').exists()).toBe(false)
    expect(varsSection.find('[data-testid="toggle-vars-editor"]').exists()).toBe(false)

    // Sticky footer inside setup scroll container exposes create CTA, disabled reason, and privacy notice
    const footer = wrapper.find('[data-testid="agent-setup"] [data-testid="agent-setup-footer"]')
    expect(footer.exists()).toBe(true)
    expect(footer.text()).toContain('android_agent.sensitive_hint')
    expect(footer.find('[data-testid="setup-disabled-reason"]').text()).toContain('android_agent.setup_required')
    expect(footer.find('[data-testid="create-session-btn"]').attributes('disabled')).toBeDefined()

    // When active session exists, zero-session banner clears and status/controls remain visible
    wrapper.vm.session = { ...sessionFixture, status: 'paused', controller: 'manual' }
    await flushPromises()
    expect(wrapper.find('[data-testid="agent-onboarding-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="agent-manual-console"]').exists()).toBe(true)
  })

  it('[P3-02 A02] preserves entered variables across collapse/expand and keeps budget summary and over-limit warning visible when collapsed', async () => {
    listModels.mockResolvedValueOnce([
      { id: 8, name: 'GPT-4o Vision', provider: 'openai', model_name: 'gpt-4o', enabled: true, supports_vision: true },
    ])
    const wrapper = mountPanel()
    await flushPromises()

    // Add variable via compact button -> shows count + expanded list
    await wrapper.find('[data-testid="add-var-btn"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="agent-vars-count"]').text()).toContain('1')
    expect(wrapper.find('[data-testid="agent-vars-list"]').attributes('style') || '').not.toContain('display: none')

    const vm = wrapper.vm as unknown as {
      formVars: Array<{ key: string; value: string }>
      formMaxSteps: number
      formMaxCalls: number
    }
    vm.formVars[0] = { key: 'username', value: 'alice' }

    // Collapse variables and re-expand -> entered values preserved
    const toggleVarsBtn = wrapper.find('[data-testid="toggle-vars-editor"]')
    await toggleVarsBtn.trigger('click')
    await flushPromises()
    expect(toggleVarsBtn.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-testid="agent-vars-list"]').attributes('style')).toContain('display: none')
    expect(vm.formVars[0]).toEqual({ key: 'username', value: 'alice' })

    await toggleVarsBtn.trigger('click')
    await flushPromises()
    expect(toggleVarsBtn.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-testid="agent-vars-list"]').attributes('style') || '').not.toContain('display: none')
    expect(vm.formVars[0]).toEqual({ key: 'username', value: 'alice' })

    // Budget over-limit warning stays visible even when budget editor is collapsed
    await wrapper.find('[data-testid="toggle-budget-editor"]').trigger('click')
    vm.formMaxCalls = 150
    await flushPromises()
    await wrapper.find('[data-testid="toggle-budget-editor"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-testid="toggle-budget-editor"]').attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-testid="agent-budget-limits"]').text()).toContain('30 / 100 · 调用 150 / 120')
    expect(wrapper.find('[data-testid="agent-budget-warning"]').classes()).toContain('is-warning')
    expect(wrapper.find('[data-testid="agent-budget-warning"]').text()).toContain('超限提示')
    expect(wrapper.find('[data-testid="agent-budget-model"]').text()).toContain('GPT-4o Vision (gpt-4o)')
  })

  it('[P3-02 A03] validates missing fields, out-of-bounds budgets, and valid boundary limits without creating invalid sessions', async () => {
    const wrapper = mountPanel()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      formDeviceId: number | undefined
      formPackage: string
      formGoal: string
      formOutcome: string
      formMaxSteps: number
      formMaxCalls: number
      canCreate: boolean
      createDisabledReason: string
      createSession: () => Promise<void>
    }

    // Missing required fields
    vm.formDeviceId = 5
    vm.formPackage = 'com.example.shop'
    vm.formGoal = '搜索商品'
    vm.formOutcome = ''
    await flushPromises()
    expect(vm.canCreate).toBe(false)
    expect(vm.createDisabledReason).toContain('成功条件')
    await vm.createSession()
    expect(createSession).not.toHaveBeenCalled()

    // Out-of-bounds budget (over max and below min)
    vm.formOutcome = '打开详情页'
    vm.formMaxSteps = 101
    await flushPromises()
    expect(vm.canCreate).toBe(false)
    expect(vm.createDisabledReason).toContain('步数需在 1–100')
    await vm.createSession()
    expect(createSession).not.toHaveBeenCalled()

    vm.formMaxSteps = 0
    vm.formMaxCalls = 121
    await flushPromises()
    expect(vm.canCreate).toBe(false)
    expect(vm.createDisabledReason).toContain('调用需在 1–120')
    await vm.createSession()
    expect(createSession).not.toHaveBeenCalled()

    // Valid lower boundary (1, 1) and upper boundary (100, 120)
    vm.formMaxSteps = 1
    vm.formMaxCalls = 1
    await flushPromises()
    expect(vm.canCreate).toBe(true)
    expect(vm.createDisabledReason).toBe('')

    vm.formMaxSteps = 100
    vm.formMaxCalls = 120
    await flushPromises()
    expect(vm.canCreate).toBe(true)
    await vm.createSession()
    expect(createSession).toHaveBeenCalledTimes(1)
    expect(createSession).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ budget: { max_steps: 100, max_calls: 120 } }),
      expect.any(String),
    )
  })

  it('[P3-02 A04] preserves single-submit guard during in-flight creation with sticky footer inside scroll container', async () => {
    let resolveCreate!: (value: typeof sessionFixture) => void
    createSession.mockImplementationOnce(
      () => new Promise<typeof sessionFixture>((resolve) => { resolveCreate = resolve }),
    )
    const wrapper = mountPanel()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      formDeviceId: number | undefined
      formPackage: string
      formGoal: string
      formOutcome: string
      createSession: () => Promise<void>
    }
    vm.formDeviceId = 5
    vm.formPackage = 'com.example.shop'
    vm.formGoal = '搜索商品'
    vm.formOutcome = '打开详情页'
    await flushPromises()

    const createBtn = wrapper.find('[data-testid="create-session-btn"]')
    const firstCall = vm.createSession()
    await flushPromises()
    expect(createBtn.attributes('disabled')).toBeDefined()

    // Second concurrent attempt must be ignored
    await createBtn.trigger('click')
    await vm.createSession()
    expect(createSession).toHaveBeenCalledTimes(1)

    resolveCreate(sessionFixture)
    await firstCall
    await flushPromises()
    expect(wrapper.vm.session?.id).toBe(11)
  })

  it('discards stale in-flight createSession response and resets budget state when switching projects', async () => {
    let resolveCreate!: (value: typeof sessionFixture) => void
    createSession.mockImplementationOnce(
      () => new Promise<typeof sessionFixture>((resolve) => { resolveCreate = resolve }),
    )
    const wrapper = mountPanel()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      formDeviceId: number | undefined
      formPackage: string
      formGoal: string
      formOutcome: string
      formMaxSteps: number
      formMaxCalls: number
      budgetExpanded: boolean
      session: typeof sessionFixture | null
      createSession: () => Promise<void>
    }
    vm.formDeviceId = 5
    vm.formPackage = 'com.example.shop'
    vm.formGoal = '搜索商品'
    vm.formOutcome = '打开详情页'
    vm.budgetExpanded = true
    vm.formMaxSteps = 80
    vm.formMaxCalls = 90
    await flushPromises()

    const pendingCreate = vm.createSession()
    await flushPromises()

    // Switch to project 2 while createSession for project 1 is still in flight
    await wrapper.setProps({ projectId: 2 })
    await flushPromises()

    expect(vm.formMaxSteps).toBe(30)
    expect(vm.formMaxCalls).toBe(40)
    expect(vm.budgetExpanded).toBe(false)

    // Late response from project 1 must be ignored
    events.mockClear()
    resolveCreate(sessionFixture)
    await pendingCreate
    await flushPromises()

    expect(vm.session).toBeNull()
    expect(events).not.toHaveBeenCalledWith(1, 11, expect.anything(), expect.anything())
  })

  it('renders em-dash instead of null in collapsed budget summary and rejects non-integer budgets', async () => {
    const wrapper = mountPanel()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      formDeviceId: number | undefined
      formPackage: string
      formGoal: string
      formOutcome: string
      formMaxSteps: number | null
      formMaxCalls: number | null
      canCreate: boolean
      isFormBudgetOverLimit: boolean
      createSession: () => Promise<void>
    }
    vm.formDeviceId = 5
    vm.formPackage = 'com.example.shop'
    vm.formGoal = '搜索商品'
    vm.formOutcome = '打开详情页'
    vm.formMaxSteps = null
    await flushPromises()

    const limitsText = wrapper.find('[data-testid="agent-budget-limits"]').text()
    expect(limitsText).toContain('步数 — / 100')
    expect(limitsText).not.toContain('null')
    expect(vm.isFormBudgetOverLimit).toBe(true)
    expect(vm.canCreate).toBe(false)

    vm.formMaxSteps = 10.5
    await flushPromises()
    expect(vm.isFormBudgetOverLimit).toBe(true)
    expect(vm.canCreate).toBe(false)
    await vm.createSession()
    expect(createSession).not.toHaveBeenCalled()
  })
})
