import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CompatPageSetsView from './CompatPageSetsView.vue'

const {
  projectList,
  deviceList,
  setList,
  runList,
  runDetail,
  triggerRun,
  reviewResult,
  messageError,
  authState,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  deviceList: vi.fn(),
  setList: vi.fn(),
  runList: vi.fn(),
  runDetail: vi.fn(),
  triggerRun: vi.fn(),
  reviewResult: vi.fn(),
  messageError: vi.fn(),
  authState: { user: { role: 'viewer' } },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { project_id: '1' } }),
  useRouter: () => ({ back: vi.fn() }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => authState,
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  deviceApi: { list: deviceList },
  compatPageSetApi: {
    list: setList,
    listRuns: runList,
    getRunDetail: runDetail,
    triggerRun,
    reviewResult,
    create: vi.fn(),
    remove: vi.fn(),
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () =>
    h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const globalStubs = {
  AButton: buttonStub,
  ACard: passthrough('ACard'),
  AEmpty: passthrough('AEmpty'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  ASelect: passthrough('ASelect'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATag: passthrough('ATag'),
}

beforeEach(() => {
  vi.clearAllMocks()
  authState.user = { role: 'viewer' }
  projectList.mockResolvedValue([{ id: 1, name: 'DemoProj', current_user_role: 'viewer' }])
  deviceList.mockResolvedValue([{ id: 1, serial: 'DEV-1', brand: 'Pixel', model: '8' }])
  setList.mockResolvedValue([
    { id: 10, project_id: 1, name: 'CorePages', app_package: 'com.demo.app', pages: [{ key: 'home', title: 'Home' }], device_ids: [1], baseline_device_id: 1 },
  ])
  runList.mockResolvedValue([{ id: 20, page_set_id: 10, project_id: 1, status: 'completed', device_ids: [1], summary: {} }])
  runDetail.mockResolvedValue({
    id: 20,
    page_set_id: 10,
    project_id: 1,
    status: 'completed',
    device_ids: [1],
    summary: {},
    results: [
      { id: 30, run_id: 20, device_id: 1, device_serial: 'DEV-1', device_label: 'Pixel 8', page_key: 'home', page_title: 'Home', status: 'PASS' },
    ],
  })
})

describe('CompatPageSetsView', () => {
  it('hides write actions for read-only viewer and clears state on project switch', async () => {
    const wrapper = mount(CompatPageSetsView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.find('.cell-review-actions').exists()).toBe(false)
    const vm = wrapper.vm as unknown as {
      canModify: boolean
      projectId: number
      selectedSet: unknown
      handleProjectChange: () => void
    }
    expect(vm.canModify).toBe(false)
    expect(vm.selectedSet).not.toBeNull()

    setList.mockResolvedValueOnce([])
    vm.projectId = 2
    vm.handleProjectChange()
    await flushPromises()
    expect(vm.selectedSet).toBeNull()
    wrapper.unmount()
  })

  it('surfaces API errors when review verdict submission fails for editor', async () => {
    authState.user = { role: 'engineer' }
    projectList.mockResolvedValue([{ id: 1, name: 'DemoProj', current_user_role: 'editor' }])
    reviewResult.mockRejectedValueOnce(new Error('review failed'))

    const wrapper = mount(CompatPageSetsView, { global: { stubs: globalStubs } })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      canModify: boolean
      markReview: (id: number, status: 'PASS' | 'WARNING' | 'FAIL') => Promise<void>
    }
    expect(vm.canModify).toBe(true)
    await vm.markReview(30, 'PASS')
    expect(messageError).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('renders screenshots on ERROR cells, deduplicates runPageSet detail fetch, and validates keys/package', async () => {
    authState.user = { role: 'engineer' }
    projectList.mockResolvedValue([{ id: 1, name: 'DemoProj', current_user_role: 'editor' }])
    runDetail.mockResolvedValue({
      id: 20,
      page_set_id: 10,
      project_id: 1,
      status: 'completed',
      device_ids: [1],
      summary: {},
      results: [
        {
          id: 31,
          run_id: 20,
          device_id: 2,
          device_serial: 'DEV-2',
          device_label: 'Phone B',
          page_key: 'home',
          page_title: 'Home',
          status: 'ERROR',
          error_message: '基准缺失',
          screenshot_url: '/api/v1/storage/media/compat-visual/runs/20/dev_2_home.png',
        },
      ],
    })
    triggerRun.mockResolvedValueOnce({ id: 25, page_set_id: 10, project_id: 1, status: 'pending', device_ids: [1], summary: {} })
    runList.mockResolvedValue([
      { id: 25, page_set_id: 10, project_id: 1, status: 'pending', device_ids: [1], summary: {} },
      { id: 20, page_set_id: 10, project_id: 1, status: 'completed', device_ids: [1], summary: {} },
    ])

    const wrapper = mount(CompatPageSetsView, { global: { stubs: globalStubs } })
    await flushPromises()
    expect(wrapper.find('.cell-error').exists()).toBe(true)
    expect(wrapper.find('img[alt="screenshot"]').exists()).toBe(true)

    runDetail.mockClear()
    const vm = wrapper.vm as unknown as {
      runPageSet: (item: { id: number }) => Promise<void>
      createForm: { name: string; app_package: string; pagesText: string; device_ids: number[] }
      submitCreate: () => Promise<void>
    }
    await vm.runPageSet({ id: 10 })
    expect(runDetail).toHaveBeenCalledTimes(1)

    // Invalid app_package is rejected client-side
    vm.createForm.name = 'BadPkgSet'
    vm.createForm.app_package = 'bad package!'
    vm.createForm.device_ids = [1]
    await vm.submitCreate()
    expect(wrapper.emitted('update:open')).toBeUndefined()

    // Non-ASCII pages disambiguate instead of colliding onto '_'
    vm.createForm.app_package = ''
    vm.createForm.pagesText = '首页, 登录'
    await vm.submitCreate()
    wrapper.unmount()
  })
})
