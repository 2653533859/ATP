import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { message } from 'ant-design-vue'

import { formatLocalDateTime } from '@/utils/dateTime'
import TaskCenterView from './TaskCenterView.vue'

const {
  projectList,
  taskList,
  retryTask,
  stopTask,
  batchAction,
  archiveTasks,
  unarchiveTasks,
  failureDiagnosis,
  caseDiagnosis,
  envList,
  caseList,
  suiteList,
  planList,
  perfListTests,
  routerPush,
  routerReplace,
  confirm,
  pollingCallbacks,
  pollingStart,
  pollingStop,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  taskList: vi.fn(),
  retryTask: vi.fn(),
  stopTask: vi.fn(),
  batchAction: vi.fn(),
  archiveTasks: vi.fn(),
  unarchiveTasks: vi.fn(),
  failureDiagnosis: vi.fn(),
  caseDiagnosis: vi.fn(),
  envList: vi.fn(),
  caseList: vi.fn(),
  suiteList: vi.fn(),
  planList: vi.fn(),
  perfListTests: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  confirm: vi.fn(),
  pollingCallbacks: [] as Array<() => unknown>,
  pollingStart: vi.fn(),
  pollingStop: vi.fn(),
}))

const route = { query: {} as Record<string, string> }

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
  Modal: { confirm },
}))
vi.mock('@/composables/useVisiblePolling', () => ({
  useVisiblePolling: (task: () => unknown) => {
    pollingCallbacks.push(task)
    return { start: pollingStart, stop: pollingStop }
  },
}))
vi.mock('@/api', () => ({
  caseApi: { list: caseList, run: vi.fn() },
  environmentApi: { list: envList },
  performanceApi: { listTests: perfListTests, triggerRun: vi.fn() },
  planApi: { list: planList, run: vi.fn() },
  suiteApi: { list: suiteList, run: vi.fn() },
  projectApi: { list: projectList },
  runApi: { generateFailureDiagnosis: caseDiagnosis },
  workbenchApi: {
    tasks: taskList,
    retry: retryTask,
    stop: stopTask,
    batchAction,
    archiveTasks,
    unarchiveTasks,
    failureDiagnosis,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean, loading: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit, attrs }) => () =>
    h(
      'button',
      {
        disabled: props.disabled,
        'data-loading': props.loading ? 'true' : 'false',
        ...attrs,
        onClick: () => emit('click'),
      },
      slots.default?.(),
    ),
})

const alertStub = defineComponent({
  name: 'AAlert',
  props: ['message', 'description', 'type'],
  setup: (props, { slots }) => () =>
    h('div', { 'data-alert-type': props.type }, [props.message, props.description, slots.action?.(), slots.default?.()]),
})

const emptyStub = defineComponent({
  name: 'AEmpty',
  props: ['description'],
  setup: (props, { slots }) => () => h('div', { 'data-test': 'a-empty' }, [props.description, slots.default?.()]),
})

const selectStub = defineComponent({
  name: 'ASelect',
  props: ['value'],
  emits: ['update:value', 'change'],
  setup: (props, { slots, attrs }) => () =>
    h('div', { 'data-select-value': props.value ?? '', ...attrs }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource', 'columns', 'scroll', 'loading', 'rowSelection'],
  setup: (props, { slots }) => () => {
    const rows = (props.dataSource || []) as Array<Record<string, unknown>>
    return h(
      'div',
      {
        'data-test': 'task-table',
        'data-loading': props.loading ? 'true' : 'false',
        'data-scroll-x': props.scroll?.x ? String(props.scroll.x) : '',
      },
      rows.length
        ? rows.map((record) =>
            h('div', { class: 'task-row', key: String(record.id) }, [
              slots.bodyCell?.({ column: { key: 'name' }, record }),
              slots.bodyCell?.({ column: { key: 'project' }, record }),
              slots.bodyCell?.({ column: { key: 'created_at' }, record }),
              slots.bodyCell?.({ column: { key: 'action' }, record }),
            ]),
          )
        : [slots.emptyText?.()],
    )
  },
})

const mountedWrappers: Array<{ unmount: () => void }> = []

function mountPage() {
  const wrapper = mount(TaskCenterView, {
    global: {
      stubs: {
        AAlert: alertStub,
        AButton: buttonStub,
        AEmpty: emptyStub,
        AModal: passthrough('AModal'),
        APagination: passthrough('APagination'),
        ASelect: selectStub,
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        ATable: tableStub,
        ATag: passthrough('ATag'),
        ATooltip: passthrough('ATooltip'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARadioButton: passthrough('ARadioButton'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        ReloadOutlined: true,
        ScheduleOutlined: true,
        PlusOutlined: true,
      },
    },
  })
  mountedWrappers.push(wrapper)
  return wrapper
}

function task(overrides: Record<string, unknown> = {}) {
  return {
    id: 'case:11',
    task_type: 'case',
    run_id: 11,
    project_id: 7,
    project_name: 'ATP',
    name: '登录回归',
    status: 'failed',
    created_at: '2026-09-09T01:00:00Z',
    detail_path: '/runs/11?project_id=7',
    can_retry: false,
    can_stop: false,
    ...overrides,
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

beforeEach(() => {
  vi.clearAllMocks()
  projectList.mockReset()
  taskList.mockReset()
  retryTask.mockReset()
  stopTask.mockReset()
  batchAction.mockReset()
  archiveTasks.mockReset()
  unarchiveTasks.mockReset()
  failureDiagnosis.mockReset()
  caseDiagnosis.mockReset()
  envList.mockReset()
  caseList.mockReset()
  suiteList.mockReset()
  planList.mockReset()
  perfListTests.mockReset()
  envList.mockResolvedValue([])
  caseList.mockResolvedValue([])
  suiteList.mockResolvedValue([])
  planList.mockResolvedValue([])
  perfListTests.mockResolvedValue([])
  pollingCallbacks.length = 0
  route.query = {}
  projectList.mockResolvedValue([
    { id: 7, name: 'ATP' },
    { id: 8, name: 'Checkout' },
  ])
  taskList.mockResolvedValue({ items: [], total: 0, generated_at: '2026-09-09T01:00:00Z', has_more: false })
  retryTask.mockResolvedValue({ message: 'ok' })
})

afterEach(() => {
  mountedWrappers.splice(0).forEach((wrapper) => wrapper.unmount())
})

describe('TaskCenterView role and deep-link contract', () => {
  it('restores project, filters, and bounded page offset from a deep link', async () => {
    route.query = { project_id: '7', status: 'failed', task_type: 'case', page: '2' }

    mountPage()
    await flushPromises()

    expect(taskList).toHaveBeenCalledWith({
      project_id: 7,
      status: 'failed',
      task_type: 'case',
      limit: 50,
      offset: 50,
    })
    expect(routerReplace).not.toHaveBeenCalled()
  })

  it('does not render retry or stop controls when the server disables viewer actions', async () => {
    taskList.mockResolvedValue({
      items: [task()],
      total: 1,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })

    const wrapper = mountPage()
    await flushPromises()

    const labels = wrapper.findAll('button').map((button) => button.text())
    expect(labels).toContain('task_center.diagnose')
    expect(labels).not.toContain('task_center.retry')
    expect(labels).not.toContain('task_center.stop')
    expect(retryTask).not.toHaveBeenCalled()
    expect(stopTask).not.toHaveBeenCalled()
  })

  it('keeps archived projects readable but excludes their rows from both row and batch writes', async () => {
    const items = [
      task({ project_archived: true, can_retry: true }),
      task({ id: 'suite:12', task_type: 'suite', run_id: 12, project_archived: true, is_archived: true, can_stop: true }),
      task({ id: 'case:13', run_id: 13, project_id: 8, project_archived: false, is_archived: true }),
    ]
    taskList.mockResolvedValue({ items, total: 3 })
    const wrapper = mountPage()
    await flushPromises()
    const rows = wrapper.findAll('.task-row')
    for (const row of rows.slice(0, 2)) {
      expect(row.text()).toContain('task_center.project_archived')
    }
    expect(rows[0].findAll('button').map(b => b.text())).toEqual(['task_center.view'])
    expect(rows[1].findAll('button').map(b => b.text())).toEqual(['task_center.view', 'task_center.diagnose'])
    await rows[0].get('button').trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/runs/11?project_id=7')
    const selection = wrapper.getComponent(tableStub).props('rowSelection')
    expect(items.map(item => selection.getCheckboxProps(item).disabled)).toEqual([true, true, false])
    selection.onChange(items.map(item => item.id))
    await flushPromises()
    expect(wrapper.getComponent(tableStub).props('rowSelection').selectedRowKeys).toEqual(['case:13'])
    await rows[2].findAll('button').find(b => b.text() === 'task_center.unarchive')!.trigger('click')
    expect(unarchiveTasks).toHaveBeenCalledExactlyOnceWith([{ task_type: 'case', run_id: 13 }])
    expect(archiveTasks).not.toHaveBeenCalled()
  })

  it('drops a newly read-only selection on polling and restores dispatch when the project reopens', async () => {
    route.query = { project_id: '7' }
    taskList.mockResolvedValueOnce({ items: [task()], total: 1 })
      .mockResolvedValueOnce({ items: [task({ project_archived: true })], total: 1 })
      .mockResolvedValue({ items: [task({ project_archived: false })], total: 1 })
    const wrapper = mountPage()
    await flushPromises()
    wrapper.getComponent(tableStub).props('rowSelection').onChange(['case:11'])
    await flushPromises()
    expect(wrapper.find('[data-test="batch-action-bar"]').exists()).toBe(true)
    await pollingCallbacks[0]()
    await flushPromises()
    expect(wrapper.find('[data-test="batch-action-bar"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="quick-dispatch-btn"]').attributes('disabled')).toBeDefined()
    await pollingCallbacks[0]()
    await flushPromises()
    expect(wrapper.get('[data-test="quick-dispatch-btn"]').attributes('disabled')).toBeUndefined()
    wrapper.getComponent(tableStub).props('rowSelection').onChange(['case:11'])
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === 'task_center.archive_selected')!.trigger('click')
    expect(archiveTasks).toHaveBeenCalledExactlyOnceWith([{ task_type: 'case', run_id: 11 }])
  })

  it('keeps the latest observed archive status when a filter hides every row', async () => {
    route.query = { project_id: '7' }
    taskList.mockResolvedValueOnce({ items: [task({ project_archived: true })], total: 1 })
    const wrapper = mountPage()
    await flushPromises()
    const dispatch = wrapper.get('[data-test="quick-dispatch-btn"]')
    expect(dispatch.attributes('disabled')).toBeDefined()
    const vm = wrapper.vm as unknown as { handleFilterChange: () => void; statusFilter: string }
    vm.statusFilter = 'running'
    vm.handleFilterChange()
    await flushPromises()
    expect(wrapper.findAll('.task-row')).toHaveLength(0)
    expect(dispatch.attributes('disabled')).toBeDefined()
    vm.statusFilter = ''
    vm.handleFilterChange()
    await flushPromises()
    expect(wrapper.get('[data-test="task-empty-first-use"]').text()).toContain('task_center.project_archived_hint')
    expect(wrapper.find('[data-test="empty-dispatch-btn"]').exists()).toBe(false)
  })

  it('uses project status with older servers and defaults cross-project dispatch to an active project', async () => {
    projectList.mockResolvedValue([{ id: 7, name: 'ATP', status: 'archived' }, { id: 8, name: 'Checkout', status: 'active' }])
    taskList.mockResolvedValue({ items: [task()], total: 1 })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.get('.task-row').text()).toContain('task_center.project_archived')
    await wrapper.get('[data-test="quick-dispatch-btn"]').trigger('click')
    expect(caseList).toHaveBeenCalledWith({ project_id: 8 })
  })

  it.each([true, false])('distinguishes an archive race from another 409 (archived = %s)', async archived => {
    const detail = 'Project is archived; restore it before writing or executing'
    archiveTasks.mockRejectedValueOnce(archived ? detail : { response: { status: 409, data: { detail: 'Conflict' } } })
    taskList.mockResolvedValueOnce({ items: [task()], total: 1 })
      .mockResolvedValue({ items: [task({ project_archived: archived })], total: 1 })
    const wrapper = mountPage()
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === 'task_center.archive')!.trigger('click')
    await flushPromises()
    if (archived) {
      expect(message.warning).toHaveBeenCalledWith('task_center.project_archived_hint')
      expect(wrapper.get('.task-row').text()).toContain('task_center.project_archived')
    } else {
      expect(message.error).toHaveBeenCalledWith('task_center.action_failed')
      expect(message.warning).not.toHaveBeenCalled()
    }
  })

  it('renders and executes only an action explicitly enabled by the server', async () => {
    taskList.mockResolvedValue({
      items: [task({ can_retry: true })],
      total: 1,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })

    const wrapper = mountPage()
    await flushPromises()
    const retryButton = wrapper.findAll('button').find((button) => button.text() === 'task_center.retry')

    expect(retryButton).toBeDefined()
    await retryButton!.trigger('click')
    await flushPromises()

    expect(retryTask).toHaveBeenCalledWith('case', 11)
    expect(stopTask).not.toHaveBeenCalled()
  })
})

describe('TaskCenterView G01-G04 workbench standards', () => {
  it('labels cross-project vs project-scoped mode explicitly in the header', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const scopeIndicator = wrapper.get('[data-test="scope-indicator"]')
    expect(scopeIndicator.attributes('data-scope')).toBe('cross')
    expect(scopeIndicator.text()).toContain('task_center.all_projects')

    const vm = wrapper.vm as unknown as { projectId?: number; handleFilterChange: () => void }
    vm.projectId = 7
    vm.handleFilterChange()
    await flushPromises()

    expect(scopeIndicator.attributes('data-scope')).toBe('project')
    expect(scopeIndicator.text()).toContain('ATP')
    expect(wrapper.find('.project-select').exists()).toBe(false)
    expect(wrapper.get('[data-test="metric-total"] small').text()).not.toContain('ATP')
  })

  it('discards stale responses and resets stale errors/selections on rapid project switch', async () => {
    const firstReq = deferred<{ items: ReturnType<typeof task>[]; total: number; generated_at: string; has_more: boolean }>()
    const project7Req = deferred<{ items: ReturnType<typeof task>[]; total: number; generated_at: string; has_more: boolean }>()
    const project8Req = deferred<{ items: ReturnType<typeof task>[]; total: number; generated_at: string; has_more: boolean }>()

    taskList
      .mockReturnValueOnce(firstReq.promise)
      .mockReturnValueOnce(project7Req.promise)
      .mockReturnValueOnce(project8Req.promise)

    const wrapper = mountPage()
    await flushPromises()

    firstReq.resolve({
      items: [task({ id: 'case:1', name: '初始任务' })],
      total: 1,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      projectId?: number
      selectedRowKeys: string[]
      loadError: boolean
      handleFilterChange: () => void
    }
    vm.selectedRowKeys = ['case:1']
    vm.loadError = true

    vm.projectId = 7
    vm.handleFilterChange()
    // Switching project resets stale selection and error immediately before responses arrive
    expect(vm.selectedRowKeys).toEqual([])
    expect(vm.loadError).toBe(false)

    vm.projectId = 8
    vm.handleFilterChange()
    await flushPromises()

    // Stale project 7 response resolves out-of-order after project 8 was requested
    project7Req.resolve({
      items: [task({ id: 'case:700', project_id: 7, project_name: 'ATP', name: '旧项目7任务' })],
      total: 1,
      generated_at: '2026-09-09T01:01:00Z',
      has_more: false,
    })
    await flushPromises()

    expect(wrapper.text()).not.toContain('旧项目7任务')
    expect(wrapper.get('[data-test="task-table"]').attributes('data-loading')).toBe('true')

    project8Req.resolve({
      items: [task({ id: 'case:800', project_id: 8, project_name: 'Checkout', name: '新项目8任务' })],
      total: 1,
      generated_at: '2026-09-09T01:02:00Z',
      has_more: false,
    })
    await flushPromises()

    expect(wrapper.text()).toContain('新项目8任务')
    expect(wrapper.text()).not.toContain('旧项目7任务')
    expect(wrapper.get('[data-test="task-table"]').attributes('data-loading')).toBe('false')
  })

  it('never flashes empty state while loading', async () => {
    const pendingProjects = deferred<Array<{ id: number; name: string }>>()
    const pendingTasks = deferred<{ items: ReturnType<typeof task>[]; total: number; generated_at: string; has_more: boolean }>()
    projectList.mockReturnValueOnce(pendingProjects.promise)
    taskList.mockReturnValueOnce(pendingTasks.promise)

    const wrapper = mountPage()
    await flushPromises()

    // Still waiting for projects before taskList even begins
    expect(wrapper.find('[data-test="task-loading-placeholder"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="task-table"] [data-test="a-empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-empty-first-use"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-empty-filtered"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-error-state"]').exists()).toBe(false)

    pendingProjects.resolve([{ id: 7, name: 'ATP' }])
    await flushPromises()

    // Waiting for tasks
    expect(wrapper.find('[data-test="task-loading-placeholder"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="task-table"] [data-test="a-empty"]').exists()).toBe(false)

    pendingTasks.resolve({
      items: [],
      total: 0,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })
    await flushPromises()

    expect(wrapper.find('[data-test="task-loading-placeholder"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-empty-first-use"]').exists()).toBe(true)
  })

  it('shows error state with Retry button on failure without falling back to empty state', async () => {
    taskList
      .mockRejectedValueOnce(new Error('network down'))
      .mockResolvedValueOnce({
        items: [task({ id: 'case:21', name: '恢复后任务' })],
        total: 1,
        generated_at: '2026-09-09T02:00:00Z',
        has_more: false,
      })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="task-error-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="task-table"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-empty-first-use"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-empty-filtered"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="metric-total"] strong').text()).toBe('—')

    await wrapper.get('[data-test="task-retry-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="task-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="task-table"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('恢复后任务')
  })

  it('renders a single empty state with zero horizontal scroll when empty and enables inner scroll when populated', async () => {
    const emptyWrapper = mountPage()
    await flushPromises()

    const emptyTable = emptyWrapper.findComponent({ name: 'ATable' })
    expect(emptyTable.props('scroll')).toBeUndefined()
    const emptyCols = emptyTable.props('columns') as Array<{ key: string; fixed?: string }>
    expect(emptyCols.find((col) => col.key === 'action')?.fixed).toBeUndefined()
    expect(emptyWrapper.findAll('[data-test="task-table"] [data-test="a-empty"]')).toHaveLength(1)
    expect(emptyWrapper.find('[data-test="task-empty-first-use"]').exists()).toBe(true)
    expect(emptyWrapper.find('[data-test="task-empty-filtered"]').exists()).toBe(false)

    // Filtered empty state shows Clear Filters CTA instead of first-use CTA
    const vm = emptyWrapper.vm as unknown as { statusFilter?: string; handleFilterChange: () => void }
    vm.statusFilter = 'failed'
    vm.handleFilterChange()
    await flushPromises()

    expect(emptyWrapper.findAll('[data-test="task-table"] [data-test="a-empty"]')).toHaveLength(1)
    expect(emptyWrapper.find('[data-test="task-empty-filtered"]').exists()).toBe(true)
    expect(emptyWrapper.find('[data-test="task-empty-first-use"]').exists()).toBe(false)

    await emptyWrapper.get('[data-test="clear-filters-btn"]').trigger('click')
    await flushPromises()
    expect(vm.statusFilter).toBeUndefined()

    // Populated state enables inner horizontal scroll and right-fixed action column
    taskList.mockResolvedValueOnce({
      items: [task()],
      total: 1,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })
    const populatedWrapper = mountPage()
    await flushPromises()

    const populatedTable = populatedWrapper.findComponent({ name: 'ATable' })
    expect(populatedTable.props('scroll')).toEqual({ x: 1000 })
    const populatedCols = populatedTable.props('columns') as Array<{ key: string; fixed?: string }>
    expect(populatedCols.find((col) => col.key === 'action')?.fixed).toBe('right')
  })

  it('formats short timestamps with full local timestamp tooltips and preserves selection during auto-refresh', async () => {
    const iso = '2026-09-09T01:05:00Z'
    const fullExpected = formatLocalDateTime(iso, 'task_center.not_available')
    const shortExpected = fullExpected.slice(5, 16)

    taskList
      .mockResolvedValueOnce({
        items: [
          task({ id: 'case:11', created_at: iso }),
          task({ id: 'case:12', created_at: iso, name: '另一任务' }),
        ],
        total: 2,
        generated_at: iso,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [task({ id: 'case:11', created_at: iso })],
        total: 1,
        generated_at: '2026-09-09T01:06:00Z',
        has_more: false,
      })

    const wrapper = mountPage()
    await flushPromises()

    const timeCell = wrapper.get('.task-time')
    expect(timeCell.text()).toBe(shortExpected)
    expect(timeCell.attributes('title')).toBe(fullExpected)

    const vm = wrapper.vm as unknown as { selectedRowKeys: string[]; loading: boolean }
    vm.selectedRowKeys = ['case:11', 'case:12']

    // Silent auto-refresh preserves still-present selection and does not toggle loading spinner
    expect(pollingCallbacks).toHaveLength(1)
    const pollPromise = pollingCallbacks[0]()
    expect(vm.loading).toBe(false)
    await pollPromise
    await flushPromises()

    expect(vm.selectedRowKeys).toEqual(['case:11'])
    expect(wrapper.find('[data-test="batch-action-bar"]').exists()).toBe(true)
  })

  it('discards stale quick dispatch target and environment responses on rapid switch', async () => {
    const envProj7 = deferred<Array<{ id: number; name: string }>>()
    const envProj8 = deferred<Array<{ id: number; name: string }>>()
    const caseProj7 = deferred<Array<{ id: number; name: string }>>()
    const caseProj8 = deferred<Array<{ id: number; name: string }>>()
    const suiteProj8 = deferred<Array<{ id: number; name: string }>>()

    envList
      .mockReturnValueOnce(envProj7.promise)
      .mockReturnValueOnce(envProj8.promise)
    caseList
      .mockReturnValueOnce(caseProj7.promise)
      .mockReturnValueOnce(caseProj8.promise)
    suiteList.mockReturnValueOnce(suiteProj8.promise)

    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      openQuickDispatch: () => void
      onDispatchProjectChange: () => void
      onDispatchTypeChange: () => void
      dispatchForm: { projectId?: number; taskType: 'case' | 'suite' | 'plan' | 'performance' }
      environmentOptions: Array<{ id: number; name: string }>
      targetOptions: Array<{ id: number; name: string }>
    }

    vm.openQuickDispatch()
    expect(vm.dispatchForm.projectId).toBe(7)

    vm.dispatchForm.projectId = 8
    vm.onDispatchProjectChange()

    vm.dispatchForm.taskType = 'suite'
    vm.onDispatchTypeChange()

    // Resolve current project 8 / suite responses first
    envProj8.resolve([{ id: 801, name: 'Prod-8' }])
    suiteProj8.resolve([{ id: 802, name: 'Suite-8' }])
    await flushPromises()

    expect(vm.environmentOptions).toEqual([{ id: 801, name: 'Prod-8' }])
    expect(vm.targetOptions).toEqual([{ id: 802, name: 'Suite-8 (#802)' }])

    // Resolve stale project 7 / case and project 8 / case responses afterwards — must be discarded
    envProj7.resolve([{ id: 701, name: 'Stale-Env-7' }])
    caseProj7.resolve([{ id: 702, name: 'Stale-Case-7' }])
    caseProj8.resolve([{ id: 803, name: 'Stale-Case-8' }])
    await flushPromises()

    expect(vm.environmentOptions).toEqual([{ id: 801, name: 'Prod-8' }])
    expect(vm.targetOptions).toEqual([{ id: 802, name: 'Suite-8 (#802)' }])
  })

  it('keeps cancelled suites and plans out of failed counts and diagnosis without hiding real errors', async () => {
    taskList.mockResolvedValueOnce({
      items: [
        task({ id: 'suite:44', task_type: 'suite', run_id: 44, status: 'cancelled', can_retry: true }),
        task({ id: 'plan:28', task_type: 'plan', run_id: 28, status: 'cancelled', can_retry: true }),
        task({ id: 'case:33', task_type: 'case', run_id: 33, status: 'cancelled', metadata: { suite_cancel_requested: true } }),
        task({ id: 'suite:45', task_type: 'suite', run_id: 45, status: 'error' }),
      ],
      total: 4, has_more: false,
    })
    const wrapper = mountPage()
    await flushPromises()
    expect((wrapper.vm as any).pageFailedCount).toBe(1)
    expect(wrapper.findAll('button').filter(button => button.text() === 'task_center.diagnose')).toHaveLength(1)
    expect(wrapper.text()).toContain('task_center.statuses.cancelled')
    wrapper.unmount()
  })

  it('renders pagination summary when total > 0 and uses non-empty loading state in diagnosis modal', async () => {
    const pendingDiagnosis = deferred<Record<string, unknown>>()
    failureDiagnosis.mockReturnValueOnce(pendingDiagnosis.promise)
    taskList.mockResolvedValueOnce({
      items: [task({ task_type: 'suite', run_id: 21, status: 'failed' })],
      total: 1,
      generated_at: '2026-09-09T01:00:00Z',
      has_more: false,
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.table-footer').exists()).toBe(true)

    const diagnoseBtn = wrapper.findAll('button').find((button) => button.text() === 'task_center.diagnose')!
    await diagnoseBtn.trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="diagnosis-loading"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="diagnosis-loading"]').text()).toContain('task_center.diagnosis_loading')
    expect(wrapper.find('[data-test="a-empty"]').exists()).toBe(false)

    pendingDiagnosis.resolve({
      status: 'done',
      source: 'llm',
      at: '2026-09-09T01:05:00Z',
      failed_step_count: 1,
      screenshot_count: 0,
      summary: 'Timeout',
      error_samples: [],
      repair_suggestions: [],
    })
    await flushPromises()
    expect(wrapper.find('[data-test="diagnosis-loading"]').exists()).toBe(false)
  })
})
