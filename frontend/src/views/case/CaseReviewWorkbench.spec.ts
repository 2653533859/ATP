import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CaseReviewWorkbench from './CaseReviewWorkbench.vue'

const { caseGet, caseReviewBatch, caseReviewHistory, caseReviewList, messageError, messageSuccess, messageWarning, routeQuery, routerPush, routerReplace } = vi.hoisted(() => ({
  caseGet: vi.fn(),
  caseReviewBatch: vi.fn(),
  caseReviewHistory: vi.fn(),
  caseReviewList: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  routeQuery: {} as Record<string, string | undefined>,
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
}))

const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ message: { error: messageError, success: messageSuccess, warning: messageWarning } }))
vi.mock('@/api', () => ({
  caseApi: { get: caseGet },
  caseReviewApi: { batch: caseReviewBatch, history: caseReviewHistory, list: caseReviewList },
}))
vi.mock('./CaseHistoryDrawer.vue', () => ({ default: defineComponent({ name: 'CaseHistoryDrawer', setup: () => () => h('div') }) }))

const passthrough = (name: string) => defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })
const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { emit, slots }) => () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})
const drawerStub = defineComponent({
  name: 'ADrawer',
  props: ['open'],
  setup: (props, { slots }) => () => (props.open ? h('div', slots.default?.()) : null),
})
const emptyStub = defineComponent({
  name: 'AEmpty',
  props: ['description'],
  setup: (props) => () => h('div', { 'data-test': 'empty-state' }, props.description),
})
const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource', 'columns', 'scroll', 'loading'],
  setup: (props, { slots }) => () => h(
    'div',
    {
      'data-test': 'review-table',
      'data-scroll-x': props.scroll?.x ? String(props.scroll.x) : '',
    },
    (props.dataSource || []).length
      ? (props.dataSource || []).map((record: Record<string, unknown>) => h(
          'div',
          { class: 'review-row', key: String(record.id) },
          ((props.columns as Array<{ key?: string }>) || [{ key: 'case' }]).map((col) =>
            slots.bodyCell?.({ column: col, record }),
          ),
        ))
      : [slots.emptyText?.()],
  ),
})

const ITEM = {
  id: 11,
  project_id: 7,
  project_name: '核心项目',
  module_id: 9,
  module_name: '登录模块',
  name: '登录成功',
  case_code: 'API-0011',
  summary: '验证正常登录',
  case_type: 'api',
  priority: 'P1',
  case_level: 'core',
  review_status: 'pending',
  automation_status: 'manual',
  creator_id: 1,
  owner_id: null,
  submitted_at: '2026-08-24T10:00:00Z',
  reviewed_at: null,
  reviewed_by: null,
  reviewer_name: null,
  review_comment: null,
  step_count: 2,
  snapshot_count: 1,
  latest_snapshot_version: 1,
  created_at: '2026-08-24T09:00:00Z',
  updated_at: '2026-08-24T10:00:00Z',
}

const mountedWrappers: Array<ReturnType<typeof mount>> = []

function mountPage(attachToBody = false) {
  const wrapper = mount(CaseReviewWorkbench, {
    ...(attachToBody ? { attachTo: document.body } : {}),
    global: {
      stubs: {
        AButton: buttonStub,
        ADrawer: drawerStub,
        AEmpty: emptyStub,
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInputSearch: passthrough('AInputSearch'),
        AModal: passthrough('AModal'),
        ASelect: passthrough('ASelect'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        ATable: tableStub,
        ATag: passthrough('ATag'),
        ATimeline: passthrough('ATimeline'),
        ATimelineItem: passthrough('ATimelineItem'),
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
  delete reactiveRouteQuery.project_id
  delete reactiveRouteQuery.review_status
  delete reactiveRouteQuery.keyword
  caseReviewList.mockResolvedValue({ items: [ITEM], total: 1, page: 1, page_size: 20, counts: { all: 1, pending: 1, approved: 0, rejected: 0 } })
  caseReviewHistory.mockResolvedValue([])
  caseGet.mockResolvedValue({ ...ITEM })
  caseReviewBatch.mockResolvedValue({ requested: 1, processed: 1, processed_ids: [11], skipped_ids: [] })
})

describe('CaseReviewWorkbench', () => {
  it('loads the pending review queue without an in-page project selector', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.project-filter').exists()).toBe(false)
    expect(wrapper.find('[aria-label="case_reviews.all_projects"]').exists()).toBe(false)
    expect(caseReviewList).toHaveBeenCalledWith(expect.objectContaining({ review_status: 'pending', page: 1 }))
    expect(wrapper.findAll('.review-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('API-0011')
    wrapper.unmount()
  })

  it('submits a batch review and refreshes the queue', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedRowKeys = [11]
    vm.openBatch('approve')
    await vm.submitBatch()
    await flushPromises()

    expect(caseReviewBatch).toHaveBeenCalledWith({ case_ids: [11], action: 'approve', comment: undefined })
    expect(messageSuccess).toHaveBeenCalled()
    expect(caseReviewList).toHaveBeenCalledTimes(2)
    expect(vm.selectedRowKeys).toEqual([])
  })

  it('keeps the case project context when opening the case detail page', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.goCase(ITEM)

    expect(routerPush).toHaveBeenCalledWith({
      name: 'case-detail',
      params: { caseId: 11 },
      query: { project_id: '7' },
    })
    wrapper.unmount()
  })

  it('removes duplicate queue titles and filters the review queue via status count pills', async () => {
    caseReviewList.mockResolvedValue({
      items: [ITEM],
      total: 1,
      page: 1,
      page_size: 20,
      counts: { all: 5, pending: 2, approved: 2, rejected: 1 },
    })
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.findAll('.queue-heading h2')).toHaveLength(1)
    expect(wrapper.find('.section-kicker').exists()).toBe(false)
    expect(wrapper.findAll('.status-filter')).toHaveLength(0)

    const pendingTab = wrapper.get('[data-status-tab="pending"]')
    const approvedTab = wrapper.get('[data-status-tab="approved"]')
    expect(pendingTab.classes()).toContain('is-active')
    expect(pendingTab.attributes('aria-selected')).toBe('true')
    expect(pendingTab.text()).toContain('2')

    await approvedTab.trigger('click')
    await flushPromises()

    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({ review_status: 'approved', page: 1 }))
    expect(approvedTab.classes()).toContain('is-active')
    expect(approvedTab.attributes('aria-selected')).toBe('true')
    expect(pendingTab.classes()).not.toContain('is-active')
    wrapper.unmount()
  })

  it('renders at most one empty state when idle and hides empty state while loading', async () => {
    let resolveQueue!: (value: unknown) => void
    caseReviewList.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveQueue = resolve
        }),
    )

    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.findAll('.queue-panel [data-test="empty-state"]')).toHaveLength(0)

    resolveQueue({ items: [], total: 0, page: 1, page_size: 20, counts: { all: 0, pending: 0, approved: 0, rejected: 0 } })
    await flushPromises()

    expect(wrapper.findAll('.queue-panel [data-test="empty-state"]')).toHaveLength(1)
    expect(wrapper.findAll('[data-test="review-table"] [data-test="empty-state"]')).toHaveLength(1)
    expect(wrapper.findComponent({ name: 'ATable' }).props('scroll')).toBeUndefined()
    wrapper.unmount()
  })

  it('shows inline loadError with Retry button when loadQueue fails and recovers on Retry', async () => {
    caseReviewList.mockRejectedValueOnce(new Error('queue timeout'))
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="review-load-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="review-load-error"]').text()).toContain('queue timeout')
    expect(wrapper.find('[data-test="empty-state"]').exists()).toBe(false)

    await wrapper.find('[data-test="review-retry-btn"]').trigger('click')
    await flushPromises()

    expect(caseReviewList).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-test="review-load-error"]').exists()).toBe(false)
    expect(wrapper.findAll('.review-row')).toHaveLength(1)
    wrapper.unmount()
  })

  it('discards stale case detail and history responses when rapidly switching rows', async () => {
    const secondItem = { ...ITEM, id: 22, name: '退出登录', case_code: 'API-0022' }
    caseReviewList.mockResolvedValue({
      items: [ITEM, secondItem],
      total: 2,
      page: 1,
      page_size: 20,
      counts: { all: 2, pending: 2, approved: 0, rejected: 0 },
    })

    let resolveGet11!: (val: unknown) => void
    let resolveHistory11!: (val: unknown) => void
    let resolveGet22!: (val: unknown) => void
    let resolveHistory22!: (val: unknown) => void

    caseGet
      .mockImplementationOnce(() => new Promise((r) => { resolveGet11 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveGet22 = r }))
    caseReviewHistory
      .mockImplementationOnce(() => new Promise((r) => { resolveHistory11 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveHistory22 = r }))

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const openFirst = vm.openDetail(ITEM)
    const openSecond = vm.openDetail(secondItem)

    resolveGet22({ ...secondItem, summary: '最新详情 22' })
    resolveHistory22([{ id: 202, source: 'workbench', action: 'submit', created_at: '2026-08-24T11:00:00Z', reviewer_name: 'Alice', comment: 'new' }])
    await openSecond
    await flushPromises()

    expect(vm.caseDetail?.id).toBe(22)
    expect(vm.caseDetail?.summary).toBe('最新详情 22')
    expect(vm.history).toHaveLength(1)
    expect(vm.history[0].id).toBe(202)
    expect(vm.detailLoading).toBe(false)

    // Stale responses for row 11 arrive late and must be ignored
    resolveGet11({ ...ITEM, summary: '过期详情 11' })
    resolveHistory11([{ id: 101, source: 'workbench', action: 'submit', created_at: '2026-08-24T10:00:00Z', reviewer_name: 'Bob', comment: 'stale' }])
    await openFirst
    await flushPromises()

    expect(vm.caseDetail?.id).toBe(22)
    expect(vm.caseDetail?.summary).toBe('最新详情 22')
    expect(vm.history).toHaveLength(1)
    expect(vm.history[0].id).toBe(202)
    wrapper.unmount()
  })

  it('supports roving tabindex, aria-controls, and ArrowRight keyboard navigation on status pill tabs', async () => {
    const wrapper = mountPage(true)
    await flushPromises()

    const pendingTab = wrapper.get('[data-status-tab="pending"]')
    const approvedTab = wrapper.get('[data-status-tab="approved"]')
    const rejectedTab = wrapper.get('[data-status-tab="rejected"]')
    const allTab = wrapper.get('[data-status-tab="all"]')

    expect(wrapper.find('#review-queue-panel[role="tabpanel"]').exists()).toBe(true)
    expect(pendingTab.attributes('tabindex')).toBe('0')
    expect(pendingTab.attributes('aria-controls')).toBe('review-queue-panel')
    expect(approvedTab.attributes('tabindex')).toBe('-1')
    expect(approvedTab.attributes('aria-controls')).toBe('review-queue-panel')

    await pendingTab.trigger('keydown', { key: 'ArrowRight' })
    await flushPromises()

    expect(document.activeElement).toBe(approvedTab.element)
    expect(approvedTab.attributes('aria-selected')).toBe('true')
    expect(approvedTab.attributes('tabindex')).toBe('0')
    expect(pendingTab.attributes('tabindex')).toBe('-1')
    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({ review_status: 'approved', page: 1 }))

    await approvedTab.trigger('keydown', { key: 'End' })
    await flushPromises()
    expect(document.activeElement).toBe(allTab.element)
    expect(allTab.attributes('aria-selected')).toBe('true')

    await allTab.trigger('keydown', { key: 'ArrowLeft' })
    await flushPromises()
    expect(document.activeElement).toBe(rejectedTab.element)
    expect(rejectedTab.attributes('aria-selected')).toBe('true')

    await rejectedTab.trigger('keydown', { key: 'Home' })
    await flushPromises()
    expect(document.activeElement).toBe(pendingTab.element)
    expect(pendingTab.attributes('aria-selected')).toBe('true')

    wrapper.unmount()
  })

  it('renders reviewer_name with timestamp when name is present', async () => {
    caseReviewList.mockResolvedValueOnce({
      items: [{
        ...ITEM,
        id: 31,
        review_status: 'approved',
        reviewer_name: 'Alice',
        reviewed_by: 9,
        reviewed_at: '2026-08-24T12:30:00Z',
      }],
      total: 1,
      page: 1,
      page_size: 20,
      counts: { all: 1, pending: 0, approved: 1, rejected: 0 },
    })
    const wrapper = mountPage()
    await flushPromises()

    const cell = wrapper.get('[data-test="reviewer-cell"]')
    expect(cell.find('strong').text()).toBe('Alice')
    expect(cell.find('span').text()).not.toBe('')
    expect(cell.find('span').text()).not.toBe('—')
    expect(cell.text()).not.toContain('#null')
    wrapper.unmount()
  })

  it('renders #id with timestamp when only reviewer id is present', async () => {
    caseReviewList.mockResolvedValueOnce({
      items: [{
        ...ITEM,
        id: 32,
        review_status: 'approved',
        reviewer_name: null,
        reviewed_by: 42,
        reviewed_at: '2026-08-24T12:30:00Z',
      }],
      total: 1,
      page: 1,
      page_size: 20,
      counts: { all: 1, pending: 0, approved: 1, rejected: 0 },
    })
    const wrapper = mountPage()
    await flushPromises()

    const cell = wrapper.get('[data-test="reviewer-cell"]')
    expect(cell.find('strong').text()).toBe('#42')
    expect(cell.find('span').text()).not.toBe('')
    expect(cell.find('span').text()).not.toBe('—')
    expect(cell.text()).not.toContain('#null')
    wrapper.unmount()
  })

  it('renders em-dash with timestamp and never #null when both reviewer name and id are null or empty', async () => {
    caseReviewList.mockResolvedValueOnce({
      items: [
        {
          ...ITEM,
          id: 33,
          review_status: 'approved',
          reviewer_name: null,
          reviewed_by: null,
          reviewed_at: '2026-08-24T12:30:00Z',
        },
        {
          ...ITEM,
          id: 34,
          review_status: 'approved',
          reviewer_name: '   ',
          reviewed_by: null,
          reviewed_at: '2026-08-24T13:00:00Z',
        },
      ],
      total: 2,
      page: 1,
      page_size: 20,
      counts: { all: 2, pending: 0, approved: 2, rejected: 0 },
    })
    const wrapper = mountPage()
    await flushPromises()

    const cells = wrapper.findAll('[data-test="reviewer-cell"]')
    expect(cells).toHaveLength(2)
    for (const cell of cells) {
      expect(cell.find('strong').text()).toBe('—')
      expect(cell.find('span').text()).not.toBe('')
      expect(cell.find('span').text()).not.toBe('—')
      expect(cell.text()).not.toContain('#null')
    }
    wrapper.unmount()
  })

  it('reacts to top-bar route.query.project_id switches while preserving filters and discarding stale queue responses', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await wrapper.get('[data-status-tab="approved"]').trigger('click')
    vm.searchInput = 'login'
    vm.applySearch()
    await flushPromises()

    let resolveProj7!: (value: unknown) => void
    let resolveProj8!: (value: unknown) => void
    caseReviewList.mockReset()
    caseReviewList
      .mockImplementationOnce(() => new Promise((r) => { resolveProj7 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveProj8 = r }))

    reactiveRouteQuery.project_id = '7'
    await nextTick()
    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({
      project_id: 7,
      review_status: 'approved',
      keyword: 'login',
      page: 1,
    }))

    reactiveRouteQuery.project_id = '8'
    await nextTick()
    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({
      project_id: 8,
      review_status: 'approved',
      keyword: 'login',
      page: 1,
    }))

    const item8 = { ...ITEM, id: 88, project_id: 8, case_code: 'API-0088' }
    resolveProj8({ items: [item8], total: 1, page: 1, page_size: 20, counts: { all: 1, pending: 0, approved: 1, rejected: 0 } })
    await flushPromises()

    // Stale response from project 7 arrives late and must be ignored
    resolveProj7({ items: [ITEM], total: 1, page: 1, page_size: 20, counts: { all: 1, pending: 0, approved: 1, rejected: 0 } })
    await flushPromises()

    expect(wrapper.text()).toContain('API-0088')
    expect(wrapper.text()).not.toContain('API-0011')

    // Clearing project_id switches back to global queue while keeping active status & keyword filters
    caseReviewList.mockResolvedValueOnce({ items: [ITEM], total: 1, page: 1, page_size: 20, counts: { all: 1, pending: 0, approved: 1, rejected: 0 } })
    reactiveRouteQuery.project_id = undefined
    await nextTick()
    await flushPromises()

    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({
      project_id: undefined,
      review_status: 'approved',
      keyword: 'login',
      page: 1,
    }))
    wrapper.unmount()
  })
})
