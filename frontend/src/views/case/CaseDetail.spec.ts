import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CaseDetail from './CaseDetail.vue'

const { caseCopy, caseGet, caseVersions, envList, modalConfirm, projectGetModules, projectList, routerPush, routerReplace, mockRoute } = vi.hoisted(() => ({
  caseCopy: vi.fn(),
  caseGet: vi.fn(),
  caseVersions: vi.fn(),
  envList: vi.fn(),
  modalConfirm: vi.fn(),
  projectGetModules: vi.fn(),
  projectList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  mockRoute: { params: { caseId: '10' }, query: {} as Record<string, string> },
}))

const reactiveRoute = reactive(mockRoute)

vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ back: vi.fn(), push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string, params?: Record<string, unknown>) => params ? `${key}:${JSON.stringify(params)}` : key }),
}))
vi.mock('ant-design-vue', () => ({
  Empty: { PRESENTED_IMAGE_SIMPLE: 'empty' },
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: 'engineer' }, fetchMe: vi.fn() }),
}))
vi.mock('@/api', () => ({
  caseApi: {
    get: caseGet,
    versions: caseVersions,
    copy: caseCopy,
    run: vi.fn(),
    submitReview: vi.fn(),
    approve: vi.fn(),
    reject: vi.fn(),
    deprecate: vi.fn(),
    reactivate: vi.fn(),
  },
  environmentApi: { list: envList },
  projectApi: { list: projectList, getModules: projectGetModules },
}))

const passthrough = (name: string) => defineComponent({
  name,
  props: ['title'],
  setup: (props, { slots }) => () => h('div', { 'data-card-title': props.title }, [slots.extra?.(), slots.default?.()]),
})

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { attrs, slots, emit }) => () =>
    h('button', { ...attrs, disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

function mountDetail() {
  return mount(CaseDetail, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADescriptions: passthrough('ADescriptions'),
        ADescriptionsItem: passthrough('ADescriptionsItem'),
        ADropdown: passthrough('ADropdown'),
        AEmpty: passthrough('AEmpty'),
        AMenu: passthrough('AMenu'),
        AMenuItem: passthrough('AMenuItem'),
        AModal: passthrough('AModal'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        ATable: passthrough('ATable'),
        ATag: passthrough('ATag'),
        ATooltip: passthrough('ATooltip'),
        AndroidCaseDrawer: passthrough('AndroidCaseDrawer'),
        CaseFormDrawer: passthrough('CaseFormDrawer'),
        CaseHistoryDrawer: passthrough('CaseHistoryDrawer'),
        WebCaseDrawer: passthrough('WebCaseDrawer'),
        DownOutlined: true,
      },
    },
  })
}

describe('CaseDetail scenario flow visibility', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    reactiveRoute.params.caseId = '10'
    reactiveRoute.query = {}
    projectList.mockResolvedValue([])
    projectGetModules.mockResolvedValue([])
    caseVersions.mockResolvedValue([])
    envList.mockResolvedValue([])
  })

  it('hides API scenario pipeline for Web lowcode cases even when config.steps exists', async () => {
    caseGet.mockResolvedValueOnce({
      id: 10,
      case_code: 'WEB-10',
      name: 'Web 低代码登录',
      case_type: 'web',
      status: 'active',
      review_status: 'approved',
      priority: 'P1',
      case_level: 'smoke',
      automation_status: 'automated',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      config: { steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://demo.test' } }] },
      created_at: '',
      updated_at: '',
    })

    const wrapper = mountDetail()
    await flushPromises()
    expect(wrapper.find('.api-steps-flow').exists()).toBe(false)
    wrapper.unmount()
  })

  it('renders API scenario pipeline for API cases with config.steps', async () => {
    caseGet.mockResolvedValueOnce({
      id: 11,
      case_code: 'API-11',
      name: 'API 场景流',
      case_type: 'api',
      status: 'active',
      review_status: 'approved',
      priority: 'P1',
      case_level: 'smoke',
      automation_status: 'automated',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      config: { steps: [{ name: '获取 Token', method: 'POST', url: '/auth/login' }] },
      created_at: '',
      updated_at: '',
    })

    const wrapper = mountDetail()
    await flushPromises()
    expect(wrapper.find('.api-steps-flow').exists()).toBe(true)
    expect(wrapper.text()).toContain('获取 Token')
    wrapper.unmount()
  })

  it('distinguishes unexecuted vs flaky cases and keeps long names readable', async () => {
    const longName = '超长连续标识_LongContinuousCaseNameWithoutSpacesForVerification_登录校验异常路径'
    caseGet.mockResolvedValueOnce({
      id: 12,
      case_code: 'API-12',
      name: longName,
      case_type: 'api',
      status: 'active',
      review_status: 'approved',
      priority: 'P0',
      case_level: 'smoke',
      automation_status: 'auto',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      flaky_stats: { is_flaky: false, total_runs: 0, passed_runs: 0, failed_runs: 0, error_runs: 0, failure_rate: 0, window_size: 10 },
      config: {},
      created_at: '',
      updated_at: '',
    })

    const unexecutedWrapper = mountDetail()
    await flushPromises()
    expect(unexecutedWrapper.find('.case-detail-title').text()).toBe(longName)
    expect(unexecutedWrapper.find('.case-detail-title').attributes('title')).toBe(longName)
    expect(unexecutedWrapper.find('[data-test="case-stability-tag"]').text()).toBe('case.flaky.no_runs')
    expect(unexecutedWrapper.text()).toContain('case.detail.unexecuted_hint')
    unexecutedWrapper.unmount()

    caseGet.mockResolvedValueOnce({
      id: 13,
      case_code: 'API-13',
      name: 'Flaky login',
      case_type: 'api',
      status: 'active',
      review_status: 'approved',
      priority: 'P0',
      case_level: 'smoke',
      automation_status: 'auto',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      flaky_stats: { is_flaky: true, total_runs: 5, passed_runs: 3, failed_runs: 2, error_runs: 0, failure_rate: 40, window_size: 10 },
      config: {},
      created_at: '',
      updated_at: '',
    })

    const flakyWrapper = mountDetail()
    await flushPromises()
    expect(flakyWrapper.find('[data-test="case-stability-tag"]').text()).toBe('case.flaky.flaky')
    expect(flakyWrapper.text()).toContain('case.flaky.tooltip')
    flakyWrapper.unmount()
  })

  it('opens edit drawer and protects unsaved edits when navigating back', async () => {
    projectList.mockResolvedValueOnce([{ id: 1, name: 'Core', current_user_role: 'editor' }])
    caseGet.mockResolvedValueOnce({
      id: 14,
      project_id: 1,
      case_code: 'API-14',
      name: 'Editable API Case',
      case_type: 'api',
      status: 'active',
      review_status: 'approved',
      priority: 'P1',
      case_level: 'core',
      automation_status: 'auto',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      config: {},
      created_at: '',
      updated_at: '',
    })

    const wrapper = mountDetail()
    await flushPromises()
    expect((wrapper.vm as any).projects).toEqual([{ id: 1, name: 'Core', current_user_role: 'editor' }])
    expect((wrapper.vm as any).canModify).toBe(true)

    await wrapper.find('[data-test="case-detail-edit-btn"]').trigger('click')
    expect((wrapper.vm as any).editFormOpen).toBe(true)

    const backBtn = wrapper.findAll('button').find((b) => b.text().includes('case.detail.back'))!
    await backBtn.trigger('click')
    expect(modalConfirm).toHaveBeenCalledOnce()
    expect(routerPush).not.toHaveBeenCalled()

    await modalConfirm.mock.calls[0][0].onOk()
    expect(routerPush).toHaveBeenCalledWith({ name: 'cases', query: {} })
    wrapper.unmount()
  })

  it('watches route.params.caseId with seq guard, coordinates copy navigation, guards openRunModal, and prioritizes caseDetail.project_id in loadMeta', async () => {
    reactiveRoute.query = { project_id: '99' }
    projectList.mockResolvedValue([{ id: 1, name: 'Core', current_user_role: 'editor' }])
    projectGetModules.mockResolvedValue([{ id: 1, name: 'Auth', children: [] }])
    const baseCase = {
      id: 10,
      project_id: 1,
      case_code: 'API-10',
      name: 'Case 10',
      case_type: 'api',
      status: 'active',
      review_status: 'approved',
      priority: 'P1',
      case_level: 'core',
      automation_status: 'auto',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 1,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [],
      config: {},
      created_at: '',
      updated_at: '',
    }
    caseGet.mockResolvedValueOnce(baseCase)

    const wrapper = mountDetail()
    await flushPromises()
    const vm = wrapper.vm as any

    // loadMeta prioritizes caseDetail.project_id (1) over query project_id (99)
    expect(projectGetModules).toHaveBeenLastCalledWith(1)

    // Watch route.params.caseId reloads and discards stale responses
    let resolveCase11!: (val: unknown) => void
    let resolveCase12!: (val: unknown) => void
    caseGet
      .mockImplementationOnce(() => new Promise((r) => { resolveCase11 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveCase12 = r }))
    reactiveRoute.params.caseId = '11'
    await flushPromises()
    reactiveRoute.params.caseId = '12'
    await flushPromises()
    resolveCase12({ ...baseCase, id: 12, name: 'Case 12' })
    await flushPromises()
    resolveCase11({ ...baseCase, id: 11, name: 'Stale Case 11' })
    await flushPromises()
    expect(vm.caseDetail.id).toBe(12)

    // Copy navigation does not trigger duplicate caseGet
    caseGet.mockClear()
    caseCopy.mockResolvedValueOnce({ ...baseCase, id: 15, case_code: 'API-15', name: 'Copied 15' })
    await vm.handleCopy()
    reactiveRoute.params.caseId = '15'
    await flushPromises()
    expect(vm.caseDetail.id).toBe(15)
    expect(caseGet).not.toHaveBeenCalled()

    // openRunModal seq guard
    let resolveEnv1!: (val: unknown) => void
    let resolveEnv2!: (val: unknown) => void
    envList
      .mockImplementationOnce(() => new Promise((r) => { resolveEnv1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveEnv2 = r }))
    const e1 = vm.openRunModal()
    const e2 = vm.openRunModal()
    resolveEnv2([{ id: 20, name: 'Prod', base_url: 'https://prod' }])
    await e2
    resolveEnv1([{ id: 10, name: 'Stale', base_url: 'https://stale' }])
    await e1
    expect(vm.runEnvOptions).toEqual([{ label: 'Prod', value: 20 }])
    wrapper.unmount()
  })

  it('condenses repeated project/module/review badges across header, summary strip, and basic info while prioritizing steps', async () => {
    projectList.mockResolvedValueOnce([{ id: 1, name: 'CoreProject', current_user_role: 'editor' }])
    projectGetModules.mockResolvedValueOnce([{ id: 2, name: 'AuthModule', children: [] }])
    caseGet.mockResolvedValueOnce({
      id: 21,
      project_id: 1,
      case_code: 'WEB-21',
      name: 'Web Login',
      case_type: 'web',
      status: 'active',
      review_status: 'approved',
      priority: 'P1',
      case_level: 'smoke',
      automation_status: 'auto',
      script_status: 'generated',
      is_ready_for_execution: true,
      module_id: 2,
      creator_id: 1,
      tags: [],
      preconditions: [],
      postconditions: [],
      steps: [{ id: 1, step_no: 1, action: 'goto', test_data: '/login', expected_result: '200', is_key_step: true, remarks: '' }],
      config: {},
      created_at: '',
      updated_at: '',
    })

    const wrapper = mountDetail()
    await flushPromises()

    const headerHtml = wrapper.find('.header-card').html()
    const summaryStrip = wrapper.find('[data-test="case-summary-strip"]')
    expect(summaryStrip.exists()).toBe(true)
    // Review status is shown in summary strip rather than repeated in title badges or basic info card
    expect(headerHtml).not.toContain('case.review_statuses.approved')
    expect(summaryStrip.text()).toContain('case.review_statuses.approved')
    const basicInfoText = wrapper.findAll('[data-card-title="case.detail.basic_info"]')[0].text()
    expect(basicInfoText).not.toContain('CoreProject')
    expect(basicInfoText).not.toContain('AuthModule')

    // Step card precedes Basic Info card so step summary has breathing room above the fold
    const html = wrapper.html()
    expect(html.indexOf('case.detail.standard_steps')).toBeLessThan(html.indexOf('case.detail.basic_info'))
    wrapper.unmount()
  })
})
