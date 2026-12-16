import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CaseList from './CaseList.vue'

const { caseList, getModules, messageError, modalConfirm, projectList, routerPush, routerReplace } = vi.hoisted(() => ({
  caseList: vi.fn(),
  getModules: vi.fn(),
  messageError: vi.fn(),
  modalConfirm: vi.fn(),
  projectList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {}, params: {} }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ message: { error: messageError, success: vi.fn() }, Modal: { confirm: modalConfirm } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: 'admin' } }) }))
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
  caseApi: { list: caseList, batchDelete: vi.fn().mockResolvedValue({ processed: 1, requested: 1 }), run: vi.fn(), copy: vi.fn(), workflow: vi.fn() },
  environmentApi: { list: vi.fn().mockResolvedValue([]) },
  projectApi: { getModules, list: projectList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  emits: ['click'],
  setup: (_p, { slots, emit }) => () => h('button', { onClick: () => emit('click') }, slots.default?.()),
})

const tagStub = defineComponent({
  name: 'ATag',
  props: ['color'],
  setup: (props, { slots }) => () => h('span', { 'data-tag-color': props.color || 'default' }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource'],
  setup(props, { slots }) {
    return () =>
      h(
        'div',
        (props.dataSource || []).map((record: Record<string, unknown>) =>
          h('div', { class: 'case-row' }, [
            slots.bodyCell?.({ column: { key: 'name' }, record }),
            slots.bodyCell?.({ column: { key: 'case_type' }, record }),
            slots.bodyCell?.({ column: { key: 'stability' }, record }),
            slots.bodyCell?.({ column: { key: 'action' }, record }),
          ]),
        ),
      )
  },
})

function mountCaseList() {
  return mount(CaseList, {
    global: {
      stubs: {
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADropdown: passthrough('ADropdown'),
        AInputSearch: passthrough('AInputSearch'),
        AMenu: passthrough('AMenu'),
        AMenuItem: passthrough('AMenuItem'),
        AModal: passthrough('AModal'),
        APopconfirm: passthrough('APopconfirm'),
        APopover: passthrough('APopover'),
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
}

beforeEach(() => {
  vi.clearAllMocks()
  projectList.mockResolvedValue([{ id: 10, name: 'Core' }])
  getModules.mockResolvedValue([{ id: 5, name: 'Auth', children: [] }])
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
})
