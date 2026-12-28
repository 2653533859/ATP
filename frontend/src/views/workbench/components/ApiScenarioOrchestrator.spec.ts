import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ApiScenarioOrchestrator from './ApiScenarioOrchestrator.vue'

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { id: 1, role: 'admin' } }),
}))

const {
  getVariables,
  previewRequest,
  suggestAssertions,
  suggestScenarioAssertions,
  apiScenarioCreate,
  apiScenarioUpdate,
  apiScenarioRecordRun,
  precheck,
  createDebugSession,
  executeDebugSession,
  recheckDebugAssertions,
  previewSourceCaseSync,
  startDebug,
} = vi.hoisted(() => ({
  getVariables: vi.fn(),
  previewRequest: vi.fn(),
  suggestAssertions: vi.fn(),
  suggestScenarioAssertions: vi.fn(),
  apiScenarioCreate: vi.fn().mockResolvedValue({ id: 90, name: '新场景', steps: [] }),
  apiScenarioUpdate: vi.fn().mockResolvedValue({ id: 90, name: '新场景', steps: [] }),
  apiScenarioRecordRun: vi.fn().mockResolvedValue({}),
  precheck: vi.fn(),
  createDebugSession: vi.fn(),
  executeDebugSession: vi.fn(),
  recheckDebugAssertions: vi.fn(),
  previewSourceCaseSync: vi.fn(),
  startDebug: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  ApiOutlined: () => null,
  FileAddOutlined: () => null,
  FilterOutlined: () => null,
  MinusCircleOutlined: () => null,
  PlayCircleOutlined: () => null,
  PlusOutlined: () => null,
  ReloadOutlined: () => null,
  SendOutlined: () => null,
  ThunderboltOutlined: () => null,
  ClusterOutlined: () => null,
  DownOutlined: () => null,
  FormatPainterOutlined: () => null,
  CopyOutlined: () => null,
  ArrowUpOutlined: () => null,
  ArrowDownOutlined: () => null,
  DeleteOutlined: () => null,
  MoreOutlined: () => null,
  HolderOutlined: () => null,
  CheckCircleOutlined: () => null,
  CloseCircleOutlined: () => null,
  SaveOutlined: () => null,
}))
vi.mock('vuedraggable', () => ({
  default: defineComponent({
    name: 'draggable',
    props: ['modelValue'],
    setup: (props, { slots }) => () =>
      h('div', (props.modelValue || []).map((element: unknown, index: number) => slots.item?.({ element, index }))),
  }),
}))
vi.mock('@/api', () => ({
  apiScenarioApi: {
    create: apiScenarioCreate,
    update: apiScenarioUpdate,
    recordRun: apiScenarioRecordRun,
    executeDag: vi.fn(),
    precheck,
    createDebugSession,
    executeDebugSession,
    recheckDebugAssertions,
    deleteDebugSession: vi.fn().mockResolvedValue(undefined),
    previewSourceCaseSync,
    startDebug,
  },
  caseApi: {
    previewRequest,
    suggestAssertions,
    suggestScenarioAssertions,
  },
  environmentApi: {
    getVariables,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: passthrough('AButton'),
  ACheckbox: passthrough('ACheckbox'),
  ACheckboxGroup: passthrough('ACheckboxGroup'),
  ACol: passthrough('ACol'),
  ADescriptions: passthrough('ADescriptions'),
  ADescriptionsItem: passthrough('ADescriptionsItem'),
  ADivider: passthrough('ADivider'),
  ADrawer: passthrough('ADrawer'),
  ADropdown: passthrough('ADropdown'),
  ADropdownButton: passthrough('ADropdownButton'),
  AEmpty: passthrough('AEmpty'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputNumber: passthrough('AInputNumber'),
  AInputPassword: passthrough('AInputPassword'),
  AInputSearch: passthrough('AInputSearch'),
  AMenu: passthrough('AMenu'),
  AMenuDivider: passthrough('AMenuDivider'),
  AMenuItem: passthrough('AMenuItem'),
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  APopover: passthrough('APopover'),
  ARadioButton: passthrough('ARadioButton'),
  ARadioGroup: passthrough('ARadioGroup'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATable: passthrough('ATable'),
  ATabPane: passthrough('ATabPane'),
  ATabs: passthrough('ATabs'),
  ATag: passthrough('ATag'),
  ATextarea: passthrough('ATextarea'),
  ATooltip: passthrough('ATooltip'),
  ATree: passthrough('ATree'),
  KvEditor: passthrough('KvEditor'),
}

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  getVariables.mockResolvedValue([
    { key: 'base_url', value: 'https://stg.example.com' },
    { key: 'api_ver', value: 'v2' },
  ])
  previewRequest.mockResolvedValue({
    status_code: 200,
    duration_ms: 15,
    headers: { 'content-type': 'text/plain' },
    body: 'user id=42 ok',
  })
})

describe('ApiScenarioOrchestrator regressions', () => {
  const baseProps = { projectId: 1, moduleId: 10, canModify: true, cases: [], environments: [] }

  function runScenario(id: number) {
    return {
      id, name: '场景' + id, project_id: 1, scenario_code: 'SC-' + id, version: 7, env_id: id,
      description: '', step_count: 2, created_at: '', updated_at: '',
      steps: [
        { uid: 'read', name: '查询', method: 'GET', url: '/check' + id,
          extractions: [{ type: 'jsonpath', variable: 'order', expression: '$.id' }] },
        { uid: 'write', name: '提交', method: 'POST', url: '/write' + id + '/{{order}}',
          headers: { 'X-Source': '{{source}}' }, body: { value: 'original' }, body_type: 'json' },
      ],
    }
  }

  async function mountRunningScenario() {
    getVariables.mockImplementation(async (id: number) => [
      { key: 'base_url', value: 'https://env' + id + '.example.com' },
      { key: 'source', value: 'env' + id },
    ])
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: { ...baseProps, initialScenario: runScenario(1), environments: [1, 2].map(id => ({
        id, project_id: 1, name: 'env' + id, created_at: '', updated_at: '',
      })) },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      handleRunScenario: () => Promise<void>
      debugCurrentStep: (mode: 'single' | 'through') => Promise<void>
      selectStep: (uid: string) => void
      markDirty: () => void
      selectedEnvId: number
      steps: Array<{ uid: string; body: { value: string } }>
      editingCaseId: number
      editingScenarioVersion: number
      selectedStepUid: string
      runtimeVariables: Record<string, string>
      stepDebugResults: Record<string, unknown>
      isDirty: boolean
    }
    return { wrapper, vm }
  }

  async function mountBranching() {
    const original = {
      ...runScenario(1), env_id: null, step_count: 4,
      steps: [
        { uid: 'read', method: 'GET', url: '/check', depends_on: [] },
        { uid: 'submit', method: 'POST', url: '/write', depends_on: [0] },
        { uid: 'other', method: 'GET', url: '/independent', depends_on: [] },
        { uid: 'confirm', method: 'POST', url: '/confirm', depends_on: [0, 1] },
      ],
    }
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: { ...baseProps, initialScenario: original }, global: { stubs: globalStubs },
    })
    await flushPromises()
    return { wrapper, vm: wrapper.vm as any, original }
  }

  it.each(['run', 'through', 'transport'] as const)('blocks dependent writes and keeps independent branches in %s', async mode => {
    const { wrapper, vm } = await mountBranching()
    if (mode === 'transport') previewRequest.mockRejectedValueOnce(new Error('offline'))
    else previewRequest.mockResolvedValueOnce({ status_code: 409, body: 'no', headers: {}, duration_ms: 3 })
    vm.selectStep(vm.steps[3].uid)
    if (mode === 'through') await vm.debugCurrentStep('through')
    else await vm.handleRunScenario()
    expect(previewRequest.mock.calls.map(call => call[1].url)).toEqual(['/check', '/independent'])
    expect(vm.stepDebugResults.submit).toMatchObject({ skipped: true, passed: false })
    expect(vm.stepDebugResults.confirm).toMatchObject({ skipped: true, passed: false })
    expect(vm.stepDebugResults.other.passed).toBe(true)
    if (mode === 'through') expect(apiScenarioRecordRun).not.toHaveBeenCalled()
    else expect(apiScenarioRecordRun).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ status: 'failed' }))
    wrapper.unmount()
  })

  it('retires failed and skipped results on save and shows only the new version after rerun', async () => {
    const { wrapper, vm } = await mountBranching()
    previewRequest.mockResolvedValueOnce({ status_code: 409, body: 'old', headers: {}, duration_ms: 3 })
    await vm.handleRunScenario()
    vm.selectStep('read')
    await flushPromises()
    expect(vm.stepDebugResults.read.passed).toBe(false)
    expect(vm.stepDebugResults.submit.skipped).toBe(true)
    expect(wrapper.findAll('.step-card-status')).toHaveLength(4)
    vm.runtimeVariables = { previous: 'old' }
    vm.steps[0].url = '/corrected'
    vm.markDirty()
    await flushPromises()
    // 编辑期间允许从旧响应取值，但不把它当作草稿的校验结果。
    expect(wrapper.findAll('.step-card-status')).toHaveLength(0)
    expect(vm.currentDebugResult.body).toBe('old')
    expect(wrapper.get('[data-test="step-response-pane"]').text()).toContain('api_scenario.ui_previous_response')
    apiScenarioUpdate.mockResolvedValueOnce({ id: 1, version: 8 })
    await vm.handleSaveScenario()
    expect(vm.currentDebugResult).toBeNull()
    expect(vm.stepDebugResults).toEqual({})
    expect(vm.runtimeVariables).toEqual({})
    expect(vm.selectedStepUid).toBe('read')
    expect(apiScenarioRecordRun).toHaveBeenCalledTimes(1)
    await vm.handleRunScenario()
    expect(apiScenarioRecordRun).toHaveBeenLastCalledWith(1, expect.objectContaining({ status: 'passed', version: 8 }))
    expect(vm.stepDebugResults.submit.passed).toBe(true)
    expect(wrapper.findAll('.step-card-status')).toHaveLength(4)
    wrapper.unmount()
  })

  it('preserves cached response tools on failed save and ignores a late response after a manual save', async () => {
    const { wrapper, vm } = await mountBranching()
    await vm.handleRunScenario()
    vm.markDirty()
    apiScenarioUpdate.mockRejectedValueOnce(new Error('conflict'))
    await vm.handleSaveScenario()
    expect(vm.isDirty).toBe(true)
    expect(vm.currentDebugResult).not.toBeNull()

    let complete!: (value: { executed: unknown[] }) => void
    createDebugSession.mockResolvedValueOnce({ session_id: 'draft-session' })
    executeDebugSession.mockReturnValueOnce(new Promise(resolve => { complete = resolve }))
    const batch = vm.runBatchAiSuggest()
    await flushPromises()
    apiScenarioUpdate.mockResolvedValueOnce({ id: 1, version: 8 })
    await vm.handleSaveScenario()
    complete({ executed: [{ step_uid: 'read', status: 'passed', response: { status_code: 200 } }] })
    await batch
    expect(vm.stepDebugResults).toEqual({})
    expect(suggestScenarioAssertions).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('preserves disabled steps without sending them or dependent writes', async () => {
    const { wrapper, vm, original } = await mountBranching()
    const steps = original.steps.map((s, i) => i ? s : { ...s, disabled: true, assertions: [] })
    await wrapper.setProps({ initialScenario: { ...original, steps } })
    apiScenarioUpdate.mockResolvedValueOnce({ ...original, steps })
    await vm.handleSaveScenario()
    expect(apiScenarioUpdate.mock.calls[0][1].steps[0].disabled).toBe(true)
    expect(vm.buildScenarioDebugStepsPayload()[0].disabled).toBe(true)
    await vm.handleRunScenario()
    expect(previewRequest.mock.calls.map(call => call[1].url)).toEqual(['/independent'])
    expect(vm.stepDebugResults.read.skipped).toBe(true)
    expect(vm.stepDebugResults.submit.skipped).toBe(true)
    expect(vm.stepDebugResults.confirm.skipped).toBe(true)
    expect(apiScenarioRecordRun).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ status: 'passed' }))
    wrapper.unmount()
  })

  it('records a skipped run if no request can execute', async () => {
    const { wrapper, vm, original } = await mountBranching()
    const steps = original.steps.map(s => ({ ...s, disabled: true }))
    await wrapper.setProps({ initialScenario: { ...original, steps } })
    await vm.handleRunScenario()
    expect(previewRequest).not.toHaveBeenCalled()
    expect(apiScenarioRecordRun).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ status: 'skipped' }))
    wrapper.unmount()
  })

  it('chains a newly appended request without overwriting existing independent branches', async () => {
    const { wrapper, vm } = await mountBranching()
    vm.addBlankStep()
    expect(vm.steps.map((s: any) => s.depends_on)).toEqual([[], [0], [], [0, 1], [3]])
    wrapper.unmount()
  })

  it('preserves identity and explicit edges across drag, deletion, duplication, save and reopen', async () => {
    const { wrapper, vm, original } = await mountBranching()
    const [read, submit, other, confirm] = vm.steps
    wrapper.getComponent({ name: 'draggable' }).vm.$emit('update:modelValue', [other, read, submit, confirm])
    await flushPromises()
    expect(vm.steps.map((s: any) => s.depends_on)).toEqual([[], [], [1], [1, 2]])
    vm.handleStepAction('remove', 1)
    vm.handleStepAction('up', 2)
    expect(vm.steps.map((s: any) => s.uid)).toEqual(['other', 'read', 'submit', 'confirm'])
    vm.handleStepAction('remove', 0)
    vm.handleStepAction('duplicate', 1)
    expect(vm.steps[2].uid).not.toBe('submit')
    await vm.handleSaveScenario()
    const saved = apiScenarioUpdate.mock.calls[0][1].steps
    expect(saved.map((s: any) => s.depends_on)).toEqual([[], [0], [0], [0, 1]])
    await wrapper.setProps({ initialScenario: { ...original, steps: saved } })
    expect(vm.steps.map((s: any) => s.uid)).toEqual(saved.map((s: any) => s.uid))
    expect(vm.buildScenarioDagNodes().map((n: any) => n.depends_on)).toEqual([[], ['step_1'], ['step_1'], ['step_1', 'step_2']])
    expect(vm.buildScenarioDebugStepsPayload().map((s: any) => s.depends_on)).toEqual([[], [0], [0], [0, 1]])
    wrapper.unmount()
  })

  it('single debug requires a fresh passing dependency and never auto-replays it', async () => {
    const { wrapper, vm } = await mountBranching()
    vm.selectStep(vm.steps[1].uid)
    await vm.debugCurrentStep('single')
    expect(previewRequest).not.toHaveBeenCalled()
    vm.selectStep(vm.steps[0].uid)
    await vm.debugCurrentStep('single')
    vm.selectStep(vm.steps[1].uid)
    await vm.debugCurrentStep('single')
    expect(previewRequest.mock.calls.map(call => call[1].url)).toEqual(['/check', '/write'])
    vm.steps[0].url = '/updated'
    vm.markDirty()
    await vm.debugCurrentStep('single')
    expect(previewRequest).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it.each([{ depends_on: [1] }, { assertions: [null] }, { assertions: [] }, { assertions: [{}] }])(
    'rejects a malformed plan before the first request %o', async invalid => {
      const { wrapper, vm, original } = await mountBranching()
      await wrapper.setProps({ initialScenario: {
        ...original, steps: [original.steps[0], { ...original.steps[1], ...invalid }],
      } })
      await flushPromises()
      await vm.handleRunScenario()
      expect(previewRequest).not.toHaveBeenCalled()
      expect(apiScenarioRecordRun).not.toHaveBeenCalled()
      wrapper.unmount()
    },
  )

  function delayFirstRequest() {
    let release!: () => void
    previewRequest.mockImplementationOnce(() => new Promise(resolve => {
      release = () => resolve({ status_code: 200, body: '{"id":42}', headers: {}, duration_ms: 3 })
    }))
    return () => release()
  }

  it.each(['run', 'through'] as const)('keeps %s on the original steps and environment after switching scenarios', async (mode) => {
    const { wrapper, vm } = await mountRunningScenario()
    const release = delayFirstRequest()
    vm.selectStep(vm.steps[1].uid)
    const running = mode === 'run' ? vm.handleRunScenario() : vm.debugCurrentStep('through')
    await flushPromises()
    expect(previewRequest).toHaveBeenCalledTimes(1)
    await wrapper.setProps({ initialScenario: runScenario(2) })
    await flushPromises()
    release()
    await running
    expect(previewRequest.mock.calls.map(call => call[1])).toEqual([
      expect.objectContaining({ url: 'https://env1.example.com/check1', env_id: 1 }),
      expect.objectContaining({
        url: 'https://env1.example.com/write1/42', env_id: 1, headers: { 'X-Source': 'env1' },
      }),
    ])
    if (mode === 'run') {
      expect(apiScenarioRecordRun).toHaveBeenCalledTimes(1)
      expect(apiScenarioRecordRun).toHaveBeenCalledWith(1, expect.objectContaining({ status: 'passed', version: 7 }))
    } else expect(apiScenarioRecordRun).not.toHaveBeenCalled()
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(vm.editingCaseId).toBe(2)
    expect(vm.selectedStepUid).toBe(vm.steps[0].uid)
    expect(vm.runtimeVariables).toEqual({})
    expect(vm.stepDebugResults).toEqual({})
    wrapper.unmount()
  })

  it('isolates nested edits, environment changes and overlapping triggers during a run', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    const release = delayFirstRequest()
    const running = vm.handleRunScenario()
    await flushPromises()
    vm.steps[1].body.value = 'edited'
    vm.selectedEnvId = 2
    await flushPromises()
    await vm.handleRunScenario()
    await vm.debugCurrentStep('single')
    release()
    await running
    expect(previewRequest).toHaveBeenCalledTimes(2)
    expect(previewRequest.mock.calls[1][1]).toMatchObject({
      url: 'https://env1.example.com/write1/42', env_id: 1, body: { value: 'original' },
    })
    expect(vm.runtimeVariables).toEqual({})
    expect(apiScenarioRecordRun).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('does not attach a late auto-save to the new scenario or start its requests', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    let release!: () => void
    apiScenarioUpdate.mockImplementationOnce(() => new Promise(resolve => {
      release = () => resolve({ id: 1, version: 8 })
    }))
    vm.isDirty = true
    const running = vm.handleRunScenario()
    await flushPromises()
    await wrapper.setProps({ initialScenario: runScenario(2) })
    await flushPromises()
    release()
    await running
    expect(previewRequest).not.toHaveBeenCalled()
    expect(apiScenarioRecordRun).not.toHaveBeenCalled()
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(vm.editingCaseId).toBe(2)
    expect(vm.editingScenarioVersion).toBe(7)
    wrapper.unmount()
  })

  it.each(['project', 'unmount', 'permission'] as const)('stops dispatching after %s invalidates the run', async (reason) => {
    const { wrapper, vm } = await mountRunningScenario()
    const release = delayFirstRequest()
    const running = vm.handleRunScenario()
    await flushPromises()
    if (reason === 'unmount') {
      wrapper.unmount()
    } else if (reason === 'project') {
      await wrapper.setProps({ projectId: 2, initialScenario: null, environments: [] })
      await wrapper.setProps({ projectId: 1, initialScenario: runScenario(1) })
    } else {
      await wrapper.setProps({ canModify: false })
      await wrapper.setProps({ canModify: true })
    }
    release()
    await running
    expect(previewRequest).toHaveBeenCalledTimes(1)
    expect(apiScenarioRecordRun).not.toHaveBeenCalled()
    if (reason !== 'unmount') wrapper.unmount()
  })

  it('keeps a late failure on the original version after switching away and back', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    let rejectFirst!: (reason: Error) => void
    previewRequest.mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectFirst = reject }))
    const running = vm.handleRunScenario()
    await flushPromises()
    await wrapper.setProps({ initialScenario: runScenario(2) })
    await wrapper.setProps({ initialScenario: { ...runScenario(1), version: 8 } })
    await flushPromises()
    rejectFirst(new Error('offline'))
    await running
    expect(apiScenarioRecordRun).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ status: 'failed', version: 7 }))
    expect(vm.editingScenarioVersion).toBe(8)
    expect(vm.stepDebugResults).toEqual({})
    expect(vm.runtimeVariables).toEqual({})
    wrapper.unmount()
  })

  it('does not use the previous environment when the next saved scenario explicitly has none', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    await wrapper.setProps({ initialScenario: { ...runScenario(2), env_id: null } })
    await flushPromises()
    await vm.debugCurrentStep('single')
    expect(previewRequest.mock.calls[0][1]).toMatchObject({ url: '/check2', env_id: null })
    wrapper.unmount()
  })

  it('keeps newer edits dirty and cancels execution while an older draft is saving', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    let release!: () => void
    apiScenarioUpdate.mockImplementationOnce(() => new Promise(resolve => {
      release = () => resolve({ id: 1, version: 8 })
    }))
    vm.isDirty = true
    const running = vm.handleRunScenario()
    await flushPromises()
    vm.steps[1].body.value = 'new'
    vm.markDirty()
    release()
    await running
    expect(apiScenarioUpdate.mock.calls[0][1].steps[1].body.value).toBe('original')
    expect(vm.editingScenarioVersion).toBe(8)
    expect(vm.isDirty).toBe(true)
    expect(previewRequest).not.toHaveBeenCalled()
    expect(apiScenarioRecordRun).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('records the returned version after successfully saving before a run', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    apiScenarioUpdate.mockResolvedValueOnce({ id: 1, version: 8 })
    vm.isDirty = true
    await vm.handleRunScenario()
    expect(apiScenarioUpdate).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ version: 7 }))
    expect(apiScenarioRecordRun).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ status: 'passed', version: 8 }))
    expect(Object.keys(vm.stepDebugResults)).toHaveLength(2)
    expect(vm.isDirty).toBe(false)
    wrapper.unmount()
  })

  it('does not retry a rejected run record as a failed execution', async () => {
    const { wrapper, vm } = await mountRunningScenario()
    apiScenarioRecordRun.mockRejectedValueOnce(new Error('version conflict'))
    await vm.handleRunScenario()
    expect(apiScenarioRecordRun).toHaveBeenCalledTimes(1)
    expect(apiScenarioRecordRun).toHaveBeenCalledWith(1, expect.objectContaining({ status: 'passed', version: 7 }))
    wrapper.unmount()
  })

  it('opens a saved scenario directly and preserves its version when restoring the draft', async () => {
    const initialScenario = {
      id: 90, name: '订单查询', version: 7, project_id: 1, scenario_code: 'SC-90',
      steps: [{ name: '列表', method: 'GET', url: '/orders' }],
      step_count: 1, description: '', created_at: '', updated_at: '',
    }
    const first = mount(ApiScenarioOrchestrator, {
      props: { ...baseProps, initialScenario }, global: { stubs: globalStubs },
    })
    await flushPromises()
    first.unmount()

    const restored = mount(ApiScenarioOrchestrator, { props: baseProps, global: { stubs: globalStubs } })
    const vm = restored.vm as unknown as { handleSaveScenario: () => Promise<number> }
    await vm.handleSaveScenario()
    expect(apiScenarioUpdate).toHaveBeenCalledWith(90, expect.objectContaining({ name: '订单查询', version: 7 }))
    restored.unmount()
  })

  it('restores a legacy draft and falls back to the first step if its selected step disappeared', async () => {
    window.localStorage.setItem('atp_api_scenario_draft_1_1', JSON.stringify({
      scenarioName: '旧草稿', editingCaseId: 90, selectedStepUid: 'deleted',
      steps: [{ uid: 'step1', method: 'POST', body_type: 'json', body: { count: 1 } }],
    }))
    const wrapper = mount(ApiScenarioOrchestrator, { props: baseProps, global: { stubs: globalStubs } })
    const vm = wrapper.vm as unknown as {
      selectedStepUid: string
      jsonBodyText: string
      handleSaveScenario: () => Promise<number>
    }
    expect(vm.selectedStepUid).toBe('step1')
    expect(JSON.parse(vm.jsonBodyText)).toEqual({ count: 1 })
    await vm.handleSaveScenario()
    expect(apiScenarioUpdate.mock.calls[0][1]).not.toHaveProperty('version')
    wrapper.unmount()
  })

  it.each([
    ['json', { count: 10 }, {}],
    ['form', { start: 'a' }, {}],
    ['raw', 'content', ''],
  ] as const)('isolates %s editor contents when switching steps', (bodyType, body, empty) => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        initialSteps: [{ body_type: bodyType, body }, { body_type: 'none' }],
      },
      global: { stubs: globalStubs },
    })
    const vm = wrapper.vm as unknown as {
      steps: Array<{ uid: string; body: unknown }>
      currentBodyType: string
      selectStep: (uid: string) => void
      handleBodyTypeChange: () => void
    }
    vm.selectStep(vm.steps[1].uid)
    vm.currentBodyType = bodyType
    vm.handleBodyTypeChange()
    expect(vm.steps[1].body).toEqual(empty)
    expect(vm.steps[0].body).toEqual(body)
    wrapper.unmount()
  })

  it('loads environment variables, extracts regex values, and evaluates negative status assertions', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        projectId: 1,
        moduleId: 10,
        canModify: true,
        cases: [],
        environments: [
          { id: 5, project_id: 1, name: 'Staging', created_at: '', updated_at: '' },
        ],
        initialSteps: [
          {
            name: 'Fetch User',
            method: 'GET',
            url: '{{base_url}}/{{api_ver}}/users',
            headers: {},
            params: {},
            cookies: {},
            body_type: 'none',
            body: '',
            assertions: [{ target: 'status_code', operator: 'ne', expected: '200' }],
            extractions: [{ variable: 'user_id', type: 'regex', expression: 'id=(\\d+)' }],
          },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedEnvId: number | undefined
      debugCurrentStep: (mode: 'single') => Promise<void>
      currentDebugResult: {
        passed: boolean
        assertionDetails: Array<{ passed: boolean }>
      } | null
      runtimeVariables: Record<string, string>
      steps: unknown[]
      scenarioName: string
    }

    expect(getVariables).toHaveBeenCalledWith(5)
    expect(vm.selectedEnvId).toBe(5)

    await vm.debugCurrentStep('single')
    expect(previewRequest).toHaveBeenCalledWith(1, expect.objectContaining({
      url: 'https://stg.example.com/v2/users',
      env_id: 5,
    }))
    expect(vm.runtimeVariables).toEqual({ user_id: '42' })
    // Explicit status_code != 200 assertion must fail on 200 instead of being overridden by < 400
    expect(vm.currentDebugResult?.passed).toBe(false)
    expect(vm.currentDebugResult?.assertionDetails[0].passed).toBe(false)

    // Switching project resets runtime state and falls back to blank step when no draft/scenarios exist
    await wrapper.setProps({ projectId: 2, environments: [] })
    await flushPromises()
    expect(vm.steps).toHaveLength(1)
    expect(vm.currentDebugResult).toBeNull()
    expect(vm.runtimeVariables).toEqual({})
    wrapper.unmount()
  })

  it('loads scenario templates and applies step presets & dynamic variables', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        projectId: 1,
        moduleId: 10,
        canModify: true,
        cases: [],
        environments: [],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      steps: Array<{
        name: string
        url: string
        params: Record<string, string>
        headers: Record<string, string>
        assertions: Array<Record<string, unknown>>
      }>
      handleMoreMenu: (payload: { key: string }) => void
      applyStepParamPreset: (id: string) => void
      applyStepHeaderPreset: (id: string) => void
      insertVariableIntoUrl: (varName: string) => void
    }

    vm.handleMoreMenu({ key: 'tpl:crud_lifecycle' })
    expect(vm.steps).toHaveLength(4)
    expect(vm.steps[0].name).toContain('创建')

    vm.applyStepParamPreset('replay_guard')
    expect(vm.steps[0].params.timestamp).toBe('{{$timestamp}}')
    expect(vm.steps[0].params.nonce).toBe('{{$random_str}}')

    vm.applyStepHeaderPreset('trace')
    expect(vm.steps[0].headers['X-Request-Id']).toBe('{{$uuid}}')

    vm.insertVariableIntoUrl('{{$uuid_hex}}')
    expect(vm.steps[0].url).toContain('{{$uuid_hex}}')

    wrapper.unmount()
  })

  it('includes schema and contract derived body templates in the request picker', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        projectId: 1,
        moduleId: 10,
        canModify: true,
        cases: [],
        environments: [],
        schemaAssets: [
          {
            id: 5,
            project_id: 1,
            name: 'UserProfile',
            definition: {
              type: 'object',
              properties: {
                email: { type: 'string', format: 'email' },
                active: { type: 'boolean' },
              },
            },
            version: 1,
            created_at: '',
            updated_at: '',
          },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      stepBodyPickerItems: Array<{ id: string }>
      jsonBodyText: string
      applyStepJsonBodyTemplate: (id: string) => void
    }

    expect(vm.stepBodyPickerItems.some((item) => item.id === 'schema_asset_5')).toBe(true)
    vm.applyStepJsonBodyTemplate('schema_asset_5')
    expect(JSON.parse(vm.jsonBodyText)).toEqual({
      email: '{{$random_email}}',
      active: true,
    })

    wrapper.unmount()
  })

  it('supports reference picking auto-extraction, one-click apply auth, source diff sync, single AI undo, and batch AI review drawer', async () => {
    previewSourceCaseSync.mockResolvedValue({
      case_id: 77,
      latest_fingerprint: 'fp-new',
      sync_status: 'conflict',
      auto_updates: [{ field: 'method', base: 'GET', latest: 'POST' }],
      conflicts: [{ field: 'url', base: '/v1/a', local: '/v1/custom', latest: '/v2/a' }],
      overridden_fields: ['url'],
    })
    createDebugSession.mockResolvedValue({ session_id: 'dbg-1', project_id: 1, editor_id: 'scenario-draft', env_id: null })
    executeDebugSession.mockResolvedValue({
      session_id: 'dbg-1',
      mode: 'collect',
      executed: [
        { step_uid: 'step_a', status: 'passed', response: { status_code: 200, duration_ms: 12, headers: {}, body: { token: 'jwt-1', code: 0 } } },
      ],
      results: {},
      context: {},
    })
    suggestAssertions.mockResolvedValue({
      assertions: [{ target: 'body', operator: 'eq', expected: '0', expression: '$.code', description: '业务码为 0' }],
      extractions: [{ variable: 'order_prefix', type: 'jsonpath', expression: '$.order_prefix', description: '订单前缀' }],
      source: 'heuristic',
      filtered_count: 1,
      filtered_reasons: ['dynamic'],
    })
    recheckDebugAssertions.mockResolvedValue({
      session_id: 'dbg-1',
      step_result: { status: 'passed', assertions: [{ passed: true, message: 'ok' }] },
      rechecked_offline: true,
    })

    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        projectId: 1,
        moduleId: 10,
        canModify: true,
        cases: [],
        environments: [],
        initialSteps: [
          { name: '登录', method: 'POST', url: '/login', sourceCaseId: 77, headers: {}, params: {}, cookies: {}, body_type: 'none', body: '', assertions: [], extractions: [] },
          { name: '查订单', method: 'GET', url: '/orders', headers: {}, params: {}, cookies: {}, body_type: 'none', body: '', assertions: [], extractions: [] },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as any
    // 1. Source sync status detected automatically and conflict resolution updates step
    expect(vm.isStepSyncStale(vm.steps[0].uid)).toBe(true)
    await vm.openStepSyncModal(vm.steps[0])
    vm.stepSyncChoices = { url: 'use_latest' }
    vm.confirmStepSync()
    expect(vm.steps[0].method).toBe('POST')
    expect(vm.steps[0].url).toBe('/v2/a')

    // 2. Reference picker auto-creates extraction on step 0 when picked on step 1
    vm.selectStep(vm.steps[1].uid)
    vm.stepDebugResults[vm.steps[0].uid] = { status_code: 200, elapsed_ms: 10, body: '', body_json: { token: 'jwt-1' }, headers: {}, passed: true, assertionDetails: [] }
    vm.openReferencePicker({ kind: 'url' }, true)
    vm.handleReferencePicked({ kind: 'step_field', token: '{{step1_token}}', stepUid: vm.steps[0].uid, path: '$.token', suggestedVarName: 'step1_token' })
    expect(vm.steps[0].extractions.some((e: any) => e.variable === 'step1_token')).toBe(true)
    expect(vm.steps[1].url).toContain('{{step1_token}}')

    // 3. One-click apply auth to downstream step
    vm.selectStep(vm.steps[0].uid)
    vm.stepDebugResults[vm.steps[0].uid] = { status_code: 200, elapsed_ms: 10, body: '', body_json: { token: 'jwt-1' }, headers: {}, passed: true, assertionDetails: [] }
    vm.openApplyAuthModal({ path: '$.token', rawValue: 'jwt-1' })
    vm.applyAuthTargetUids = [vm.steps[1].uid]
    vm.confirmApplyAuthToDownstream()
    expect(vm.steps[1].headers.Authorization).toContain('Bearer {{')

    // 4. Single-step AI suggestion apply & undo
    await vm.requestSuggestions()
    expect(vm.pendingSuggestions?.result?.assertions).toHaveLength(1)
    await vm.applySuggestions()
    expect(vm.hasUndoableSingleAiForCurrentStep).toBe(true)
    const countAfterApply = vm.steps[0].assertions.length
    await vm.undoLastSingleAiSuggestions()
    expect(vm.steps[0].assertions.length).toBeLessThan(countAfterApply)

    // 5. Batch AI grouped review drawer apply & undo
    suggestScenarioAssertions.mockResolvedValue({
      debug_session_id: 'dbg-1',
      source: 'heuristic',
      items: [
        {
          step_uid: vm.steps[0].uid,
          step_index: 0,
          step_name: '登录',
          failure_kind: 'none',
          note: '',
          assertions: [{ target: 'body', operator: 'eq', expected: 'true', expression: '$.ok', description: 'ok=true' }],
          extractions: [],
          filtered_count: 0,
          filtered_reasons: [],
          already_exists_count: 0,
        },
      ],
    })
    await vm.runBatchAiSuggest()
    expect(vm.batchAiPhase).toBe('review')
    await vm.applyBatchReviewedSuggestions()
    expect(vm.batchAiPhase).toBe('done')
    expect(vm.lastBatchAppliedSnapshot).toHaveLength(1)
    vm.undoLastBatchAiSuggestions()
    expect(vm.lastBatchAppliedSnapshot).toBeNull()

    wrapper.unmount()
  })

  it('places method and url on a full-width primary row and secondary controls on a separate toolbar row', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        initialSteps: [{ name: '查询', method: 'GET', url: 'https://api.example.com/v1/items', timeout: 25 }],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const primaryRow = wrapper.find('[data-test="request-primary-row"]')
    const secondaryToolbar = wrapper.find('[data-test="request-secondary-toolbar"]')
    expect(primaryRow.exists()).toBe(true)
    expect(secondaryToolbar.exists()).toBe(true)

    expect(primaryRow.find('[data-test="step-method-select"]').exists()).toBe(true)
    expect(primaryRow.find('[data-test="step-url-input"]').exists()).toBe(true)
    expect(primaryRow.find('[data-test="url-ref-picker-btn"]').exists()).toBe(false)
    expect(primaryRow.find('[data-test="debug-step-btn"]').exists()).toBe(false)
    expect(primaryRow.find('[data-test="step-timeout-input"]').exists()).toBe(false)

    expect(secondaryToolbar.find('[data-test="url-ref-picker-btn"]').exists()).toBe(true)
    expect(secondaryToolbar.find('[data-test="quick-param-preset-btn"]').exists()).toBe(true)
    expect(secondaryToolbar.find('[data-test="quick-header-preset-btn"]').exists()).toBe(true)
    expect(secondaryToolbar.find('[data-test="step-timeout-input"]').exists()).toBe(true)
    expect(secondaryToolbar.find('[data-test="toggle-response-pane-btn"]').exists()).toBe(true)
    expect(secondaryToolbar.find('[data-test="debug-step-btn"]').exists()).toBe(true)

    wrapper.unmount()
  })

  it('preserves steps, assertions, extractions, variables, and drafts across tab and pane switches without sending requests', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        initialSteps: [
          {
            name: '登录',
            method: 'POST',
            url: '/api/login',
            headers: { 'X-Trace': '1' },
            params: { lang: 'zh' },
            body_type: 'json',
            body: { username: 'alice' },
            assertions: [{ target: 'status_code', operator: 'eq', expected: '200' }],
            extractions: [{ variable: 'token', type: 'jsonpath', expression: '$.token' }],
          },
          {
            name: '个人资料',
            method: 'GET',
            url: '/api/profile',
            headers: {},
            params: {},
            body_type: 'none',
            body: '',
            assertions: [],
            extractions: [],
          },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      steps: Array<{
        uid: string
        url: string
        headers: Record<string, string>
        params: Record<string, string>
        body: unknown
        assertions: Array<Record<string, unknown>>
        extractions: Array<Record<string, unknown>>
      }>
      currentStep: { uid: string }
      inspectorMainTab: 'request' | 'assertions' | 'extractions'
      requestSubTab: 'params' | 'body' | 'headers' | 'auth' | 'advanced'
      responseTab: 'fields' | 'raw' | 'assertions'
      responsePaneCollapsed: boolean
      runtimeVariables: Record<string, string>
      isDirty: boolean
      stepDebugResults: Record<string, unknown>
      jsonBodyText: string
      syncJsonTextToStep: () => void
      markDirty: () => void
      debugCurrentStep: (mode: 'single') => Promise<void>
    }

    vm.runtimeVariables = { token: 'secret-token' }
    vm.steps[0].url = 'https://example.com/api/v2/login?very_long_query=1'
    vm.jsonBodyText = JSON.stringify({ username: 'bob', remember: true }, null, 2)
    vm.syncJsonTextToStep()
    vm.steps[0].assertions.push({ target: 'jsonpath', expression: '$.ok', operator: 'eq', expected: 'true' })
    vm.steps[0].extractions.push({ variable: 'uid', type: 'jsonpath', expression: '$.uid' })
    vm.markDirty()

    await wrapper.find('[data-test="toggle-response-pane-btn"]').trigger('click')
    expect(vm.responsePaneCollapsed).toBe(true)
    expect(wrapper.find('[data-test="step-response-pane"]').classes()).toContain('is-collapsed')

    vm.inspectorMainTab = 'assertions'
    vm.requestSubTab = 'headers'
    vm.inspectorMainTab = 'extractions'
    vm.inspectorMainTab = 'request'
    vm.requestSubTab = 'params'
    vm.requestSubTab = 'body'
    vm.responseTab = 'raw'
    await flushPromises()

    await wrapper.find('[data-test="response-pane-collapse-btn"]').trigger('click')
    expect(vm.responsePaneCollapsed).toBe(false)

    expect(previewRequest).not.toHaveBeenCalled()
    expect(vm.steps).toHaveLength(2)
    expect(vm.steps[0].url).toBe('https://example.com/api/v2/login?very_long_query=1')
    expect(vm.steps[0].params).toEqual({ lang: 'zh' })
    expect(vm.steps[0].headers).toEqual({ 'X-Trace': '1' })
    expect(vm.steps[0].body).toEqual({ username: 'bob', remember: true })
    expect(vm.steps[0].assertions).toHaveLength(2)
    expect(vm.steps[0].extractions).toHaveLength(2)
    expect(vm.runtimeVariables).toEqual({ token: 'secret-token' })
    expect(vm.isDirty).toBe(true)

    // Explicit debug expands a collapsed response pane and runs the request
    await wrapper.find('[data-test="toggle-response-pane-btn"]').trigger('click')
    expect(vm.responsePaneCollapsed).toBe(true)
    await vm.debugCurrentStep('single')
    expect(previewRequest).toHaveBeenCalledTimes(1)
    expect(vm.responsePaneCollapsed).toBe(false)

    wrapper.unmount()
  })

  it('excludes masked is_secret env variables from extra_vars, initial_context, and previewRequest while allowing explicit runtimeVariables override', async () => {
    getVariables.mockResolvedValue([
      { key: 'base_url', value: 'https://stg.example.com', is_secret: false },
      { key: 'api_secret', value: '******', is_secret: true },
    ])
    precheck.mockResolvedValue({ valid: true, issues: [] })
    createDebugSession.mockResolvedValue({ session_id: 'dbg-sec', project_id: 1, editor_id: 'scenario-draft', env_id: 5 })
    executeDebugSession.mockResolvedValue({ session_id: 'dbg-sec', mode: 'collect', executed: [], results: {}, context: {} })
    suggestScenarioAssertions.mockResolvedValue({ debug_session_id: 'dbg-sec', source: 'heuristic', items: [] })
    startDebug.mockResolvedValue({
      session_id: 'wf-sec',
      state: 'paused',
      current_node_index: 0,
      total_nodes: 1,
      watchers: {},
      context_diff: {},
      context: {},
      history: [],
    })

    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        environments: [{ id: 5, project_id: 1, name: 'Staging', created_at: '', updated_at: '' }],
        initialSteps: [
          {
            name: 'Auth Step',
            method: 'GET',
            url: '{{base_url}}/auth',
            headers: { 'X-Api-Key': '{{api_secret}}' },
            params: {},
            cookies: {},
            body_type: 'none',
            body: '',
            assertions: [],
            extractions: [],
          },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      runtimeVariables: Record<string, string>
      handlePrecheckScenario: () => Promise<void>
      runBatchAiSuggest: () => Promise<void>
      handleStartDebug: () => Promise<void>
      debugCurrentStep: (mode: 'single') => Promise<void>
    }

    await vm.handlePrecheckScenario()
    expect(precheck).toHaveBeenCalledWith(expect.objectContaining({
      env_id: 5,
      extra_vars: { base_url: 'https://stg.example.com' },
    }))
    expect(precheck.mock.calls[0][0].extra_vars).not.toHaveProperty('api_secret')

    await vm.runBatchAiSuggest()
    expect(executeDebugSession).toHaveBeenCalledWith('dbg-sec', expect.objectContaining({
      extra_vars: { base_url: 'https://stg.example.com' },
    }))
    expect(executeDebugSession.mock.calls[0][1].extra_vars).not.toHaveProperty('api_secret')

    await vm.handleStartDebug()
    expect(startDebug).toHaveBeenCalledWith(expect.objectContaining({
      initial_context: { base_url: 'https://stg.example.com' },
    }))
    expect(startDebug.mock.calls[0][0].initial_context).not.toHaveProperty('api_secret')

    // previewRequest keeps placeholder {{api_secret}} instead of masked '******' so backend decrypts via env_id
    await vm.debugCurrentStep('single')
    expect(previewRequest).toHaveBeenCalledWith(1, expect.objectContaining({
      url: 'https://stg.example.com/auth',
      headers: { 'X-Api-Key': '{{api_secret}}' },
      env_id: 5,
    }))

    // Explicit local runtimeVariables override still takes effect
    vm.runtimeVariables = { api_secret: 'custom-override-token' }
    await vm.debugCurrentStep('single')
    expect(previewRequest).toHaveBeenLastCalledWith(1, expect.objectContaining({
      headers: { 'X-Api-Key': 'custom-override-token' },
    }))

    wrapper.unmount()
  })

  it('falls back to props.scenarios[0] on project switch when no draft exists and preserves selectedEnvId across transient empty environments', async () => {
    window.localStorage.setItem('atp_api_scenario_draft_1_2', JSON.stringify({
      scenarioName: '项目2草稿',
      editingCaseId: null,
      selectedEnvId: 88,
      selectedStepUid: 'draft-step-1',
      isDirty: true,
      steps: [{ uid: 'draft-step-1', name: '草稿步骤', method: 'GET', url: '/p2', headers: {}, params: {}, cookies: {}, body_type: 'none', body: '', assertions: [], extractions: [] }],
    }))

    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        projectId: 1,
        environments: [{ id: 5, project_id: 1, name: 'Env1', created_at: '', updated_at: '' }],
        scenarios: [],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedEnvId: number | undefined
      scenarioName: string
      steps: Array<{ name: string }>
    }

    // Switching to project 2 with transient empty environments preserves draft's selectedEnvId (88) and localStorage draft
    await wrapper.setProps({ projectId: 2, environments: [] })
    await flushPromises()
    expect(vm.selectedEnvId).toBe(88)
    expect(vm.scenarioName).toBe('项目2草稿')
    expect(JSON.parse(window.localStorage.getItem('atp_api_scenario_draft_1_2') || '{}').selectedEnvId).toBe(88)

    // Subsequent matching environment list keeps 88
    await wrapper.setProps({
      environments: [{ id: 88, project_id: 2, name: 'Prod', created_at: '', updated_at: '' }],
    })
    await flushPromises()
    expect(vm.selectedEnvId).toBe(88)

    // Switching to project 3 with no draft falls back to scenarios[0]
    await wrapper.setProps({
      projectId: 3,
      environments: [],
      scenarios: [
        {
          id: 301,
          name: '项目3默认场景',
          version: 2,
          project_id: 3,
          scenario_code: 'SC-301',
          steps: [{ name: '步骤A', method: 'POST', url: '/p3/a' }],
          step_count: 1,
          description: '',
          created_at: '',
          updated_at: '',
        },
      ],
    })
    await flushPromises()
    expect(vm.scenarioName).toBe('项目3默认场景')
    expect(vm.steps).toHaveLength(1)
    expect(vm.steps[0].name).toBe('步骤A')

    wrapper.unmount()
  })

  it('supports keyboard Enter and Space selection on step cards without intercepting inner buttons', async () => {
    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        ...baseProps,
        initialSteps: [
          { name: '步骤一', method: 'GET', url: '/one' },
          { name: '步骤二', method: 'POST', url: '/two' },
        ],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      steps: Array<{ uid: string }>
      selectedStepUid: string | null
    }
    const cards = wrapper.findAll('.step-card[role="button"]')
    expect(cards).toHaveLength(2)
    expect(vm.selectedStepUid).toBe(vm.steps[0].uid)

    await cards[1].trigger('keydown', { key: 'Enter' })
    expect(vm.selectedStepUid).toBe(vm.steps[1].uid)

    await cards[0].trigger('keydown', { key: ' ' })
    expect(vm.selectedStepUid).toBe(vm.steps[0].uid)

    // Inner more button should not trigger .self keydown handler on the card
    const innerBtn = cards[1].find('.step-more-btn')
    await innerBtn.trigger('keydown', { key: 'Enter' })
    expect(vm.selectedStepUid).toBe(vm.steps[0].uid)

    wrapper.unmount()
  })
})
