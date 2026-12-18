import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import SpecialTaskListView from './SpecialTaskListView.vue'

const {
  projectList,
  deviceList,
  apkList,
  listTasks,
  createTask,
  updateTask,
  deleteTask,
  triggerTask,
  routerPush,
  authState,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  deviceList: vi.fn(),
  apkList: vi.fn(),
  listTasks: vi.fn(),
  createTask: vi.fn(),
  updateTask: vi.fn(),
  deleteTask: vi.fn(),
  triggerTask: vi.fn(),
  routerPush: vi.fn(),
  authState: { user: { role: 'admin' } },
}))

const routeQuery = reactive<Record<string, string | undefined>>({})

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (k: string) => k }) }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: routeQuery }),
  useRouter: () => ({ push: routerPush }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => authState }))
vi.mock('@/runtimeMode', () => ({ getRuntimeMode: () => ({ mode: 'server' }) }))
vi.mock('@/utils/devicePackages', () => ({
  loadDevicePackagesAsync: vi.fn().mockResolvedValue({ packages: [], current_package: null }),
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  deviceApi: { list: deviceList },
  apkApi: { list: apkList },
  mobileSpecialApi: {
    listTasks,
    createTask,
    updateTask,
    deleteTask,
    triggerTask,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () =>
    h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource'],
  setup: (props, { slots }) => () =>
    h(
      'div',
      (props.dataSource || []).map((record: Record<string, unknown>) =>
        h('div', { class: 'task-row', key: String(record.id) }, [
          slots.bodyCell?.({ column: { key: 'action' }, record }),
        ]),
      ),
    ),
})

function mountView() {
  return mount(SpecialTaskListView, {
    global: {
      stubs: {
        AButton: buttonStub,
        ACheckbox: passthrough('ACheckbox'),
        ADivider: passthrough('ADivider'),
        ADrawer: passthrough('ADrawer'),
        AEmpty: passthrough('AEmpty'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        APopconfirm: passthrough('APopconfirm'),
        ASelect: passthrough('ASelect'),
        ASpin: passthrough('ASpin'),
        ASwitch: passthrough('ASwitch'),
        ATable: tableStub,
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  authState.user = { role: 'admin' }
  delete routeQuery.project_id
  projectList.mockResolvedValue([{ id: 3, name: 'Mobile', current_user_role: 'owner' }])
  deviceList.mockResolvedValue([{ id: 10, serial: 'emu-1', status: 'online' }])
  apkList.mockResolvedValue([])
  listTasks.mockResolvedValue([
    {
      id: 1,
      project_id: 3,
      name: 'Monkey Smoke',
      task_type: 'stability',
      source_type: 'apk_only',
      device_scope_type: 'single_device',
      schedule_enabled: false,
      created_at: '',
      updated_at: '',
    },
  ])
})

describe('SpecialTaskListView regressions', () => {
  it('hides unimplemented source/scope options and clears state on project reset', async () => {
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      sourceTypeOptions: Array<{ value: string }>
      deviceScopeOptions: Array<{ value: string }>
      selectedProjectId: number | null
      tasks: unknown[]
      onProjectChange: () => void
    }

    expect(vm.sourceTypeOptions.map((o) => o.value)).toEqual(['apk_only', 'monkey'])
    expect(vm.deviceScopeOptions.map((o) => o.value)).toEqual(['single_device'])
    expect(vm.tasks).toHaveLength(1)

    vm.selectedProjectId = null
    vm.onProjectChange()
    expect(vm.tasks).toEqual([])
    wrapper.unmount()
  })

  it('disables write buttons when user only holds project viewer role', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValueOnce([{ id: 3, name: 'Mobile', current_user_role: 'viewer' }])
    const wrapper = mountView()
    await flushPromises()

    const vm = wrapper.vm as unknown as { canModify: boolean }
    expect(vm.canModify).toBe(false)

    const createBtn = wrapper.findAll('button').find((b) => b.text().includes('mobile_special.new_task'))!
    const execBtn = wrapper.findAll('button').find((b) => b.text() === 'mobile_special.execute')!
    const editBtn = wrapper.findAll('button').find((b) => b.text() === 'common.edit')!
    const delBtn = wrapper.findAll('button').find((b) => b.text() === 'common.delete')!
    expect(createBtn.attributes('disabled')).toBeDefined()
    expect(execBtn.attributes('disabled')).toBeDefined()
    expect(editBtn.attributes('disabled')).toBeDefined()
    expect(delBtn.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('applies quick templates and collapses budget/advanced options by default while preserving creation and execution', async () => {
    createTask.mockResolvedValueOnce({ id: 99 })
    triggerTask.mockResolvedValueOnce({ id: 501 })

    const wrapper = mountView()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      openCreate: () => void
      handleSave: () => Promise<void>
      advancedOptionsExpanded: boolean
      form: {
        name: string
        task_type: string
        source_type: string
        device_id: number | null
        app_package: string
        config_duration: number
        config_operation_interval: number
      }
    }

    vm.openCreate()
    await flushPromises()

    expect(wrapper.find('[data-testid="special-task-templates"]').exists()).toBe(true)
    expect(vm.advancedOptionsExpanded).toBe(false)
    expect(wrapper.find('[data-testid="toggle-advanced-options"]').attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-testid="advanced-options-body"]').attributes('style')).toContain('display: none')

    vm.form.device_id = 10
    vm.form.app_package = 'com.demo.app'
    await wrapper.find('[data-testid="template-card-monkey_stability"]').trigger('click')
    expect(vm.form.task_type).toBe('stability')
    expect(vm.form.source_type).toBe('monkey')
    expect(vm.form.config_duration).toBe(600)
    expect(vm.form.config_operation_interval).toBe(300)
    expect(vm.form.device_id).toBe(10)
    expect(vm.form.app_package).toBe('com.demo.app')

    await wrapper.find('[data-testid="toggle-advanced-options"]').trigger('click')
    expect(vm.advancedOptionsExpanded).toBe(true)
    expect(wrapper.find('[data-testid="toggle-advanced-options"]').attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-testid="advanced-options-body"]').attributes('style') || '').not.toContain('display: none')

    await vm.handleSave()
    expect(createTask).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Monkey 稳定性压测',
      project_id: 3,
      task_type: 'stability',
      source_type: 'monkey',
      device_id: 10,
      app_package: 'com.demo.app',
      config_json: expect.objectContaining({
        duration_seconds: 600,
        operation_interval_ms: 300,
      }),
    }))

    const execBtn = wrapper.findAll('button').find((b) => b.text() === 'mobile_special.execute')!
    await execBtn.trigger('click')
    await flushPromises()
    expect(triggerTask).toHaveBeenCalledWith(1, {})
    expect(routerPush).toHaveBeenCalledWith('/mobile-special/reports/501')
    wrapper.unmount()
  })

  it('shows quick-template bar when task list is empty and keeps advanced options collapsed on edit', async () => {
    listTasks.mockResolvedValueOnce([])
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.find('[data-testid="empty-template-bar"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="special-task-table-panel"]').exists()).toBe(false)
    await wrapper.find('[data-testid="empty-template-perf_baseline"]').trigger('click')
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      drawerVisible: boolean
      advancedOptionsExpanded: boolean
      form: { task_type: string; config_interval: number }
      openEdit: (task: Record<string, unknown>) => void
    }
    expect(vm.drawerVisible).toBe(true)
    expect(vm.form.task_type).toBe('performance')
    expect(vm.form.config_interval).toBe(3)
    expect(vm.advancedOptionsExpanded).toBe(false)

    vm.advancedOptionsExpanded = true
    vm.openEdit({
      id: 1,
      project_id: 3,
      name: 'Existing',
      task_type: 'fluency',
      source_type: 'apk_only',
      device_scope_type: 'single_device',
      schedule_enabled: false,
      config_json: {},
      created_at: '',
      updated_at: '',
    })
    await flushPromises()
    expect(vm.advancedOptionsExpanded).toBe(false)
    wrapper.unmount()
  })

  it('prevents duplicate triggerRun calls while pending and guards loadApks across project switch', async () => {
    let resolveTrigger!: (val: { id: number }) => void
    triggerTask.mockImplementationOnce(() => new Promise((r) => { resolveTrigger = r }))

    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      selectedProjectId: number | null
      form: { apk_id: number | null; app_package: string }
      apkOptions: Array<{ value: number }>
      onProjectChange: () => void
    }

    const execBtn = wrapper.findAll('button').find((b) => b.text() === 'mobile_special.execute')!
    await execBtn.trigger('click')
    await execBtn.trigger('click')
    expect(triggerTask).toHaveBeenCalledTimes(1)

    resolveTrigger({ id: 700 })
    await flushPromises()

    let resolveApk1!: (val: unknown[]) => void
    let resolveApk2!: (val: unknown[]) => void
    apkList
      .mockImplementationOnce(() => new Promise((r) => { resolveApk1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveApk2 = r }))

    vm.form.apk_id = 99
    vm.form.app_package = 'com.old.app'
    vm.selectedProjectId = 3
    vm.onProjectChange()
    expect(vm.form.apk_id).toBeNull()
    expect(vm.form.app_package).toBe('')

    vm.selectedProjectId = 4
    vm.onProjectChange()
    resolveApk2([{ id: 401, project_id: 4, filename: 'new.apk', package_name: 'com.new.app' }])
    await flushPromises()
    resolveApk1([{ id: 301, project_id: 3, filename: 'old.apk', package_name: 'com.old.app' }])
    await flushPromises()

    expect(vm.apkOptions.map((o) => o.value)).toEqual([401])
    wrapper.unmount()
  })

  it('omits in-page project selector, reacts to top-bar route project_id changes, and shows empty state when unselected', async () => {
    projectList.mockResolvedValueOnce([
      { id: 3, name: 'Mobile', current_user_role: 'owner' },
      { id: 4, name: 'Mobile 2', current_user_role: 'owner' },
    ])
    routeQuery.project_id = '3'
    const wrapper = mountView()
    await flushPromises()

    // Toolbar only has task-type filter select, no in-page project selector
    expect(wrapper.findAll('.toolbar-right a-select-stub, .toolbar-right select')).toHaveLength(0)
    expect(wrapper.find('.toolbar-right').text()).not.toContain('mobile_special.select_project')
    expect(wrapper.find('.project-empty').exists()).toBe(false)

    listTasks.mockClear()
    routeQuery.project_id = '4'
    await flushPromises()
    expect(listTasks).toHaveBeenCalledWith({ project_id: 4 })

    routeQuery.project_id = undefined
    await flushPromises()
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    expect(wrapper.find('.project-empty').attributes('description')).toBe('mobile_special.select_project')
    wrapper.unmount()
  })
})
