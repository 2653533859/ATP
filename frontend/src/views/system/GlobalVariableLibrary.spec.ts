import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import GlobalVariableLibrary from './GlobalVariableLibrary.vue'

const {
  authRoleState,
  projectList,
  variableList,
  variableGet,
  variableCreate,
  variableUpdate,
  variableDelete,
  routerReplace,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  authRoleState: { value: 'admin' as string },
  projectList: vi.fn(),
  variableList: vi.fn(),
  variableGet: vi.fn(),
  variableCreate: vi.fn(),
  variableUpdate: vi.fn(),
  variableDelete: vi.fn(),
  routerReplace: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

const mockRoute = reactive<{ path: string; query: Record<string, unknown> }>({
  path: '/system/global-variables',
  query: {},
})

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({
  useRoute: () => mockRoute,
  useRouter: () => ({ replace: routerReplace }),
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get user() {
      return { role: authRoleState.value }
    },
  }),
}))
vi.mock('@/utils/permissions', () => ({
  canManageSystem: (role?: string | null) => role === 'admin',
  canEditProjectByRole: (globalRole?: string | null, projectRole?: string | null) =>
    globalRole === 'admin' || projectRole === 'owner' || projectRole === 'editor',
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  globalVariableApi: {
    list: variableList,
    get: variableGet,
    create: variableCreate,
    update: variableUpdate,
    delete: variableDelete,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) =>
    () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: { dataSource: { type: Array, default: () => [] }, columns: { type: Array, default: () => [] } },
  setup: (props, { slots }) => () =>
    h(
      'div',
      { 'data-test': 'table-rows' },
      (props.dataSource as Array<Record<string, unknown>>).map((row) =>
        h(
          'div',
          { 'data-row-id': String(row.id ?? '') },
          (props.columns as Array<{ key?: string }>).map((col) =>
            slots.bodyCell ? slots.bodyCell({ column: col, record: row }) : null,
          ),
        ),
      ),
    ),
})

function mountPage() {
  return mount(GlobalVariableLibrary, {
    global: {
      stubs: {
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        AEmpty: passthrough('AEmpty'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputPassword: passthrough('AInputPassword'),
        AModal: passthrough('AModal'),
        APopconfirm: passthrough('APopconfirm'),
        ASelect: passthrough('ASelect'),
        ASpin: passthrough('ASpin'),
        ASwitch: passthrough('ASwitch'),
        ATable: tableStub,
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        ATooltip: defineComponent({
          name: 'ATooltip',
          props: { title: { type: String, default: '' } },
          setup: (props, { slots }) => () => h('span', { 'data-tooltip': props.title }, slots.default?.()),
        }),
      },
    },
  })
}

const PROJECTS = [
  { id: 1, name: 'Alpha', current_user_role: 'admin' },
  { id: 2, name: 'Beta', current_user_role: 'admin' },
]

const GLOBAL_VAR = {
  id: 101,
  scope_type: 'global',
  project_id: null,
  key: 'PLATFORM_BASE',
  value: 'https://platform.example.com',
  is_secret: false,
  description: 'Global URL',
}

const PROJECT_A_VAR = {
  id: 201,
  scope_type: 'project',
  project_id: 1,
  key: 'ALPHA_SECRET',
  value: '******',
  is_secret: true,
  description: 'Alpha secret',
}

const PROJECT_B_VAR = {
  id: 202,
  scope_type: 'project',
  project_id: 2,
  key: 'BETA_KEY',
  value: 'beta-val',
  is_secret: false,
  description: 'Beta var',
}

beforeEach(() => {
  vi.clearAllMocks()
  authRoleState.value = 'admin'
  mockRoute.query = {}
  projectList.mockResolvedValue(PROJECTS)
  variableList.mockResolvedValue([GLOBAL_VAR])
  variableGet.mockResolvedValue({ ...PROJECT_A_VAR, value: 'revealed-alpha-secret' })
  variableCreate.mockResolvedValue({ id: 300 })
  variableUpdate.mockResolvedValue({ id: 300 })
  variableDelete.mockResolvedValue({})
})

describe('GlobalVariableLibrary', () => {
  it('defaults to platform-level global scope when no project_id query is provided', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(variableList).toHaveBeenCalledWith({ scope_type: 'global' })
    expect(wrapper.get('[data-test="scope-badge"]').text()).toContain('平台级')
    expect(wrapper.text()).toContain('PLATFORM_BASE')
    wrapper.unmount()
  })

  it('auto-selects project scope from route.query.project_id and syncs query on switch', async () => {
    mockRoute.query = { project_id: '2' }
    variableList.mockResolvedValueOnce([PROJECT_B_VAR])

    const wrapper = mountPage()
    await flushPromises()

    expect(variableList).toHaveBeenCalledWith({ scope_type: 'project', project_id: 2 })
    expect(wrapper.get('[data-test="scope-badge"]').text()).toContain('Beta')
    expect(wrapper.text()).toContain('BETA_KEY')

    await wrapper.get('[data-test="scope-global"]').trigger('click')
    await flushPromises()

    expect(routerReplace).toHaveBeenCalledWith({ path: '/system/global-variables', query: {} })
    expect(variableList).toHaveBeenLastCalledWith({ scope_type: 'global' })
    wrapper.unmount()
  })

  it('clears revealed secrets and discards stale responses when switching projects quickly', async () => {
    mockRoute.query = { project_id: '1' }
    variableList.mockResolvedValueOnce([PROJECT_A_VAR])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await vm.toggleReveal(PROJECT_A_VAR)
    expect(vm.revealedValues[201]).toBe('revealed-alpha-secret')

    let resolveSlowA!: (rows: unknown[]) => void
    const slowA = new Promise((resolve) => {
      resolveSlowA = resolve
    })
    variableList.mockReturnValueOnce(slowA)

    vm.onProjectChange(1)
    expect(vm.revealedValues).toEqual({})
    expect(vm.variables).toEqual([])

    variableList.mockResolvedValueOnce([PROJECT_B_VAR])
    vm.onProjectChange(2)
    await flushPromises()

    // Old request for Project A resolves late and must be ignored
    resolveSlowA([PROJECT_A_VAR])
    await flushPromises()

    expect(vm.variables).toEqual([PROJECT_B_VAR])
    expect(wrapper.text()).toContain('BETA_KEY')
    expect(wrapper.text()).not.toContain('ALPHA_SECRET')
    wrapper.unmount()
  })

  it('never calls list without project_id in project scope and prevents stale project_id on global save', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await wrapper.get('[data-test="scope-project"]').trigger('click')
    await flushPromises()

    variableList.mockClear()
    vm.onProjectChange(null)
    await flushPromises()

    expect(variableList).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="gv-select-project-state"]').exists()).toBe(true)

    await wrapper.get('[data-test="scope-global"]').trigger('click')
    await flushPromises()

    vm.openCreate()
    vm.form.key = 'GLOBAL_TOKEN'
    vm.form.value = 'abc'
    vm.form.project_id = 2 // simulate dirty state
    await vm.handleSave()

    expect(variableCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        key: 'GLOBAL_TOKEN',
        scope_type: 'global',
        project_id: null,
      }),
    )
    wrapper.unmount()
  })

  it('pre-fills non-secret values on edit, allows empty value on secret edit, filters editable project options, and isolates concurrent reveals', async () => {
    authRoleState.value = 'tester'
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'Alpha', current_user_role: 'editor' },
      { id: 2, name: 'Beta', current_user_role: 'viewer' },
    ])
    mockRoute.query = { project_id: '1' }
    const secret202 = { ...PROJECT_A_VAR, id: 202, key: 'SECOND_SECRET' }
    const plain203 = { id: 203, scope_type: 'project', project_id: 1, key: 'PLAIN_VAR', value: 'plain-123', is_secret: false, description: 'plain' }
    variableList.mockResolvedValue([PROJECT_A_VAR, secret202, plain203])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // Only projects with edit permission appear in modal options
    expect(vm.editableProjectOptions).toEqual([{ label: 'Alpha', value: 1 }])

    // Non-secret edit pre-fills record.value
    vm.openEdit(plain203)
    expect(vm.form.value).toBe('plain-123')

    // Secret edit starts empty and updates without value_encrypted if left blank
    vm.openEdit(PROJECT_A_VAR)
    expect(vm.form.value).toBe('')
    vm.form.description = 'updated desc'
    await vm.handleSave()
    expect(variableUpdate).toHaveBeenCalledWith(201, {
      key: 'ALPHA_SECRET',
      is_secret: true,
      description: 'updated desc',
      scope_type: 'project',
      project_id: 1,
    })

    // Unauthorized global or viewer-project save is blocked
    variableCreate.mockClear()
    vm.openCreate()
    vm.form.scope_type = 'global'
    vm.form.key = 'DENIED_GLOBAL'
    vm.form.value = 'v'
    await vm.handleSave()
    expect(variableCreate).not.toHaveBeenCalled()

    vm.form.scope_type = 'project'
    vm.form.project_id = 2
    await vm.handleSave()
    expect(variableCreate).not.toHaveBeenCalled()

    // Concurrent reveal on two different IDs resolves both
    let resolve201!: (v: unknown) => void
    let resolve202!: (v: unknown) => void
    variableGet.mockReturnValueOnce(new Promise((r) => { resolve201 = r }))
    variableGet.mockReturnValueOnce(new Promise((r) => { resolve202 = r }))
    const p1 = vm.toggleReveal(PROJECT_A_VAR)
    const p2 = vm.toggleReveal(secret202)
    resolve202({ ...secret202, value: 'secret-202' })
    resolve201({ ...PROJECT_A_VAR, value: 'secret-201' })
    await Promise.all([p1, p2])
    expect(vm.revealedValues).toEqual({ 201: 'secret-201', 202: 'secret-202' })

    // Scope reset clears revealed values and reveal map
    vm.switchScope('global')
    await flushPromises()
    expect(vm.revealedValues).toEqual({})
    wrapper.unmount()
  })

  it('deduplicates repeated project name in subtitle and widens description with tooltip', async () => {
    mockRoute.query = { project_id: '2' }
    variableList.mockResolvedValueOnce([{ ...PROJECT_B_VAR, description: 'Beta environment base URL description' }])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(wrapper.get('[data-test="scope-badge"]').text()).toContain('Beta')
    expect(wrapper.get('[data-test="scope-subtitle"]').text()).not.toContain('Beta')
    const descCol = vm.columns.find((col: { key: string }) => col.key === 'description')
    expect(descCol.width).toBe('28%')
    expect(wrapper.get('[data-test="gv-desc-cell"]').text()).toBe('Beta environment base URL description')
    expect(wrapper.find('[data-tooltip="Beta environment base URL description"]').exists()).toBe(true)
    wrapper.unmount()
  })
})
