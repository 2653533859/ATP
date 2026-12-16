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
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  ApiOutlined: true,
  FileAddOutlined: true,
  FilterOutlined: true,
  MinusCircleOutlined: true,
  PlayCircleOutlined: true,
  PlusOutlined: true,
  ReloadOutlined: true,
  SendOutlined: true,
  ThunderboltOutlined: true,
  ClusterOutlined: true,
  DownOutlined: true,
  FormatPainterOutlined: true,
  CopyOutlined: true,
  ArrowUpOutlined: true,
  ArrowDownOutlined: true,
  DeleteOutlined: true,
  MoreOutlined: true,
  HolderOutlined: true,
  CheckCircleOutlined: true,
  CloseCircleOutlined: true,
  SaveOutlined: true,
}))
vi.mock('vuedraggable', () => ({
  default: defineComponent({
    name: 'draggable',
    props: ['modelValue'],
    setup: () => () => h('div'),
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
  ACol: passthrough('ACol'),
  ADivider: passthrough('ADivider'),
  ADrawer: passthrough('ADrawer'),
  ADropdown: passthrough('ADropdown'),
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
  APopover: passthrough('APopover'),
  ARadioButton: passthrough('ARadioButton'),
  ARadioGroup: passthrough('ARadioGroup'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATabPane: passthrough('ATabPane'),
  ATabs: passthrough('ATabs'),
  ATag: passthrough('ATag'),
  ATextarea: passthrough('ATextarea'),
  ATooltip: passthrough('ATooltip'),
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

    // Switching project resets orchestrator scenario steps and runtime state
    await wrapper.setProps({ projectId: 2, environments: [] })
    await flushPromises()
    expect(vm.steps).toEqual([])
    expect(vm.currentDebugResult).toBeNull()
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
      global: {
        stubs: {
          ...globalStubs,
          ATree: passthrough('ATree'),
          ADescriptions: passthrough('ADescriptions'),
          ADescriptionsItem: passthrough('ADescriptionsItem'),
        },
      },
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
})
