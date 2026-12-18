import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import NotificationList from './NotificationList.vue'

const {
  projectList,
  notificationList,
  notificationCreate,
  notificationUpdate,
  notificationTest,
  notificationDelete,
  notificationDeliveries,
  suiteList,
  planList,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  notificationList: vi.fn(),
  notificationCreate: vi.fn(),
  notificationUpdate: vi.fn(),
  notificationTest: vi.fn(),
  notificationDelete: vi.fn(),
  notificationDeliveries: vi.fn(),
  suiteList: vi.fn(),
  planList: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
const { routeState, routerReplace } = vi.hoisted(() => ({
  routeState: { path: '/system/notifications', query: {} as Record<string, unknown> },
  routerReplace: vi.fn(),
}))
vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ replace: routerReplace }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  notificationApi: {
    list: notificationList,
    create: notificationCreate,
    update: notificationUpdate,
    test: notificationTest,
    delete: notificationDelete,
    deliveries: notificationDeliveries,
  },
  suiteApi: { list: suiteList },
  planApi: { list: planList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const popconfirmStub = defineComponent({
  name: 'APopconfirm',
  emits: ['confirm'],
  setup: (_props, { slots, emit }) => () => h('span', { 'data-test': 'confirm', onClick: () => emit('confirm') }, slots.default?.()),
})

function mountPage() {
  return mount(NotificationList, {
    global: {
      stubs: {
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACheckboxGroup: passthrough('ACheckboxGroup'),
        ADivider: passthrough('ADivider'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        AInputPassword: passthrough('AInputPassword'),
        AModal: passthrough('AModal'),
        APopconfirm: popconfirmStub,
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        ASwitch: passthrough('ASwitch'),
        ATable: passthrough('ATable'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        PlusOutlined: true,
      },
    },
  })
}

const PROJECTS = [{ id: 10, name: 'Core' }]
const NOTIFICATION = {
  id: 5,
  name: 'Failure email',
  channel: 'email',
  is_enabled: true,
  config: {
    recipients: ['qa@example.com'],
    subject_prefix: '[ATP]',
    language: 'en-US',
    scope: 'suites',
    suite_ids: [2],
    plan_ids: [],
    status_filters: ['failed'],
    retry_attempts: 2,
    retry_backoff_seconds: 0.5,
  },
}

beforeEach(() => {
  vi.clearAllMocks()
  routeState.query = {}
  projectList.mockResolvedValue(PROJECTS)
  notificationList.mockResolvedValue([NOTIFICATION])
  notificationCreate.mockResolvedValue({ id: 6 })
  notificationUpdate.mockResolvedValue({})
  notificationTest.mockResolvedValue({})
  notificationDelete.mockResolvedValue({})
  notificationDeliveries.mockResolvedValue([])
  suiteList.mockResolvedValue([{ id: 2, name: 'Smoke' }])
  planList.mockResolvedValue([{ id: 3, name: 'Nightly' }])
})

describe('NotificationList mount', () => {
  it('loads projects, notifications, and target options after project selection', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 10
    await vm.handleProjectChange()

    expect(projectList).toHaveBeenCalledOnce()
    expect(notificationList).toHaveBeenCalledWith({ project_id: 10 })
    expect(suiteList).toHaveBeenCalledWith({ project_id: 10 })
    expect(planList).toHaveBeenCalledWith({ project_id: 10 })
    expect(notificationDeliveries).toHaveBeenCalledWith({ project_id: 10, limit: 20 })
    expect(vm.suiteOptions).toEqual([{ label: 'Smoke (#2)', value: 2 }])
    expect(vm.deliveries).toEqual([])
  })

  it('validates email settings and builds a scoped create payload', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 10
    await wrapper.vm.$nextTick()
    await wrapper.findAll('button').find((button) => button.text().includes('system_pages.notification.add'))!.trigger('click')
    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('system_pages.notification.msg.name_required')

    vm.form.name = 'Failure email'
    vm.emailRecipients = 'qa@example.com\n ops@example.com '
    vm.notificationScope = 'suites'
    vm.selectedSuiteIds = [2]
    vm.statusFilters = ['failed', 'error']
    await vm.handleSave()

    expect(notificationCreate).toHaveBeenCalledWith({
      name: 'Failure email',
      channel: 'email',
      is_enabled: true,
      project_id: 10,
      config: {
        recipients: ['qa@example.com', 'ops@example.com'],
        subject_prefix: '[ATP]',
        language: 'zh-CN',
        scope: 'suites',
        suite_ids: [2],
        plan_ids: [],
        status_filters: ['failed', 'error'],
        retry_attempts: 0,
        retry_backoff_seconds: 1,
      },
    })
  })

  it('covers channel-specific validation and edit config reconstruction', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.projectId = 10
    vm.openCreate()
    vm.form.name = 'WeChat'
    vm.form.channel = 'wechat'
    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('system_pages.notification.msg.wechat_url_required')

    vm.wechatUrl = 'https://wechat.example/hook'
    await vm.handleSave()
    expect(notificationCreate).toHaveBeenCalledWith(expect.objectContaining({
      channel: 'wechat',
      config: expect.objectContaining({ webhook_url: 'https://wechat.example/hook' }),
    }))

    vm.openEdit(NOTIFICATION)
    expect(vm.emailRecipients).toBe('qa@example.com')
    expect(vm.notificationLanguage).toBe('en-US')
    expect(vm.notificationScope).toBe('suites')
    expect(vm.selectedSuiteIds).toEqual([2])
    expect(vm.retryAttempts).toBe(2)
    expect(vm.retryBackoffSeconds).toBe(0.5)
    await vm.handleSave()
    expect(notificationUpdate).toHaveBeenCalledWith(5, expect.objectContaining({ name: 'Failure email' }))
  })

  it('tests and deletes a notification, including failure feedback', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 10

    await vm.handleTest(NOTIFICATION)
    expect(notificationTest).toHaveBeenCalledWith(5)
    expect(messageSuccess).toHaveBeenCalledWith('system_pages.notification.msg.test_success')
    expect(notificationDeliveries).toHaveBeenCalledWith({ project_id: 10, limit: 20 })

    await vm.handleDelete(5)
    expect(notificationDelete).toHaveBeenCalledWith(5)
    expect(messageSuccess).toHaveBeenCalledWith('system_pages.notification.msg.delete_success')

    notificationTest.mockRejectedValueOnce(new Error('webhook failed'))
    await vm.handleTest(NOTIFICATION)
    expect(messageError).toHaveBeenCalledWith('webhook failed')
    expect(notificationDeliveries).toHaveBeenCalledWith({ project_id: 10, limit: 20 })
  })

  it('surfaces backend validation details when saving fails', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.projectId = 10
    vm.openCreate()
    vm.form.name = 'Broken WeChat'
    vm.form.channel = 'wechat'
    vm.wechatUrl = 'https://wechat.example/hook'
    notificationCreate.mockRejectedValueOnce('Webhook 通知需要 webhook_url')

    await vm.handleSave()

    expect(messageError).toHaveBeenCalledWith('Webhook 通知需要 webhook_url')
  })

  it('auto-selects project from route query project_id and loads notification configs', async () => {
    routeState.query = { project_id: '2' }
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'P1' },
      { id: 2, name: 'P2' },
    ])
    notificationList.mockResolvedValueOnce([])
    suiteList.mockResolvedValueOnce([])
    planList.mockResolvedValueOnce([])
    notificationDeliveries.mockResolvedValueOnce([])

    const wrapper = mountPage()
    await flushPromises()

    expect((wrapper.vm as any).projectId).toBe(2)
    expect(notificationList).toHaveBeenCalledWith({ project_id: 2 })
    routeState.query = {}
  })

  it('keeps channel filters in one compact row and synchronizes delivery history on filter & mutations', async () => {
    notificationList.mockResolvedValueOnce([
      NOTIFICATION,
      { id: 8, name: 'Release DingTalk', channel: 'dingtalk', is_enabled: true, config: {} },
    ])
    notificationDeliveries.mockResolvedValueOnce([
      { id: 1, project_id: 10, notification_name: 'Failure email', channel: 'email', status: 'sent', attempts: 1, created_at: '2026-12-01T10:00:00Z' },
      { id: 2, project_id: 10, notification_name: 'Release DingTalk', channel: 'dingtalk', status: 'failed', attempts: 2, error_message: 'timeout', created_at: '2026-12-01T10:05:00Z' },
    ])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(wrapper.find('[data-test="channel-filter-row"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="delivery-section"]').exists()).toBe(true)
    expect(vm.filteredConfigs).toHaveLength(2)
    expect(vm.filteredDeliveries).toHaveLength(2)

    await wrapper.get('[data-test="channel-filter-dingtalk"]').trigger('click')
    expect(vm.filteredConfigs).toHaveLength(1)
    expect(vm.filteredConfigs[0].channel).toBe('dingtalk')
    expect(vm.filteredDeliveries).toHaveLength(1)
    expect(vm.filteredDeliveries[0].channel).toBe('dingtalk')
    expect(wrapper.find('[data-test="delivery-channel-sync-tag"]').exists()).toBe(true)

    await wrapper.get('[data-test="reset-filters-btn"]').trigger('click')
    expect(vm.filteredConfigs).toHaveLength(2)
    expect(vm.filteredDeliveries).toHaveLength(2)

    notificationDeliveries.mockClear()
    await vm.handleDelete(8)
    expect(notificationDeliveries).toHaveBeenCalledWith({ project_id: 10, limit: 20 })
    wrapper.unmount()
  })

  it('resets loading flags on project clear, closes edit modal on switch, syncs route query bidirectionally, trims whitespace-only names, and omits redundant customRender', async () => {
    const reactiveQuery = reactive<Record<string, unknown>>({ project_id: '10' })
    routeState.query = reactiveQuery
    projectList.mockResolvedValueOnce([
      { id: 10, name: 'Core' },
      { id: 11, name: 'Pay' },
    ])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // deliveryColumns deliveryChannel has no customRender overridden by #bodyCell
    const deliveryChannelCol = vm.deliveryColumns.find((col: { key: string }) => col.key === 'deliveryChannel')
    expect(deliveryChannelCol.customRender).toBeUndefined()

    // Whitespace-only name is rejected
    vm.openEdit(NOTIFICATION)
    vm.form.name = '   '
    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('system_pages.notification.msg.name_required')
    expect(notificationUpdate).not.toHaveBeenCalled()

    // Clearing projectId closes modal, clears query, and resets loading flags
    vm.loading = true
    vm.deliveryLoading = true
    vm.projectId = undefined
    await vm.handleProjectChange()
    expect(vm.formOpen).toBe(false)
    expect(vm.loading).toBe(false)
    expect(vm.deliveryLoading).toBe(false)
    expect(routerReplace).toHaveBeenCalledWith({ path: '/system/notifications', query: {} })

    // Selecting project updates route query
    vm.projectId = 11
    await vm.handleProjectChange()
    expect(routerReplace).toHaveBeenCalledWith({ path: '/system/notifications', query: { project_id: '11' } })

    // Clearing route query clears projectId
    reactiveQuery.project_id = undefined
    await flushPromises()
    expect(vm.projectId).toBeUndefined()
    routeState.query = {}
    wrapper.unmount()
  })
})
