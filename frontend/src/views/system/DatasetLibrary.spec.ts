import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import DatasetLibrary from './DatasetLibrary.vue'

const {
  projectList,
  datasetList,
  datasetGet,
  datasetCreate,
  datasetUpdate,
  datasetDelete,
  datasetImpact,
  datasetVersions,
  datasetRollback,
  datasetUpload,
  datasetPreviewUpload,
  datasetValidate,
  datasetAiGenerate,
  messageError,
  messageSuccess,
  messageWarning,
  modalConfirm,
  routerPush,
  routerReplace,
  mockRoute,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  datasetList: vi.fn(),
  datasetGet: vi.fn(),
  datasetCreate: vi.fn(),
  datasetUpdate: vi.fn(),
  datasetDelete: vi.fn(),
  datasetImpact: vi.fn(),
  datasetVersions: vi.fn(),
  datasetRollback: vi.fn(),
  datasetUpload: vi.fn(),
  datasetPreviewUpload: vi.fn(),
  datasetValidate: vi.fn(),
  datasetAiGenerate: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  modalConfirm: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  mockRoute: { path: '/system/datasets', query: {} as Record<string, string | undefined> },
}))

const reactiveRoute = reactive(mockRoute)

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => (key === 'system_pages.dataset.impact_reasons.case_dataset_binding' ? '用例直接绑定' : key),
  }),
}))
const authState = vi.hoisted(() => ({ user: { role: 'admin' } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => authState }))

vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))

vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
  Modal: { confirm: modalConfirm },
}))

vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  datasetApi: {
    list: datasetList,
    get: datasetGet,
    create: datasetCreate,
    update: datasetUpdate,
    delete: datasetDelete,
    getImpact: datasetImpact,
    listVersions: datasetVersions,
    rollback: datasetRollback,
    upload: datasetUpload,
    previewUpload: datasetPreviewUpload,
    validate: datasetValidate,
    aiGenerate: datasetAiGenerate,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { attrs, slots, emit }) => () => h(
    'button',
    { ...attrs, disabled: props.disabled, onClick: () => emit('click') },
    slots.default?.(),
  ),
})

const inputStub = (name: string, tag: 'input' | 'textarea') => defineComponent({
  name,
  props: ['value'],
  emits: ['update:value'],
  setup: (props, { emit }) => () => h(tag, {
    value: props.value,
    onInput: (event: Event) => emit('update:value', (event.target as HTMLInputElement).value),
  }),
})

const drawerStub = defineComponent({
  name: 'ADrawer',
  setup: (_props, { slots }) => () => h('div', { 'data-test': 'dataset-drawer' }, [
    slots.default?.(),
    slots.footer?.(),
  ]),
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

const tableStub = defineComponent({
  name: 'ATable',
  inheritAttrs: false,
  props: ['columns', 'dataSource', 'scroll', 'expandedRowKeys'],
  setup: (props, { attrs, slots }) => () => h(
    'div',
    { ...attrs, 'data-scroll-x': props.scroll?.x ?? '' },
    (props.dataSource || []).map((record: Record<string, unknown>, index: number) => h(
      'div',
      { class: 'dataset-row', key: String(record.id) },
      [
        ...(props.columns || []).map((column: Record<string, unknown>) =>
          h(
            'div',
            { class: `cell-${String(column.key)}` },
            slots.bodyCell?.({ column, record, index }) ?? String(record[String(column.dataIndex)] ?? ''),
          )),
        ...(Array.isArray(props.expandedRowKeys) && props.expandedRowKeys.includes(record.id)
          ? [h('div', { class: 'dataset-expanded-row' }, slots.expandedRowRender?.({ record }))]
          : []),
      ],
    )),
  ),
})

const confirmStub = defineComponent({
  name: 'APopconfirm',
  emits: ['confirm'],
  setup: (_props, { slots, emit }) => () => h(
    'span',
    { 'data-test': 'confirm', onClick: () => emit('confirm') },
    slots.default?.(),
  ),
})

function mountPage() {
  return mount(DatasetLibrary, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACheckbox: passthrough('ACheckbox'),
        ACol: passthrough('ACol'),
        ADrawer: drawerStub,
        ADropdown: dropdownStub,
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: inputStub('AInput', 'input'),
        AInputNumber: passthrough('AInputNumber'),
        AInputSearch: passthrough('AInputSearch'),
        AMenu: passthrough('AMenu'),
        AMenuDivider: passthrough('AMenuDivider'),
        AMenuItem: menuItemStub,
        AModal: passthrough('AModal'),
        APopconfirm: confirmStub,
        ARadio: passthrough('ARadio'),
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARow: passthrough('ARow'),
        ASelect: defineComponent({
          name: 'ASelect',
          inheritAttrs: false,
          props: ['value', 'disabled', 'options'],
          emits: ['update:value', 'change'],
          setup: (props, { attrs, emit }) => () => h('div', { class: 'select-stub' }, [
            h(
              'button',
              {
                ...attrs,
                disabled: props.disabled,
                onClick: () => {
                  const target = (props.options as Array<{ value: number }> | undefined)?.[1]?.value ?? 2
                  emit('update:value', target)
                  emit('change', target)
                },
              },
              'select',
            ),
            h(
              'button',
              {
                'data-test': 'dataset-project-clear-btn',
                onClick: () => {
                  emit('update:value', undefined)
                  emit('change', undefined)
                },
              },
              'clear',
            ),
          ]),
        }),
        ASpace: passthrough('ASpace'),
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
        AStatistic: passthrough('AStatistic'),
        ATable: tableStub,
        ATabPane: passthrough('ATabPane'),
        ATabs: passthrough('ATabs'),
        ATextarea: inputStub('ATextarea', 'textarea'),
        ATag: passthrough('ATag'),
        ATooltip: defineComponent({
          name: 'ATooltip',
          props: ['title'],
          setup: (props, { slots }) => () => h('span', { 'data-tooltip': props.title }, slots.default?.()),
        }),
        AUpload: passthrough('AUpload'),
        FileAddOutlined: true,
        MoreOutlined: true,
        PlusOutlined: true,
        ThunderboltOutlined: true,
      },
    },
  })
}

const PROJECTS = [{ id: 1, name: 'Core', owner_id: 1 }]
const DATASETS = [{
  id: 11,
  project_id: 1,
  name: 'Users',
  description: 'test users',
  format: 'json',
  storage_mode: 'database',
  row_count: 2,
  schema_field_count: 1,
  validation_policy: 'hard',
  updated_at: '2026-08-01T10:00:00Z',
}]

beforeEach(() => {
  vi.clearAllMocks()
  projectList.mockReset()
  datasetList.mockReset()
  reactiveRoute.query = {}
  authState.user = { role: 'admin' }
  projectList.mockResolvedValue(PROJECTS)
  datasetList.mockResolvedValue(DATASETS)
  datasetGet.mockResolvedValue({
    ...DATASETS[0],
    rows: [{ id: 1 }],
    schema_fields: [{ name: 'id', type: 'integer', required: true, default: 0 }],
  })
  datasetCreate.mockResolvedValue({ id: 12 })
  datasetUpdate.mockResolvedValue({})
  datasetDelete.mockResolvedValue({})
  datasetImpact.mockResolvedValue({ dataset_id: 11, cases: [], suites: [], plans: [], total_count: 0 })
  datasetVersions.mockResolvedValue([{ version: 1, created_at: '2026-08-01T10:00:00Z' }])
  datasetRollback.mockResolvedValue({})
  datasetUpload.mockResolvedValue({})
  datasetPreviewUpload.mockResolvedValue({ valid: true, can_upload: true, issues: [], normalized_rows: [] })
  datasetValidate.mockResolvedValue({ valid: true, can_upload: true, issues: [], normalized_rows: [] })
  datasetAiGenerate.mockResolvedValue({
    project_id: 1,
    dataset_id: null,
    rows: [{ username: 'synthetic-1' }],
    schema_fields: [{ name: 'username', type: 'string', required: false, default: null }],
    warnings: [],
  })
})

describe('DatasetLibrary mount', () => {
  it('loads the first project and its datasets on mount', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(datasetList).toHaveBeenCalledWith(1)
    expect(wrapper.findAll('.dataset-row')).toHaveLength(1)
    expect(wrapper.text()).toContain('dataset.title')
  })

  it('validates a new dataset and sends normalized rows and schema fields', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await wrapper.findAll('button').find((button) => button.text().includes('system_pages.dataset.create'))!.trigger('click')
    await wrapper.findAll('button').find((button) => button.text() === 'common.save')!.trigger('click')
    expect(messageWarning).toHaveBeenCalledWith('system_pages.dataset.name_required')

    vm.form.name = 'Orders'
    vm.rowsText = '[{"id": 1}]'
    vm.form.schema_fields = [{ name: 'id', type: 'integer', required: true, defaultText: '0' }]
    await wrapper.findAll('button').find((button) => button.text() === 'common.save')!.trigger('click')

    expect(datasetCreate).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Orders',
      project_id: 1,
      rows: [{ id: 1 }],
      schema_fields: [{ name: 'id', type: 'integer', required: true, default: 0 }],
      validation_policy: 'soft',
      storage_mode: 'database',
    }))
    expect(messageSuccess).toHaveBeenCalledWith('common.saved')
  })

  it('generates synthetic rows in the dataset editor without saving automatically', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openAIDatasetGeneration()
    vm.aiDatasetName = 'AI Users'
    vm.aiDatasetRequirement = '生成不含真实个人信息的测试用户'
    vm.aiDatasetRowCount = 1
    await vm.generateAIDataset()

    expect(datasetAiGenerate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 1,
      requirement: '生成不含真实个人信息的测试用户',
      row_count: 1,
    }))
    expect(vm.editorOpen).toBe(true)
    expect(vm.form.name).toBe('AI Users')
    expect(vm.form.rows).toEqual([{ username: 'synthetic-1' }])
    expect(datasetCreate).not.toHaveBeenCalled()
    expect(messageSuccess).toHaveBeenCalledWith('system_pages.dataset.ai_generate_success')
  })

  it('saves an explicitly selected MinIO storage mode', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openCreate()
    vm.form.name = 'Large Orders'
    vm.form.storage_mode = 'minio'
    vm.rowsText = '[{"id": 1}]'
    await vm.onSave()

    expect(datasetCreate).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Large Orders',
      storage_mode: 'minio',
      rows: [{ id: 1 }],
    }))
  })

  it('uses the selected dataset schema when generating replacement rows', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openAIDatasetGeneration(DATASETS[0])
    await vm.generateAIDataset()

    expect(datasetAiGenerate).toHaveBeenCalledWith(expect.objectContaining({ dataset_id: 11 }))
    expect(datasetGet).toHaveBeenCalledWith(11)
    expect(vm.editing.id).toBe(11)
    expect(vm.form.rows).toEqual([{ username: 'synthetic-1' }])
    await vm.onSave()
    expect(datasetUpdate).toHaveBeenCalledWith(11, expect.objectContaining({
      rows: [{ username: 'synthetic-1' }],
    }))
  })

  it('explains missing project selection and surfaces save failures', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.projectId = null
    vm.openCreate()
    expect(messageWarning).toHaveBeenCalledWith('system_pages.dataset.select_project_before_create')

    vm.projectId = 1
    vm.form.name = 'Orders'
    datasetCreate.mockRejectedValueOnce(new Error('request failed'))
    await vm.onSave()
    expect(messageError).toHaveBeenCalledWith('request failed')
  })

  it('rejects malformed rows, validates data, and confirms an upload', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openCreate()
    vm.form.name = 'Orders'
    vm.rowsText = '{bad json'
    await vm.onSave()
    expect(vm.rowsTextError).toBe('system_pages.dataset.rows_parse_failed')
    expect(datasetCreate).not.toHaveBeenCalled()

    vm.rowsText = '[{"id": 1}]'
    vm.form.schema_fields = []
    await vm.validateCurrentRows()
    expect(datasetValidate).toHaveBeenCalledWith({ schema_fields: [], rows: [{ id: 1 }], preview_limit: 5 })
    expect(vm.validationOpen).toBe(true)

    const file = { name: 'orders.json' } as File
    const result = await vm.onUpload(11, file)
    expect(result).toBe(false)
    expect(datasetPreviewUpload).toHaveBeenCalledWith(11, file)
    await vm.confirmValidationAction()
    expect(datasetUpload).toHaveBeenCalledWith(11, file)
  })

  it('supports edit, version rollback, impact lookup, and deletion', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await vm.openEdit(DATASETS[0])
    expect(datasetGet).toHaveBeenCalledWith(11)
    expect(vm.form.name).toBe('Users')

    await vm.openVersions(DATASETS[0])
    expect(datasetVersions).toHaveBeenCalledWith(11)
    await vm.rollbackVersion(1)
    expect(datasetRollback).toHaveBeenCalledWith(11, 1)

    await vm.openImpact(DATASETS[0])
    expect(datasetImpact).toHaveBeenCalledWith(11)
    modalConfirm.mockImplementationOnce(async ({ onOk }: { onOk?: () => Promise<void> | void }) => {
      await onOk?.()
    })
    await wrapper.find('.dataset-row [data-menu-item="true"]:last-child').trigger('click')
    await flushPromises()
    expect(modalConfirm).toHaveBeenCalledOnce()
    expect(datasetDelete).toHaveBeenCalledWith(11)
    expect(messageSuccess).toHaveBeenCalledWith('common.deleted')
  })

  it('keeps the selected project when opening suite or plan impact targets', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openImpactTarget({ category: 'case', id: 11 })
    vm.openImpactTarget({ category: 'suite', id: 21 })
    vm.openImpactTarget({ category: 'plan', id: 31 })

    expect(routerPush).toHaveBeenNthCalledWith(1, { name: 'case-detail', params: { caseId: '11' }, query: { project_id: '1' } })
    expect(routerPush).toHaveBeenNthCalledWith(2, { name: 'suites', query: { project_id: '1' } })
    expect(routerPush).toHaveBeenNthCalledWith(3, { name: 'plans', query: { project_id: '1' } })
    wrapper.unmount()
  })

  it('disables write actions when user only has project viewer role', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValueOnce([{ id: 1, name: 'Core', owner_id: 1, current_user_role: 'viewer' }])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.canModify).toBe(false)

    const createBtn = wrapper.findAll('button').find((button) => button.text().includes('dataset.create'))!
    const editBtn = wrapper.findAll('button').find((button) => button.text() === 'common.edit')!
    const generateBtn = wrapper.findAll('button').find((button) => button.text().includes('system_pages.dataset.ai_generate') && !button.attributes('data-menu-item'))!
    const aiDataMenuItem = wrapper.findAll('button[data-menu-item="true"]').find((button) => button.text().includes('system_pages.dataset.ai_generate_data'))!
    const uploadMenuItem = wrapper.findAll('button[data-menu-item="true"]').find((button) => button.text().includes('system_pages.dataset.upload'))!
    const impactMenuItem = wrapper.findAll('button[data-menu-item="true"]').find((button) => button.text().includes('system_pages.dataset.impact'))!
    const versionsMenuItem = wrapper.findAll('button[data-menu-item="true"]').find((button) => button.text().includes('system_pages.dataset.versions'))!
    const deleteBtn = wrapper.findAll('button[data-menu-item="true"]').find((button) => button.text() === 'common.delete')!
    expect(createBtn.attributes('disabled')).toBeDefined()
    expect(editBtn.attributes('disabled')).toBeDefined()
    expect(generateBtn.attributes('disabled')).toBeDefined()
    expect(aiDataMenuItem.attributes('disabled')).toBeDefined()
    expect(uploadMenuItem.attributes('disabled')).toBeDefined()
    expect(impactMenuItem.attributes('disabled')).toBeUndefined()
    expect(versionsMenuItem.attributes('disabled')).toBeUndefined()
    expect(deleteBtn.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('compacts table columns, localizes timestamps, and keeps full name tooltips', async () => {
    const longName = 'Web 示例数据 — 超长数据集名称用于验证文本省略与完整名称悬浮提示'
    datasetList.mockResolvedValueOnce([{
      ...DATASETS[0],
      name: longName,
      format: 'csv',
      storage_mode: 'minio',
      row_count: 42,
      schema_field_count: 6,
    }])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    const { formatLocalDateTime } = await import('@/utils/dateTime')
    const expectedFullTime = formatLocalDateTime(DATASETS[0].updated_at)

    expect(vm.columns.map((c: any) => c.key)).toEqual([
      'id',
      'name',
      'format_storage',
      'validation_policy',
      'row_schema',
      'updated_at',
      'actions',
    ])
    expect(wrapper.find('[data-test="dataset-table"]').attributes('data-scroll-x')).toBe('1000')
    expect(wrapper.find('.dataset-name-text').text()).toBe(longName)
    expect(wrapper.find('.dataset-name-text').attributes('title')).toBe(longName)
    expect(wrapper.find('.cell-format_storage').text()).toContain('CSV')
    expect(wrapper.find('.cell-format_storage').text()).toContain('system_pages.dataset.storage_minio')
    expect(wrapper.find('.cell-row_schema').text()).toBe('42 行 · 6 字段')
    expect(wrapper.find('.dataset-time').text()).toBe(expectedFullTime.slice(5, 16))
    expect(wrapper.find('.dataset-time').attributes('title')).toBe(expectedFullTime)

    await wrapper.find('.dataset-row .cell-actions button').trigger('click')
    await flushPromises()
    expect(datasetGet).toHaveBeenCalledWith(11)
    expect(vm.editorOpen).toBe(true)

    const menuItems = wrapper.findAll('.dataset-row button[data-menu-item="true"]')
    await menuItems.find((item) => item.text().includes('system_pages.dataset.impact'))!.trigger('click')
    await flushPromises()
    expect(datasetImpact).toHaveBeenCalledWith(11)
    expect(vm.impactOpen).toBe(true)

    await menuItems.find((item) => item.text().includes('system_pages.dataset.versions'))!.trigger('click')
    await flushPromises()
    expect(datasetVersions).toHaveBeenCalledWith(11)
    expect(vm.versionOpen).toBe(true)
  })

  it('syncs route.query.project_id on initial load, selector change, and external route updates', async () => {
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'Core', owner_id: 1 },
      { id: 2, name: 'Mobile', owner_id: 1 },
    ])
    const wrapper = mountPage()
    await flushPromises()

    expect(routerReplace).toHaveBeenCalledWith({
      path: '/system/datasets',
      query: { project_id: '1' },
    })

    const selectBtn = wrapper.find('[data-test="dataset-project-select"]')
    expect(selectBtn.attributes('aria-label')).toBe('system_pages.dataset.select_project')
    await selectBtn.trigger('click')
    await flushPromises()

    expect(datasetList).toHaveBeenLastCalledWith(2)
    expect(routerReplace).toHaveBeenLastCalledWith({
      path: '/system/datasets',
      query: { project_id: '2' },
    })

    routerReplace.mockClear()
    reactiveRoute.query = { project_id: '1' }
    await flushPromises()
    expect(datasetList).toHaveBeenLastCalledWith(1)
    expect(routerReplace).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('discards stale loadList responses and resets transient state on project switch', async () => {
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'Core', owner_id: 1 },
      { id: 2, name: 'Mobile', owner_id: 1 },
    ])

    let resolveProj1Refresh!: (val: typeof DATASETS) => void
    let resolveProj2!: (val: typeof DATASETS) => void
    datasetList
      .mockResolvedValueOnce(DATASETS)
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveProj1Refresh = resolve
      }))
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveProj2 = resolve
      }))

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.keyword = 'Users'
    vm.editorOpen = true
    vm.editing = { id: 11 }
    vm.pendingUpload = { id: 11, file: { name: 'a.json' } }
    vm.loadError = 'old error'

    await wrapper.find('[data-test="dataset-refresh-btn"]').trigger('click')
    reactiveRoute.query = { project_id: '2' }
    await nextTick()

    expect(vm.keyword).toBe('')
    expect(vm.editorOpen).toBe(false)
    expect(vm.editing).toBeNull()
    expect(vm.pendingUpload).toBeNull()
    expect(vm.loadError).toBeNull()

    resolveProj2([{ ...DATASETS[0], id: 22, project_id: 2, name: 'MobileUsers' }])
    await flushPromises()
    expect(wrapper.find('.dataset-name-text').text()).toBe('MobileUsers')

    resolveProj1Refresh([{ ...DATASETS[0], id: 99, project_id: 1, name: 'StaleCoreUsers' }])
    await flushPromises()
    expect(wrapper.findAll('.dataset-row')).toHaveLength(1)
    expect(wrapper.find('.dataset-name-text').text()).toBe('MobileUsers')
    wrapper.unmount()
  })

  it('renders standalone unselected-project state without double empty state and disables scroll.x when empty', async () => {
    const wrapper = mountPage()
    await flushPromises()

    await wrapper.find('[data-test="dataset-project-clear-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="dataset-unselected-project"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="dataset-summary-row"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="dataset-table"]').exists()).toBe(false)

    datasetList.mockResolvedValueOnce([])
    await wrapper.find('[data-test="dataset-select-first-project-btn"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="dataset-unselected-project"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="dataset-table"]').attributes('data-scroll-x')).toBe('')
    wrapper.unmount()
  })

  it('shows explicit loadError state with Retry button and recovers on retry', async () => {
    datasetList.mockRejectedValueOnce(new Error('datasets fetch failed'))
    const wrapper = mountPage()
    await flushPromises()

    expect(messageError).toHaveBeenCalledWith('datasets fetch failed')
    expect(wrapper.find('[data-test="dataset-error-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="dataset-summary-row"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="dataset-table"]').exists()).toBe(false)
    const retryBtn = wrapper.find('[data-test="dataset-retry-btn"]')
    expect(retryBtn.text()).toBe('重试')

    datasetList.mockResolvedValueOnce(DATASETS)
    await retryBtn.trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="dataset-error-state"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="dataset-table"]').exists()).toBe(true)
    expect(wrapper.find('.dataset-name-text').text()).toBe('Users')
    wrapper.unmount()
  })

  it('distinguishes AI generate cases vs AI generate data and loads schema/versions/impact in expandable row', async () => {
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'Core', owner_id: 1 },
      { id: 2, name: 'Mobile', owner_id: 1 },
    ])
    datasetVersions.mockResolvedValue([{ id: 1, version: 2, change_type: 'update', row_count: 2, created_at: '2026-08-01T10:00:00Z' }])
    datasetImpact.mockResolvedValue({ dataset_id: 11, cases: [{ id: 5, name: 'Login', reason: 'case_dataset_binding' }], suites: [], plans: [], total_count: 1 })

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const aiDataBtn = wrapper.find('[data-test="dataset-ai-data-btn"]')
    const aiCasesBtn = wrapper.find('[data-test="dataset-ai-cases-btn"]')
    expect(aiDataBtn.text()).toContain('system_pages.dataset.ai_generate_data')
    expect(aiCasesBtn.text()).toContain('system_pages.dataset.ai_generate')
    const tooltips = wrapper.findAll('[data-tooltip]').map((n) => n.attributes('data-tooltip'))
    expect(tooltips).toContain('system_pages.dataset.ai_generate_data_tooltip')
    expect(tooltips).toContain('system_pages.dataset.ai_generate_cases_tooltip')

    vm.onExpandDatasetRow(true, DATASETS[0])
    await flushPromises()
    expect(datasetGet).toHaveBeenCalledWith(11)
    expect(datasetVersions).toHaveBeenCalledWith(11)
    expect(datasetImpact).toHaveBeenCalledWith(11)
    const expandedPanel = wrapper.find('[data-test="dataset-expand-11"]')
    expect(expandedPanel.exists()).toBe(true)
    expect(expandedPanel.text()).toContain('id')
    expect(expandedPanel.text()).toContain('v2')
    expect(expandedPanel.text()).toContain('system_pages.dataset.impact_found')

    await wrapper.find('[data-test="dataset-project-select"]').trigger('click')
    await flushPromises()
    expect(vm.expandedRowKeys).toEqual([])
    wrapper.unmount()
  })

  it('uses per-dataset seq for concurrent row expansions, fixes impactReasonLabel key, and guards generateAIDataset/confirmValidationAction on project switch', async () => {
    projectList.mockResolvedValueOnce([
      { id: 1, name: 'Core', owner_id: 1 },
      { id: 2, name: 'Mobile', owner_id: 1 },
    ])
    datasetList.mockResolvedValue([
      DATASETS[0],
      { ...DATASETS[0], id: 22, name: 'Orders' },
    ])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    let resolveGet11!: (val: unknown) => void
    let resolveGet22!: (val: unknown) => void
    datasetGet
      .mockImplementationOnce(() => new Promise((r) => { resolveGet11 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveGet22 = r }))
    const p11 = vm.loadExpandedDetail(11)
    const p22 = vm.loadExpandedDetail(22)
    resolveGet22({ ...DATASETS[0], id: 22, rows: [], schema_fields: [{ name: 'order_id', type: 'string', required: true }] })
    await p22
    resolveGet11({ ...DATASETS[0], id: 11, rows: [], schema_fields: [{ name: 'user_id', type: 'integer', required: true }] })
    await p11
    expect(vm.expandedRowState[11].detail.schema_fields[0].name).toBe('user_id')
    expect(vm.expandedRowState[22].detail.schema_fields[0].name).toBe('order_id')

    expect(vm.impactReasonLabel('case_dataset_binding')).toBe('用例直接绑定')
    expect(vm.impactReasonLabel('unknown_reason')).toBe('unknown_reason')

    let resolveAi!: (val: unknown) => void
    datasetAiGenerate.mockImplementationOnce(() => new Promise((r) => { resolveAi = r }))
    vm.openAIDatasetGeneration()
    vm.aiDatasetName = 'Stale AI'
    const aiPromise = vm.generateAIDataset()
    await vm.switchProject(2, false)
    resolveAi({ project_id: 1, dataset_id: null, rows: [{ a: 1 }], schema_fields: [], warnings: [] })
    await aiPromise
    expect(vm.editorOpen).toBe(false)

    let resolveUpload!: (val: unknown) => void
    datasetUpload.mockImplementationOnce(() => new Promise((r) => { resolveUpload = r }))
    vm.pendingUpload = { id: 11, file: new File(['{}'], 'u.json') }
    vm.validationOpen = true
    const uploadPromise = vm.confirmValidationAction()
    await vm.switchProject(1, false)
    resolveUpload({})
    await uploadPromise
    expect(messageSuccess).not.toHaveBeenCalledWith('system_pages.dataset.upload_success')
    wrapper.unmount()
  })
})
