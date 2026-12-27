import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ApiWorkbenchView from './ApiWorkbenchView.vue'
import ApiScenarioOrchestrator from './components/ApiScenarioOrchestrator.vue'

const {
  caseGet,
  caseList,
  caseRun,
  previewRequest,
  suggestAssertions,
  environmentList,
  projectList,
  runList,
  routerPush,
  routerReplace,
  apiScenarioList,
  apiScenarioCreate,
  routeQuery,
} = vi.hoisted(() => ({
  caseGet: vi.fn(),
  caseList: vi.fn(),
  caseRun: vi.fn(),
  previewRequest: vi.fn(),
  suggestAssertions: vi.fn(),
  environmentList: vi.fn(),
  projectList: vi.fn(),
  runList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  apiScenarioList: vi.fn().mockResolvedValue([]),
  apiScenarioCreate: vi.fn(),
  routeQuery: { project_id: '1', scenario_id: '', step_index: '' },
}))

const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  ApiOutlined: { render: () => null },
  ClusterOutlined: { render: () => null },
  DownOutlined: { render: () => null },
  FileAddOutlined: { render: () => null },
  FilterOutlined: { render: () => null },
  FormatPainterOutlined: { render: () => null },
  MenuFoldOutlined: { render: () => null },
  MenuUnfoldOutlined: { render: () => null },
  MinusCircleOutlined: { render: () => null },
  PlayCircleOutlined: { render: () => null },
  PlusOutlined: { render: () => null },
  ReloadOutlined: { render: () => null },
  SendOutlined: { render: () => null },
  ThunderboltOutlined: { render: () => null },
  UndoOutlined: { render: () => null },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: 'admin' } }),
}))
vi.mock('@/api', () => ({
  apiContractAssetApi: { list: vi.fn().mockResolvedValue([]) },
  apiScenarioApi: {
    list: apiScenarioList,
    create: apiScenarioCreate,
    delete: vi.fn(),
    validateDag: vi.fn().mockResolvedValue({ valid: true, total_nodes: 0, execution_order: [], sorted_nodes: [] }),
    validateDataflow: vi.fn().mockResolvedValue({ valid: true, total_nodes: 0, total_variables: 0, missing_variable_count: 0, reverse_reference_count: 0, unused_variable_count: 0, missing_variables: [], reverse_references: [], unused_variables: [], variable_lineage: [] }),
    startDebug: vi.fn(),
    stepDebug: vi.fn(),
    resumeDebug: vi.fn(),
    stopDebug: vi.fn(),
  },
  apiSchemaAssetApi: { list: vi.fn().mockResolvedValue([]), create: vi.fn(), update: vi.fn(), delete: vi.fn() },
  caseApi: { get: caseGet, list: caseList, run: caseRun, previewRequest, suggestAssertions, listRequestFiles: vi.fn().mockResolvedValue([]), renameRequestFile: vi.fn(), deleteRequestFile: vi.fn() },
  environmentApi: { list: environmentList },
  performanceApi: { uploadScript: vi.fn(), createTest: vi.fn() },
  projectApi: { list: projectList },
  runApi: { list: runList },
}))
vi.mock('@/components/common/ModuleTree.vue', () => ({
  default: defineComponent({ name: 'ModuleTree', setup: () => () => h('div', 'module-tree') }),
}))
vi.mock('@/components/common/CaseFormDrawer.vue', () => ({
  default: defineComponent({ name: 'CaseFormDrawer', setup: () => () => h('div') }),
}))
vi.mock('@/views/case/AIGenerateDrawer.vue', () => ({
  default: defineComponent({ name: 'AIGenerateDrawer', setup: () => () => h('div') }),
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: ['disabled', 'loading'],
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource'],
  setup(props, { slots }) {
    return () => h('div', (props.dataSource || []).map((record: Record<string, unknown>) => h('div', [
      slots.bodyCell?.({ column: { key: 'name' }, record }),
      slots.bodyCell?.({ column: { key: 'protocol' }, record }),
      slots.bodyCell?.({ column: { key: 'action' }, record }),
    ])))
  },
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_props, { slots }) => () => h('div', { class: 'dropdown-stub' }, [slots.default?.(), slots.overlay?.()]),
})

const menuStub = defineComponent({
  name: 'AMenu',
  emits: ['click'],
  setup: (_props, { slots, emit }) => () => h('div', {
    class: 'menu-stub',
    onClick: (event: Event) => {
      const target = (event.target as HTMLElement | null)?.closest('[data-menu-key]')
      const key = target?.getAttribute('data-menu-key')
      if (key) emit('click', { key })
    },
  }, slots.default?.()),
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  props: { disabled: Boolean },
  setup: (props, { slots, attrs }) => () => {
    const testId = String(attrs['data-test'] || '')
    const key = testId.replace(/^asset-more-/, '')
    return h('button', {
      type: 'button',
      disabled: props.disabled,
      'data-menu-key': key || undefined,
      'data-test': attrs['data-test'],
    }, slots.default?.())
  },
})

const tooltipStub = defineComponent({
  name: 'ATooltip',
  props: ['title'],
  setup: (props, { slots }) => () => h('span', { 'data-tooltip': props.title }, slots.default?.()),
})

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: buttonStub,
  ACheckboxGroup: passthrough('ACheckboxGroup'),
  ADescriptions: passthrough('ADescriptions'),
  ADescriptionsItem: passthrough('ADescriptionsItem'),
  ADrawer: passthrough('ADrawer'),
  ADropdown: dropdownStub,
  AEmpty: defineComponent({
    name: 'AEmpty',
    props: ['description'],
    setup: (props) => () => h('div', { class: 'a-empty-stub' }, props.description),
  }),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputSearch: passthrough('AInputSearch'),
  AMenu: menuStub,
  AMenuItem: menuItemStub,
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  APopover: passthrough('APopover'),
  ASelect: passthrough('ASelect'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATable: tableStub,
  ATag: passthrough('ATag'),
  ATooltip: tooltipStub,
  ApiOutlined: defineComponent({ render: () => h('span') }),
  ClusterOutlined: defineComponent({ render: () => h('span') }),
  DownOutlined: defineComponent({ render: () => h('span') }),
  FilterOutlined: defineComponent({ render: () => h('span') }),
  MenuFoldOutlined: defineComponent({ render: () => h('span') }),
  MenuUnfoldOutlined: defineComponent({ render: () => h('span') }),
  MinusCircleOutlined: defineComponent({ render: () => h('span') }),
  PlayCircleOutlined: defineComponent({ render: () => h('span') }),
  PlusOutlined: defineComponent({ render: () => h('span') }),
  ReloadOutlined: defineComponent({ render: () => h('span') }),
  SendOutlined: defineComponent({ render: () => h('span') }),
  ThunderboltOutlined: defineComponent({ render: () => h('span') }),
  UndoOutlined: defineComponent({ render: () => h('span') }),
}

const apiCase = {
  id: 101,
  name: '登录接口',
  description: '登录校验',
  case_code: 'API-001',
  summary: '登录',
  case_type: 'api',
  status: 'active',
  priority: 'P1',
  case_level: 'core',
  review_status: 'approved',
  automation_status: 'automated',
  tags: [],
  module_id: 7,
  creator_id: 1,
  is_ready_for_execution: true,
  created_at: '2026-08-24T08:00:00Z',
  updated_at: '2026-08-24T09:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  reactiveRouteQuery.project_id = '1'
  reactiveRouteQuery.scenario_id = ''
  reactiveRouteQuery.step_index = ''
  projectList.mockResolvedValue([{ id: 1, name: '核心项目', current_user_role: 'owner' }])
  environmentList.mockResolvedValue([{ id: 3, name: '测试环境' }])
  caseList.mockResolvedValue([apiCase, { ...apiCase, id: 102, case_type: 'web' }])
  runList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 100 })
  caseRun.mockResolvedValue({ id: 500 })
  apiScenarioCreate.mockResolvedValue({ id: 9, scenario_code: 'SCN-0009', project_id: 1, steps: [] })
  previewRequest.mockResolvedValue({ status_code: 200, duration_ms: 20, body: '{"code":0,"data":{"user_id":42}}', headers: {} })
  suggestAssertions.mockResolvedValue({
    source: 'heuristic',
    assertions: [{ target: 'body', operator: 'eq', expression: '$.code', expected: '0', description: '业务码' }],
    extractions: [{ variable: 'user_id', type: 'jsonpath', expression: '$.data.user_id', description: '用户' }],
  })
  routerPush.mockResolvedValue(undefined)
  routerReplace.mockResolvedValue(undefined)
})

function mountWorkbench() {
  return mount(ApiWorkbenchView, { global: { stubs: globalStubs } })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((nextResolve) => { resolve = nextResolve })
  return { promise, resolve }
}

describe('ApiWorkbenchView', () => {
  it('keeps source case IDs when creating a scenario from selected cases', async () => {
    caseGet.mockResolvedValue({ ...apiCase, config: { method: 'GET', url: '/login' } })
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      selectedBatchCaseIds: number[]
      orchestrateSelectedIntoScenario: () => Promise<void>
    }
    vm.selectedBatchCaseIds = [101]
    await vm.orchestrateSelectedIntoScenario()

    const payload = apiScenarioCreate.mock.calls[0]?.[0]
    expect(payload.steps[0]).toMatchObject({ method: 'GET', url: '/login', sourceCaseId: 101 })
    wrapper.unmount()
  })

  it('opens a linked scenario at its affected step', async () => {
    reactiveRouteQuery.scenario_id = '9'
    reactiveRouteQuery.step_index = '1'
    apiScenarioList.mockResolvedValueOnce([{
      id: 9, project_id: 1, name: '回归场景', steps: [
        { name: '准备', method: 'GET', url: '/ready' },
        { name: '受影响步骤', method: 'GET', url: '/orders', sourceCaseId: 101 },
      ],
    }])

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      isAutomationMode: boolean
      activeScenarioRecord: { id: number } | null
      linkedStepIndex: number | null
    }
    expect(apiScenarioList).toHaveBeenCalledWith({ project_id: 1 })
    expect(vm.isAutomationMode).toBe(true)
    expect(vm.activeScenarioRecord?.id).toBe(9)
    expect(vm.linkedStepIndex).toBe(1)
    const orchestrator = wrapper.findComponent(ApiScenarioOrchestrator)
    const child = orchestrator.vm as unknown as { currentStep: { name: string; sourceCaseId?: number } }
    expect(child.currentStep.name).toBe('受影响步骤')
    expect(child.currentStep.sourceCaseId).toBe(101)
    wrapper.unmount()
  })

  it('applies response suggestions once and rechecks without sending another request', async () => {
    reactiveRouteQuery.scenario_id = '9'
    apiScenarioList.mockResolvedValueOnce([{
      id: 9, project_id: 1, name: '回归场景', steps: [{ name: '查询', method: 'GET', url: '/orders' }],
    }])
    const wrapper = mountWorkbench()
    await flushPromises()
    const child = wrapper.findComponent(ApiScenarioOrchestrator).vm as unknown as {
      debugCurrentStep: (mode: 'single') => Promise<void>
      requestSuggestions: () => Promise<void>
      applySuggestions: () => void
      currentStep: { assertions: Array<{ expression: string }>; extractions: Array<{ variable: string }> }
      currentDebugResult: { passed: boolean; assertionDetails: Array<{ passed: boolean }> }
    }

    await child.debugCurrentStep('single')
    await child.requestSuggestions()
    child.applySuggestions()
    await child.requestSuggestions()
    child.applySuggestions()

    expect(previewRequest).toHaveBeenCalledTimes(1)
    expect(suggestAssertions).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 1, status_code: 200, response_body: { code: 0, data: { user_id: 42 } },
    }))
    expect(child.currentStep.assertions.filter((item) => item.expression === '$.code')).toHaveLength(1)
    expect(child.currentStep.extractions.filter((item) => item.variable === 'user_id')).toHaveLength(1)
    expect(child.currentDebugResult.passed).toBe(true)
    expect(child.currentDebugResult.assertionDetails[0].passed).toBe(true)
    wrapper.unmount()
  })

  it('rejects suggestions after the request draft changes', async () => {
    reactiveRouteQuery.scenario_id = '9'
    apiScenarioList.mockResolvedValueOnce([{
      id: 9, project_id: 1, name: '回归场景', steps: [{ name: '查询', method: 'GET', url: '/orders' }],
    }])
    const wrapper = mountWorkbench()
    await flushPromises()
    const child = wrapper.findComponent(ApiScenarioOrchestrator).vm as unknown as {
      debugCurrentStep: (mode: 'single') => Promise<void>
      requestSuggestions: () => Promise<void>
      applySuggestions: () => void
      currentStep: { url: string; assertions: Array<unknown> }
    }

    await child.debugCurrentStep('single')
    await child.requestSuggestions()
    child.currentStep.url = '/changed'
    child.applySuggestions()

    expect(child.currentStep.assertions).toHaveLength(1)
    expect(previewRequest).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('checks body text suggestions against the full cached response', async () => {
    reactiveRouteQuery.scenario_id = '9'
    apiScenarioList.mockResolvedValueOnce([{
      id: 9, project_id: 1, name: '回归场景', steps: [{ name: '查询', method: 'GET', url: '/orders' }],
    }])
    previewRequest.mockResolvedValueOnce({
      status_code: 200, duration_ms: 20, body: `${'x'.repeat(130)}needle`, headers: {},
    })
    suggestAssertions.mockResolvedValueOnce({
      source: 'llm',
      assertions: [{ target: 'body', operator: 'contains', expression: '', expected: 'needle', description: '响应文本' }],
      extractions: [],
    })
    const wrapper = mountWorkbench()
    await flushPromises()
    const child = wrapper.findComponent(ApiScenarioOrchestrator).vm as unknown as {
      debugCurrentStep: (mode: 'single') => Promise<void>
      requestSuggestions: () => Promise<void>
      applySuggestions: () => void
      currentDebugResult: { passed: boolean; assertionDetails: Array<{ passed: boolean }> }
    }
    await child.debugCurrentStep('single')
    await child.requestSuggestions()
    child.applySuggestions()

    expect(child.currentDebugResult.passed).toBe(true)
    expect(child.currentDebugResult.assertionDetails[child.currentDebugResult.assertionDetails.length - 1]?.passed).toBe(true)
    expect(previewRequest).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('loads the selected project and keeps only API protocols without an in-page project selector', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(wrapper.find('.project-select-dropdown').exists()).toBe(false)
    expect(projectList).toHaveBeenCalledOnce()
    expect(environmentList).toHaveBeenCalledWith(1)
    expect(caseList).toHaveBeenCalledWith({ project_id: 1, module_id: undefined, keyword: undefined })
    expect((wrapper.vm as unknown as { filteredCases: (typeof apiCase)[] }).filteredCases).toHaveLength(1)

    wrapper.unmount()
  })

  it('starts a ready API case and navigates to its run detail', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      openRun: (item: typeof apiCase) => void
      confirmRun: () => Promise<void>
    }

    vm.openRun(apiCase)
    await vm.confirmRun()

    expect(caseRun).toHaveBeenCalledWith(101, { env_id: undefined })
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: '500' } })

    wrapper.unmount()
  })

  it('does not let a stale run-history response replace the latest module', async () => {
    const firstCases = deferred<typeof apiCase[]>()
    const secondCases = deferred<typeof apiCase[]>()
    const firstRuns = deferred<{ items: Array<Record<string, unknown>>; total: number; page: number; page_size: number }>()
    const secondRuns = deferred<{ items: Array<Record<string, unknown>>; total: number; page: number; page_size: number }>()
    caseList.mockReset()
    caseList
      .mockImplementationOnce(() => firstCases.promise)
      .mockImplementationOnce(() => secondCases.promise)
    runList.mockReset()
    runList
      .mockImplementationOnce(() => firstRuns.promise)
      .mockImplementationOnce(() => secondRuns.promise)

    const wrapper = mountWorkbench()
    await flushPromises()
    firstCases.resolve([apiCase])
    await flushPromises()
    expect(runList).toHaveBeenCalledTimes(1)

    const vm = wrapper.vm as unknown as {
      handleModuleSelect: (moduleId: number | null) => Promise<void>
      recentRuns: Array<{ case_id: number }>
    }
    const latestLoad = vm.handleModuleSelect(8)
    await flushPromises()
    secondCases.resolve([{ ...apiCase, id: 102, name: '最新接口' }])
    await flushPromises()
    secondRuns.resolve({
      items: [{ id: 2, case_id: 102, status: 'passed', created_at: '2026-08-24T10:00:00Z' }],
      total: 1,
      page: 1,
      page_size: 100,
    })
    await latestLoad
    firstRuns.resolve({
      items: [{ id: 1, case_id: 101, status: 'failed', created_at: '2026-08-24T09:00:00Z' }],
      total: 1,
      page: 1,
      page_size: 100,
    })
    await flushPromises()

    expect(vm.recentRuns).toEqual([{ id: 2, case_id: 102, status: 'passed', created_at: '2026-08-24T10:00:00Z' }])
    wrapper.unmount()
  })

  it('does not let a stale case detail replace the latest selection', async () => {
    const firstDetail = deferred<Record<string, unknown>>()
    const secondDetail = deferred<Record<string, unknown>>()
    caseGet.mockReset()
    caseGet
      .mockImplementationOnce(() => firstDetail.promise)
      .mockImplementationOnce(() => secondDetail.promise)

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      openDetail: (item: typeof apiCase) => Promise<void>
      selectedCase: typeof apiCase | null
      selectedCaseDetail: { id: number } | null
      detailLoading: boolean
    }
    const firstLoad = vm.openDetail(apiCase)
    await flushPromises()
    const latestCase = { ...apiCase, id: 102, name: '最新接口' }
    const latestLoad = vm.openDetail(latestCase)
    await flushPromises()

    secondDetail.resolve({ ...latestCase, config: { steps: [] } })
    await latestLoad
    firstDetail.resolve({ ...apiCase, config: { steps: [{ method: 'GET', url: '/old' }] } })
    await firstLoad
    await flushPromises()

    expect(vm.selectedCase?.id).toBe(102)
    expect(vm.selectedCaseDetail?.id).toBe(102)
    expect(vm.detailLoading).toBe(false)
    wrapper.unmount()
  })

  it('does not reopen the edit drawer after a pending detail request is closed', async () => {
    const editDetail = deferred<Record<string, unknown>>()
    caseGet.mockReset().mockImplementationOnce(() => editDetail.promise)

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      openEdit: (item: typeof apiCase) => Promise<void>
      closeCaseForm: () => void
      caseFormOpen: boolean
      editingCase: Record<string, unknown> | null
    }
    const editLoad = vm.openEdit(apiCase)
    await flushPromises()
    vm.closeCaseForm()
    editDetail.resolve({ ...apiCase, config: { steps: [] } })
    await editLoad
    await flushPromises()

    expect(vm.caseFormOpen).toBe(false)
    expect(vm.editingCase).toBeNull()
    wrapper.unmount()
  })

  it('does not let a stale project environment response replace the latest project', async () => {
    const secondProjectEnvironments = deferred<Array<{ id: number; name: string }>>()
    const latestProjectEnvironments = deferred<Array<{ id: number; name: string }>>()
    environmentList.mockReset()
    environmentList
      .mockResolvedValueOnce([{ id: 1, name: '项目一环境' }])
      .mockImplementationOnce(() => secondProjectEnvironments.promise)
      .mockImplementationOnce(() => latestProjectEnvironments.promise)

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      environments: Array<{ id: number; name: string }>
    }
    reactiveRouteQuery.project_id = '2'
    await nextTick()
    await flushPromises()
    reactiveRouteQuery.project_id = '3'
    await nextTick()
    await flushPromises()

    latestProjectEnvironments.resolve([{ id: 3, name: '项目三环境' }])
    await flushPromises()
    secondProjectEnvironments.resolve([{ id: 2, name: '项目二环境' }])
    await flushPromises()

    expect(vm.environments).toEqual([{ id: 3, name: '项目三环境' }])
    wrapper.unmount()
  })

  it('does not let a stale refresh response replace the latest project list', async () => {
    const staleRefresh = deferred<Array<{ id: number; name: string; current_user_role: string }>>()
    const latestRefresh = deferred<Array<{ id: number; name: string; current_user_role: string }>>()
    projectList.mockReset()
    projectList
      .mockResolvedValueOnce([{ id: 1, name: '初始项目', current_user_role: 'owner' }])
      .mockImplementationOnce(() => staleRefresh.promise)
      .mockImplementationOnce(() => latestRefresh.promise)

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      refreshWorkbench: () => Promise<void>
      projects: Array<{ id: number; name: string }>
      selectedProjectId: number | null
    }
    const staleLoad = vm.refreshWorkbench()
    await flushPromises()
    const latestLoad = vm.refreshWorkbench()
    await flushPromises()

    latestRefresh.resolve([{ id: 3, name: '最新项目', current_user_role: 'owner' }])
    await latestLoad
    staleRefresh.resolve([{ id: 1, name: '旧项目', current_user_role: 'owner' }])
    await staleLoad
    await flushPromises()

    expect(vm.projects).toEqual([{ id: 3, name: '最新项目', current_user_role: 'owner' }])
    expect(vm.selectedProjectId).toBe(3)
    wrapper.unmount()
  })

  it('clears cases and invalidates an in-flight request when the project is cleared', async () => {
    const staleCases = deferred<typeof apiCase[]>()
    caseList.mockReset().mockImplementationOnce(() => staleCases.promise)

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      cases: Array<typeof apiCase>
    }
    reactiveRouteQuery.project_id = ''
    await flushPromises()
    staleCases.resolve([apiCase])
    await flushPromises()

    expect(vm.cases).toEqual([])
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    wrapper.unmount()
  })

  it('preserves request console reset key when selecting or resetting module', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      handleModuleSelect: (moduleId: number | null) => Promise<void>
      handleModuleReset: () => Promise<void>
      consoleResetKey: number
      selectedModuleId: number | null
    }

    const initialResetKey = vm.consoleResetKey
    await vm.handleModuleSelect(5)
    await flushPromises()

    expect(vm.selectedModuleId).toBe(5)
    expect(vm.consoleResetKey).toBe(initialResetKey)

    await vm.handleModuleReset()
    await flushPromises()
    expect(vm.selectedModuleId).toBe(null)
    expect(vm.consoleResetKey).toBe(initialResetKey)
    wrapper.unmount()
  })

  it('handles collection plus menu actions for debug, case, and scenario', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      handlePlusMenuClick: (payload: { key: string }) => void
      isAutomationMode: boolean
      consoleResetKey: number
      initialScenarioSteps: unknown[] | null
      selectedModuleId: number | null
      caseFormOpen: boolean
    }

    // 1. debug option resets console and exits automation mode
    vm.isAutomationMode = true
    const resetKeyBefore = vm.consoleResetKey
    vm.handlePlusMenuClick({ key: 'debug' })
    expect(vm.isAutomationMode).toBe(false)
    expect(vm.consoleResetKey).toBe(resetKeyBefore + 1)

    // 2. case option validates module selection and opens creation drawer
    vm.selectedModuleId = null
    vm.handlePlusMenuClick({ key: 'case' })
    expect(vm.caseFormOpen).toBe(false)

    vm.selectedModuleId = 3
    vm.handlePlusMenuClick({ key: 'case' })
    expect(vm.caseFormOpen).toBe(true)

    // 3. scenario option activates automation mode and initializes blank scenario
    vm.handlePlusMenuClick({ key: 'scenario' })
    expect(vm.isAutomationMode).toBe(true)
    expect(vm.initialScenarioSteps).toHaveLength(1)

    wrapper.unmount()
  })

  it('sends the displayed version when deleting a scenario', async () => {
    const apiModule = await import('@/api')
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as { handleDeleteScenario: (id: number, version: number) => Promise<void> }
    await vm.handleDeleteScenario(77, 3)
    expect(apiModule.apiScenarioApi.delete).toHaveBeenCalledWith(77, 3)
    wrapper.unmount()
  })

  it('keeps the newly selected scenario when the previous save refresh completes', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      activeScenarioRecord: { id: number } | null
      handleScenarioSaved: (id: number) => Promise<void>
      selectSavedScenario: (scenario: { id: number }) => void
    }
    vm.selectSavedScenario({ id: 77 })
    let release!: () => void
    apiScenarioList.mockImplementationOnce(() => new Promise(resolve => {
      release = () => resolve([{ id: 77 }, { id: 78 }])
    }))
    const saving = vm.handleScenarioSaved(77)
    vm.selectSavedScenario({ id: 78 })
    release()
    await saving
    expect(vm.activeScenarioRecord?.id).toBe(78)
    wrapper.unmount()
  })

  it('ignores a delayed refresh if the nested editor has opened a different draft', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      activeScenarioRecord: { id: number } | null
      handleScenarioSaved: (id: number, stillCurrent: () => boolean) => Promise<void>
    }
    apiScenarioList.mockResolvedValueOnce([{ id: 77 }])
    let current = true
    const refreshing = vm.handleScenarioSaved(77, () => current)
    current = false
    await refreshing
    expect(vm.activeScenarioRecord).toBeNull()
    wrapper.unmount()
  })

  it('updates scenario in place on handleScenarioSaved to preserve step state', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      activeScenarioRecord: { id: number; name: string } | null
      scenarios: Array<{ id: number; name: string }>
      handleScenarioSaved: (id: number) => Promise<void>
    }

    const existing = { id: 77, name: '原始名称' }
    vm.activeScenarioRecord = existing
    apiScenarioList.mockResolvedValueOnce([{ id: 77, name: '更新后的名称' }])

    await vm.handleScenarioSaved(77)

    expect(existing.name).toBe('更新后的名称')
    expect(vm.activeScenarioRecord?.name).toBe('更新后的名称')

    wrapper.unmount()
  })

  it('clears scenario state and reloads when switching projects in automation mode', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      isAutomationMode: boolean
      activeScenarioRecord: { id: number } | null
      selectedBatchCaseIds: number[]
    }

    vm.isAutomationMode = true
    vm.activeScenarioRecord = { id: 99 }
    vm.selectedBatchCaseIds = [1, 2]

    apiScenarioList.mockClear()
    reactiveRouteQuery.project_id = '2'
    await flushPromises()

    expect(vm.activeScenarioRecord).toBeNull()
    expect(vm.selectedBatchCaseIds).toEqual([])
    expect(apiScenarioList).toHaveBeenCalledWith({ project_id: 2 })

    wrapper.unmount()
  })

  it('creates, updates, and deletes schema assets from the manager drawer', async () => {
    const apiModule = await import('@/api')
    const schemaMock = vi.mocked(apiModule.apiSchemaAssetApi)
    schemaMock.create.mockResolvedValue({ id: 5, name: 'UserSchema', definition: { type: 'object' } } as any)
    schemaMock.update.mockResolvedValue({ id: 5, name: 'UserSchemaV2', definition: { type: 'object' } } as any)
    schemaMock.delete.mockResolvedValue(undefined)

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openSchemaManager()
    vm.openSchemaEditor(null)
    vm.schemaFormName = 'UserSchema'
    vm.schemaFormDescription = '用户返回结构'
    vm.schemaFormDefinition = '{"type":"object","properties":{"id":{"type":"integer"}}}'
    await vm.handleSaveSchema()
    expect(schemaMock.create).toHaveBeenCalledWith(1, {
      name: 'UserSchema',
      description: '用户返回结构',
      definition: { type: 'object', properties: { id: { type: 'integer' } } },
    })

    vm.openSchemaEditor({ id: 5, name: 'UserSchema', description: '旧', definition: { type: 'object' } })
    vm.schemaFormName = 'UserSchemaV2'
    await vm.handleSaveSchema()
    expect(schemaMock.update).toHaveBeenCalledWith(5, expect.objectContaining({ name: 'UserSchemaV2' }))

    await vm.handleDeleteSchema(5)
    expect(schemaMock.delete).toHaveBeenCalledWith(5)
    wrapper.unmount()
  })

  it('lists, renames, and deletes api request files', async () => {
    const apiModule = await import('@/api')
    const caseMock = vi.mocked(apiModule.caseApi)
    caseMock.listRequestFiles.mockResolvedValue([
      { object_name: 'api-files/projects/1/payload.json', filename: 'payload.json', size: 120, last_modified: '2026-11-27T00:00:00Z' },
    ])
    caseMock.renameRequestFile.mockResolvedValue({ object_name: 'api-files/projects/1/v2.json', old_object_name: 'api-files/projects/1/payload.json', filename: 'v2.json', content_type: 'application/json', size: 120 })
    caseMock.deleteRequestFile.mockResolvedValue(undefined)

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openRequestFilesManager()
    await flushPromises()
    expect(caseMock.listRequestFiles).toHaveBeenCalledWith(1)
    expect(vm.requestFiles).toHaveLength(1)

    vm.openRenameRequestFile({ object_name: 'api-files/projects/1/payload.json', filename: 'payload.json' })
    vm.renameRequestFileForm.filename = 'v2.json'
    await vm.handleRenameRequestFile()
    expect(caseMock.renameRequestFile).toHaveBeenCalledWith(1, { object_name: 'api-files/projects/1/payload.json', filename: 'v2.json' })

    await vm.handleDeleteRequestFile('api-files/projects/1/payload.json')
    expect(caseMock.deleteRequestFile).toHaveBeenCalledWith(1, 'api-files/projects/1/payload.json')
    wrapper.unmount()
  })

  it('validates scenario DAG topology and manages breakpoint debug sessions', async () => {
    const apiModule = await import('@/api')
    const scenarioMock = vi.mocked(apiModule.apiScenarioApi)
    scenarioMock.startDebug.mockResolvedValue({
      session_id: 'dbg_1',
      state: 'paused',
      current_node_index: 0,
      total_nodes: 1,
      breakpoints: ['step_1'],
      context: {},
      context_diff: {},
      watchers: [],
      history: [],
    })
    scenarioMock.stepDebug.mockResolvedValue({
      session_id: 'dbg_1',
      state: 'completed',
      current_node_index: 1,
      total_nodes: 1,
      breakpoints: ['step_1'],
      context: { token: 'abc' },
      context_diff: { token: { old: undefined, new: 'abc' } },
      watchers: [{ name: 'token', value: 'abc', type: 'str', changed_in_last_step: true }],
      history: [{ node_id: 'step_1', status: 'passed' }],
    })
    scenarioMock.stopDebug.mockResolvedValue(undefined)

    const wrapper = mount(ApiScenarioOrchestrator, {
      props: {
        projectId: 1,
        moduleId: 10,
        canModify: true,
        cases: [],
        scenarios: [],
        environments: [{ id: 1, project_id: 1, name: 'dev', base_url: 'https://api.example.com', variables: { env_flag: '1' } } as any],
        schemaAssets: [],
        contractAssets: [],
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedEnvId = 1
    vm.addBlankStep()
    vm.steps[0].url = '/api/v1/login'
    vm.steps[0].extractions = [{ variable: 'token', type: 'jsonpath', expression: '$.data.token' }]
    await vm.handleValidateDagAndDataflow()
    expect(scenarioMock.validateDag).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({
          config: expect.objectContaining({
            url: 'https://api.example.com/api/v1/login',
            extractions: { token: '$.data.token' },
          }),
        }),
      ]),
    )
    expect(scenarioMock.validateDataflow).toHaveBeenCalledWith(
      expect.objectContaining({
        initial_context: expect.objectContaining({ base_url: 'https://api.example.com' }),
        nodes: expect.arrayContaining([
          expect.objectContaining({
            config: expect.objectContaining({
              extractions: { token: '$.data.token' },
            }),
          }),
        ]),
      }),
    )

    vm.openDebugSessionDrawer()
    vm.debugWatchersText = 'token'
    await vm.handleStartDebug()
    expect(scenarioMock.startDebug).toHaveBeenCalled()
    await vm.handleStepDebug()
    expect(scenarioMock.stepDebug).toHaveBeenCalledWith('dbg_1')
    // Closing drawer or restarting should release active debug session
    await vm.handleStartDebug()
    expect(scenarioMock.stopDebug).toHaveBeenCalledWith('dbg_1')
    await vm.handleStopDebug()
    expect(scenarioMock.stopDebug).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('supports adjusting request/response split ratio presets, slider, and reset control', async () => {
    window.localStorage.removeItem('atp.apiWorkbench.splitRatio.v1')
    const wrapper = mountWorkbench()
    await flushPromises()

    const frame = wrapper.find('.workspace-frame')
    expect(frame.classes()).not.toContain('has-custom-split')
    expect(wrapper.find('[data-test="reset-split-ratio"]').attributes('disabled')).toBeDefined()

    await wrapper.find('[data-test="split-preset-65"]').trigger('click')
    expect(frame.classes()).toContain('has-custom-split')
    expect(frame.attributes('style')).toContain('--api-split-req: 65fr')
    expect(frame.attributes('style')).toContain('--api-split-res: 35fr')
    expect(wrapper.find('[data-test="split-ratio-value"]').text()).toBe('65:35')
    expect(window.localStorage.getItem('atp.apiWorkbench.splitRatio.v1')).toBe('65')

    const slider = wrapper.find('[data-test="split-ratio-slider"]')
    await slider.setValue('40')
    await slider.trigger('input')
    expect(wrapper.find('[data-test="split-ratio-value"]').text()).toBe('40:60')
    expect(frame.attributes('style')).toContain('--api-split-req: 40fr')

    await wrapper.find('[data-test="reset-split-ratio"]').trigger('click')
    expect(frame.classes()).not.toContain('has-custom-split')
    expect(window.localStorage.getItem('atp.apiWorkbench.splitRatio.v1')).toBeNull()
    expect(wrapper.find('[data-test="reset-split-ratio"]').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('preserves unsaved debug and scenario drafts across mode switches', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const consoleComp = wrapper.findComponent({ name: 'ApiRequestConsole' })
    const consoleVm = consoleComp.vm as unknown as {
      draft: { url: string; method: string }
    }
    consoleVm.draft.method = 'POST'
    consoleVm.draft.url = 'https://example.test/unsaved-debug'

    await wrapper.find('[data-test="mode-automation"]').trigger('click')
    await flushPromises()
    const orchestratorVm = wrapper.findComponent(ApiScenarioOrchestrator).vm as unknown as {
      scenarioName: string
      steps: Array<{ url: string }>
    }
    orchestratorVm.scenarioName = '未保存编排草稿'
    orchestratorVm.steps[0].url = '/unsaved-scenario-step'

    await wrapper.find('[data-test="mode-assets"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.assets-overview-pane').isVisible()).toBe(true)

    await wrapper.find('[data-test="mode-debug"]').trigger('click')
    await flushPromises()
    expect(consoleVm.draft.method).toBe('POST')
    expect(consoleVm.draft.url).toBe('https://example.test/unsaved-debug')

    await wrapper.find('[data-test="mode-automation"]').trigger('click')
    await flushPromises()
    expect(orchestratorVm.scenarioName).toBe('未保存编排草稿')
    expect(orchestratorVm.steps[0].url).toBe('/unsaved-scenario-step')
    wrapper.unmount()
  })

  it('cleanly collapses and restores the collections pane across debug and automation modes', async () => {
    const wrapper = mount(ApiWorkbenchView, {
      attachTo: document.body,
      global: { stubs: globalStubs },
    })
    await flushPromises()

    expect(wrapper.find('.collections-pane').isVisible()).toBe(true)
    expect(wrapper.find('[data-test="collections-collapsed-rail"]').exists()).toBe(false)

    await wrapper.find('[data-test="collapse-collections-inline"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="collections-collapsed-rail"]').exists()).toBe(true)
    expect(wrapper.find('.collections-pane').attributes('style')).toContain('display: none')
    expect(wrapper.find('.collections-pane').isVisible()).toBe(false)

    await wrapper.find('[data-test="restore-collections-pane"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.collections-pane').isVisible()).toBe(true)
    expect(wrapper.find('[data-test="collections-collapsed-rail"]').exists()).toBe(false)

    await wrapper.find('[data-test="mode-automation"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="collections-collapsed-rail"]').exists()).toBe(true)
    await wrapper.find('[data-test="restore-collections-pane"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('.collections-pane').isVisible()).toBe(true)
    wrapper.unmount()
  })

  it('loads scenarios in assets view on project change and refresh, and keeps scenario rows in automation mode', async () => {
    const scenarioCase = { ...apiCase, id: 202, name: '场景资产用例', case_code: 'SCN-202', is_scenario: true }
    projectList.mockResolvedValue([
      { id: 1, name: '核心项目', current_user_role: 'owner' },
      { id: 2, name: '扩展项目', current_user_role: 'owner' },
    ])
    caseList.mockResolvedValue([apiCase, scenarioCase])
    caseGet.mockResolvedValue({ ...scenarioCase, config: { steps: [] } })

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      workbenchView: 'assets' | 'debug' | 'automation'
      isAutomationMode: boolean
      refreshWorkbench: () => Promise<void>
      handleRequestItemClick: (item: typeof scenarioCase) => Promise<void>
    }

    await wrapper.find('[data-test="mode-assets"]').trigger('click')
    await flushPromises()
    expect(vm.workbenchView).toBe('assets')

    apiScenarioList.mockClear()
    reactiveRouteQuery.project_id = '2'
    await flushPromises()
    expect(apiScenarioList).toHaveBeenCalledWith({ project_id: 2 })

    apiScenarioList.mockClear()
    await vm.refreshWorkbench()
    expect(apiScenarioList).toHaveBeenCalledWith({ project_id: 2 })

    const scenarioRow = wrapper.findAll('.assets-overview-pane .dense-asset-row').find((row) => row.text().includes('场景资产用例'))
    expect(scenarioRow).toBeDefined()
    await scenarioRow!.trigger('click')
    await flushPromises()
    expect(vm.workbenchView).toBe('automation')
    expect(vm.isAutomationMode).toBe(true)
    wrapper.unmount()
  })

  it('renders case_code as a single-line tooltip subtitle, keeps only primary buttons + More menu, and clarifies scenario counts', async () => {
    const scenarioCase = {
      ...apiCase,
      id: 202,
      name: '复杂多步骤登录下单流程',
      case_code: 'CASE-API-2026-LONG-SCENARIO-CODE-0001',
      is_scenario: true,
    }
    caseList.mockResolvedValue([apiCase, scenarioCase])
    caseGet.mockResolvedValue({ ...apiCase, config: { steps: [] } })

    const wrapper = mountWorkbench()
    await flushPromises()

    // Single-collection badge distinguishes multi-step scenario cases from standalone scenarios
    expect(wrapper.find('[data-test="collection-scenario-case-badge"]').text()).toBe('多步用例')

    await wrapper.find('[data-test="mode-assets"]').trigger('click')
    await flushPromises()

    // Meta and tabs clarify multi-step scenario cases vs standalone saved scenarios
    expect(wrapper.find('[data-test="assets-mode-meta"]').text()).toContain('含多步骤场景用例 1')
    expect(wrapper.find('[data-test="assets-mode-meta"]').text()).toContain('独立自动化场景 0')
    expect(wrapper.find('[data-test="assets-tab-scenarios"]').text()).toContain('独立自动化场景 (0)')

    // Case code is placed in the name cell subtitle with full tooltip, not a separate table column
    const headers = wrapper.findAll('.assets-overview-pane thead th').map((th) => th.text())
    expect(headers).not.toContain('编号')
    const firstRow = wrapper.findAll('.assets-overview-pane .dense-asset-row')[0]
    expect(firstRow.find('.asset-name-cell [data-test="asset-case-code"]').text()).toBe('API-001')
    const secondRow = wrapper.findAll('.assets-overview-pane .dense-asset-row')[1]
    expect(secondRow.find('[data-test="asset-scenario-case-tag"]').text()).toContain('多步骤场景用例')
    expect(secondRow.find('[data-tooltip="CASE-API-2026-LONG-SCENARIO-CODE-0001"]').exists()).toBe(true)

    // Only primary 调试 and 运行 buttons + 更多 dropdown trigger exist inline
    const inlineButtons = firstRow.findAll('.dense-row-actions > button').map((btn) => btn.text().trim())
    expect(inlineButtons).toEqual(['调试', '运行'])
    expect(firstRow.find('[data-test="asset-more-btn"]').exists()).toBe(true)

    await firstRow.find('[data-test="asset-more-edit"]').trigger('click')
    await flushPromises()
    expect(caseGet).toHaveBeenCalledWith(101)

    // Switching to scenarios sub-tab shows clear explanation when saved scenarios = 0 while multi-step case exists
    await wrapper.find('[data-test="assets-tab-scenarios"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="saved-scenarios-empty"]').text()).toContain('多步骤场景用例')
    wrapper.unmount()
  })
})
