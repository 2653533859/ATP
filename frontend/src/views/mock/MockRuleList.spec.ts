import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import MockRuleList from './MockRuleList.vue'

const {
  projectList,
  ruleList,
  ruleCreate,
  ruleUpdate,
  ruleDelete,
  ruleLogs,
  ruleExport,
  ruleImport,
  ruleAiGenerate,
  ruleSnapshots,
  ruleRollback,
  rulePromoteSample,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  ruleList: vi.fn(),
  ruleCreate: vi.fn(),
  ruleUpdate: vi.fn(),
  ruleDelete: vi.fn(),
  ruleLogs: vi.fn(),
  ruleExport: vi.fn(),
  ruleImport: vi.fn(),
  ruleAiGenerate: vi.fn(),
  ruleSnapshots: vi.fn(),
  ruleRollback: vi.fn(),
  rulePromoteSample: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string, params?: Record<string, unknown>) => params ? `${key}:${JSON.stringify(params)}` : key }),
}))
const authState = vi.hoisted(() => ({ user: { role: 'admin' } }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => authState }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
}))
vi.mock('@/api/http', () => ({ getBackendOrigin: () => 'http://backend' }))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  mockRuleApi: {
    list: ruleList,
    create: ruleCreate,
    update: ruleUpdate,
    delete: ruleDelete,
    logs: ruleLogs,
    exportRules: ruleExport,
    importRules: ruleImport,
    aiGenerate: ruleAiGenerate,
    listSnapshots: ruleSnapshots,
    rollback: ruleRollback,
    promoteSample: rulePromoteSample,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource'],
  setup: (props, { slots }) => () => h(
    'div',
    { 'data-test': 'rule-table' },
    (props.dataSource || []).map((record: Record<string, unknown>) => h(
      'div',
      { class: 'rule-row', key: String(record.id) },
      slots.bodyCell?.({ column: { key: 'action' }, record }),
    )),
  ),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  props: { disabled: Boolean },
  setup: (_props, { slots }) => () => h('div', { class: 'dropdown-stub' }, [slots.default?.(), slots.overlay?.()]),
})

const menuStub = defineComponent({
  name: 'AMenu',
  emits: ['click'],
  setup: (_props, { slots, emit }) => () => h('div', {
    class: 'menu-stub',
    onClick: (event: Event) => {
      const target = (event.target as HTMLElement | null)?.closest('[data-menu-key]')
      const key = target?.getAttribute('data-menu-key')
      if (key) emit('click', { key })
    },
  }, slots.default?.()),
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  props: { disabled: Boolean },
  setup: (props, { slots, attrs }) => () => h('button', {
    type: 'button',
    disabled: props.disabled,
    'data-menu-key': attrs['data-test'] === 'mock-import-menu-item' ? 'import' : attrs['data-test'] === 'mock-export-menu-item' ? 'export' : undefined,
    'data-test': attrs['data-test'],
  }, slots.default?.()),
})

function mountPage() {
  return mount(MockRuleList, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADivider: passthrough('ADivider'),
        ADrawer: passthrough('ADrawer'),
        ADropdown: dropdownStub,
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        AMenu: menuStub,
        AMenuItem: menuItemStub,
        AModal: passthrough('AModal'),
        APopconfirm: passthrough('APopconfirm'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        ASwitch: passthrough('ASwitch'),
        ATable: tableStub,
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        AUpload: passthrough('AUpload'),
        CheckOutlined: true,
        CopyOutlined: true,
        DownOutlined: true,
        PlusOutlined: true,
        UnorderedListOutlined: true,
        ThunderboltOutlined: true,
      },
    },
  })
}

const PROJECTS = [{ id: 7, name: 'Core' }]
const RULE = {
  id: 8,
  project_id: 7,
  name: 'Users',
  method: 'GET',
  path: '/api/users',
  status_code: 200,
  delay_ms: 0,
  is_enabled: true,
  render_template: false,
  record_requests: true,
  response_headers: { 'Content-Type': 'application/json' },
  response_body: '{"ok":true}',
  match_conditions: { query: { scene: 'ok' }, headers: {}, body: {} },
  recorded_samples: [{ path: '/api/users' }],
}

beforeEach(() => {
  vi.clearAllMocks()
  authState.user = { role: 'admin' }
  projectList.mockResolvedValue(PROJECTS)
  ruleList.mockResolvedValue([RULE])
  ruleCreate.mockResolvedValue({ id: 9 })
  ruleUpdate.mockResolvedValue({})
  ruleDelete.mockResolvedValue({})
  ruleLogs.mockResolvedValue([{ timestamp: '2026-08-01T10:00:00Z', method: 'GET', path: '/api/users', matched: true }])
  ruleExport.mockResolvedValue({ project_id: 7, rules: [RULE] })
  ruleImport.mockResolvedValue([RULE])
  ruleAiGenerate.mockResolvedValue({
    project_id: 7,
    rules: [{
      name: 'Generated users',
      method: 'GET',
      path: '/api/users/generated',
      status_code: 200,
      response_headers: { 'Content-Type': 'application/json' },
      response_body: '{"ok":true}',
      match_conditions: { query: {}, headers: {}, body: {} },
      delay_ms: 0,
      is_enabled: true,
      render_template: false,
      record_requests: false,
    }],
    warnings: [],
  })
})

describe('MockRuleList mount', () => {
  it('loads projects and rules for the selected project', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 7
    await vm.loadRules()

    expect(projectList).toHaveBeenCalledOnce()
    expect(ruleList).toHaveBeenCalledWith({ project_id: 7 })
    expect(wrapper.findAll('.rule-row')).toHaveLength(1)
    expect(vm.mockBaseUrl).toBe('http://backend/mock/7')
  })

  it('normalizes paths and JSON conditions when creating a rule', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 7
    vm.openCreate()
    vm.form.name = 'Orders'
    vm.form.path = 'api/orders'
    vm.form.response_body = '{"ok":true}'
    vm.headersText = '{"Content-Type":"application/json"}'
    vm.queryConditionsText = '{"scene":"success"}'
    vm.headerConditionsText = '{}'
    vm.bodyConditionsText = '{}'

    await vm.handleSave()
    expect(ruleCreate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 7,
      path: '/api/orders',
      response_headers: { 'Content-Type': 'application/json' },
      match_conditions: { query: { scene: 'success' }, headers: {}, body: {} },
    }))
  })

  it('rejects invalid JSON, supports edit/copy, and imports rules', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 7
    vm.openCreate()
    vm.form.name = 'Broken'
    vm.form.path = '/broken'
    vm.headersText = '{bad json'
    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalled()
    expect(ruleCreate).not.toHaveBeenCalled()

    vm.openEdit(RULE)
    expect(vm.isEdit).toBe(true)
    expect(vm.currentSamples).toHaveLength(1)
    vm.handleCopy(RULE)
    expect(vm.isEdit).toBe(false)
    expect(vm.form.name).toContain('mock.copy_name')
    expect(vm.currentSamples).toEqual([])

    await vm.beforeImportRules({ text: async () => JSON.stringify({ rules: [RULE] }) } as File)
    expect(ruleImport).toHaveBeenCalledWith({ project_id: 7, rules: [RULE] })
    expect(messageSuccess).toHaveBeenCalledWith('mock.msg.import_success')
  })

  it('loads logs, exports rules, and deletes a rule', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 7
    await wrapper.vm.$nextTick()
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    await vm.openLogs()
    expect(ruleLogs).toHaveBeenCalledWith(7)
    await wrapper.find('[data-test="mock-export-menu-item"]').trigger('click')
    expect(ruleExport).toHaveBeenCalledWith(7)
    expect(messageSuccess).toHaveBeenCalledWith('mock.msg.export_success')
    await vm.handleDelete(8)
    expect(ruleDelete).toHaveBeenCalledWith(8)
    expect(messageSuccess).toHaveBeenCalledWith('mock.msg.delete_success')

    createObjectURL.mockRestore()
    revokeObjectURL.mockRestore()
    anchorClick.mockRestore()
  })

  it('generates Mock drafts for review and saves them only after confirmation', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.projectId = 7
    vm.selectedRuleIds = [8]

    vm.openAIMockGeneration()
    expect(vm.aiMockGenerateOpen).toBe(true)
    await vm.generateAIMockRules()

    expect(ruleAiGenerate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 7,
      rule_ids: [8],
      rule_count: 1,
    }))
    expect(vm.aiMockPreviewOpen).toBe(true)
    expect(ruleCreate).not.toHaveBeenCalled()

    await vm.saveAIMockRules()
    expect(ruleCreate).toHaveBeenCalledWith(expect.objectContaining({
      project_id: 7,
      name: 'Generated users',
      path: '/api/users/generated',
    }))
    expect(vm.aiMockPreviewOpen).toBe(false)
  })

  it('disables write actions when user only has project viewer role', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValueOnce([{ id: 7, name: 'Core', current_user_role: 'viewer' }])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.canModify).toBe(false)

    const createBtn = wrapper.findAll('button').find((button) => button.text().includes('mock.add_rule'))!
    const editBtn = wrapper.findAll('button').find((button) => button.text() === 'common.edit')!
    const deleteBtn = wrapper.findAll('button').find((button) => button.text() === 'common.delete')!
    expect(createBtn.attributes('disabled')).toBeDefined()
    expect(editBtn.attributes('disabled')).toBeDefined()
    expect(deleteBtn.attributes('disabled')).toBeDefined()
  })

  it('lists snapshots, rolls back a snapshot, and promotes a recorded sample', async () => {
    ruleSnapshots.mockResolvedValue({
      items: [{ id: 55, rule_id: 8, version: 1, snapshot_data: { method: 'GET', path: '/api/u', status_code: 200 }, note: 'init', changed_by: 1, created_at: '2026-11-26T00:00:00Z' }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    ruleRollback.mockResolvedValue({ id: 8 })
    rulePromoteSample.mockResolvedValue({ id: 9 })

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.openSnapshots({ id: 8, name: 'Mock A' })
    expect(ruleSnapshots).toHaveBeenCalledWith(8)
    expect(vm.snapshots).toHaveLength(1)

    await vm.handleRollbackSnapshot(55)
    expect(ruleRollback).toHaveBeenCalledWith(8, 55)

    vm.openSamples({ id: 8, name: 'Mock A', recorded_samples: [{ request: { query: {} }, response: { status_code: 200 } }] })
    await vm.handlePromoteSample(0)
    expect(rulePromoteSample).toHaveBeenCalledWith(8, { sample_index: 0, enable: true })
  })

  it('copies the Mock endpoint URL with one click and shows visual feedback', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="mock-base-url"]').text()).toBe('http://backend/mock/7')
    const copyBtn = wrapper.find('[data-test="copy-mock-url-btn"]')
    await copyBtn.trigger('click')
    await flushPromises()

    expect(writeText).toHaveBeenCalledWith('http://backend/mock/7')
    expect(copyBtn.classes()).toContain('is-copied')
    expect(copyBtn.text()).toContain('已复制')
    expect(messageSuccess).toHaveBeenCalledWith('已复制 Mock 服务地址')
    wrapper.unmount()
  })

  it('merges import and export in one dropdown menu and enforces viewer permissions', async () => {
    authState.user = { role: 'tester' }
    projectList.mockResolvedValueOnce([{ id: 7, name: 'Core', current_user_role: 'viewer' }])
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="mock-io-menu-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="mock-import-menu-item"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="mock-export-menu-item"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('guards openSnapshots and loadRules against stale async responses and prevents AI batch retry duplicates', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // 1. openSnapshots clears stale snapshots and discards out-of-order response
    let resolveFirstSnap!: (val: unknown) => void
    let resolveSecondSnap!: (val: unknown) => void
    ruleSnapshots
      .mockImplementationOnce(() => new Promise((r) => { resolveFirstSnap = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveSecondSnap = r }))

    vm.snapshots = [{ id: 1, rule_id: 99, version: 1, snapshot_data: {}, created_at: '' }]
    const p1 = vm.openSnapshots({ id: 8, name: 'Rule 8' })
    expect(vm.snapshots).toEqual([])
    const p2 = vm.openSnapshots({ id: 9, name: 'Rule 9' })
    resolveSecondSnap({ items: [{ id: 20, rule_id: 9, version: 2, snapshot_data: {}, created_at: '' }] })
    await p2
    resolveFirstSnap({ items: [{ id: 10, rule_id: 8, version: 1, snapshot_data: {}, created_at: '' }] })
    await p1
    expect(vm.snapshotsRule.id).toBe(9)
    expect(vm.snapshots.map((s: { id: number }) => s.id)).toEqual([20])

    // 2. loadRules discards stale responses
    let resolveFirstRules!: (val: unknown) => void
    let resolveSecondRules!: (val: unknown) => void
    ruleList
      .mockImplementationOnce(() => new Promise((r) => { resolveFirstRules = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveSecondRules = r }))

    const r1 = vm.loadRules()
    const r2 = vm.loadRules()
    resolveSecondRules([{ ...RULE, id: 22, name: 'Newer' }])
    await r2
    resolveFirstRules([{ ...RULE, id: 11, name: 'Stale' }])
    await r1
    expect(vm.rules.map((r: { id: number }) => r.id)).toEqual([22])

    // 3. saveAIMockRules removes already-created rules from preview on partial failure
    vm.aiMockPreviewOpen = true
    vm.aiMockPreviewText = JSON.stringify([
      { name: 'Rule A', method: 'GET', path: '/a' },
      { name: 'Rule B', method: 'POST', path: '/b' },
    ])
    ruleCreate
      .mockResolvedValueOnce({ id: 101 })
      .mockRejectedValueOnce(new Error('duplicate path'))
    ruleList.mockResolvedValueOnce([{ ...RULE, id: 101, name: 'Rule A' }])
    await vm.saveAIMockRules()
    await flushPromises()

    expect(messageError).toHaveBeenCalled()
    expect(vm.aiMockPreviewOpen).toBe(true)
    const remaining = JSON.parse(vm.aiMockPreviewText)
    expect(remaining).toHaveLength(1)
    expect(remaining[0].name).toBe('Rule B')

    ruleCreate.mockResolvedValueOnce({ id: 102 })
    await vm.saveAIMockRules()
    expect(ruleCreate).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Rule B', path: '/b' }))
    wrapper.unmount()
  })

  it('adds separation classes and wider spacing between delay and action columns', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      columns: Array<{ key?: string; width?: number; className?: string }>
    }
    const delayCol = vm.columns.find((col) => col.key === 'delay_ms')
    const actionCol = vm.columns.find((col) => col.key === 'action')
    expect(delayCol?.width).toBeGreaterThanOrEqual(100)
    expect(delayCol?.className).toBe('mock-delay-col')
    expect(actionCol?.className).toBe('mock-action-col')
    wrapper.unmount()
  })
})
