import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CaseFormDrawer from './CaseFormDrawer.vue'

const { caseGet, caseUpdate, caseCreate, datasetList, datasetVersions, projectList, schemaList, projectGetModules } = vi.hoisted(() => ({
  caseGet: vi.fn(),
  caseUpdate: vi.fn().mockResolvedValue({ id: 55 }),
  caseCreate: vi.fn().mockResolvedValue({ id: 56 }),
  datasetVersions: vi.fn().mockResolvedValue([]),
  datasetList: vi.fn().mockResolvedValue([]),
  projectList: vi.fn().mockResolvedValue([]),
  schemaList: vi.fn().mockResolvedValue([]),
  projectGetModules: vi.fn().mockResolvedValue([]),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  PlusOutlined: () => null,
  MinusCircleOutlined: () => null,
  FormatPainterOutlined: () => null,
  ThunderboltOutlined: () => null,
  ReloadOutlined: () => null,
  ApiOutlined: () => null,
  DownOutlined: () => null,
}))
vi.mock('@/api', () => ({
  caseApi: {
    get: caseGet,
    create: caseCreate,
    update: caseUpdate,
    previewRequest: vi.fn(),
    suggestAssertions: vi.fn(),
    generateGrpcProto: vi.fn(),
    introspectGraphql: vi.fn(),
  },
  datasetApi: { list: datasetList, listVersions: datasetVersions },
  projectApi: { list: projectList, getModules: projectGetModules },
  apiSchemaAssetApi: { list: schemaList },
  apiContractAssetApi: { list: vi.fn().mockResolvedValue([]) },
}))
vi.mock('@/components/common/ApiLibraryPickerDrawer.vue', () => ({
  default: defineComponent({ name: 'ApiLibraryPickerDrawer', setup: () => () => h('div') }),
}))
vi.mock('@/components/common/ApiScenarioPipeline.vue', () => ({
  default: defineComponent({ name: 'ApiScenarioPipeline', setup: () => () => h('div') }),
}))
vi.mock('@/components/common/KvEditor.vue', () => ({
  default: defineComponent({ name: 'KvEditor', setup: () => () => h('div') }),
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const formStub = defineComponent({
  name: 'AForm',
  setup(_props, { slots, expose }) {
    expose({ validate: () => Promise.resolve() })
    return () => h('form', slots.default?.())
  },
})

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: passthrough('AButton'),
  ACheckbox: passthrough('ACheckbox'),
  ACol: passthrough('ACol'),
  ADivider: passthrough('ADivider'),
  ADrawer: defineComponent({
    name: 'ADrawer',
    setup: (_props, { slots }) => () => h('div', [slots.default?.(), slots.footer?.()]),
  }),
  ADropdown: passthrough('ADropdown'),
  AForm: formStub,
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputGroup: passthrough('AInputGroup'),
  AInputNumber: passthrough('AInputNumber'),
  AInputPassword: passthrough('AInputPassword'),
  AMenu: passthrough('AMenu'),
  AMenuDivider: passthrough('AMenuDivider'),
  AMenuItem: passthrough('AMenuItem'),
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  APopover: passthrough('APopover'),
  ARadioButton: passthrough('ARadioButton'),
  ARadioGroup: passthrough('ARadioGroup'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ASwitch: passthrough('ASwitch'),
  ATabPane: passthrough('ATabPane'),
  ATabs: passthrough('ATabs'),
  ATag: passthrough('ATag'),
  ATextarea: passthrough('ATextarea'),
  ATreeSelect: passthrough('ATreeSelect'),
  AUpload: passthrough('AUpload'),
  SmartJsonEditor: passthrough('SmartJsonEditor'),
}

beforeEach(() => {
  vi.clearAllMocks()
  projectGetModules.mockReset().mockResolvedValue([])
})

describe('CaseFormDrawer', () => {
  async function openConfiguredCase(caseType: 'api' | 'websocket' | 'grpc' | 'graphql' | 'ios', config: Record<string, unknown>) {
    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: false, projectId: 1, moduleId: 7,
        editCase: { id: 55, name: '用例', case_type: caseType, priority: 'P1', case_level: 'core', tags: [], config },
      },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()
    return wrapper
  }

  it.each([
    { kind: 'api', first: { method: 'POST', url: '/pay', retry_count: 2 }, extra: { require_assertions: true } },
    { kind: 'graphql', first: { endpoint: '/graphql', query: '{ ok }' }, extra: {} },
    { kind: 'websocket', first: { url: 'wss://demo.test', messages: [{ action: 'receive', extra: 8 }] }, extra: {} },
    { kind: 'grpc', first: { target: 'demo.test:8080', proto_content: 'service A {}', service: 'A', method: 'Go' }, extra: {} },
    { kind: 'ios', first: { action: 'wait' }, extra: { ios_device_id: 83, udid: 'dev', appium_server_url: 'http://localhost:4723' } },
  ] as const)('preserves the complete $kind execution plan on description-only edits and reopen', async ({ kind, first, extra }) => {
    const base = { ...first, uid: 'a', name: '第一步', extension: { flags: ['custom'] } }
    const config = {
      ...extra, failure_strategy: 'stop', custom: { enabled: true },
      steps: [base, { ...base, uid: 'b', name: '第二步', depends_on: [0], retry_count: 1 }],
    }
    const original = JSON.parse(JSON.stringify(config))
    for (let i = 0; i < 2; i++) {
      const wrapper = await openConfiguredCase(kind, i === 0 ? config : caseUpdate.mock.calls[0][1].config)
      const vm = wrapper.vm as any
      vm.form.description = '新的描述' + i
      await vm.handleSave()
      expect(caseUpdate).toHaveBeenCalledTimes(i + 1)
      expect(JSON.parse(JSON.stringify(caseUpdate.mock.calls[i][1].config))).toEqual(original)
      expect(config).toEqual(original)
      wrapper.unmount()
    }
  })

  it('keeps strict mode, retries and unknown fields while clearing assertions and disabling legacy reuse', async () => {
    const first = { name: '支付', url: '/pay', method: 'POST', retry_count: 2, assertions: [{ target: 'status_code', expected: 201 }] }
    const config = { require_assertions: true, session_lifecycle: 'reuse', reuse_api_session: true, steps: [first] }
    const wrapper = await openConfiguredCase('api', config)
    const vm = wrapper.vm as any
    vm.cfg.assertions = []
    vm.cfg.session_lifecycle = 'isolated'
    vm.cfg.url = '/next'
    await vm.handleSave()
    expect(caseUpdate.mock.calls[0][1].config).toMatchObject({
      require_assertions: true, reuse_api_session: false, session_lifecycle: 'isolated',
      steps: [expect.objectContaining({ ...first, url: '/next', assertions: [] })],
    })
    expect(first.assertions).toHaveLength(1)
    wrapper.unmount()
  })

  it.each([
    ['isolated', true, 'isolated'],
    ['reuse', false, 'reuse'],
    [undefined, true, 'reuse'],
    [undefined, 'false', 'isolated'],
  ])('uses explicit lifecycle %s ahead of legacy reuse %s when reopened', async (current, legacy, expected) => {
    const first = { url: 'https://example.test/one', method: 'GET' }
    const config = { session_lifecycle: current, reuse_api_session: legacy, steps: [first, { ...first }] }
    const wrapper = await openConfiguredCase('api', config)
    const vm = wrapper.vm as any
    expect(vm.cfg.session_lifecycle).toBe(expected)
    await vm.handleSave()
    const saved = caseUpdate.mock.calls[0][1].config
    expect(saved.reuse_api_session).toBe(expected === 'reuse')
    expect(saved.steps).toEqual(config.steps)
    wrapper.unmount()
    const reopened = await openConfiguredCase('api', saved)
    expect((reopened.vm as any).cfg.session_lifecycle).toBe(expected)
    reopened.unmount()
  })

  it('edits only the displayed protocol step, removes cleared fields and retains the trailing steps', async () => {
    const first = { name: '第一步', target: 'old', proto_content: 'service A {}', service: 'A', method: 'Go', tls_server_name: 'test', capture: true }
    const second = { ...first, name: '第二步', target: 'other' }
    const wrapper = await openConfiguredCase('grpc', { steps: [first, second] })
    const vm = wrapper.vm as any
    vm.grpcCfg.target = 'new'
    vm.grpcCfg.tls_server_name = ''
    await vm.handleSave()
    const saved = JSON.parse(JSON.stringify(caseUpdate.mock.calls[0][1].config))
    expect(saved.steps).toHaveLength(2)
    expect(saved.steps[0]).toMatchObject({ target: 'new', capture: true, name: '第一步' })
    expect(saved.steps[0]).not.toHaveProperty('tls_server_name')
    expect(saved.steps[1]).toEqual(second)
    wrapper.unmount()
  })

  function mountPinnedCase() {
    return mount(CaseFormDrawer, {
      props: {
        open: true, projectId: 1, moduleId: 7,
        editCase: {
          id: 55, name: '登录', case_type: 'api', priority: 'P1', case_level: 'core', tags: [],
          dataset_id: 8, dataset_version: 3, config: { steps: [{ method: 'GET', url: '/login' }] },
        },
      },
      global: { stubs: globalStubs },
    })
  }

  it('sends an explicit null when clearing a pinned dataset version', async () => {
    datasetVersions.mockResolvedValueOnce([{ version: 3, row_count: 1 }])
    const wrapper = mountPinnedCase()
    await flushPromises()
    const select = wrapper.findAllComponents({ name: 'ASelect' })
      .find(item => item.attributes('placeholder') === 'case_form.basic.dataset_version_placeholder')!
    select.vm.$emit('update:value', undefined)
    await (wrapper.vm as any).handleSave()
    expect(caseUpdate).toHaveBeenCalledWith(55, expect.objectContaining({ dataset_id: 8, dataset_version: null }))
    wrapper.unmount()
  })

  it('removes previous version choices immediately while switching datasets', async () => {
    datasetVersions.mockResolvedValueOnce([{ version: 3, row_count: 1 }])
    const wrapper = mountPinnedCase()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.datasetVersionOptions).toHaveLength(1)
    vm.handleDatasetChange(9)
    expect(vm.datasetVersionOptions).toEqual([])
    await flushPromises()
    wrapper.unmount()
  })

  it('ignores a late version response after reopening for creation', async () => {
    let finish!: (rows: unknown[]) => void
    datasetVersions.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const wrapper = mountPinnedCase()
    await flushPromises()
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true, editCase: null })
    finish([{ version: 3, row_count: 1 }])
    await flushPromises()
    expect((wrapper.vm as any).datasetVersionOptions).toEqual([])
    wrapper.unmount()
  })

  it('blocks saving the previous case under a new ID while details load', async () => {
    let finish!: (row: unknown) => void
    caseGet.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const wrapper = mountPinnedCase()
    await flushPromises()
    const next = { ...wrapper.props('editCase')!, id: 56, name: '订单', config: {} }
    await wrapper.setProps({ editCase: next })
    const vm = wrapper.vm as any
    await vm.handleSave()
    expect(caseUpdate).not.toHaveBeenCalled()
    expect(wrapper.getComponent({ name: 'ADrawer' }).findComponent({ name: 'AForm' }).exists()).toBe(false)
    finish({ ...next, config: { steps: [{ method: 'GET', url: '/orders' }] } })
    await flushPromises()
    await vm.handleSave()
    expect(caseUpdate).toHaveBeenCalledWith(56, expect.objectContaining({ name: '订单' }))
    wrapper.unmount()
  })

  it('cancels editing when a case detail request fails instead of using a partial record', async () => {
    caseGet.mockRejectedValueOnce(new Error('offline'))
    const wrapper = mountPinnedCase()
    await flushPromises()
    await wrapper.setProps({ editCase: { ...wrapper.props('editCase')!, id: 56, config: {} } })
    await flushPromises()
    await (wrapper.vm as any).handleSave()
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(caseUpdate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('ignores a failed detail request after opening another case', async () => {
    let fail!: (reason: Error) => void
    caseGet.mockReturnValueOnce(new Promise((_, reject) => { fail = reject }))
    const wrapper = mountPinnedCase()
    await flushPromises()
    const first = wrapper.props('editCase')!
    await wrapper.setProps({ editCase: { ...first, id: 56, config: {} } })
    await wrapper.setProps({ editCase: first })
    fail(new Error('late failure'))
    await flushPromises()
    expect(wrapper.emitted('close')).toBeUndefined()
    await (wrapper.vm as any).handleSave()
    expect(caseUpdate).toHaveBeenCalledWith(55, expect.objectContaining({ name: '登录' }))
    wrapper.unmount()
  })

  it('only submits once and does not close a new drawer when the old save finishes', async () => {
    let finish!: () => void
    const request = new Promise<void>(resolve => { finish = resolve })
    caseUpdate.mockReturnValueOnce(request)
    const wrapper = mountPinnedCase()
    await flushPromises()
    const vm = wrapper.vm as any
    const first = vm.handleSave()
    const duplicate = vm.handleSave()
    await flushPromises()
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true, editCase: null })
    vm.form.name = '新草稿'
    finish()
    await Promise.all([first, duplicate])
    expect(caseUpdate).toHaveBeenCalledOnce()
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(vm.form.name).toBe('新草稿')
    expect(vm.saving).toBe(false)
    wrapper.unmount()
  })

  it('discards old project dataset choices when reopened in another project', async () => {
    let finish!: (rows: unknown[]) => void
    datasetList.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
      .mockResolvedValueOnce([{ id: 9, name: 'new', row_count: 2 }])
    const wrapper = mountPinnedCase()
    await flushPromises()
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true, projectId: 2, editCase: null })
    await flushPromises()
    finish([{ id: 8, name: 'old', row_count: 3 }])
    await flushPromises()
    expect((wrapper.vm as any).datasetOptions.map((row: { value: number }) => row.value)).toEqual([9])
    wrapper.unmount()
  })

  it('does not create a case after closing during a module retry', async () => {
    let finish!: (tree: unknown[]) => void
    projectGetModules.mockResolvedValueOnce([]).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const wrapper = mount(CaseFormDrawer, {
      props: { open: true, projectId: 1, moduleId: null, editCase: null },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.form.name = '接口用例'
    vm.cfg.url = 'https://example.test/api'
    const saving = vm.handleSave()
    await flushPromises()
    expect(projectGetModules).toHaveBeenCalledTimes(2)
    await wrapper.setProps({ open: false })
    finish([{ id: 82, name: '通用模块', module_type: 'general', children: [] }])
    await saving
    expect(caseCreate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('does not restore a sidebar module from a different domain on save', async () => {
    const modules = [{ id: 81, name: '移动端模块', module_type: 'app', children: [] }]
    projectGetModules.mockResolvedValueOnce(modules).mockResolvedValueOnce(modules)
    const wrapper = mount(CaseFormDrawer, {
      props: { open: true, projectId: 1, moduleId: 81, editCase: null },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.form.name = '接口用例'
    vm.cfg.url = 'https://example.test/api'
    await vm.handleSave()
    expect(caseCreate).not.toHaveBeenCalled()
    expect(vm.form.module_id).toBeNull()
    wrapper.unmount()
  })

  it.each([
    {
      caseType: 'graphql', component: 'GraphqlCaseFields',
      config: { steps: [{ endpoint: '/graphql', query: 'query { orders }', variables: { id: 2 } }] },
      expected: { steps: [expect.objectContaining({ endpoint: '/updated', variables: { id: 2 } })] },
    },
    {
      caseType: 'websocket', component: 'WebsocketCaseFields',
      config: { steps: [{ url: 'wss://example.com', messages: [{ action: 'send', data: 'hello' }] }] },
      expected: { steps: [expect.objectContaining({ url: '/updated', messages: [{ action: 'send', data: 'hello' }] })] },
    },
    {
      caseType: 'grpc', component: 'GrpcCaseFields',
      config: { steps: [{ target: 'localhost:50051', proto_content: 'service Test {}', service: 'Test', method: 'List' }] },
      expected: { steps: [expect.objectContaining({ target: '/updated', method: 'List' })] },
    },
    {
      caseType: 'ios', component: 'IosCaseFields',
      config: { appium_server_url: 'http://localhost:4723', udid: 'device1', steps: [{ action: 'wait' }] },
      expected: { appium_server_url: '/updated', udid: 'device1', steps: [{ action: 'wait' }] },
    },
  ] as const)('saves edits made in the $caseType fields through the parent drawer', async ({ caseType, component, config, expected }) => {
    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: true,
        moduleId: 7,
        projectId: 1,
        editCase: { id: 55, name: '测试', case_type: caseType, priority: 'P2', case_level: 'core', tags: [], config },
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const fields = wrapper.getComponent({ name: component })
    fields.getComponent({ name: 'AInput' }).vm.$emit('update:value', '/updated')
    const save = wrapper.findAllComponents({ name: 'AButton' }).find((button) => button.text() === 'case_form.buttons.save')
    await save!.trigger('click')
    await flushPromises()
    expect(caseUpdate).toHaveBeenCalledWith(55, expect.objectContaining({ config: expect.objectContaining(expected) }))
    wrapper.unmount()
  })

  it('saves single-step edits in cfg instead of discarding them to stale apiScenarioSteps', async () => {
    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: false,
        moduleId: 7,
        projectId: 1,
        editCase: {
          id: 55,
          name: '登录接口',
          case_type: 'api',
          priority: 'P1',
          case_level: 'core',
          tags: [],
          config: {
            steps: [
              {
                name: '登录',
                method: 'GET',
                url: 'https://old.example/login',
                headers: { Accept: 'application/json' },
                params: {},
                cookies: {},
                body_type: 'none',
                assertions: [],
              },
            ],
          },
        },
      },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      cfg: { method: string; url: string }
      apiConfigTab: string
      handleSave: () => Promise<void>
    }

    expect(vm.apiConfigTab).toBe('request')
    expect(vm.cfg.url).toBe('https://old.example/login')

    vm.cfg.method = 'POST'
    vm.cfg.url = 'https://updated.example/v2'
    await vm.handleSave()

    expect(caseUpdate).toHaveBeenCalledTimes(1)
    const [updatedId, payload] = caseUpdate.mock.calls[0]
    expect(updatedId).toBe(55)
    expect(payload.config.steps).toHaveLength(1)
    expect(payload.config.steps[0]).toMatchObject({
      method: 'POST',
      url: 'https://updated.example/v2',
    })
    wrapper.unmount()
  })

  it('applies unified request, assertion, and extraction presets cleanly', async () => {
    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: false,
        moduleId: 7,
        projectId: 1,
        editCase: null,
      },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      cfg: {
        method: string
        headers: Record<string, string>
        body_type: string
        body: string
        assertions: Array<Record<string, unknown>>
        extractions: Array<Record<string, unknown>>
      }
      handleApplyRequestTemplate: (payload: { key: string }) => void
      handleApplyAssertionPreset: (payload: { key: string }) => void
      handleApplyExtractionPreset: (payload: { key: string }) => void
    }

    vm.handleApplyRequestTemplate({ key: 'webhook_callback_post' })
    expect(vm.cfg.method).toBe('POST')
    expect(vm.cfg.headers['X-Request-Id']).toBe('{{$uuid}}')
    expect(vm.cfg.body_type).toBe('json')
    expect(vm.cfg.body).toContain('{{$timestamp}}')

    const initialAssertions = vm.cfg.assertions.length
    vm.handleApplyAssertionPreset({ key: 'json_code_zero' })
    expect(vm.cfg.assertions).toHaveLength(initialAssertions + 1)
    expect(vm.cfg.assertions[initialAssertions]).toMatchObject({
      target: 'body',
      expression_type: 'jsonpath',
      expression: '$.code',
      operator: 'eq',
      expected: '0',
    })

    const initialExtractions = vm.cfg.extractions.length
    vm.handleApplyExtractionPreset({ key: 'extract_id' })
    expect(vm.cfg.extractions).toHaveLength(initialExtractions + 1)
    expect(vm.cfg.extractions[initialExtractions]).toMatchObject({
      variable: 'created_id',
      type: 'jsonpath',
      expression: '$.data.id',
    })

    wrapper.unmount()
  })

  it('derives schema body templates and saves/applies custom project request templates', async () => {
    window.localStorage.clear()
    schemaList.mockResolvedValueOnce([
      {
        id: 88,
        project_id: 1,
        name: 'OrderCreate',
        definition: {
          type: 'object',
          properties: {
            request_id: { type: 'string', format: 'uuid' },
            amount: { type: 'number', minimum: 10 },
          },
        },
        version: 1,
        created_at: '',
        updated_at: '',
      },
    ])

    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: false,
        moduleId: 7,
        projectId: 1,
        editCase: null,
      },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      cfg: { method: string; url: string; body_type: string; body: string }
      apiBodyTemplates: Array<{ id: string; value: string; group?: string }>
      customRequestTemplates: Array<{ id: string; label: string }>
      saveCustomTemplateForm: { label: string; description: string }
      handleApplyBodyTemplate: (payload: { key: string }) => void
      confirmSaveCustomRequestTemplate: () => void
      handleApplyRequestTemplate: (payload: { key: string }) => void
    }

    const derived = vm.apiBodyTemplates.find((item) => item.id === 'schema_asset_88')
    expect(derived).toBeTruthy()
    expect(derived?.group).toBe('schema')
    vm.handleApplyBodyTemplate({ key: 'schema_asset_88' })
    expect(JSON.parse(vm.cfg.body)).toEqual({ request_id: '{{$uuid}}', amount: 10 })

    vm.cfg.method = 'PUT'
    vm.cfg.url = ''
    vm.cfg.body_type = 'json'
    vm.saveCustomTemplateForm.label = '订单回调预设'
    vm.saveCustomTemplateForm.description = 'PUT JSON'
    vm.confirmSaveCustomRequestTemplate()

    expect(vm.customRequestTemplates).toHaveLength(1)
    const customId = vm.customRequestTemplates[0].id
    vm.cfg.method = 'GET'
    vm.cfg.body = '{}'
    vm.handleApplyRequestTemplate({ key: customId })
    expect(vm.cfg.method).toBe('PUT')
    expect(JSON.parse(vm.cfg.body)).toEqual({ request_id: '{{$uuid}}', amount: 10 })

    window.localStorage.clear()
    wrapper.unmount()
  })

  it('preserves editCase.module_id over sidebar moduleId and allows changing module on save', async () => {
    const wrapper = mount(CaseFormDrawer, {
      props: {
        open: false,
        moduleId: 7,
        projectId: 1,
        editCase: {
          id: 55,
          name: '订单查询',
          case_type: 'api',
          module_id: 22,
          priority: 'P1',
          case_level: 'core',
          tags: [],
          config: {
            steps: [{ name: '查询', method: 'GET', url: 'https://example.test/orders' }],
          },
        },
      },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      form: { module_id: number | null }
      handleSave: () => Promise<void>
    }
    expect(wrapper.find('[data-testid="api-case-module-select"]').exists()).toBe(true)
    expect(vm.form.module_id).toBe(22)

    await vm.handleSave()
    expect(caseUpdate).toHaveBeenLastCalledWith(55, expect.objectContaining({ module_id: 22 }))

    vm.form.module_id = 33
    await vm.handleSave()
    expect(caseUpdate).toHaveBeenLastCalledWith(55, expect.objectContaining({ module_id: 33 }))
    wrapper.unmount()
  })

  it('selects a compatible general module when no exact-domain module exists', async () => {
    // The initial drawer load can legitimately return no modules. The save
    // fallback must still filter a later complete-tree response by domain.
    projectGetModules.mockResolvedValueOnce([]).mockResolvedValueOnce([
      { id: 81, name: '移动端模块', module_type: 'app', project_id: 1, sort_order: 0, created_at: '', children: [] },
      { id: 82, name: '通用模块', module_type: 'general', project_id: 1, sort_order: 1, created_at: '', children: [] },
    ])
    const wrapper = mount(CaseFormDrawer, {
      props: { open: false, projectId: 1, moduleId: null, editCase: null },
      global: { stubs: globalStubs },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      form: { name: string; module_id: number | null }
      cfg: { url: string }
      handleSave: () => Promise<void>
    }
    vm.form.name = '接口用例'
    vm.cfg.url = 'https://example.test/api'
    await vm.handleSave()

    expect(projectGetModules).toHaveBeenCalledTimes(2)
    expect(projectGetModules).toHaveBeenNthCalledWith(2, 1)
    expect(caseCreate).toHaveBeenLastCalledWith(expect.objectContaining({ module_id: 82 }))
    wrapper.unmount()
  })
})
