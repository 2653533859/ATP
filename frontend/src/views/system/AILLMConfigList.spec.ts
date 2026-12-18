import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AILLMConfigList from './AILLMConfigList.vue'

const {
  configList,
  discoverModels,
  testConnection,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  configList: vi.fn(),
  discoverModels: vi.fn(),
  testConnection: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params ? `${key}:${JSON.stringify(params)}` : key,
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: {
    error: messageError,
    success: messageSuccess,
    warning: messageWarning,
  },
}))

vi.mock('@/api', () => ({
  aiLLMConfigApi: {
    list: configList,
    discoverModels,
    testConnection,
  },
}))

const passthrough = (name: string) => defineComponent({
  name,
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: {
    dataSource: { type: Array, default: () => [] },
    columns: { type: Array, default: () => [] },
  },
  setup: (props, { slots }) => () =>
    h('div', { 'data-test': 'llm-table' }, [
      h(
        'div',
        { 'data-test': 'llm-headers' },
        (props.columns as Array<{ key?: string; title?: string }>).map((col) =>
          h('span', { 'data-col-key': col.key ?? '' }, col.title ?? ''),
        ),
      ),
      ...(props.dataSource as Array<Record<string, unknown>>).map((row) =>
        h(
          'div',
          { 'data-row-id': String(row.id ?? '') },
          (props.columns as Array<{ key?: string }>).map((col) =>
            slots.bodyCell ? slots.bodyCell({ column: col, record: row }) : null,
          ),
        ),
      ),
    ]),
})

const tooltipStub = defineComponent({
  name: 'ATooltip',
  props: { title: { type: String, default: '' } },
  setup: (props, { slots }) => () => h('span', { 'data-tooltip': props.title }, slots.default?.()),
})

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit, attrs }) => () =>
    h('button', { ...attrs, disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

function mountPage() {
  return mount(AILLMConfigList, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: buttonStub,
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInput: passthrough('AInput'),
        AInputPassword: passthrough('AInputPassword'),
        AAutoComplete: passthrough('AAutoComplete'),
        AModal: passthrough('AModal'),
        APopconfirm: passthrough('APopconfirm'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpin: passthrough('ASpin'),
        ASwitch: passthrough('ASwitch'),
        ATable: tableStub,
        ATextarea: passthrough('ATextarea'),
        ATag: passthrough('ATag'),
        ATooltip: tooltipStub,
        CopyOutlined: true,
      },
    },
  })
}

describe('AILLMConfigList', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    configList.mockResolvedValue([])
    discoverModels.mockResolvedValue({
      provider: 'openai_compatible',
      endpoint: 'http://llm.example.test/v1',
      models: [{
        id: 'qwen2.5-vl',
        label: 'qwen2.5-vl',
        supports_vision: true,
        supports_reasoning: null,
        capability_source: 'model-name-hint',
        capabilities: ['vision'],
      }],
    })
    testConnection.mockResolvedValue({
      provider: 'ollama',
      model_name: 'qwen3',
      latency_ms: 42.5,
      response_received: true,
      message: '连接成功',
    })
  })

  it('offers a dedicated third-party compatible provider and requires its endpoint', async () => {
    const wrapper = mountPage()
    await Promise.resolve()
    const vm = wrapper.vm as any

    expect(vm.providerOptions.map((item: { value: string }) => item.value)).toEqual([
      'openai_compatible',
      'openai_responses',
      'anthropic',
    ])
    expect(vm.providerOptions).toContainEqual({
      label: 'system_pages.ai_llm.providers.openai_compatible',
      value: 'openai_compatible',
      desc: 'system_pages.ai_llm.provider_desc.openai_compatible',
    })

    vm.resetForm()
    vm.form.provider = 'openai_compatible'
    vm.form.name = 'third-party'
    vm.form.model_name = 'qwen2.5-vl'
    vm.form.api_key = 'service-token'
    vm.form.endpoint = ''
    await vm.handleSave()

    expect(messageWarning).toHaveBeenCalledWith('system_pages.ai_llm.msg.compatible_endpoint_required')
    expect(discoverModels).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('fetches models using the compatible provider selection', async () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.resetForm()
    vm.form.provider = 'openai_compatible'
    vm.form.api_key = 'service-token'
    vm.form.endpoint = 'http://llm.example.test/v1'
    await vm.handleDiscoverModels()

    expect(discoverModels).toHaveBeenCalledWith({
      config_id: undefined,
      provider: 'openai_compatible',
      api_key: 'service-token',
      endpoint: 'http://llm.example.test/v1',
    })
    expect(vm.modelOptions).toHaveLength(1)
    expect(messageSuccess).toHaveBeenCalledWith('system_pages.ai_llm.msg.models_loaded:{"count":1}')
    wrapper.unmount()
  })

  it('maps legacy ollama configs to openai_compatible on edit and tests connection with api key', async () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.openEdit({
      id: 12,
      name: 'Local Ollama',
      provider: 'ollama',
      endpoint: null,
      model_name: 'qwen3',
      default_params: {},
      enabled: true,
      supports_vision: false,
      description: null,
      has_api_key: true,
    })
    expect(vm.form.provider).toBe('openai_compatible')
    expect(vm.form.endpoint).toBe('http://localhost:11434/v1')

    vm.resetForm()
    vm.form.provider = 'openai_compatible'
    vm.form.api_key = 'local-token'
    vm.form.model_name = 'qwen3'
    vm.form.endpoint = 'http://ollama.example.test:11434/v1'
    await vm.handleTestConnection()

    expect(testConnection).toHaveBeenCalledWith({
      config_id: undefined,
      provider: 'openai_compatible',
      api_key: 'local-token',
      endpoint: 'http://ollama.example.test:11434/v1',
      model_name: 'qwen3',
      default_params: {},
    })
    expect(messageSuccess).toHaveBeenCalledWith(
      'system_pages.ai_llm.msg.connection_success:{"latency":42.5}',
    )
    wrapper.unmount()
  })

  it('provides thinking shortcuts without enabling reasoning by default', async () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.resetForm()
    vm.defaultParamsText = '{"temperature":0.2,"thinking":true}'
    expect(vm.parseDefaultParams()).toEqual({ temperature: 0.2, thinking: true })

    vm.handleThinkingModeChange('reasoning_effort_medium')
    expect(JSON.parse(vm.defaultParamsText)).toEqual({
      temperature: 0.2,
      reasoning_effort: 'medium',
    })
    expect(vm.thinkingMode).toBe('reasoning_effort_medium')

    vm.handleThinkingModeChange('')
    expect(JSON.parse(vm.defaultParamsText)).toEqual({ temperature: 0.2 })
    wrapper.unmount()
  })

  it('shows model capability hints after model discovery', () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    vm.resetForm()
    vm.form.model_name = 'qwen3'
    vm.modelOptions = [{
      id: 'qwen3',
      label: 'qwen3',
      supports_vision: false,
      supports_reasoning: true,
      capability_source: 'model-name-hint',
      capabilities: ['reasoning'],
    }]

    expect(vm.reasoningCapabilityHint).toBe('system_pages.ai_llm.reasoning_supported')
    expect(vm.selectedModelOption.supports_reasoning).toBe(true)
    wrapper.unmount()
  })

  it('uses short base URL header, widens model column with tooltip, and keeps masked key status', async () => {
    const longModel = 'anthropic.claude-3-7-sonnet-20250219-v1:0-extended-context'
    configList.mockResolvedValueOnce([
      {
        id: 7,
        name: 'Claude Prod',
        provider: 'anthropic',
        endpoint: 'https://llm-gateway.internal.example.com/v1',
        model_name: longModel,
        default_params: {},
        enabled: true,
        supports_vision: true,
        description: null,
        has_api_key: true,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    ])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    const endpointCol = vm.columns.find((col: { key: string }) => col.key === 'endpoint')
    const modelCol = vm.columns.find((col: { key: string }) => col.key === 'model_name')
    expect(endpointCol.title).toBe('基础地址')
    expect(modelCol.width).toBeGreaterThanOrEqual(220)

    const modelCell = wrapper.get('[data-test="model-name-cell"]')
    expect(modelCell.text()).toBe(longModel)
    expect(wrapper.find(`[data-tooltip="${longModel}"]`).exists()).toBe(true)
    expect(wrapper.get('[data-test="api-key-status"]').text()).toBe('密钥已录入')
    wrapper.unmount()
  })

  it('redacts API keys in error messages and copies only model name without secrets', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(globalThis.navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })

    configList.mockResolvedValueOnce([
      {
        id: 9,
        name: 'DeepSeek Prod',
        provider: 'openai_compatible',
        endpoint: 'https://api.deepseek.com/v1',
        model_name: 'deepseek-reasoner-long-name',
        default_params: {},
        enabled: true,
        supports_vision: false,
        description: null,
        has_api_key: true,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    ])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await wrapper.get('[data-test="copy-model-btn"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('deepseek-reasoner-long-name')

    vm.resetForm()
    vm.form.provider = 'openai_compatible'
    vm.form.api_key = 'sk-mysecret987654'
    vm.form.model_name = 'deepseek-reasoner-long-name'
    testConnection.mockRejectedValueOnce(new Error('Unauthorized for Bearer sk-mysecret987654'))
    await vm.handleTestConnection()

    expect(messageError).toHaveBeenCalled()
    const shownError = messageError.mock.calls[0][0] as string
    expect(shownError).not.toContain('sk-mysecret987654')
    expect(shownError).toContain('***')
    wrapper.unmount()
  })

  it('resets thinkingModeDirty on manual params edit, guards discoverModels against stale provider/seq, and shows error when clipboard is unavailable', async () => {
    Object.defineProperty(globalThis.navigator, 'clipboard', {
      value: undefined,
      configurable: true,
    })

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // Manual edit clears thinkingModeDirty so parseDefaultParams does not overwrite user JSON
    vm.resetForm()
    vm.handleThinkingModeChange('thinking')
    expect(vm.thinkingModeDirty).toBe(true)
    vm.defaultParamsText = '{"temperature": 0.6}'
    expect(vm.thinkingModeDirty).toBe(false)
    expect(vm.parseDefaultParams()).toEqual({ temperature: 0.6 })

    // Stale discoverModels response discarded when provider changes in flight
    let resolveSlowDiscover!: (val: unknown) => void
    discoverModels.mockReturnValueOnce(new Promise((resolve) => { resolveSlowDiscover = resolve }))
    vm.form.provider = 'openai_compatible'
    vm.form.api_key = 'token-1'
    const discovering = vm.handleDiscoverModels()
    vm.handleProviderChange()
    vm.form.provider = 'anthropic'
    resolveSlowDiscover({
      provider: 'openai_compatible',
      endpoint: null,
      models: [{ id: 'stale-model', label: 'stale-model', supports_vision: false, supports_reasoning: null, capabilities: [] }],
    })
    await discovering
    expect(vm.modelOptions).toEqual([])

    // HTTP fallback without clipboard shows error toast rather than success
    await vm.copyModelName({ model_name: 'gpt-4o' })
    expect(messageError).toHaveBeenCalled()
    expect(messageSuccess).not.toHaveBeenCalledWith(expect.stringContaining('gpt-4o'))
    wrapper.unmount()
  })

  it('folds description into the name subtitle with tooltip and keeps total column widths within 1060px', async () => {
    const desc = 'Primary production gateway for UI & API case generation'
    configList.mockResolvedValueOnce([
      {
        id: 21,
        name: 'Gateway Prod',
        provider: 'openai_compatible',
        endpoint: 'https://llm.example.com/v1',
        model_name: 'deepseek-chat',
        default_params: {},
        enabled: true,
        supports_vision: false,
        description: desc,
        has_api_key: true,
      },
      {
        id: 22,
        name: 'Gateway Empty Desc',
        provider: 'anthropic',
        endpoint: null,
        model_name: 'claude-3-7-sonnet',
        default_params: {},
        enabled: true,
        supports_vision: true,
        description: null,
        has_api_key: false,
      },
    ])

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.columns.find((col: { key: string }) => col.key === 'description')).toBeUndefined()
    const totalWidth = (vm.columns as Array<{ width?: number }>).reduce((sum, col) => sum + (col.width ?? 0), 0)
    expect(totalWidth).toBeLessThanOrEqual(1060)

    const descCells = wrapper.findAll('[data-test="config-desc-cell"]')
    expect(descCells).toHaveLength(1)
    expect(descCells[0].text()).toBe(desc)
    expect(wrapper.find(`[data-tooltip="${desc}"]`).exists()).toBe(true)
    wrapper.unmount()
  })
})
