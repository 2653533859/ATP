import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import CaseReviewWorkbench from './CaseReviewWorkbench.vue'
import { splitDateTimeLines } from '@/utils/caseCodeDisplay'
import { formatLocalDateTime } from '@/utils/dateTime'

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

  it('T01: separates submitted_at, reviewed_at, and updated_at across table and detail drawer', async () => {
    const t01Item = {
      ...ITEM,
      id: 101,
      review_status: 'approved',
      submitted_at: '2026-12-02T01:00:00Z',
      reviewed_at: '2026-12-02T02:00:00Z',
      updated_at: '2026-12-02T03:00:00Z',
      reviewed_by: 9,
      reviewer_name: 'Alice',
    }
    caseReviewList.mockResolvedValueOnce({
      items: [t01Item],
      total: 1,
      page: 1,
      page_size: 20,
      counts: { all: 1, pending: 0, approved: 1, rejected: 0 },
    })
    caseGet.mockResolvedValueOnce({ ...t01Item })

    const wrapper = mountPage()
    await flushPromises()

    const submittedLines = splitDateTimeLines(t01Item.submitted_at)!
    const reviewedLines = splitDateTimeLines(t01Item.reviewed_at)!
    const updatedFull = formatLocalDateTime(t01Item.updated_at, '—')

    const submittedCell = wrapper.get('[data-test="submitted-cell"]')
    expect(submittedCell.find('.datetime-date').text()).toBe(submittedLines.date)
    expect(submittedCell.find('.datetime-time').text()).toBe(submittedLines.time)
    expect(wrapper.get('[data-test="review-table"]').text()).not.toContain(updatedFull.slice(11, 19))

    const reviewerCell = wrapper.get('[data-test="reviewer-cell"]')
    expect(reviewerCell.text()).toContain(reviewedLines.date)
    expect(reviewerCell.text()).toContain(reviewedLines.time)
    expect(wrapper.find('[data-test="review-time-anomaly"]').exists()).toBe(false)

    await wrapper.get('[data-test="case-open-detail"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-test="detail-submitted-at"]').text()).toBe(submittedLines.full)
    expect(wrapper.get('[data-test="detail-reviewed-at"]').text()).toContain(reviewedLines.full)
    expect(wrapper.get('[data-test="detail-updated-at"]').text()).toBe(updatedFull)
    wrapper.unmount()
  })

  it('T02: renders em-dash for missing or invalid submitted_at and null reviewer without #null or Invalid Date', async () => {
    const t02Items = [
      {
        ...ITEM,
        id: 102,
        review_status: 'approved',
        submitted_at: null,
        reviewed_at: '2026-12-02T04:30:00Z',
        updated_at: '2026-12-02T05:30:00Z',
        reviewed_by: null,
        reviewer_name: null,
      },
      {
        ...ITEM,
        id: 103,
        review_status: 'approved',
        submitted_at: 'not-a-valid-date',
        reviewed_at: '2026-12-02T04:45:00Z',
        updated_at: '2026-12-02T05:45:00Z',
        reviewed_by: null,
        reviewer_name: null,
      },
    ]
    caseReviewList.mockResolvedValueOnce({
      items: t02Items,
      total: 2,
      page: 1,
      page_size: 20,
      counts: { all: 2, pending: 0, approved: 2, rejected: 0 },
    })

    const wrapper = mountPage()
    await flushPromises()

    const submittedEmpties = wrapper.findAll('[data-test="submitted-empty"]')
    expect(submittedEmpties).toHaveLength(2)
    expect(submittedEmpties.every((el) => el.text() === '—')).toBe(true)
    expect(wrapper.findAll('[data-test="submitted-cell"]')).toHaveLength(0)

    const reviewerCells = wrapper.findAll('[data-test="reviewer-cell"]')
    expect(reviewerCells).toHaveLength(2)
    expect(reviewerCells[0].find('strong').text()).toBe('—')
    expect(reviewerCells[0].text()).toContain(splitDateTimeLines(t02Items[0].reviewed_at)!.time)
    expect(wrapper.text()).not.toContain('#null')
    expect(wrapper.text()).not.toContain('Invalid Date')
    expect(wrapper.find('[data-test="review-time-anomaly"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('T03: clears last-handled timestamp on pending round and shows new round plus history after approval', async () => {
    const pendingRound = {
      ...ITEM,
      id: 104,
      review_status: 'pending',
      submitted_at: '2026-12-02T09:00:00Z',
      reviewed_at: null,
      reviewed_by: null,
      reviewer_name: null,
    }
    const approvedRound = {
      ...pendingRound,
      review_status: 'approved',
      reviewed_at: '2026-12-02T10:15:00Z',
      reviewed_by: 8,
      reviewer_name: 'Bob',
    }
    caseReviewList
      .mockResolvedValueOnce({
        items: [pendingRound],
        total: 1,
        page: 1,
        page_size: 20,
        counts: { all: 1, pending: 1, approved: 0, rejected: 0 },
      })
      .mockResolvedValueOnce({
        items: [approvedRound],
        total: 1,
        page: 1,
        page_size: 20,
        counts: { all: 1, pending: 0, approved: 1, rejected: 0 },
      })
    caseReviewHistory.mockResolvedValueOnce([
      { id: 2, case_id: 104, action: 'approve', status: 'approved', reviewer_name: 'Bob', created_at: '2026-12-02T10:15:00Z', comment: 'pass', source: 'workbench' },
      { id: 1, case_id: 104, action: 'reject', status: 'rejected', reviewer_name: 'Alice', created_at: '2026-12-01T10:00:00Z', comment: 'old round', source: 'workbench' },
    ])

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.get('[data-test="reviewer-empty"]').text()).toBe('—')
    expect(wrapper.find('[data-test="reviewer-cell"]').exists()).toBe(false)

    await wrapper.get('[data-status-tab="approved"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-test="reviewer-cell"] strong').text()).toBe('Bob')
    expect(wrapper.get('[data-test="reviewer-cell"]').text()).toContain(splitDateTimeLines(approvedRound.reviewed_at)!.time)

    await wrapper.get('[data-test="case-open-detail"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('old round')
    wrapper.unmount()
  })

  it('T04: avoids false anomalies across equivalent timezones and flags real reviewed < submitted while preserving values', async () => {
    const equivalentRow = {
      ...ITEM,
      id: 105,
      review_status: 'approved',
      submitted_at: '2026-12-02T08:00:00Z',
      reviewed_at: '2026-12-02T16:00:00+08:00',
      reviewer_name: 'Alice',
    }
    const anomalyRow = {
      ...ITEM,
      id: 106,
      review_status: 'approved',
      submitted_at: '2026-12-02T18:02:12+08:00',
      reviewed_at: '2026-12-02T16:59:46+08:00',
      reviewer_name: 'Bob',
    }
    caseReviewList.mockResolvedValueOnce({
      items: [equivalentRow, anomalyRow],
      total: 2,
      page: 1,
      page_size: 20,
      counts: { all: 2, pending: 0, approved: 2, rejected: 0 },
    })

    const wrapper = mountPage()
    await flushPromises()

    const rows = wrapper.findAll('.review-row')
    expect(rows).toHaveLength(2)
    expect(rows[0].find('[data-test="review-time-anomaly"]').exists()).toBe(false)

    const anomalyBadge = rows[1].get('[data-test="review-time-anomaly"]')
    expect(anomalyBadge.text()).toBe('时间待核对')
    expect(rows[1].get('[data-test="submitted-cell"]').text()).toContain(splitDateTimeLines(anomalyRow.submitted_at)!.time)
    expect(rows[1].get('[data-test="reviewer-cell"]').text()).toContain(splitDateTimeLines(anomalyRow.reviewed_at)!.time)
    wrapper.unmount()
  })

  it('Q01-Q02: renders compact short case code and shows project_name only in cross-project mode', async () => {
    const compactItem = {
      ...ITEM,
      id: 201,
      project_id: 7,
      project_name: '数字人管理平台',
      module_name: '会话鉴权',
      case_code: 'PROJECT-CF89B78E6401-MODULE-API-0005',
      name: '超长用例名称用于验证紧凑行渲染与详情入口可达性',
    }
    caseReviewList.mockResolvedValue({
      items: [compactItem],
      total: 1,
      page: 1,
      page_size: 20,
      counts: { all: 1, pending: 1, approved: 0, rejected: 0 },
    })

    const wrapper = mountPage()
    await flushPromises()

    const openBtn = wrapper.get('[data-test="case-open-detail"]')
    expect(openBtn.attributes('title')).toBe(compactItem.name)
    expect(wrapper.get('[data-test="case-short-code"]').text()).toBe('API-0005')
    expect(wrapper.get('[data-test="case-project-name"]').text()).toBe('数字人管理平台')
    expect(wrapper.get('[data-test="case-module-name"]').text()).toBe('会话鉴权')

    reactiveRouteQuery.project_id = '7'
    await nextTick()
    await flushPromises()

    expect(wrapper.get('[data-test="case-short-code"]').text()).toBe('API-0005')
    expect(wrapper.find('[data-test="case-project-name"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="review-table"]').text()).not.toContain('数字人管理平台')
    expect(wrapper.get('[data-test="case-module-name"]').text()).toBe('会话鉴权')
    wrapper.unmount()
  })

  it('Q03-Q04: hides summary from table while keeping detail drawer completeness and preserving filters and page', async () => {
    const qItem = {
      ...ITEM,
      id: 301,
      case_code: 'PROJECT-CF89B78E6401-MODULE-API-0009',
      name: '摘要检索与分页状态保持用例',
      summary: '用于验证表格隐藏摘要正文但详情抽屉完整展示并支持关键词命中',
    }
    caseReviewList.mockResolvedValue({
      items: [qItem],
      total: 45,
      page: 2,
      page_size: 20,
      counts: { all: 45, pending: 15, approved: 30, rejected: 0 },
    })
    caseGet.mockResolvedValueOnce({ ...qItem })

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await wrapper.get('[data-status-tab="approved"]').trigger('click')
    await flushPromises()
    vm.searchInput = '隐藏摘要正文'
    vm.applySearch()
    await flushPromises()
    vm.handleTableChange({ current: 2, pageSize: 20 })
    await flushPromises()

    expect(caseReviewList).toHaveBeenLastCalledWith(expect.objectContaining({
      review_status: 'approved',
      keyword: '隐藏摘要正文',
      page: 2,
      page_size: 20,
    }))
    expect(wrapper.get('[data-test="review-table"]').text()).not.toContain(qItem.summary)

    await wrapper.get('[data-test="case-open-detail"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-test="detail-case-code"]').text()).toBe(qItem.case_code)
    expect(wrapper.get('[data-test="detail-case-name"]').text()).toBe(qItem.name)
    expect(wrapper.get('[data-test="detail-summary"]').text()).toBe(qItem.summary)

    vm.detailOpen = false
    await nextTick()

    expect(vm.reviewStatus).toBe('approved')
    expect(vm.keyword).toBe('隐藏摘要正文')
    expect(vm.page).toBe(2)
    wrapper.unmount()
  })

  it('shows detail-time-anomaly in drawer when reviewed_at < submitted_at and prefers detail reviewer over queueItem', async () => {
    const anomalyQueueItem = {
      ...ITEM,
      id: 401,
      review_status: 'approved',
      submitted_at: '2026-12-02T18:02:12+08:00',
      reviewed_at: '2026-12-02T16:59:46+08:00',
      reviewed_by: 7,
      reviewer_name: 'QueueReviewer',
    }
    const detailWithNewReviewer = {
      ...anomalyQueueItem,
      reviewed_by: 99,
      reviewer_name: 'DetailReviewer',
    }
    const detailWithoutReviewer = {
      ...ITEM,
      id: 402,
      review_status: 'approved',
      submitted_at: '2026-12-02T08:00:00Z',
      reviewed_at: '2026-12-02T09:00:00Z',
      reviewed_by: null,
      reviewer_name: null,
    }
    const queueWithFallbackReviewer = {
      ...detailWithoutReviewer,
      reviewed_by: 15,
      reviewer_name: 'FallbackReviewer',
    }

    caseReviewList.mockResolvedValueOnce({
      items: [anomalyQueueItem, queueWithFallbackReviewer],
      total: 2,
      page: 1,
      page_size: 20,
      counts: { all: 2, pending: 0, approved: 2, rejected: 0 },
    })
    caseGet
      .mockResolvedValueOnce(detailWithNewReviewer)
      .mockResolvedValueOnce(detailWithoutReviewer)

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const openButtons = wrapper.findAll('[data-test="case-open-detail"]')
    await openButtons[0]!.trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-test="detail-time-anomaly"]').text()).toBe('时间待核对')
    expect(wrapper.get('[data-test="detail-reviewed-at"]').text()).toContain('DetailReviewer')
    expect(wrapper.get('[data-test="detail-reviewed-at"]').text()).not.toContain('QueueReviewer')

    // Detail without reviewer_name but with a different reviewed_by prefers detail.reviewed_by
    expect(vm.formatDetailHandled(anomalyQueueItem, { ...anomalyQueueItem, reviewer_name: null, reviewed_by: 88 })).toContain('#88')
    // Detail without reviewer_name or reviewed_by falls back to queueItem
    await openButtons[1]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="detail-time-anomaly"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="detail-reviewed-at"]').text()).toContain('FallbackReviewer')
    wrapper.unmount()
  })
})
