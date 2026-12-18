import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ProjectList from './ProjectList.vue'
import ProjectOverviewView from './ProjectOverviewView.vue'

const {
  projectList,
  projectGet,
  projectCreate,
  projectUpdate,
  projectDelete,
  projectCopy,
  projectExport,
  projectArchive,
  projectRestore,
  previewImport,
  importProject,
  llmList,
  routeQuery,
  routerPush,
  routerReplace,
  modalConfirm,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  projectGet: vi.fn(),
  projectCreate: vi.fn(),
  projectUpdate: vi.fn(),
  projectDelete: vi.fn(),
  projectCopy: vi.fn(),
  projectExport: vi.fn(),
  projectArchive: vi.fn(),
  projectRestore: vi.fn(),
  previewImport: vi.fn(),
  importProject: vi.fn(),
  llmList: vi.fn(),
  routeQuery: { value: {} as Record<string, string> },
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  modalConfirm: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

const routeParams = reactive({ projectId: '1' } as Record<string, string>)

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params ? `${key}:${Object.values(params).join('|')}` : key,
  }),
}))
vi.mock('vue-router', () => ({
  createRouter: () => ({ push: routerPush, beforeEach: vi.fn() }),
  createWebHistory: () => ({}),
  useRoute: () => ({ query: routeQuery.value, params: routeParams }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { id: 9, role: 'engineer' } }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@/api', () => ({
  apiContractAssetApi: { list: vi.fn().mockResolvedValue([]) },
  apiSchemaAssetApi: { list: vi.fn().mockResolvedValue([]) },
  caseApi: { list: vi.fn().mockResolvedValue([]) },
  datasetApi: { list: vi.fn().mockResolvedValue([]) },
  environmentApi: { list: vi.fn().mockResolvedValue([]) },
  globalVariableApi: { list: vi.fn().mockResolvedValue([]) },
  mockRuleApi: { list: vi.fn().mockResolvedValue([]) },
  planApi: { list: vi.fn().mockResolvedValue([]) },
  statisticsApi: { overview: vi.fn().mockResolvedValue({ total_cases: 0, total_runs: 0, pass_rate: 0, recent_runs_7d: 0 }) },
  suiteApi: { list: vi.fn().mockResolvedValue([]) },
  webAssetsApi: { listElements: vi.fn().mockResolvedValue([]), listPageObjects: vi.fn().mockResolvedValue([]) },
  webVisualApi: { listBaselines: vi.fn().mockResolvedValue([]) },
  projectApi: {
    list: projectList,
    get: projectGet,
    create: projectCreate,
    update: projectUpdate,
    delete: projectDelete,
    copy: projectCopy,
    export: projectExport,
    archive: projectArchive,
    restore: projectRestore,
    previewImport,
    importProject,
  },
  aiLLMConfigApi: { list: llmList },
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', [slots.default?.(), slots.title?.(), slots.extra?.(), slots.overlay?.()]),
})

const buttonStub = defineComponent({
  props: { disabled: { type: Boolean, default: false } },
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h('button', { disabled: props.disabled, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
})

const menuItemStub = defineComponent({
  props: { disabled: { type: Boolean, default: false } },
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h(
    'button',
    { disabled: props.disabled, onClick: (e: MouseEvent) => { if (!props.disabled) emit('click', e) } },
    slots.default?.(),
  ),
})

const modalStub = defineComponent({
  props: {
    open: { type: Boolean, default: false },
    okButtonProps: { type: Object as () => { disabled?: boolean }, default: undefined },
  },
  emits: ['ok', 'cancel', 'update:open'],
  setup: (props, { slots }) => () => h(
    'div',
    {
      'data-open': String(props.open),
      'data-ok-disabled': String(Boolean(props.okButtonProps?.disabled)),
    },
    [slots.default?.(), slots.footer?.()],
  ),
})

function mountPage() {
  const names = [
    'AAlert', 'AButton', 'ACard', 'ACol', 'ADescriptions', 'ADescriptionsItem', 'ADropdown', 'AEmpty', 'AForm', 'AFormItem', 'AInput', 'AInputSearch',
    'AMenu', 'AMenuDivider', 'AModal', 'APopconfirm', 'ARow', 'ASelect', 'ASelectOption', 'ASpace', 'ASpin', 'AStatistic', 'ATag',
    'ATextarea', 'AUpload', 'MemberManageDrawer',
  ]
  return mount(ProjectList, {
    global: {
      stubs: {
        ...Object.fromEntries(names.map((name) => [name, passthrough])),
        AButton: buttonStub,
        'a-button': buttonStub,
        AMenuItem: menuItemStub,
        'a-menu-item': menuItemStub,
        AModal: modalStub,
        'a-modal': modalStub,
        ArrowRightOutlined: true,
        DownOutlined: true,
      },
    },
  })
}

const PROJECTS = [
  { id: 1, name: 'Core', description: 'API tests', ai_llm_config_id: 7, status: 'active', current_user_role: 'owner' },
  { id: 2, name: 'Archived', description: null, ai_llm_config_id: null, status: 'archived', current_user_role: 'owner' },
]

beforeEach(() => {
  vi.clearAllMocks()
  routeQuery.value = {}
  routeParams.projectId = '1'
  projectList.mockResolvedValue(PROJECTS)
  projectGet.mockResolvedValue(PROJECTS[0])
  llmList.mockResolvedValue([
    { id: 7, name: 'GPT', provider: 'openai', model_name: 'model-a', enabled: true },
    { id: 8, name: 'Disabled', provider: 'local', model_name: 'model-b', enabled: false },
  ])
  projectCreate.mockResolvedValue(PROJECTS[0])
  projectUpdate.mockResolvedValue(PROJECTS[0])
  projectDelete.mockResolvedValue(undefined)
  projectCopy.mockResolvedValue(PROJECTS[0])
  projectExport.mockResolvedValue({ project: { name: 'Core' } })
  projectArchive.mockResolvedValue(PROJECTS[0])
  projectRestore.mockResolvedValue(PROJECTS[0])
  previewImport.mockResolvedValue({ valid: true, conflicts: [], warnings: [] })
  importProject.mockResolvedValue(PROJECTS[0])
})

describe('ProjectList', () => {
  it('opens the project from its title while keeping action clicks separate', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.find('.project-card-name').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'project-overview', params: { projectId: 1 } })
    expect(projectExport).not.toHaveBeenCalled()

    routerPush.mockClear()
    const edit = wrapper.find('.project-card-actions').findAll('button')
      .find((button) => button.text() === 'common.edit')!
    await edit.trigger('click')
    expect(routerPush).not.toHaveBeenCalled()
    expect((wrapper.vm as any).showModal).toBe(true)
  })

  it('loads projects and computes filters, summaries, options, and drawer state', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(projectList).toHaveBeenCalledOnce()
    expect(llmList).toHaveBeenCalledOnce()
    expect(wrapper.findAll('button').some((button) =>
      button.text().includes('common.edit') && button.attributes('disabled') !== undefined,
    )).toBe(true)
    expect(vm.aiBoundCount).toBe(1)
    expect(vm.llmOptions).toEqual([{ label: 'GPT (openai/model-a)', value: 7 }])
    expect(vm.llmConfigLabel(7)).toBe('GPT')
    expect(vm.llmConfigLabel(99)).toBe('#99')
    expect(vm.llmConfigLabel(null)).toBe('project.unbound')
    expect(vm.templateOptions).toHaveLength(5)

    vm.keyword = 'api'
    expect(vm.filteredProjects).toHaveLength(1)
    vm.keyword = 'missing'
    expect(vm.filteredProjects).toHaveLength(0)
    vm.keyword = ''
    vm.openMembers(PROJECTS[1])
    expect(vm.memberProjectId).toBe(2)
    expect(vm.memberProjectStatus).toBe('archived')
    vm.openCreate()
    expect(vm.showModal).toBe(true)
    expect(vm.form.name).toBe('')
    vm.openEdit(PROJECTS[0])
    expect(vm.editingId).toBe(1)
    expect(vm.form.name).toBe('Core')
    vm.openCopy(PROJECTS[0])
    expect(vm.copySource.id).toBe(1)
    vm.saving = true
    vm.handleCancel()
    expect(vm.showModal).toBe(true)
    vm.saving = false
    vm.handleCancel()
    expect(vm.showModal).toBe(false)
  })

  it('creates and updates projects with validation and error handling', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('project.msg.name_required')

    const spy = vi.spyOn(window, 'dispatchEvent')
    vm.form.name = '  New project  '
    vm.form.description = ' description '
    vm.form.ai_llm_config_id = 7
    vm.form.template = 'web'
    await vm.handleSave()
    expect(projectCreate).toHaveBeenCalledWith({
      name: 'New project', description: 'description', ai_llm_config_id: 7, template: 'web',
    })
    expect(messageSuccess).toHaveBeenCalledWith('project.msg.create_success')
    expect(spy.mock.calls.some(([ev]) => ev instanceof CustomEvent && ev.type === 'atp:projects-changed')).toBe(true)
    spy.mockRestore()

    vm.editingId = 1
    vm.form.name = 'Updated'
    vm.form.ai_llm_config_id = undefined
    await vm.handleSave()
    expect(projectUpdate).toHaveBeenCalledWith(1, {
      name: 'Updated', description: undefined, ai_llm_config_id: null,
    })

    projectCreate.mockRejectedValueOnce(new Error('create failed'))
    vm.editingId = null
    vm.form.name = 'Broken'
    await vm.handleSave()
    expect(messageError).toHaveBeenCalledWith('create failed')
    expect(vm.saving).toBe(false)
  })

  it('copies, exports, archives, restores, and deletes projects', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openCopy(PROJECTS[0])
    vm.copyName = ''
    await vm.handleCopy()
    expect(messageWarning).toHaveBeenCalledWith('project.msg.copy_name_required')
    vm.copyName = 'Core copy'
    await vm.handleCopy()
    expect(projectCopy).toHaveBeenCalledWith(1, { name: 'Core copy' })

    vi.useFakeTimers()
    try {
      const anchor = { href: '', download: '', click: vi.fn() }
      const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:project')
      const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
      const createElement = vi.spyOn(document, 'createElement').mockReturnValue(anchor as unknown as HTMLElement)
      await vm.handleExport(PROJECTS[0])
      expect(anchor.download).toBe('Core-project.json')
      expect(anchor.click).toHaveBeenCalledOnce()
      expect(createUrl).toHaveBeenCalledOnce()
      expect(revokeUrl).not.toHaveBeenCalled()
      vi.advanceTimersByTime(1000)
      expect(revokeUrl).toHaveBeenCalledWith('blob:project')
      createElement.mockRestore()
      createUrl.mockRestore()
      revokeUrl.mockRestore()
    } finally {
      vi.useRealTimers()
    }

    await vm.handleArchive(1)
    await vm.handleRestore(2)
    vm.openDeleteConfirm(PROJECTS[0])
    await vm.confirmDelete()
    expect(projectArchive).toHaveBeenCalledWith(1)
    expect(projectRestore).toHaveBeenCalledWith(2)
    expect(projectDelete).toHaveBeenCalledWith(1)

    projectCopy.mockRejectedValueOnce(new Error('copy failed'))
    vm.copySource = PROJECTS[0]
    vm.copyName = 'retry'
    await vm.handleCopy()
    projectExport.mockRejectedValueOnce(new Error('export failed'))
    await vm.handleExport(PROJECTS[0])
    projectArchive.mockRejectedValueOnce(new Error('archive failed'))
    await vm.handleArchive(1)
    projectRestore.mockRejectedValueOnce(new Error('restore failed'))
    await vm.handleRestore(2)
    projectDelete.mockRejectedValueOnce(new Error('delete failed'))
    vm.openDeleteConfirm(PROJECTS[0])
    await vm.confirmDelete()
    expect(messageError).toHaveBeenCalled()

    projectList.mockRejectedValueOnce(new Error('load failed'))
    await vm.loadProjects()
    expect(messageError).toHaveBeenCalledWith('load failed')
    llmList.mockRejectedValueOnce({ response: { status: 403 } })
    await vm.loadLLMConfigs()
    llmList.mockRejectedValueOnce(new Error('llm load failed'))
    await vm.loadLLMConfigs()
    expect(messageError).toHaveBeenCalledWith('project.msg.load_ai_failed')
  })

  it('previews and imports valid files, while rejecting invalid or failed imports', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    const validFile = { name: 'project.json', text: () => Promise.resolve('{"project":{"name":"Core"}}') }
    const invalidFile = { name: 'broken.json', text: () => Promise.resolve('{broken') }

    expect(await vm.handleImportFile(validFile)).toBe(false)
    expect(previewImport).toHaveBeenCalledWith({
      payload: { project: { name: 'Core' } }, conflict_policy: 'fail',
    })
    expect(vm.importModalOpen).toBe(true)
    vm.importPolicy = 'rename'
    await vm.refreshImportPreview()
    expect(previewImport).toHaveBeenLastCalledWith({
      payload: { project: { name: 'Core' } }, conflict_policy: 'rename',
    })
    await vm.handleImport()
    expect(importProject).toHaveBeenCalledWith({
      payload: { project: { name: 'Core' } }, conflict_policy: 'rename',
    })
    expect(vm.importModalOpen).toBe(false)

    await vm.handleImportFile(invalidFile)
    expect(messageError).toHaveBeenCalledWith(expect.stringContaining('Expected property name'))
    vm.importPayload = { project: { name: 'Core' } }
    vm.importPreview = { valid: false, conflicts: ['duplicate'], warnings: [] }
    await vm.handleImport()
    expect(importProject).toHaveBeenCalledOnce()

    previewImport.mockRejectedValueOnce(new Error('preview failed'))
    vm.importPayload = { project: { name: 'Core' } }
    await vm.refreshImportPreview()
    expect(vm.importPreview).toBe(null)
    importProject.mockRejectedValueOnce(new Error('import failed'))
    vm.importPreview = { valid: true, conflicts: [], warnings: [] }
    await vm.handleImport()
    expect(vm.importing).toBe(false)
    vm.importModalOpen = true
    vm.importing = true
    vm.resetImport()
    expect(vm.importModalOpen).toBe(true)
    vm.importing = false
    vm.resetImport()
    expect(vm.importModalOpen).toBe(false)
  })

  it('opens a secondary confirmation modal before deleting a project without requiring name input', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const deleteButtons = wrapper.findAll('[data-test="project-delete-btn"]')
    expect(deleteButtons.length).toBeGreaterThan(0)
    await deleteButtons[0].trigger('click')

    expect(projectDelete).not.toHaveBeenCalled()
    expect(vm.deleteModalOpen).toBe(true)
    expect(vm.deleteTarget?.id).toBe(1)

    const modal = wrapper.find('[data-test="project-delete-modal"]')
    expect(modal.attributes('data-open')).toBe('true')
    expect(modal.attributes('data-ok-disabled')).toBe('false')
    expect(wrapper.find('[data-test="project-delete-confirm-input"]').exists()).toBe(false)

    await vm.confirmDelete()
    await flushPromises()

    expect(projectDelete).toHaveBeenCalledWith(1)
    expect(messageSuccess).toHaveBeenCalledWith('project.msg.delete_success')
    expect(vm.deleteModalOpen).toBe(false)
    expect(vm.deleteTarget).toBe(null)
  })

  it('groups copy/export/archive/delete in More dropdown without navigating into the project and preserves search', async () => {
    routeQuery.value = { keyword: 'Core' }
    const wrapper = mountPage()
    await flushPromises()

    expect((wrapper.vm as any).keyword).toBe('Core')
    expect((wrapper.vm as any).filteredProjects).toHaveLength(1)

    // Primary Enter CTA and Members button exist
    expect(wrapper.find('[data-test="project-enter-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="project-members-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="project-more-btn"]').exists()).toBe(true)

    // Clicking More dropdown items never triggers navigation into the project
    await wrapper.find('[data-test="project-copy-btn"]').trigger('click')
    expect(routerPush).not.toHaveBeenCalled()
    expect((wrapper.vm as any).copyModalOpen).toBe(true)

    await wrapper.find('[data-test="project-archive-btn"]').trigger('click')
    expect(routerPush).not.toHaveBeenCalled()
    expect(modalConfirm).toHaveBeenCalledOnce()

    // Entering project preserves search keyword in query
    await wrapper.find('[data-test="project-enter-btn"]').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({
      name: 'project-overview',
      params: { projectId: 1 },
      query: { keyword: 'Core' },
    })
  })

  it('disables import confirmation during previewLoading and discards stale import preview results', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    let resolveFirst!: (val: unknown) => void
    let resolveSecond!: (val: unknown) => void
    previewImport
      .mockImplementationOnce(() => new Promise((r) => { resolveFirst = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveSecond = r }))

    vm.importModalOpen = true
    vm.importPayload = { project: { name: 'Core' } }
    vm.importPolicy = 'fail'
    const first = vm.refreshImportPreview()
    await wrapper.vm.$nextTick()

    expect(vm.previewLoading).toBe(true)
    const modals = wrapper.findAll('[data-open="true"]')
    expect(modals.some((m) => m.attributes('data-ok-disabled') === 'true')).toBe(true)

    vm.importPolicy = 'rename'
    const second = vm.refreshImportPreview()
    resolveSecond({ valid: true, conflicts: [], warnings: ['renamed'] })
    await second
    expect(vm.previewLoading).toBe(false)
    expect(vm.importPreview).toEqual({ valid: true, conflicts: [], warnings: ['renamed'] })

    resolveFirst({ valid: false, conflicts: ['stale'], warnings: [] })
    await first
    expect(vm.importPreview).toEqual({ valid: true, conflicts: [], warnings: ['renamed'] })
    wrapper.unmount()
  })
})

describe('ProjectOverviewView', () => {
  it('reloads overview when projectId changes and reports error on critical failure', async () => {
    const names = [
      'AAlert', 'ACard', 'ACol', 'ADescriptions', 'ADescriptionsItem', 'ARow', 'ASpace', 'ASpin', 'AStatistic', 'ATag',
    ]
    const wrapper = mount(ProjectOverviewView, {
      global: {
        stubs: {
          ...Object.fromEntries(names.map((name) => [name, passthrough])),
          AButton: buttonStub,
          'a-button': buttonStub,
        },
      },
    })
    await flushPromises()
    expect(projectGet).toHaveBeenCalledWith(1)

    projectGet.mockRejectedValueOnce(new Error('not found'))
    routeParams.projectId = '2'
    await flushPromises()
    expect(projectGet).toHaveBeenCalledWith(2)
    expect(messageError).toHaveBeenCalledWith('project.overview.load_failed')
    wrapper.unmount()
  })
  it('renders only one back button, links directly to project cases, and preserves search on return', async () => {
    routeQuery.value = { keyword: 'Core' }
    const names = [
      'AAlert', 'ACard', 'ACol', 'ADescriptions', 'ADescriptionsItem', 'ARow', 'ASpace', 'ASpin', 'AStatistic', 'ATag',
    ]
    const wrapper = mount(ProjectOverviewView, {
      global: {
        stubs: {
          ...Object.fromEntries(names.map((name) => [name, passthrough])),
          AButton: buttonStub,
          'a-button': buttonStub,
        },
      },
    })
    await flushPromises()

    const backButtons = wrapper.findAll('button').filter((b) => b.text().includes('project.overview.back') || b.text().includes('project.overview.project_list'))
    expect(backButtons).toHaveLength(1)

    await wrapper.find('[data-test="overview-open-cases-btn"]').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'cases', query: { project_id: '1' } })

    routerPush.mockClear()
    await wrapper.find('[data-test="overview-back-btn"]').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'projects', query: { keyword: 'Core' } })
  })
})
