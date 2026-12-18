import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import EnvironmentList from './EnvironmentList.vue'
import { formatLocalDateTime } from '@/utils/dateTime'

const {
  projectList,
  environmentList,
  environmentGetVariables,
  environmentCreate,
  environmentUpdate,
  environmentDelete,
  environmentSaveVariables,
  environmentRefreshAuth,
  environmentClearAuthCache,
  messageError,
  messageSuccess,
  messageWarning,
  modalConfirm,
  routerReplace,
  routerPush,
  authState,
  mockRoute,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  environmentList: vi.fn(),
  environmentGetVariables: vi.fn(),
  environmentCreate: vi.fn(),
  environmentUpdate: vi.fn(),
  environmentDelete: vi.fn(),
  environmentSaveVariables: vi.fn(),
  environmentRefreshAuth: vi.fn(),
  environmentClearAuthCache: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  modalConfirm: vi.fn(),
  routerReplace: vi.fn(),
  routerPush: vi.fn(),
  authState: { user: { role: 'admin' } as { role: string } | null },
  mockRoute: { path: '/system/environments', query: {} as Record<string, string | undefined> },
}))

const reactiveRoute = reactive(mockRoute)

vi.mock('@/api', () => ({
  caseApi: { list: vi.fn().mockResolvedValue([]) },
  projectApi: { list: projectList },
  environmentApi: {
    list: environmentList,
    getVariables: environmentGetVariables,
    saveVariables: environmentSaveVariables,
    create: environmentCreate,
    update: environmentUpdate,
    delete: environmentDelete,
    refreshAuth: environmentRefreshAuth,
    clearAuthCache: environmentClearAuthCache,
  },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => authState,
}))

vi.mock('ant-design-vue', () => ({
  message: {
    error: messageError,
    success: messageSuccess,
    warning: messageWarning,
    info: vi.fn(),
  },
  Modal: {
    confirm: modalConfirm,
  },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => key,
  }),
}))

vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ replace: routerReplace, push: routerPush }),
}))

const passthrough = (name: string) =>
  defineComponent({
    name,
    setup: (_props, { attrs, slots }) => () => h('div', attrs, slots.default?.()),
  })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean, loading: Boolean },
  emits: ['click'],
  setup: (props, { attrs, slots, emit }) => () => h(
    'button',
    {
      ...attrs,
      disabled: props.disabled,
      onClick: () => {
        if (!props.disabled) emit('click')
      },
    },
    slots.default?.(),
  ),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['columns', 'dataSource', 'scroll', 'loading'],
  setup: (props, { attrs, slots }) => () => h(
    'div',
    {
      ...attrs,
      'data-scroll-x': props.scroll?.x ?? '',
    },
    (props.dataSource || []).map((record: Record<string, unknown>, index: number) => h(
      'div',
      { class: 'env-row', key: String(record.id ?? record._idx ?? index) },
      (props.columns || []).map((column: Record<string, unknown>) =>
        h(
          'div',
          { class: `cell-${String(column.key)}` },
          slots.bodyCell?.({ column, record, index }) ?? String(record[String(column.dataIndex)] ?? ''),
        )),
    )),
  ),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_props, { slots }) => () => h('div', { class: 'dropdown-stub' }, [
    slots.default?.(),
    slots.overlay?.(),
  ]),
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  props: { disabled: Boolean, danger: Boolean },
  emits: ['click'],
  setup: (props, { attrs, slots, emit }) => () => h(
    'button',
    {
      ...attrs,
      'data-menu-item': 'true',
      disabled: props.disabled,
      onClick: () => {
        if (!props.disabled) emit('click')
      },
    },
    slots.default?.(),
  ),
})

const drawerStub = defineComponent({
  name: 'ADrawer',
  props: ['open', 'title'],
  emits: ['update:open', 'close'],
  setup: (props, { attrs, slots }) => () =>
    props.open
      ? h('div', { ...attrs, 'data-drawer-title': props.title }, [slots.default?.()])
      : null,
})

const inputStub = (name: string, tag: 'input' | 'textarea' = 'input') =>
  defineComponent({
    name,
    props: ['value', 'disabled'],
    emits: ['update:value'],
    setup: (props, { attrs, emit }) => () => h(tag, {
      ...attrs,
      value: props.value,
      disabled: props.disabled,
      onInput: (event: Event) => emit('update:value', (event.target as HTMLInputElement).value),
    }),
  })

const switchStub = defineComponent({
  name: 'ASwitch',
  props: ['checked', 'disabled'],
  emits: ['update:checked'],
  setup: (props, { attrs, emit }) => () => h('input', {
    ...attrs,
    type: 'checkbox',
    checked: props.checked,
    disabled: props.disabled,
    onChange: (event: Event) => emit('update:checked', (event.target as HTMLInputElement).checked),
  }),
})

const stubs = {
  PlusOutlined: passthrough('PlusOutlined'),
  MoreOutlined: passthrough('MoreOutlined'),
  ASpace: passthrough('ASpace'),
  AButton: buttonStub,
  ATag: passthrough('ATag'),
  AAlert: passthrough('AAlert'),
  ATooltip: passthrough('ATooltip'),
  ADropdown: dropdownStub,
  AMenu: passthrough('AMenu'),
  AMenuItem: menuItemStub,
  AMenuDivider: passthrough('AMenuDivider'),
  ADrawer: drawerStub,
  ATable: tableStub,
  ATabs: passthrough('ATabs'),
  ATabPane: passthrough('ATabPane'),
  ARow: passthrough('ARow'),
  ACol: passthrough('ACol'),
  ARadioGroup: passthrough('ARadioGroup'),
  ARadioButton: passthrough('ARadioButton'),
  AInputNumber: passthrough('AInputNumber'),
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  APopover: passthrough('APopover'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: inputStub('AInput'),
  AInputPassword: inputStub('AInputPassword'),
  ATextarea: inputStub('ATextarea', 'textarea'),
  ASwitch: switchStub,
  ASelectOption: passthrough('ASelectOption'),
  ASelect: defineComponent({
    name: 'ASelect',
    props: ['value', 'disabled', 'options'],
    emits: ['update:value', 'change'],
    setup: (props, { attrs, emit }) => () => h('div', { class: 'select-stub' }, [
      h(
        'button',
        {
          ...attrs,
          disabled: props.disabled,
          onClick: () => {
            emit('update:value', 1)
            emit('change', 1)
          },
        },
        'select',
      ),
      h(
        'button',
        {
          'data-test': 'project-clear-btn',
          onClick: () => {
            emit('update:value', undefined)
            emit('change', undefined)
          },
        },
        'clear',
      ),
    ]),
  }),
  ASpin: defineComponent({
    name: 'ASpin',
    props: ['spinning'],
    setup: (props, { slots }) => () => h('div', { 'data-spinning': String(props.spinning) }, slots.default?.()),
  }),
  AEmpty: defineComponent({
    name: 'AEmpty',
    props: ['description'],
    setup: (props, { slots }) => () => h('div', { 'data-empty-desc': props.description }, [
      h('span', props.description),
      slots.default?.(),
    ]),
  }),
}

const mountedWrappers: VueWrapper[] = []

function mountPage() {
  const wrapper = mount(EnvironmentList, { global: { stubs } })
  mountedWrappers.push(wrapper)
  return wrapper
}

describe('EnvironmentList', () => {
  afterEach(() => {
    while (mountedWrappers.length > 0) {
      mountedWrappers.pop()?.unmount()
    }
  })
  beforeEach(() => {
    authState.user = { role: 'admin' }
    reactiveRoute.query = {}
    projectList.mockReset()
    environmentList.mockReset()
    environmentGetVariables.mockReset()
    environmentCreate.mockReset()
    environmentUpdate.mockReset()
    environmentDelete.mockReset()
    environmentSaveVariables.mockReset()
    environmentRefreshAuth.mockReset()
    environmentClearAuthCache.mockReset()
    messageError.mockReset()
    messageSuccess.mockReset()
    messageWarning.mockReset()
    modalConfirm.mockReset()
    routerReplace.mockReset()
    routerPush.mockReset()

    projectList.mockResolvedValue([{ id: 1, name: 'Demo', owner_id: 1, current_user_role: 'owner' }])
    environmentList.mockResolvedValue([])
    environmentGetVariables.mockResolvedValue([])
  })

  it('selects the first project from workspace context and renders empty state with create CTA when permitted', async () => {
    const wrapper = mountPage()

    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(environmentList).toHaveBeenCalledWith(1)
    expect(routerReplace).toHaveBeenCalledWith({
      path: '/system/environments',
      query: { project_id: '1' },
    })
    expect(wrapper.find('[data-test="project-select"]').attributes('aria-label')).toBe('mobile_special.select_project')
    expect(wrapper.find('[data-test="loading"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-table"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="empty"]').text()).toContain('system_pages.environment.no_environments')
    expect(wrapper.find('[data-test="empty-create-env-btn"]').exists()).toBe(true)
  })

  it('shows strictly one loading state while fetching and never flashes empty state prematurely', async () => {
    let resolveEnvironments!: (value: never[]) => void
    environmentList.mockReturnValue(new Promise((resolve) => {
      resolveEnvironments = resolve
    }))
    const wrapper = mountPage()

    await flushPromises()
    await nextTick()

    expect(wrapper.find('[data-test="loading"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="loading"]').attributes('data-spinning')).toBe('true')
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-table"]').exists()).toBe(false)

    resolveEnvironments([])
    await flushPromises()

    expect(wrapper.find('[data-test="loading"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
  })

  it('shows dedicated error state with Retry button on failure and recovers on retry', async () => {
    environmentList.mockRejectedValueOnce(new Error('environment request failed'))
    const wrapper = mountPage()

    await flushPromises()

    expect(messageError).toHaveBeenCalledWith('environment request failed')
    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="loading"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-table"]').exists()).toBe(false)

    environmentList.mockResolvedValueOnce([
      { id: 10, name: 'Staging', project_id: 1, updated_at: '2026-08-24T11:00:00Z' },
    ])
    await wrapper.find('[data-test="env-retry-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-table"]').exists()).toBe(true)
    expect(wrapper.find('.env-name-text').text()).toBe('Staging')
  })

  it('discards stale project responses and resets drawer/selection state when switching projects quickly', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: 'Project A', owner_id: 1, current_user_role: 'owner' },
      { id: 2, name: 'Project B', owner_id: 1, current_user_role: 'owner' },
    ])

    let resolveProjA!: (val: unknown[]) => void
    let resolveProjB!: (val: unknown[]) => void
    environmentList
      .mockImplementationOnce(() => Promise.resolve([
        { id: 101, name: 'Env A1', project_id: 1, updated_at: '2026-08-24T10:00:00Z' },
      ]))
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveProjA = resolve
      }))
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveProjB = resolve
      }))

    const wrapper = mountPage()
    await flushPromises()

    // Open drawer for Env A1 in Project A and edit a secret draft
    await wrapper.find('.env-name-btn').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="env-config-drawer"]').exists()).toBe(true)
    const vm = wrapper.vm as unknown as {
      editingVars: Array<{ key: string; value: string; is_secret: boolean; _idx: number; _wasSecret: boolean }>
    }
    vm.editingVars = [{ key: 'SECRET_A', value: 'leaked-secret', is_secret: true, _idx: 1, _wasSecret: false }]

    // Trigger refresh on A (slow), then rapidly switch via route.query.project_id to Project B
    await wrapper.find('[data-test="refresh-envs-btn"]').trigger('click')
    reactiveRoute.query = { project_id: '2' }
    await nextTick()

    // Stale drawer and draft variables must be cleared immediately on switch
    expect(wrapper.find('[data-test="env-config-drawer"]').exists()).toBe(false)
    expect(vm.editingVars).toEqual([])

    // Resolve Project B first, then slow Project A later
    resolveProjB([{ id: 202, name: 'Env B1', project_id: 2, updated_at: '2026-08-24T12:00:00Z' }])
    await flushPromises()
    expect(wrapper.find('.env-name-text').text()).toBe('Env B1')

    // Slow Project A resolves afterwards — must be discarded!
    resolveProjA([{ id: 109, name: 'Stale Env A', project_id: 1, updated_at: '2026-08-24T09:00:00Z' }])
    await flushPromises()

    expect(wrapper.findAll('.env-row')).toHaveLength(1)
    expect(wrapper.find('.env-name-text').text()).toBe('Env B1')
    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(false)
  })

  it('discards stale project rejection errors after switching to another project', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: 'Project A', owner_id: 1, current_user_role: 'owner' },
      { id: 2, name: 'Project B', owner_id: 1, current_user_role: 'owner' },
    ])

    let rejectProjA!: (reason?: unknown) => void
    let resolveProjB!: (val: unknown[]) => void
    environmentList
      .mockImplementationOnce(() => new Promise((_resolve, reject) => {
        rejectProjA = reject
      }))
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveProjB = resolve
      }))

    reactiveRoute.query = { project_id: '1' }
    const wrapper = mountPage()
    await flushPromises()

    // Switch quickly to Project B before Project A rejects
    reactiveRoute.query = { project_id: '2' }
    await nextTick()

    resolveProjB([{ id: 202, name: 'Env B1', project_id: 2, updated_at: '2026-08-24T12:00:00Z' }])
    await flushPromises()

    rejectProjA(new Error('stale project A error'))
    await flushPromises()

    expect(messageError).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="env-error-state"]').exists()).toBe(false)
    expect(wrapper.find('.env-name-text').text()).toBe('Env B1')
  })

  it('shows clear unselected-project guidance when no project is selected', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.find('[data-test="project-clear-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="unselected-project-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="env-table"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="create-env-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="select-first-project-btn"]').exists()).toBe(true)
  })

  it('hides and disables write actions for read-only project viewers', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValue([{ id: 1, name: 'Readonly Proj', owner_id: 1, current_user_role: 'viewer' }])
    environmentList.mockResolvedValue([
      {
        id: 11,
        name: 'Prod Readonly',
        project_id: 1,
        base_url: 'https://api.prod.test',
        updated_at: '2026-08-24T11:00:00Z',
      },
    ])
    environmentGetVariables.mockResolvedValue([
      { id: 1, key: 'API_HOST', value: 'https://api.prod.test', is_secret: false },
    ])

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="readonly-badge"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="create-env-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-edit-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-more-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="env-delete-menu-item"]').exists()).toBe(false)

    // Viewer can inspect variables in read-only drawer without mutation buttons
    await wrapper.find('[data-test="env-config-btn"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="env-config-drawer"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="add-var-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="save-vars-btn"]').exists()).toBe(false)

    // Empty state for viewer should not show Create CTA either
    environmentList.mockResolvedValueOnce([])
    await wrapper.find('[data-test="refresh-envs-btn"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="empty-create-env-btn"]').exists()).toBe(false)
  })

  it('prioritizes environment name with tooltip, localizes timestamps, and confirms delete via dropdown modal', async () => {
    const longName = '生产灰度回归验证环境 — 超长环境名称用于验证单行省略与完整提示'
    const updatedAt = '2026-08-24T11:30:45Z'
    environmentList.mockResolvedValue([
      {
        id: 501,
        name: longName,
        description: '用于发布前回归',
        base_url: 'https://api.staging.example.com',
        web_base_url: 'https://web.staging.example.com',
        auth_config: { enabled: true },
        auth_cache_status: { has_cache: true, expired: false, variable_keys: ['token'], cookie_names: [], header_names: [] },
        project_id: 1,
        updated_at: updatedAt,
      },
    ])
    environmentDelete.mockResolvedValueOnce(undefined)

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="env-table"]').attributes('data-scroll-x')).toBe('880')
    expect(wrapper.find('.env-name-text').text()).toBe(longName)
    expect(wrapper.find('.env-name-btn').attributes('title')).toBe(longName)
    expect(wrapper.find('.env-time').attributes('title')).toBe(formatLocalDateTime(updatedAt))

    await wrapper.find('[data-test="env-delete-menu-item"]').trigger('click')
    expect(modalConfirm).toHaveBeenCalledOnce()
    const confirmArg = modalConfirm.mock.calls[0]?.[0] as { okType?: string; onOk?: () => Promise<void> }
    expect(confirmArg.okType).toBe('danger')
    await confirmArg.onOk?.()
    expect(environmentDelete).toHaveBeenCalledWith(501)
  })

  it('appends preset variables without overwriting existing or secret keys', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      editingVars: Array<{ key: string; value: string; is_secret: boolean; _wasSecret: boolean }>
      handleApplyEnvPreset: (payload: { key: string }) => void
    }

    vm.editingVars = [
      { key: 'base_url', value: 'https://custom.internal', is_secret: false, _wasSecret: false },
      { key: 'token', value: '', is_secret: true, _wasSecret: true },
    ]
    vm.handleApplyEnvPreset({ key: 'jwt_auth' })

    expect(vm.editingVars.find((item) => item.key === 'base_url')?.value).toBe('https://custom.internal')
    expect(vm.editingVars.find((item) => item.key === 'token')?._wasSecret).toBe(true)
    expect(vm.editingVars.some((item) => item.key === 'auth_username')).toBe(true)
    expect(vm.editingVars.some((item) => item.key === 'auth_password' && item.is_secret)).toBe(true)
  })

  it('populates starter preset variables when creating a new environment with initialPresetId', async () => {
    environmentCreate.mockResolvedValueOnce({ id: 77, name: 'Staging', project_id: 1, description: '', created_at: '', updated_at: '' })
    environmentSaveVariables.mockResolvedValueOnce([])

    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      envForm: { name: string; description: string }
      initialPresetId: string | undefined
      handleSaveEnv: () => Promise<void>
    }

    vm.envForm.name = 'Staging'
    vm.initialPresetId = 'rest_basic'
    await vm.handleSaveEnv()

    expect(environmentCreate).toHaveBeenCalledWith(expect.objectContaining({ name: 'Staging', project_id: 1 }))
    expect(environmentSaveVariables).toHaveBeenCalledWith(77, {
      variables: expect.arrayContaining([
        expect.objectContaining({ key: 'base_url', is_secret: false }),
      ]),
    })

    messageWarning.mockClear()
    environmentCreate.mockResolvedValueOnce({ id: 78, name: 'QA2', project_id: 1, description: '', created_at: '', updated_at: '' })
    environmentSaveVariables.mockRejectedValueOnce(new Error('save failed'))
    vm.envForm.name = 'QA2'
    vm.initialPresetId = 'rest_basic'
    await vm.handleSaveEnv()
    expect(messageWarning).toHaveBeenCalledWith('system_pages.environment.msg.save_vars_failed')
  })

  it('saves environment base_url/web_base_url and triggers auto-auth refresh and clear', async () => {
    const envItem = {
      id: 91,
      name: 'PreProd',
      project_id: 1,
      base_url: 'https://api.preprod.test',
      web_base_url: 'https://web.preprod.test',
      auth_config: { enabled: true, mode: 'http', url: '/api/v1/login', method: 'POST', extractions: [] },
      auth_cache_status: { has_cache: false, expired: true, variable_keys: [], cookie_names: [], header_names: [] },
    }
    environmentList.mockResolvedValue([envItem])
    environmentUpdate.mockResolvedValueOnce(envItem)
    environmentRefreshAuth.mockResolvedValueOnce({
      has_cache: true,
      expired: false,
      variable_keys: ['token'],
      cookie_names: ['sid'],
      header_names: ['Authorization'],
      refreshed: true,
    })
    environmentClearAuthCache.mockResolvedValueOnce(undefined)

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      selectEnv: (e: typeof envItem) => Promise<void>
      authForm: { enabled: boolean; url: string; inject_header_name: string }
      handleRefreshAuth: () => Promise<void>
      handleClearAuthCache: () => Promise<void>
      selectedEnv: typeof envItem | null
    }
    await vm.selectEnv(envItem)
    vm.authForm.enabled = true
    vm.authForm.url = '/api/v1/login'
    await vm.handleRefreshAuth()

    expect(environmentUpdate).toHaveBeenCalledWith(91, expect.objectContaining({ auth_config: expect.objectContaining({ enabled: true }) }))
    expect(environmentRefreshAuth).toHaveBeenCalledWith(91)
    expect(vm.selectedEnv?.auth_cache_status?.has_cache).toBe(true)

    await vm.handleClearAuthCache()
    expect(environmentClearAuthCache).toHaveBeenCalledWith(91)
  })

  it('sends empty description string on update so clearing description persists to backend', async () => {
    const envItem = {
      id: 92,
      name: 'QA',
      description: 'Old description',
      base_url: 'https://api.qa.test',
      web_base_url: '',
      project_id: 1,
      updated_at: '2026-08-24T11:00:00Z',
    }
    environmentList.mockResolvedValue([envItem])
    environmentUpdate.mockResolvedValueOnce({ ...envItem, description: '' })

    const wrapper = mountPage()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      openEditModal: (env: typeof envItem) => void
      envForm: { name: string; description: string; base_url: string; web_base_url: string }
      handleSaveEnv: () => Promise<void>
    }
    vm.openEditModal(envItem)
    vm.envForm.description = '   '
    await vm.handleSaveEnv()

    expect(environmentUpdate).toHaveBeenCalledWith(92, expect.objectContaining({
      name: 'QA',
      description: '',
    }))
  })
})
