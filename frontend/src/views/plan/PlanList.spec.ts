import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import PlanList from './PlanList.vue'

const {
  authState,
  environmentList,
  messageError,
  messageSuccess,
  messageWarning,
  modalConfirm,
  planBatchDelete,
  planBatchToggle,
  planCreate,
  planDelete,
  planGetRun,
  planList,
  planListRuns,
  planRun,
  planUpdate,
  projectList,
  planRouteQuery,
  routerPush,
  routerReplace,
  suiteList,
} = vi.hoisted(() => ({
  authState: { user: { role: 'admin' } },
  environmentList: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  modalConfirm: vi.fn(),
  planBatchDelete: vi.fn(),
  planBatchToggle: vi.fn(),
  planCreate: vi.fn(),
  planDelete: vi.fn(),
  planGetRun: vi.fn(),
  planList: vi.fn(),
  planListRuns: vi.fn(),
  planRun: vi.fn(),
  planUpdate: vi.fn(),
  projectList: vi.fn(),
  planRouteQuery: {} as Record<string, string | undefined>,
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  suiteList: vi.fn(),
}))

const reactivePlanRouteQuery = reactive(planRouteQuery)

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string, params?: Record<string, unknown>) => (params ? `${key}:${JSON.stringify(params)}` : key) }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => authState }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactivePlanRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@/api', () => ({
  environmentApi: { list: environmentList },
  planApi: {
    batchDelete: planBatchDelete,
    batchToggle: planBatchToggle,
    create: planCreate,
    delete: planDelete,
    getRun: planGetRun,
    exportRunHtml: vi.fn(),
    exportRunPdf: vi.fn(),
    exportRunJunit: vi.fn(),
    list: planList,
    listRuns: planListRuns,
    run: planRun,
    update: planUpdate,
  },
  projectApi: { list: projectList },
  suiteApi: { list: suiteList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (p, { slots, emit }) => () => h('button', { disabled: p.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const inputStub = (name: string) =>
  defineComponent({
    name,
    props: ['value'],
    emits: ['update:value'],
    setup: (props, { emit }) =>
      () => h('input', { value: props.value, onInput: (event: Event) => emit('update:value', (event.target as HTMLInputElement).value) }),
  })

const selectStub = defineComponent({
  name: 'ASelect',
  props: ['value', 'options'],
  emits: ['update:value', 'change'],
  setup: (props, { emit, slots }) =>
    () =>
      h(
        'select',
        {
          'data-test': 'select',
          value: props.value ?? '',
          onChange: (event: Event) => {
            const raw = (event.target as HTMLSelectElement).value
            const value = raw === '' ? undefined : Number(raw)
            emit('update:value', value)
            emit('change', value)
          },
        },
        props.options?.length
          ? props.options.map((option: { label: string; value: number | string }) =>
              h('option', { value: option.value }, option.label),
            )
          : slots.default?.(),
      ),
})

const popconfirmStub = defineComponent({
  name: 'APopconfirm',
  emits: ['confirm'],
  setup: (_p, { slots, emit }) => () => h('span', { 'data-test': 'confirm', onClick: () => emit('confirm') }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource', 'rowSelection'],
  setup(props, { slots }) {
    return () =>
      h(
        'div',
        { 'data-test': 'plan-table' },
        [
          h('button', {
            'data-test': 'select-first-row',
            onClick: () => props.rowSelection?.onChange?.([1]),
          }),
          ...(props.dataSource?.length
            ? props.dataSource.map((record: Record<string, unknown>) =>
                h('div', { class: 'plan-row', key: record.id as number }, [
                  h('span', { class: 'plan-name' }, String(record.name)),
                  slots.bodyCell?.({ column: { key: 'schedule_type' }, record }),
                  slots.bodyCell?.({ column: { key: 'is_enabled' }, record }),
                  slots.bodyCell?.({ column: { key: 'next_run_at' }, record }),
                  slots.bodyCell?.({ column: { key: 'suites' }, record }),
                  slots.bodyCell?.({ column: { key: 'action' }, record }),
                ]),
              )
            : [slots.emptyText?.()]),
        ],
      )
  },
})

function mountPlanList() {
  return mount(PlanList, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADivider: passthrough('ADivider'),
        ADrawer: passthrough('ADrawer'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: inputStub('AInput'),
        AInputGroup: passthrough('AInputGroup'),
        AInputNumber: inputStub('AInputNumber'),
        AModal: passthrough('AModal'),
        APopconfirm: popconfirmStub,
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARow: passthrough('ARow'),
        ASelect: selectStub,
        ASpace: passthrough('ASpace'),
        ASwitch: passthrough('ASwitch'),
        ATable: tableStub,
        ATag: defineComponent({ name: 'ATag', setup: (_p, { slots }) => () => h('span', { 'data-test': 'tag' }, slots.default?.()) }),
        ATextarea: inputStub('ATextarea'),
        ATooltip: defineComponent({
          name: 'ATooltip',
          props: ['title'],
          setup: (p, { slots }) => () => h('span', { 'data-tooltip': p.title }, slots.default?.()),
        }),
        BatchOperationBar: passthrough('BatchOperationBar'),
        CalendarOutlined: true,
        PlusOutlined: true,
        QuestionCircleOutlined: true,
      },
    },
  })
}

const PROJECTS = [{ id: 10, name: 'Core' }]
const PLANS = [
  {
    id: 1,
    name: 'Nightly',
    description: '',
    project_id: 10,
    suite_ids: [{ suite_id: 2, sort: 0 }],
    schedule_type: 'cron',
    cron_expression: '0 9 * * *',
    is_enabled: true,
    auto_create_bugs: false,
    config: { execution_mode: 'sequential', fail_strategy: 'continue', max_workers: 1, min_pass_rate: 0.8 },
    created_at: '2026-07-11T01:00:00Z',
  },
]

beforeEach(() => {
  vi.clearAllMocks()
  authState.user = { role: 'admin' }
  window.history.replaceState({}, '', '/')
  Object.keys(reactivePlanRouteQuery).forEach((key) => delete reactivePlanRouteQuery[key])
  projectList.mockResolvedValue(PROJECTS)
  planList.mockResolvedValue(PLANS)
  suiteList.mockResolvedValue([{ id: 2, name: 'Smoke' }])
  environmentList.mockResolvedValue([{ id: 5, name: 'staging' }])
  planRun.mockResolvedValue({ id: 99 })
  planDelete.mockResolvedValue({})
  planListRuns.mockResolvedValue([{ id: 77, status: 'passed', created_at: '2026-07-11T02:00:00Z' }])
  planGetRun.mockResolvedValue({ id: 77, plan_id: 1 })
  planCreate.mockResolvedValue({ id: 3 })
  planUpdate.mockResolvedValue({})
  planBatchDelete.mockResolvedValue({ requested: 1, processed: 1 })
  planBatchToggle.mockResolvedValue({ requested: 1, processed: 1 })
})

async function chooseProject(wrapper: ReturnType<typeof mountPlanList>) {
  await flushPromises()
  await wrapper.find('[data-test="select"]').setValue('10')
  await flushPromises()
}

describe('PlanList mount', () => {
  it.each(['selection', 'project', 'unmount'])('discards stale delete confirmation after %s', async change => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any
    vm.plans = [PLANS[0], { ...PLANS[0], id: 2 }]
    vm.selectedRowKeys = [1]
    vm.confirmBatchDelete()
    if (change === 'selection') vm.selectedRowKeys = [2]
    else if (change === 'project') vm.projectId = 20
    else wrapper.unmount()
    await modalConfirm.mock.calls[0][0].onOk()
    expect(planBatchDelete).not.toHaveBeenCalled()
    if (change === 'selection') wrapper.unmount()
  })

  it('submits once and preserves later selections when deletion finishes', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any
    vm.plans = [PLANS[0], { ...PLANS[0], id: 2 }]
    vm.selectedRowKeys = [1]
    vm.confirmBatchDelete()
    const confirm = modalConfirm.mock.calls[0][0].onOk
    const pending = confirm()
    const duplicate = confirm()
    vm.selectedRowKeys = [1, 2]
    await Promise.all([pending, duplicate])
    expect(planBatchDelete).toHaveBeenCalledOnce()
    expect(planBatchDelete).toHaveBeenCalledWith([1])
    expect(vm.selectedRowKeys).toEqual([2])
    expect(vm.plans.map((row: { id: number }) => row.id)).toEqual([2])
    wrapper.unmount()
  })

  it('keeps a newly opened form intact when a prior save finishes', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any
    await vm.openEdit(PLANS[0])
    const save = vm.handleSave()
    expect(planUpdate).toHaveBeenCalledOnce()
    vm.formOpen = false
    vm.openCreate()
    vm.form.name = 'New draft'
    await save
    expect(vm.formOpen).toBe(true)
    expect(vm.form.name).toBe('New draft')
    wrapper.unmount()
  })

  it('submits only one create while saving a plan', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any
    vm.openCreate()
    vm.form.name = 'New plan'
    vm.selectedSuiteIds = [2]
    await Promise.all([vm.handleSave(), vm.handleSave()])
    expect(planCreate).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('loads project options on mount and plans after project selection', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    expect(projectList).toHaveBeenCalledOnce()
    expect(planList).toHaveBeenCalledWith({ project_id: 10 })
    expect(wrapper.findAll('.plan-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('Nightly')
  })

  it('imports a confirmed Hermes draft without saving it', async () => {
    reactivePlanRouteQuery.project_id = '10'
    reactivePlanRouteQuery.hermes_draft = '1'
    window.history.replaceState({
      hermesPlanDraft: {
        projectId: 10,
        name: 'Hermes release gate',
        objective: '验证核心登录链路',
        testPoints: ['校验成功登录', '校验失败提示'],
        moduleIds: [3],
        caseIds: [21],
        regressionTaskIds: ['task-1'],
        suiteIds: [7],
      },
    }, '', '/plans?project_id=10&hermes_draft=1')

    const wrapper = mountPlanList()
    await flushPromises()

    expect((wrapper.vm as any).hermesDraftLoaded).toBe(true)
    expect((wrapper.vm as any).form.name).toBe('Hermes release gate')
    expect((wrapper.vm as any).form.description).toContain('验证核心登录链路')
    expect((wrapper.vm as any).form.description).toContain('• 校验失败提示')
    expect((wrapper.vm as any).hermesDraftScope).toEqual({ modules: 1, cases: 1, regressions: 1 })
    expect((wrapper.vm as any).selectedSuiteIds).toEqual([7])
    expect((wrapper.vm as any).form.is_enabled).toBe(false)
    expect(planCreate).not.toHaveBeenCalled()
    expect(routerReplace).toHaveBeenCalledWith({ query: { project_id: '10' } })
    wrapper.unmount()
  })

  it('runs, opens records, and deletes from row actions', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    planList.mockClear()

    const buttons = wrapper.findAll('button')
    await buttons.find((button) => button.text().includes('plan.actions.run'))!.trigger('click')
    await flushPromises()
    expect(planRun).toHaveBeenCalledWith(1)
    expect(messageSuccess).toHaveBeenCalled()

    await buttons.find((button) => button.text().includes('plan.actions.records'))!.trigger('click')
    await flushPromises()
    expect(planListRuns).toHaveBeenCalledWith({ plan_id: 1 })

    const confirms = wrapper.findAll('[data-test="confirm"]')
    await confirms[confirms.length - 1].trigger('click')
    await flushPromises()
    expect(planDelete).toHaveBeenCalledWith(1)
  })

  it('opens the requested plan run from a defect evidence link', async () => {
    reactivePlanRouteQuery.run_id = '77'
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    expect(planGetRun).toHaveBeenCalledWith(77)
    expect(planListRuns).toHaveBeenCalledWith({ plan_id: 1 })
    expect((wrapper.vm as any).runsOpen).toBe(true)
    expect((wrapper.vm as any).expandedRunKeys).toEqual([77])
    wrapper.unmount()
  })

  it('opens a linked suite report from the plan run details', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    ;(wrapper.vm as any).openSuiteRun({ suite_run_id: 88 })

    expect(routerPush).toHaveBeenCalledWith({ path: '/suites', query: { project_id: '10', run_id: '88' } })
    wrapper.unmount()
  })

  it('opens create flow and saves a valid manual plan', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    await wrapper.findAll('button').find((button) => button.text().includes('plan.new'))!.trigger('click')
    await flushPromises()
    await wrapper.findAll('input')[0].setValue('Release gate')
    await wrapper.findAll('button').find((button) => button.text().includes('plan.actions.edit'))!.trigger('click')
    await flushPromises()

    expect(suiteList).toHaveBeenCalledWith({ project_id: 10 })
    expect(environmentList).toHaveBeenCalledWith(10)
  })

  it('supports batch selection and enable toggle', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    await wrapper.find('[data-test="select-first-row"]').trigger('click')
    await wrapper.findAll('button').find((button) => button.text().includes('plan.batch_enable'))!.trigger('click')
    await flushPromises()

    expect(planBatchToggle).toHaveBeenCalledWith([1], true)
    expect(messageSuccess).toHaveBeenCalled()
  })

  it('surfaces load failures', async () => {
    planList.mockRejectedValue(new Error('计划权限受限'))
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    expect(messageError).toHaveBeenCalledWith('计划权限受限')
    expect(wrapper.findAll('.plan-row')).toHaveLength(0)
  })

  it('disables mutating controls for viewer project role', async () => {
    authState.user = { role: 'viewer' }
    projectList.mockResolvedValue([{ id: 10, name: 'Core', current_user_role: 'viewer' }])
    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    const newBtn = wrapper.findAll('button').find((b) => b.text().includes('plan.new'))!
    const editBtn = wrapper.findAll('button').find((b) => b.text().includes('plan.actions.edit'))!
    const runBtn = wrapper.findAll('button').find((b) => b.text().includes('plan.actions.run'))!
    const deleteBtn = wrapper.findAll('button').find((b) => b.text().includes('plan.actions.delete'))!
    expect(newBtn.attributes('disabled')).toBeDefined()
    expect(editBtn.attributes('disabled')).toBeDefined()
    expect(runBtn.attributes('disabled')).toBeDefined()
    expect(deleteBtn.attributes('disabled')).toBeDefined()
  })

  it('requires modal confirmation before batch deleting plans', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any

    await wrapper.find('[data-test="select-first-row"]').trigger('click')
    await wrapper.findAll('button').find((button) => button.text().includes('plan.batch_delete'))!.trigger('click')
    expect(planBatchDelete).not.toHaveBeenCalled()
    expect(modalConfirm).toHaveBeenCalledOnce()

    await modalConfirm.mock.calls[0][0].onOk()
    expect(planBatchDelete).toHaveBeenCalledWith([1])
    expect(vm.selectedRowKeys).toEqual([])
  })

  it('distinguishes active scheduled, paused, and unscheduled plans and places stat descriptions in tooltips', async () => {
    planList.mockResolvedValue([
      {
        id: 1,
        name: 'Cron Active',
        project_id: 10,
        suite_ids: [{ suite_id: 2, sort: 0 }],
        schedule_type: 'cron',
        cron_expression: '0 9 * * *',
        is_enabled: true,
        next_run_at: '2026-07-12T09:00:00Z',
        created_at: '2026-07-11T01:00:00Z',
      },
      {
        id: 2,
        name: 'Cron Paused',
        project_id: 10,
        suite_ids: [{ suite_id: 2, sort: 0 }],
        schedule_type: 'cron',
        cron_expression: '0 9 * * *',
        is_enabled: false,
        next_run_at: null,
        created_at: '2026-07-11T01:00:00Z',
      },
      {
        id: 3,
        name: 'Manual Plan',
        project_id: 10,
        suite_ids: [],
        schedule_type: 'manual',
        cron_expression: '',
        is_enabled: true,
        next_run_at: null,
        created_at: '2026-07-11T01:00:00Z',
      },
    ])

    const wrapper = mountPlanList()
    await chooseProject(wrapper)

    expect(wrapper.find('.kpi-sub').exists()).toBe(false)
    expect(wrapper.findAll('[data-tooltip]').map((n) => n.attributes('data-tooltip'))).toContain('plan.kpi.total_tip')

    const rows = wrapper.findAll('.plan-row')
    expect(rows).toHaveLength(3)
    expect(rows[0].find('[data-test="plan-status-tag"]').text()).toBe('plan.status.scheduled')
    expect(rows[0].find('.plan-next-run-active').exists()).toBe(true)
    expect(rows[1].find('[data-test="plan-status-tag"]').text()).toBe('plan.status.paused')
    expect(rows[1].find('[data-test="plan-next-run"]').text()).toBe('plan.next_run.paused')
    expect(rows[2].find('[data-test="plan-status-tag"]').text()).toBe('plan.status.unscheduled')
    expect(rows[2].find('[data-test="plan-next-run"]').text()).toBe('plan.next_run.unscheduled')

    ;(wrapper.vm as any).statusFilter = 'paused'
    ;(wrapper.vm as any).handleStatusFilterChange()
    await flushPromises()
    expect(wrapper.findAll('.plan-row')).toHaveLength(1)
    expect(routerReplace).toHaveBeenLastCalledWith({ query: { project_id: '10', status: 'paused' } })
    wrapper.unmount()
  })

  it('clears loading when projectId is cleared via route watch and resets hermesDraftLoaded on openCreate', async () => {
    reactivePlanRouteQuery.project_id = '10'
    const wrapper = mountPlanList()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.hermesDraftLoaded = true
    vm.openCreate()
    expect(vm.hermesDraftLoaded).toBe(false)

    vm.loading = true
    reactivePlanRouteQuery.project_id = undefined
    await flushPromises()
    expect(vm.projectId).toBeUndefined()
    expect(vm.loading).toBe(false)
    expect(vm.plans).toEqual([])
    wrapper.unmount()
  })

  it('discards stale viewRuns, loadSuites, and loadEnvs responses and copies secret with fallback/error handling', async () => {
    const wrapper = mountPlanList()
    await chooseProject(wrapper)
    const vm = wrapper.vm as any

    let resolveSuites1!: (val: unknown) => void
    let resolveSuites2!: (val: unknown) => void
    suiteList
      .mockImplementationOnce(() => new Promise((r) => { resolveSuites1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveSuites2 = r }))
    const s1 = vm.loadSuites()
    const s2 = vm.loadSuites()
    resolveSuites2([{ id: 22, name: 'Latest Suite' }])
    await s2
    resolveSuites1([{ id: 11, name: 'Stale Suite' }])
    await s1
    expect(vm.suiteOptions).toEqual([{ label: 'Latest Suite', value: 22 }])

    let resolveEnvs1!: (val: unknown) => void
    let resolveEnvs2!: (val: unknown) => void
    environmentList
      .mockImplementationOnce(() => new Promise((r) => { resolveEnvs1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveEnvs2 = r }))
    const e1 = vm.loadEnvs()
    const e2 = vm.loadEnvs()
    resolveEnvs2([{ id: 52, name: 'Prod' }])
    await e2
    resolveEnvs1([{ id: 51, name: 'Stale Env' }])
    await e1
    expect(vm.envOptions).toEqual([{ label: 'Prod', value: 52 }])

    let resolveRuns1!: (val: unknown) => void
    let resolveRuns2!: (val: unknown) => void
    planListRuns
      .mockImplementationOnce(() => new Promise((r) => { resolveRuns1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveRuns2 = r }))
    const r1 = vm.viewRuns({ id: 1 })
    const r2 = vm.viewRuns({ id: 2 })
    resolveRuns2([{ id: 202, status: 'passed', created_at: '2026-07-11T02:00:00Z' }])
    await r2
    resolveRuns1([{ id: 101, status: 'failed', created_at: '2026-07-11T01:00:00Z' }])
    await r1
    expect(vm.planRuns.map((item: { id: number }) => item.id)).toEqual([202])

    vm.editingPlan = { ...PLANS[0], webhook_secret: 'sec-123' }
    const writeText = vi.fn().mockRejectedValueOnce(new Error('denied'))
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
    const execCommandSpy = vi.fn().mockReturnValue(true)
    ;(document as any).execCommand = execCommandSpy
    await vm.copySecret()
    expect(execCommandSpy).toHaveBeenCalledWith('copy')
    expect(messageSuccess).toHaveBeenCalledWith('plan.msg.secret_copied')

    writeText.mockRejectedValueOnce(new Error('denied'))
    execCommandSpy.mockReturnValueOnce(false)
    await vm.copySecret()
    expect(messageError).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('shows concise first-time creation guidance in a single empty table state', async () => {
    planList.mockResolvedValue([])
    const wrapper = mountPlanList()
    await flushPromises()
    expect(wrapper.findAll('[data-test="plan-empty-guide"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="plan-empty-guide"]').text()).toContain('测试套件')

    await wrapper.find('[data-test="select"]').setValue('')
    await flushPromises()
    expect(wrapper.findAll('[data-test="plan-empty-guide"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="plan-empty-guide"]').text()).toContain('选择项目')
    wrapper.unmount()
  })
})
