import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CaseFormDrawer from './CaseFormDrawer.vue'

const { caseUpdate, caseCreate, datasetList, projectList, schemaList } = vi.hoisted(() => ({
  caseUpdate: vi.fn().mockResolvedValue({ id: 55 }),
  caseCreate: vi.fn().mockResolvedValue({ id: 56 }),
  datasetList: vi.fn().mockResolvedValue([]),
  projectList: vi.fn().mockResolvedValue([]),
  schemaList: vi.fn().mockResolvedValue([]),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  PlusOutlined: true,
  MinusCircleOutlined: true,
  FormatPainterOutlined: true,
  ThunderboltOutlined: true,
  ReloadOutlined: true,
  ApiOutlined: true,
  DownOutlined: true,
}))
vi.mock('@/api', () => ({
  caseApi: {
    create: caseCreate,
    update: caseUpdate,
    previewRequest: vi.fn(),
    suggestAssertions: vi.fn(),
    generateGrpcProto: vi.fn(),
    introspectGraphql: vi.fn(),
  },
  datasetApi: { list: datasetList, listVersions: vi.fn().mockResolvedValue([]) },
  projectApi: { list: projectList },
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
  APopover: passthrough('APopover'),
  ARadioButton: passthrough('ARadioButton'),
  ARadioGroup: passthrough('ARadioGroup'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATabPane: passthrough('ATabPane'),
  ATabs: passthrough('ATabs'),
  ATag: passthrough('ATag'),
  ATextarea: passthrough('ATextarea'),
  ATreeSelect: passthrough('ATreeSelect'),
  AUpload: passthrough('AUpload'),
  SmartJsonEditor: passthrough('SmartJsonEditor'),
  DownOutlined: true,
  PlusOutlined: true,
  MinusCircleOutlined: true,
  FormatPainterOutlined: true,
  ThunderboltOutlined: true,
  ReloadOutlined: true,
  ApiOutlined: true,
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('CaseFormDrawer', () => {
  it.each([
    {
      caseType: 'graphql', component: 'GraphqlCaseFields',
      config: { steps: [{ endpoint: '/graphql', query: 'query { orders }', variables: { id: 2 } }] },
      expected: { steps: [expect.objectContaining({ endpoint: '/updated', variables: { id: 2 } })] },
    },
    {
      caseType: 'websocket', component: 'WebsocketCaseFields',
      config: { steps: [{ url: 'wss://example.com', messages: [{ action: 'send', data: 'hello' }] }] },
      expected: { steps: [expect.objectContaining({ url: '/updated', messages: [{ action: 'send', data: 'hello', data_type: 'text' }] })] },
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
})
