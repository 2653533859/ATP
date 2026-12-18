import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ApiContractAssetsView from './ApiContractAssetsView.vue'

const {
  projectList,
  assetList,
  assetCreate,
  assetUpdate,
  assetDelete,
  compareAssets,
  previewImpact,
  routerPush,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  assetList: vi.fn(),
  assetCreate: vi.fn(),
  assetUpdate: vi.fn(),
  assetDelete: vi.fn(),
  compareAssets: vi.fn(),
  previewImpact: vi.fn(),
  routerPush: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
const authState = vi.hoisted(() => ({ user: { role: 'admin' } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => authState }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: routerPush }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  apiContractAssetApi: {
    list: assetList,
    create: assetCreate,
    update: assetUpdate,
    delete: assetDelete,
  },
  apiContractApi: { compareAssets, previewImpact },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h('button', {
    disabled: props.disabled,
    onClick: () => emit('click'),
  }, slots.default?.()),
})

const drawerStub = defineComponent({
  name: 'ADrawer',
  setup: (_props, { slots }) => () => h('div', { 'data-test': 'contract-drawer' }, [slots.default?.(), slots.footer?.()]),
})

const cardStub = defineComponent({
  name: 'ACard',
  setup: (_props, { slots }) => () => h('div', { class: 'card-stub' }, [slots.title?.(), slots.default?.()]),
})

const radioGroupStub = defineComponent({
  name: 'ARadioGroup',
  props: { value: String },
  emits: ['update:value'],
  setup: (_props, { slots }) => () => h('div', { class: 'ant-radio-group' }, slots.default?.()),
})

function mountPage() {
  return mount(ApiContractAssetsView, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: cardStub,
        ACol: passthrough('ACol'),
        ACollapse: passthrough('ACollapse'),
        ACollapsePanel: passthrough('ACollapsePanel'),
        ADrawer: drawerStub,
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        APopconfirm: passthrough('APopconfirm'),
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: radioGroupStub,
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASpace: passthrough('ASpace'),
        ATable: passthrough('ATable'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
      },
    },
  })
}

const PROJECTS = [{ id: 1, name: 'Core', owner_id: 1 }]
const ASSETS = [
  {
    id: 11,
    project_id: 1,
    name: 'Orders Provider',
    role: 'provider',
    format: 'openapi',
    description: 'provider contract',
    definition: { openapi: '3.0.0', paths: {} },
    version: 1,
    owner_id: 1,
    created_at: '2026-08-01T10:00:00Z',
    updated_at: '2026-08-01T10:00:00Z',
  },
  {
    id: 12,
    project_id: 1,
    name: 'Orders Consumer',
    role: 'consumer',
    format: 'openapi',
    description: 'consumer contract',
    definition: { openapi: '3.0.0', paths: { '/orders': { get: {} } } },
    version: 2,
    owner_id: 1,
    created_at: '2026-08-02T10:00:00Z',
    updated_at: '2026-08-02T10:00:00Z',
  },
]

beforeEach(() => {
  vi.clearAllMocks()
  authState.user = { role: 'admin' }
  projectList.mockResolvedValue(PROJECTS)
  assetList.mockResolvedValue(ASSETS)
  assetCreate.mockResolvedValue(ASSETS[0])
  assetUpdate.mockResolvedValue(ASSETS[0])
  assetDelete.mockResolvedValue(undefined)
  compareAssets.mockResolvedValue({ compatible: false, breaking_changes: [{ severity: 'breaking', location: '$.id', message: 'removed' }], warnings: [], summary: '1 breaking change' })
  previewImpact.mockResolvedValue({
    diffs: [{ endpoint: 'GET /orders', change_type: 'modification', case_id: 5, case_name: 'Orders', details: ['新增必填参数'] }],
    scenario_impacts: [{ scenario_id: 9, scenario_name: '下单', step_index: 1, step_name: '查询订单', endpoint: 'GET /orders', source_case_id: 5, review_reason: '需人工确认' }],
  })
})

describe('ApiContractAssetsView', () => {
  it('previews specification impact and opens the affected scenario step', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.currentAssetId = 12
    await vm.previewImpact()
    expect(previewImpact).toHaveBeenCalledWith(1, ASSETS[1].definition, ASSETS[0].definition)
    expect(vm.impactPreview.scenario_impacts).toHaveLength(1)
    vm.openScenario(9, 1)
    expect(routerPush).toHaveBeenCalledWith({
      name: 'api-workbench',
      query: { project_id: '1', scenario_id: '9', step_index: '1' },
    })
  })

  it('loads project-scoped assets and derives role/version summaries', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(projectList).toHaveBeenCalledOnce()
    expect(assetList).toHaveBeenCalledWith(1)
    expect(vm.providerCount).toBe(1)
    expect(vm.consumerCount).toBe(1)
    expect(vm.latestVersion).toBe(2)
  })

  it('validates JSON and creates a contract asset', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openCreate()
    vm.form.name = ''
    await vm.saveAsset()
    expect(messageWarning).toHaveBeenCalledWith('api_contract_assets.name_required')

    vm.form.name = 'Payments Provider'
    vm.form.role = 'provider'
    vm.form.format = 'openapi'
    vm.form.definitionText = '{bad json'
    await vm.saveAsset()
    expect(assetCreate).not.toHaveBeenCalled()
    expect(vm.definitionError).toBe('api_contract_assets.definition_invalid')

    vm.form.definitionText = '{"openapi":"3.0.0","paths":{}}'
    await vm.saveAsset()
    expect(assetCreate).toHaveBeenCalledWith(1, expect.objectContaining({
      name: 'Payments Provider',
      role: 'provider',
      format: 'openapi',
      definition: { openapi: '3.0.0', paths: {} },
    }))
    expect(messageSuccess).toHaveBeenCalledWith('api_contract_assets.saved')
  })

  it('compares selected assets and keeps the breaking result visible', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.baselineAssetId = 11
    vm.currentAssetId = 12
    await vm.compareAssets()

    expect(compareAssets).toHaveBeenCalledWith(1, 11, 12)
    expect(vm.comparison.compatible).toBe(false)
    expect(vm.comparison.breaking_changes).toHaveLength(1)
  })

  it('disables create button when user only has project viewer role', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValueOnce([{ id: 1, name: 'Core', owner_id: 1, current_user_role: 'viewer' }])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.canModify).toBe(false)

    const createBtn = wrapper.findAll('button').find((button) => button.text().includes('api_contract_assets.new_asset'))!
    expect(createBtn.attributes('disabled')).toBeDefined()
  })

  it('renders horizontal role filters and stacked-ready comparison workspace while keeping 2-version selection', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const filterGroup = wrapper.find('[data-test="contract-role-filter"]')
    expect(filterGroup.exists()).toBe(true)
    expect(filterGroup.classes()).toContain('role-filter-group')

    expect(vm.filteredAssets).toHaveLength(2)
    vm.roleFilter = 'provider'
    await flushPromises()
    expect(vm.filteredAssets).toHaveLength(1)
    expect(vm.filteredAssets[0].role).toBe('provider')

    vm.roleFilter = 'consumer'
    await flushPromises()
    expect(vm.filteredAssets).toHaveLength(1)
    expect(vm.filteredAssets[0].role).toBe('consumer')

    expect(wrapper.find('[data-test="contract-workspace-grid"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="contract-compare-pane"]').exists()).toBe(true)
    expect(vm.baselineAssetId).toBe(11)
    expect(vm.currentAssetId).toBe(12)

    await vm.compareAssets()
    expect(compareAssets).toHaveBeenCalledWith(1, 11, 12)
    expect(vm.comparison.summary).toBe('1 breaking change')
    wrapper.unmount()
  })

  it('discards stale loadAssets, compareAssets, and previewImpact responses on concurrent changes', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // 1. loadAssets discards stale response when project switches
    let resolveLoad1!: (val: unknown) => void
    let resolveLoad2!: (val: unknown) => void
    assetList
      .mockImplementationOnce(() => new Promise((r) => { resolveLoad1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveLoad2 = r }))

    vm.projectId = 1
    const pLoad1 = vm.loadAssets()
    vm.projectId = 2
    const pLoad2 = vm.loadAssets()
    resolveLoad2([{ ...ASSETS[1], id: 22, project_id: 2 }])
    await pLoad2
    resolveLoad1([{ ...ASSETS[0], id: 11, project_id: 1 }])
    await pLoad1
    expect(vm.assets.map((a: { id: number }) => a.id)).toEqual([22])

    // 2. compareAssets & previewImpact discard stale responses if selection changes
    vm.assets = ASSETS
    vm.projectId = 1
    vm.baselineAssetId = 11
    vm.currentAssetId = 12
    let resolveCompare!: (val: unknown) => void
    let resolveImpact!: (val: unknown) => void
    compareAssets.mockImplementationOnce(() => new Promise((r) => { resolveCompare = r }))
    previewImpact.mockImplementationOnce(() => new Promise((r) => { resolveImpact = r }))

    const pCompare = vm.compareAssets()
    const pImpact = vm.previewImpact()
    vm.currentAssetId = 11
    await flushPromises()

    resolveCompare({ compatible: true, breaking_changes: [], warnings: [], summary: 'stale' })
    resolveImpact({ diffs: [], scenario_impacts: [] })
    await pCompare
    await pImpact

    expect(vm.comparison).toBeNull()
    expect(vm.impactPreview).toBeNull()
    wrapper.unmount()
  })
})
