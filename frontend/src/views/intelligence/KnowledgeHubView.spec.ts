import { defineComponent, h, reactive, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import KnowledgeHubView from './KnowledgeHubView.vue'

const {
  knowledgeCreate,
  knowledgeGet,
  knowledgeList,
  projectList,
  routeQuery,
  routerPush,
  routerReplace,
} = vi.hoisted(() => ({
  knowledgeCreate: vi.fn(),
  knowledgeGet: vi.fn(),
  knowledgeList: vi.fn(),
  projectList: vi.fn(),
  routeQuery: { project_id: '1' } as Record<string, string | undefined>,
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
}))
const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string, values?: Record<string, unknown>) => values ? `${key}:${JSON.stringify(values)}` : key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), info: vi.fn() },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: 'admin' } }),
}))
vi.mock('@/api', () => ({
  knowledgeApi: {
    list: knowledgeList,
    get: knowledgeGet,
    create: knowledgeCreate,
    update: vi.fn(),
    delete: vi.fn(),
  },
  projectApi: { list: projectList },
}))
vi.mock('@ant-design/icons-vue', () => {
  const iconStub = { setup: () => () => null }
  return {
    AppstoreOutlined: iconStub,
    ArrowRightOutlined: iconStub,
    BookOutlined: iconStub,
    BulbOutlined: iconStub,
    ExperimentOutlined: iconStub,
    FileTextOutlined: iconStub,
    FolderOpenOutlined: iconStub,
    GlobalOutlined: iconStub,
    LinkOutlined: iconStub,
    LockOutlined: iconStub,
    DeleteOutlined: iconStub,
    EditOutlined: iconStub,
    PlusOutlined: iconStub,
    ReloadOutlined: iconStub,
    SafetyCertificateOutlined: iconStub,
    SearchOutlined: iconStub,
  }
})

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const globalStubs = {
  ...Object.fromEntries(
    ['AAlert', 'ADrawer', 'AEmpty', 'AForm', 'AFormItem', 'AInput', 'APopconfirm', 'ASelect', 'ASpin', 'ATag', 'ATextarea', 'ATooltip']
      .map((name) => [name, passthrough]),
  ),
  AButton: defineComponent({
    props: ['disabled', 'loading'],
    emits: ['click'],
    setup(props, { slots, emit }) {
      return () => h('button', { type: 'button', disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
    },
  }),
}

const entry = {
  key: 'entry:1',
  document_id: 1,
  source_type: 'runbook',
  title: '登录排查手册',
  excerpt: '先确认认证服务和 Redis 状态。',
  project_id: 1,
  project_name: '核心项目',
  source_ref: 'SOP-LOGIN',
  tags: ['登录'],
  status: 'published',
  match_terms: [],
  match_score: 0,
  target_path: null,
  is_global: false,
  is_editable: true,
  updated_at: '2026-08-24T10:00:00Z',
}

const builtin = {
  key: 'defect:2',
  source_type: 'defect',
  title: '登录超时',
  excerpt: '历史失败模式',
  project_id: 1,
  project_name: '核心项目',
  source_ref: 'BUG-2',
  tags: ['P1'],
  status: 'open',
  match_terms: ['登录'],
  match_score: 12,
  target_path: '/bugs?project_id=1&defect_id=2',
  is_global: false,
  is_editable: false,
  updated_at: '2026-08-23T10:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  reactiveRouteQuery.project_id = '1'
  delete reactiveRouteQuery.knowledge_id
  projectList.mockResolvedValue([{ id: 1, name: '核心项目', owner_id: 1, current_user_role: 'owner' }])
  knowledgeList.mockResolvedValue({ items: [entry, builtin], total: 2, page: 1, page_size: 40, source_counts: { runbook: 1, defect: 1 } })
  knowledgeGet.mockResolvedValue({ ...entry, summary: '认证服务异常时的排查顺序。', content: '先确认认证服务和 Redis 状态。', version: 2, author_id: 7, created_at: entry.updated_at })
  routerReplace.mockResolvedValue(undefined)
})

function mountView() {
  return mount(KnowledgeHubView, { global: { stubs: globalStubs } })
}

describe('KnowledgeHubView', () => {
  it('loads the selected project and opens the selected manual entry', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(knowledgeList).toHaveBeenCalledWith({ project_id: 1, keyword: undefined, source_type: undefined, status: undefined })
    expect(knowledgeGet).toHaveBeenCalledWith(1)
    expect((wrapper.vm as any).selectedDetail.content).toContain('Redis')
    expect((wrapper.vm as any).sourceCounts.runbook).toBe(1)
    wrapper.unmount()
  })

  it('opens the knowledge source requested by a Hermes deep link', async () => {
    reactiveRouteQuery.knowledge_id = '1'
    const wrapper = mountView()
    await flushPromises()

    expect(knowledgeGet).toHaveBeenCalledWith(1)
    expect((wrapper.vm as any).selectedItem.document_id).toBe(1)
    expect(routerReplace).toHaveBeenLastCalledWith({ query: { project_id: '1' } })
    wrapper.unmount()
  })

  it('searches by source filter and opens built-in source routes without editing them', async () => {
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.selectSource('defect')

    expect(knowledgeList).toHaveBeenLastCalledWith({ project_id: 1, keyword: undefined, source_type: 'defect', status: undefined })
    await vm.selectItem(builtin)
    await vm.openSource(builtin)
    expect(routerPush).toHaveBeenCalledWith('/bugs?project_id=1&defect_id=2')
    expect(vm.selectedDetail).toBe(null)
    expect(vm.selectedItem.is_editable).toBe(false)
    wrapper.unmount()
  })

  it('creates a project knowledge entry from trimmed editable form data', async () => {
    knowledgeCreate.mockResolvedValue({ ...entry, title: '新的经验' })
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openCreate()
    vm.form.title = '  新的经验  '
    vm.form.content = '  检查 Worker 日志  '
    vm.form.summary = '  可复用排查顺序  '
    vm.form.tags = ['Worker', 'Worker']
    await vm.saveEntry()

    expect(knowledgeCreate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 1,
      title: '新的经验',
      content: '检查 Worker 日志',
      summary: '可复用排查顺序',
      tags: ['Worker'],
    }))
    wrapper.unmount()
  })

  it('places search and reset next to search input, resets empty filters, and toggles full reader pane', async () => {
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    const searchGroup = wrapper.get('[data-test="knowledge-search-group"]')
    expect(searchGroup.find('[data-test="knowledge-search-btn"]').exists()).toBe(true)
    expect(searchGroup.find('[data-test="knowledge-reset-btn"]').exists()).toBe(true)

    knowledgeList.mockResolvedValueOnce({ items: [], total: 0, page: 1, page_size: 40, source_counts: {} })
    vm.keyword = '不存在的词条'
    await searchGroup.get('[data-test="knowledge-search-btn"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="empty-reset-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="knowledge-reader-pane"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('knowledge_hub.reader_hint')

    await wrapper.get('[data-test="empty-reset-btn"]').trigger('click')
    await flushPromises()
    expect(vm.keyword).toBe('')
    expect(knowledgeList).toHaveBeenLastCalledWith({ project_id: 1, keyword: undefined, source_type: undefined, status: undefined })
    expect(wrapper.find('[data-test="knowledge-reader-pane"]').exists()).toBe(true)

    await wrapper.get('[data-test="reader-expand-btn"]').trigger('click')
    expect(wrapper.find('.knowledge-grid.reader-expanded').exists()).toBe(true)
    wrapper.unmount()
  })

  it('isolates projectApi.list failures, resets loadingDetail on empty/non-doc items, formats dates safely, and watches route.query.project_id', async () => {
    projectList.mockRejectedValueOnce(new Error('projects down'))
    const wrapper = mountView()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(knowledgeList).toHaveBeenCalled()
    expect(vm.results).toHaveLength(2)
    expect(vm.loadError).toBe('projects down')

    let resolveSlowDoc!: (val: unknown) => void
    knowledgeGet.mockImplementationOnce(() => new Promise((r) => { resolveSlowDoc = r }))
    const docPromise = vm.selectItem(entry)
    expect(vm.loadingDetail).toBe(true)
    await vm.selectItem(builtin)
    expect(vm.loadingDetail).toBe(false)
    resolveSlowDoc({ ...entry, content: 'stale' })
    await docPromise
    expect(vm.selectedDetail).toBeNull()

    knowledgeList.mockResolvedValueOnce({ items: [], total: 0, page: 1, page_size: 40, source_counts: {} })
    await vm.loadKnowledge()
    expect(vm.loadingDetail).toBe(false)

    expect(vm.formatTime('not-a-date')).toBe('—')
    expect(vm.formatTime('2026-08-24T10:00:00Z')).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/)

    projectList.mockResolvedValueOnce([{ id: 1, name: '核心项目' }, { id: 2, name: '二号项目' }])
    await vm.loadProjects()
    knowledgeList.mockClear()
    reactiveRouteQuery.project_id = '2'
    await flushPromises()
    expect(vm.selectedProjectId).toBe(2)
    expect(knowledgeList).toHaveBeenCalledWith(expect.objectContaining({ project_id: 2 }))
    wrapper.unmount()
  })
})
