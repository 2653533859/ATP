import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CaseList from './CaseList.vue'
import TabbedHubLayout from '@/layouts/TabbedHubLayout.vue'

const {
  caseList,
  getModules,
  messageError,
  mockRole,
  mockRoute,
  modalConfirm,
  projectList,
  routerPush,
  routerReplace,
  runList,
} = vi.hoisted(() => ({
  caseList: vi.fn(),
  getModules: vi.fn(),
  messageError: vi.fn(),
  mockRole: { value: 'admin' },
  mockRoute: {
    path: '/cases',
    query: {} as Record<string, string>,
    params: {} as Record<string, string>,
    matched: [] as Array<{ meta?: Record<string, unknown> }>,
  },
  modalConfirm: vi.fn(),
  projectList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  runList: vi.fn(),
}))

const reactiveRoute = reactive(mockRoute)
const reactiveRole = ref(mockRole.value)

vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ message: { error: messageError, success: vi.fn(), warning: vi.fn() }, Modal: { confirm: modalConfirm } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: reactiveRole.value } }) }))
vi.mock('@/runtimeMode', () => ({ supportsFeature: () => true }))
vi.mock('@/components/common/ModuleTree.vue', () => ({ default: defineComponent({ name: 'ModuleTree', emits: ['select'], setup: (_p, { emit }) => () => h('button', { 'data-test': 'module-tree', onClick: () => emit('select', 5) }, 'module') }) }))
vi.mock('@/components/common/CaseFormDrawer.vue', () => ({ default: defineComponent({ name: 'CaseFormDrawer', setup: () => () => h('div') }) }))
vi.mock('@/views/case/WebCaseDrawer.vue', () => ({ default: defineComponent({ name: 'WebCaseDrawer', setup: () => () => h('div') }) }))
vi.mock('@/views/case/AndroidCaseDrawer.vue', () => ({ default: defineComponent({ name: 'AndroidCaseDrawer', setup: () => () => h('div') }) }))
vi.mock('@/views/case/CaseHistoryDrawer.vue', () => ({
  __esModule: true,
  default: defineComponent({ name: 'CaseHistoryDrawer', setup: () => () => h('div') }),
}))
vi.mock('@/views/case/AIGenerateDrawer.vue', () => ({ default: defineComponent({ name: 'AIGenerateDrawer', setup: () => () => h('div') }) }))
vi.mock('@/api', () => ({
  caseApi: {
    list: caseList,
    batchDelete: vi.fn().mockResolvedValue({ processed: 1, requested: 1 }),
    batchCopy: vi.fn().mockResolvedValue({ processed: 1, requested: 1 }),
    run: vi.fn(), copy: vi.fn(), workflow: vi.fn(),
  },
  environmentApi: { list: vi.fn().mockResolvedValue([]) },
  projectApi: { getModules, list: projectList },
  runApi: { list: runList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: ['disabled', 'type', 'size'],
  emits: ['click'],
  setup: (props, { slots, emit, attrs }) => () =>
    h(
      'button',
      {
        ...attrs,
        disabled: props.disabled,
        onClick: () => emit('click'),
      },
      slots.default?.(),
    ),
})

const resultStub = defineComponent({
  name: 'AResult',
  props: ['title', 'subTitle', 'status'],
  setup: (props, { slots, attrs }) => () =>
    h('div', { ...attrs, class: 'result-stub' }, [
      h('div', { class: 'result-title' }, props.title),
      h('div', { class: 'result-subtitle' }, props.subTitle),
      slots.extra?.(),
    ]),
})

const tagStub = defineComponent({
  name: 'ATag',
  props: ['color'],
  setup: (props, { slots }) => () => h('span', { 'data-tag-color': props.color || 'default' }, slots.default?.()),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_p, { slots }) => () =>
    h('div', { class: 'dropdown-stub' }, [
      slots.default?.(),
      h('div', { class: 'dropdown-overlay-stub' }, slots.overlay?.()),
    ]),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource', 'columns', 'scroll'],
  setup(props, { slots }) {
    return () =>
      h(
        'div',
        {
          'data-test': 'case-table',
          'data-scroll-x': props.scroll?.x ? String(props.scroll.x) : '',
        },
        (props.dataSource || []).length
          ? (props.dataSource || []).map((record: Record<string, unknown>) =>
              h('div', { class: 'case-row' }, [
                slots.bodyCell?.({ column: { key: 'name' }, record }),
                slots.bodyCell?.({ column: { key: 'case_type' }, record }),
                slots.bodyCell?.({ column: { key: 'stability' }, record }),
                slots.bodyCell?.({ column: { key: 'action' }, record }),
              ]),
            )
          : [slots.emptyText?.()],
      )
  },
})

const mountedWrappers: Array<VueWrapper<any>> = []

function mountCaseList() {
  const wrapper = mount(CaseList, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADropdown: dropdownStub,
        AEmpty: passthrough('AEmpty'),
        AInputSearch: passthrough('AInputSearch'),
        AMenu: passthrough('AMenu'),
        AMenuDivider: true,
        AMenuItem: passthrough('AMenuItem'),
        AModal: passthrough('AModal'),
        APopconfirm: passthrough('APopconfirm'),
        APopover: passthrough('APopover'),
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: passthrough('ARadioGroup'),
        AResult: resultStub,
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        AStatistic: defineComponent({ name: 'AStatistic', props: ['value'], setup: (props) => () => h('span', { 'data-test': 'stat' }, String(props.value)) }),
        ATable: tableStub,
        ATag: tagStub,
        ATooltip: passthrough('ATooltip'),
        AUpload: passthrough('AUpload'),
        BatchOperationBar: passthrough('BatchOperationBar'),
        DownOutlined: true,
        FileTextOutlined: true,
        FolderOpenOutlined: true,
        HistoryOutlined: true,
        PlusOutlined: true,
        ThunderboltOutlined: true,
      },
    },
  })
  mountedWrappers.push(wrapper)
  return wrapper
}

afterEach(() => {
  while (mountedWrappers.length) {
    mountedWrappers.pop()?.unmount()
  }
})

beforeEach(() => {
  vi.clearAllMocks()
  reactiveRole.value = 'admin'
  reactiveRoute.path = '/cases'
  reactiveRoute.query = {}
  reactiveRoute.params = {}
  reactiveRoute.matched = []
  projectList.mockResolvedValue([{ id: 10, name: 'Core' }])
  getModules.mockResolvedValue([{ id: 5, name: 'Auth', children: [] }])
  runList.mockResolvedValue({ items: [] })
  caseList.mockResolvedValue([
    {
      id: 100,
      name: 'Login',
      case_code: 'API-100',
      module_id: 5,
      case_type: 'api',
      priority: 'P1',
      case_level: 'smoke',
      status: 'active',
      review_status: 'approved',
      automation_status: 'auto',
      tags: ['smoke'],
      summary: 'happy path',
      is_flaky: false,
    },
  ])
})

describe('CaseList mount', () => {
  it('keeps a module deep link and case type through search and clearing the type', async () => {
    reactiveRoute.query = { project_id: '10', module_id: '5', case_type: 'api' }
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(getModules).toHaveBeenCalledTimes(1)
    expect(vm.selectedModuleId).toBe(5)
    vm.keyword = 'login'
    vm.handleSearch()
    await flushPromises()
    expect(routerReplace).toHaveBeenLastCalledWith({
      name: 'cases', query: { project_id: '10', module_id: '5', case_type: 'api', keyword: 'login' },
    })
    reactiveRoute.query = { ...reactiveRoute.query, keyword: 'login' }
    await flushPromises()
    vm.clearFilter('type')
    await flushPromises()
    expect(routerReplace).toHaveBeenLastCalledWith({
      name: 'cases', query: { project_id: '10', module_id: '5', keyword: 'login' },
    })
    expect(getModules).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('chooses a compatible create target without changing the current list filter', async () => {
    getModules.mockResolvedValue([
      { id: 5, name: 'Auth', module_type: 'api', children: [] },
      { id: 7, name: 'Shared', module_type: 'general', children: [] },
    ])
    reactiveRoute.query = { project_id: '10', module_id: '5' }
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openCreate('android')
    expect(vm.createModuleId).toBe(7)
    expect(vm.androidDrawerOpen).toBe(true)
    expect(vm.selectedModuleId).toBe(5)
    wrapper.unmount()
  })

  it('keeps the drawer closed when the project has no compatible module', async () => {
    getModules.mockResolvedValue([{ id: 5, name: 'Auth', module_type: 'api', children: [] }])
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openCreate('web')
    expect(vm.webDrawerOpen).toBeFalsy()
    expect(vm.selectedModuleId).toBeNull()
    wrapper.unmount()
  })

  it('loads only the requested drawer and keeps its instance across close and reopen', async () => {
    const wrapper = mountCaseList()
    await flushPromises()
    const history = () => wrapper.findComponent({ name: 'CaseHistoryDrawer' })
    expect(history().exists()).toBe(false)
    const vm = wrapper.vm as unknown as { openHistory: (id: number) => void }
    vm.openHistory(100)
    await vi.waitFor(() => expect(history().exists()).toBe(true))
    expect(history().attributes('case-id')).toBe('100')
    expect(history().attributes('open')).toBe('true')
    expect(wrapper.findComponent({ name: 'WebCaseDrawer' }).exists()).toBe(false)
    const first = history().vm
    first.$emit('close')
    await flushPromises()
    expect(history().attributes('open')).toBe('false')
    vm.openHistory(101)
    await flushPromises()
    expect(history().vm).toBe(first)
    expect(history().attributes('case-id')).toBe('101')
    wrapper.unmount()
  })

  it('loads default project modules and cases', async () => {
    const wrapper = mountCaseList()
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(getModules).toHaveBeenCalledWith(10)
    expect(caseList).toHaveBeenCalledWith(expect.objectContaining({ project_id: 10 }))
    expect(wrapper.findAll('.case-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('Login')
  })

  it('syncs route when selecting a module from ModuleTree', async () => {
    const wrapper = mountCaseList()
    await flushPromises()

    await wrapper.find('[data-test="module-tree"]').trigger('click')
    await flushPromises()

    expect(routerReplace).toHaveBeenCalledWith(expect.objectContaining({ name: 'cases' }))
  })

  it('shows a neutral status before the first run and colors measured stability', async () => {
    const baseCase = (id: number, stats?: Record<string, unknown>) => ({
      id,
      name: `Case ${id}`,
      case_code: `API-${id}`,
      module_id: 5,
      case_type: 'api',
      priority: 'P1',
      case_level: 'smoke',
      status: 'active',
      review_status: 'approved',
      automation_status: 'auto',
      tags: [],
      summary: '',
      flaky_stats: stats,
    })
    caseList.mockResolvedValue([
      baseCase(1, { total_runs: 0, is_flaky: false }),
      baseCase(2, { total_runs: 3, is_flaky: false }),
      baseCase(3, { total_runs: 3, is_flaky: true }),
      baseCase(4),
    ])

    const wrapper = mountCaseList()
    await flushPromises()

    const rows = wrapper.findAll('.case-row')
    expect(rows).toHaveLength(4)
    expect(rows[0].get('.tag-none').text()).toBe('case.flaky.no_runs')
    expect(rows[1].get('.is-stable').text()).toBe('case.flaky.stable')
    expect(rows[2].get('.is-danger').text()).toBe('case.flaky.flaky')
    expect(rows[3].get('.tag-none').text()).toBe('case.flaky.no_runs')
  })

  it('formats latest run timestamp in local timezone and preserves project_id when running a case', async () => {
    const apiMod = await import('@/api')
    const { formatLocalDateTime } = await import('@/utils/dateTime')
    vi.mocked(apiMod.caseApi.run).mockResolvedValueOnce({ id: 314 } as any)

    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any

    const utcIso = '2026-11-27T07:11:29'
    expect(vm.formatShortTime(utcIso)).toBe(formatLocalDateTime(utcIso, '').slice(5, 16))

    vm.pendingRunCase = { id: 100, name: 'Login' }
    await vm.confirmRun()
    await flushPromises()

    expect(routerPush).toHaveBeenCalledWith({
      name: 'run-detail',
      params: { runId: 314 },
      query: { project_id: '10' },
    })
    wrapper.unmount()
  })

  it.each(['category', 'level', 'api_sub'])('drops hidden rows from the selection after changing %s', async (filter) => {
    const apiMod = await import('@/api')
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedRowKeys = [100]
    if (filter === 'category') vm.handleCategoryTabChange('web')
    if (filter === 'level') vm.filterLevel = 'core'
    if (filter === 'api_sub') {
      vm.handleCategoryTabChange('api')
      vm.apiSubFilter = 'scenario'
    }
    await flushPromises()
    expect(vm.filteredCases).toHaveLength(0)
    expect(vm.selectedRowKeys).toEqual([])
    vm.confirmBatchDelete()
    expect(modalConfirm).not.toHaveBeenCalled()
    expect(apiMod.caseApi.batchDelete).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('retains only selected rows still visible after filtering', async () => {
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.cases = [...vm.cases, { ...vm.cases[0], id: 101, case_type: 'web' }]
    vm.selectedRowKeys = [100, 101]
    vm.handleCategoryTabChange('web')
    await flushPromises()
    expect(vm.selectedRowKeys).toEqual([101])
    wrapper.unmount()
  })

  it.each(['selection', 'project', 'unmount'])('invalidates a pending delete on %s change', async (change) => {
    const apiMod = await import('@/api')
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedRowKeys = [100]
    vm.confirmBatchDelete()
    if (change === 'selection') vm.selectedRowKeys.splice(0, 1, 101)
    if (change === 'project') vm.selectedProjectId = 11
    if (change === 'unmount') wrapper.unmount()
    await modalConfirm.mock.calls[0][0].onOk()
    expect(apiMod.caseApi.batchDelete).not.toHaveBeenCalled()
    if (change !== 'unmount') wrapper.unmount()
  })

  it('submits a batch deletion once and keeps rows selected while it was in flight', async () => {
    const { caseApi } = await import('@/api')
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.cases = [...vm.cases, { ...vm.cases[0], id: 101 }]
    vm.selectedRowKeys = [100]
    vm.confirmBatchDelete()
    const confirm = modalConfirm.mock.calls[0][0].onOk
    const first = confirm()
    const duplicate = confirm()
    vm.selectedRowKeys = [100, 101]
    await Promise.all([first, duplicate])
    expect(caseApi.batchDelete).toHaveBeenCalledOnce()
    expect(caseApi.batchDelete).toHaveBeenCalledWith([100])
    expect(vm.selectedRowKeys).toEqual([101])
    expect(vm.cases.map((row: { id: number }) => row.id)).toEqual([101])
    wrapper.unmount()
  })

  it.each(['selection', 'roundtrip', 'unmount'])('discards stale copy confirmation on %s', async change => {
    const { caseApi } = await import('@/api')
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedRowKeys = [100]
    vm.confirmBatchCopy()
    if (change === 'selection') vm.selectedRowKeys = [101]
    if (change === 'roundtrip') {
      const project = vm.selectedProjectId
      vm.selectedProjectId = 11
      vm.selectedProjectId = project
    }
    if (change === 'unmount') wrapper.unmount()
    await modalConfirm.mock.calls[0][0].onOk()
    expect(caseApi.batchCopy).not.toHaveBeenCalled()
    if (change !== 'unmount') wrapper.unmount()
  })

  it('requires modal confirmation before batch deleting cases', async () => {
    const apiMod = await import('@/api')
    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.selectedRowKeys = [1, 2]
    vm.confirmBatchDelete()
    expect(apiMod.caseApi.batchDelete).not.toHaveBeenCalled()
    expect(modalConfirm).toHaveBeenCalledOnce()

    await modalConfirm.mock.calls[0][0].onOk()
    expect(apiMod.caseApi.batchDelete).toHaveBeenCalledWith([1, 2])
    wrapper.unmount()
  })

  it('consolidates module metadata into the name cell and collapses import tools into the dropdown menu', async () => {
    const wrapper = mountCaseList()
    await flushPromises()

    expect(wrapper.find('.case-module-chip').text()).toBe('Auth')
    const headerButtons = wrapper.findAll('.integrated-table-header .view-actions > button, .integrated-table-header .view-actions > .dropdown-stub > button')
    expect(headerButtons.some((btn) => btn.text().includes('case.import_zip'))).toBe(false)
    expect(wrapper.find('[data-test="case-tools-menu-btn"]').exists()).toBe(true)
    const overlayText = wrapper.findAll('.dropdown-overlay-stub').map((node) => node.text()).join(' ')
    expect(overlayText).toContain('case.import_zip')
    expect(overlayText).toContain('case.import_template')
    wrapper.unmount()
  })

  it('disables horizontal scroll when empty and reserves non-overlapping stability/action widths when populated', async () => {
    caseList.mockResolvedValueOnce([])
    const emptyWrapper = mountCaseList()
    await flushPromises()

    const emptyTable = emptyWrapper.findComponent({ name: 'ATable' })
    expect(emptyTable.props('scroll')).toBeUndefined()
    const emptyCols = emptyTable.props('columns') as Array<{ key: string; fixed?: string }>
    expect(emptyCols.find((col) => col.key === 'action')?.fixed).toBeUndefined()
    emptyWrapper.unmount()

    const populatedWrapper = mountCaseList()
    await flushPromises()
    const populatedTable = populatedWrapper.findComponent({ name: 'ATable' })
    expect(populatedTable.props('scroll')).toEqual({ x: 778 })
    const cols = populatedTable.props('columns') as Array<{ key: string; width?: number; fixed?: string }>
    expect(cols.find((col) => col.key === 'module')).toBeUndefined()
    expect(cols.find((col) => col.key === 'stability')?.width).toBeGreaterThanOrEqual(100)
    expect(cols.find((col) => col.key === 'action')).toMatchObject({ width: 148, fixed: 'right' })
    populatedWrapper.unmount()
  })

  it('shows inline loadError with Retry recovery instead of empty-data state when caseApi.list fails', async () => {
    caseList.mockRejectedValueOnce(new Error('network timeout'))
    const wrapper = mountCaseList()
    await flushPromises()

    expect(wrapper.find('[data-test="case-load-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="case-load-error"]').text()).toContain('network timeout')
    expect(wrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="case-empty-filtered"]').exists()).toBe(false)

    await wrapper.find('[data-test="case-retry-btn"]').trigger('click')
    await flushPromises()

    expect(caseList).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-test="case-load-error"]').exists()).toBe(false)
    expect(wrapper.findAll('.case-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('Login')
    wrapper.unmount()
  })

  it('separates loading placeholder, filtered empty state, and first-use empty state with permission-aware CTA', async () => {
    let resolvePending!: (rows: unknown[]) => void
    caseList.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolvePending = resolve
        }),
    )

    const loadingWrapper = mountCaseList()
    await flushPromises()
    expect(loadingWrapper.find('.table-loading-placeholder').exists()).toBe(true)
    expect(loadingWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(false)
    expect(loadingWrapper.find('[data-test="case-empty-filtered"]').exists()).toBe(false)

    resolvePending([])
    await flushPromises()
    expect(loadingWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(true)
    expect(loadingWrapper.find('[data-test="case-empty-create-btn"]').exists()).toBe(true)

    const vm = loadingWrapper.vm as any
    vm.keyword = 'missing-keyword'
    await flushPromises()
    // 未提交搜索前，当前筛选与空态不应提前变化
    expect(loadingWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(true)
    expect(loadingWrapper.find('[data-test="case-empty-filtered"]').exists()).toBe(false)
    expect(vm.activeFilterTags).toEqual([])

    caseList.mockResolvedValueOnce([])
    vm.handleSearch()
    await flushPromises()
    expect(loadingWrapper.find('[data-test="case-empty-filtered"]').exists()).toBe(true)
    expect(loadingWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(false)
    expect(vm.activeFilterTags.map((tag: { key: string }) => tag.key)).toContain('keyword')

    caseList.mockResolvedValueOnce([])
    await loadingWrapper.find('[data-test="case-clear-filters-btn"]').trigger('click')
    await flushPromises()
    expect(vm.keyword).toBe('')
    expect(vm.appliedKeyword).toBe('')
    expect(loadingWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(true)
    loadingWrapper.unmount()

    reactiveRole.value = 'viewer'
    caseList.mockResolvedValueOnce([])
    const viewerWrapper = mountCaseList()
    await flushPromises()
    expect(viewerWrapper.find('[data-test="case-empty-first-use"]').exists()).toBe(true)
    expect(viewerWrapper.find('[data-test="case-empty-create-btn"]').exists()).toBe(false)
    viewerWrapper.unmount()
  })

  it('clears stale state immediately on fast project switch and drops stale responses from previous project', async () => {
    projectList.mockResolvedValue([
      { id: 10, name: 'Project A' },
      { id: 20, name: 'Project B' },
    ])
    runList.mockResolvedValueOnce({
      items: [{ id: 901, case_id: 100, status: 'passed', created_at: '2026-11-27T07:11:29' }],
    })

    const wrapper = mountCaseList()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedRowKeys = [100]
    expect(vm.cases).toHaveLength(1)
    expect(vm.latestRunMap[100]?.id).toBe(901)

    let resolveCasesA!: (rows: unknown[]) => void
    let resolveModulesA!: (mods: unknown[]) => void
    let resolveCasesB!: (rows: unknown[]) => void
    let resolveModulesB!: (mods: unknown[]) => void
    let resolveRunsB!: (res: { items: unknown[] }) => void

    getModules
      .mockImplementationOnce(() => new Promise((r) => { resolveModulesA = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveModulesB = r }))
    caseList
      .mockImplementationOnce(() => new Promise((r) => { resolveCasesA = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveCasesB = r }))
    runList
      .mockImplementationOnce(() => new Promise((r) => { resolveRunsB = r }))

    const switchA = vm.handleProjectChange(10)
    // Immediately cleared before project A/B resolves
    expect(vm.cases).toEqual([])
    expect(vm.latestRunMap).toEqual({})
    expect(vm.selectedRowKeys).toEqual([])
    expect(vm.loadError).toBeNull()

    const switchB = vm.handleProjectChange(20)
    expect(vm.selectedProjectId).toBe(20)

    // Project B resolves first
    resolveModulesB([{ id: 55, name: 'Billing', children: [] }])
    resolveCasesB([
      {
        id: 200,
        name: 'Checkout B',
        case_code: 'API-200',
        module_id: 55,
        case_type: 'api',
        priority: 'P0',
        case_level: 'core',
        status: 'active',
        review_status: 'approved',
        automation_status: 'auto',
      },
    ])
    await flushPromises()
    resolveRunsB({ items: [{ id: 902, case_id: 200, status: 'failed', created_at: '2026-11-28T07:11:29' }] })
    await switchB
    await flushPromises()

    // Stale responses from Project A resolve late — must be ignored (never triggers A's runList)
    resolveModulesA([{ id: 5, name: 'Stale Auth', children: [] }])
    resolveCasesA([
      {
        id: 100,
        name: 'Stale Login A',
        case_code: 'API-100',
        module_id: 5,
        case_type: 'api',
        priority: 'P1',
        case_level: 'smoke',
        status: 'active',
        review_status: 'approved',
        automation_status: 'auto',
      },
    ])
    await switchA
    await flushPromises()
    expect(runList).toHaveBeenCalledTimes(2)

    expect(vm.selectedProjectId).toBe(20)
    expect(vm.cases).toHaveLength(1)
    expect(vm.cases[0].name).toBe('Checkout B')
    expect(vm.moduleNameMap[55]).toBe('Billing')
    expect(vm.moduleNameMap[5]).toBeUndefined()
    expect(vm.latestRunMap[200]?.id).toBe(902)

    // Preserves active filters when top-bar switches route.query.project_id
    vm.filterPriority = 'P0'
    getModules.mockResolvedValueOnce([{ id: 5, name: 'Auth', children: [] }])
    caseList.mockResolvedValueOnce([])
    reactiveRoute.query = { project_id: '10', keyword: 'smoke' }
    await nextTick()
    await flushPromises()
    expect(vm.selectedProjectId).toBe(10)
    expect(caseList).toHaveBeenLastCalledWith(expect.objectContaining({
      project_id: 10,
      priority: 'P0',
      keyword: 'smoke',
    }))

    // Clearing route.query.project_id renders clean guidance without stale data
    reactiveRoute.query = {}
    await nextTick()
    await flushPromises()
    expect(vm.cases).toEqual([])
    expect(vm.latestRunMap).toEqual({})
    expect(wrapper.find('[data-test="unselected-project-result"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('renders TabbedHubLayout graphite underline tabs with deep-link matching and keyboard navigation', async () => {
    reactiveRoute.path = '/projects/12/cases'
    reactiveRoute.query = { project_id: '12' }
    reactiveRoute.matched = [{ meta: { hubId: 'cases' } }]

    const hubWrapper = mount(TabbedHubLayout, {
      attachTo: document.body,
      global: {
        stubs: {
          RouterView: true,
        },
      },
    })
    await flushPromises()

    const nav = hubWrapper.find('nav.hub-tabbar')
    expect(nav.exists()).toBe(true)
    expect(nav.classes()).toContain('is-graphite')

    const tabs = hubWrapper.findAll('button[role="tab"]')
    expect(tabs).toHaveLength(2)
    expect(tabs[0].classes()).toContain('is-active')
    expect(tabs[0].attributes('aria-selected')).toBe('true')
    expect(tabs[0].attributes('tabindex')).toBe('0')
    expect(tabs[1].attributes('aria-selected')).toBe('false')
    expect(tabs[1].attributes('tabindex')).toBe('-1')

    await tabs[0].trigger('keydown', { key: 'ArrowRight' })
    expect(document.activeElement).toBe(tabs[1].element)

    await tabs[1].trigger('click')
    expect(routerPush).toHaveBeenCalledWith({
      path: '/case-reviews',
      query: { project_id: '12' },
    })
    hubWrapper.unmount()
  })

  it('adds aria-labels on filter selects, filters level client-side without refetching, and skips duplicate fetch on default project route sync', async () => {
    routerReplace.mockImplementationOnce((loc: { query?: Record<string, string> }) => {
      reactiveRoute.query = { ...(loc.query || {}) }
    })
    caseList.mockResolvedValue([
      {
        id: 100,
        name: 'Smoke Case',
        case_code: 'API-100',
        module_id: 5,
        case_type: 'api',
        priority: 'P1',
        case_level: 'smoke',
        status: 'active',
        review_status: 'approved',
        automation_status: 'auto',
        tags: [],
        summary: '',
      },
      {
        id: 101,
        name: 'Core Case',
        case_code: 'API-101',
        module_id: 5,
        case_type: 'api',
        priority: 'P1',
        case_level: 'core',
        status: 'active',
        review_status: 'approved',
        automation_status: 'auto',
        tags: [],
        summary: '',
      },
    ])

    const wrapper = mountCaseList()
    await flushPromises()

    expect(caseList).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[aria-label="case.select_project"]').exists()).toBe(false)
    expect(wrapper.find('.case-project-select').exists()).toBe(false)
    expect(wrapper.find('[aria-label="case.filters.priority"]').exists()).toBe(true)
    expect(wrapper.find('[aria-label="case.filters.level"]').exists()).toBe(true)

    const vm = wrapper.vm as any
    vm.quickFilterLevel('smoke')
    await flushPromises()

    expect(caseList).toHaveBeenCalledTimes(1)
    expect(wrapper.findAll('.case-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('Smoke Case')
    expect(wrapper.text()).not.toContain('Core Case')
    wrapper.unmount()
  })

  it('resets activeCategoryTab and apiSubFilter when resetting filters', async () => {
    caseList.mockResolvedValueOnce([])
    const wrapper = mountCaseList()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.activeCategoryTab = 'api'
    vm.apiSubFilter = 'scenario'
    await flushPromises()

    caseList.mockResolvedValueOnce([])
    vm.handleResetFilters()
    await flushPromises()

    expect(vm.activeCategoryTab).toBe('all')
    expect(vm.apiSubFilter).toBe('all')
    wrapper.unmount()
  })
})
