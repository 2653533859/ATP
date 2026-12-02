import { describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import AIGenerateDrawer from './AIGenerateDrawer.vue'
import zhCN from '@/locales/zh-CN'

const { generateMock, getModulesMock } = vi.hoisted(() => ({
  generateMock: vi.fn(),
  getModulesMock: vi.fn(),
}))

vi.mock('@/api', () => ({
  aiCaseGenerationApi: {
    parseSchema: vi.fn(),
    generate: generateMock,
  },
  datasetApi: {
    list: vi.fn().mockResolvedValue([]),
    listVersions: vi.fn().mockResolvedValue([]),
  },
  mockRuleApi: {
    list: vi.fn().mockResolvedValue([]),
  },
  projectApi: {
    getModules: getModulesMock,
  },
  caseApi: {
    importCases: vi.fn(),
  },
}))

const passthrough = (name: string) => defineComponent({
  name,
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const drawerStub = defineComponent({
  name: 'ADrawer',
  setup(_props, { slots }) {
    return () => h('section', [slots.default?.(), slots.footer?.()])
  },
})

describe('AIGenerateDrawer', () => {
  const i18n = createI18n({
    legacy: false,
    locale: 'zh-CN',
    messages: { 'zh-CN': zhCN },
  })

  it('renders and allows switching sourceType without throwing compilation error', async () => {
    const wrapper = mount(AIGenerateDrawer, {
      props: {
        open: true,
        projectId: 1,
        moduleId: 1,
      },
      global: {
        plugins: [i18n],
        stubs: {
          ADrawer: drawerStub,
          ACard: passthrough('ACard'),
          ACollapse: passthrough('ACollapse'),
          ACollapsePanel: passthrough('ACollapsePanel'),
          ASpace: passthrough('ASpace'),
          ATag: passthrough('ATag'),
          AInputNumber: passthrough('AInputNumber'),
          ARadioGroup: defineComponent({
            name: 'ARadioGroup',
            props: ['value'],
            emits: ['update:value'],
            setup(_props, { slots, emit }) {
              return () => h('div', { class: 'ant-radio-group', onClick: () => emit('update:value', 'curl') }, slots.default?.())
            },
          }),
          ARadio: passthrough('ARadio'),
          AAlert: passthrough('AAlert'),
          ATextarea: passthrough('ATextarea'),
          AButton: passthrough('AButton'),
          ASelect: passthrough('ASelect'),
          ASelectOption: passthrough('ASelectOption'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          ARow: passthrough('ARow'),
          ACol: passthrough('ACol'),
        },
      },
    })

    expect(wrapper.exists()).toBe(true)

    const radioGroup = wrapper.findComponent({ name: 'ARadioGroup' })
    expect(radioGroup.exists()).toBe(true)

    // Verify switching to curl and sample works without throwing message compilation errors
    await radioGroup.vm.$emit('update:value', 'curl')
    expect(wrapper.text()).toContain('cURL 命令')

    await radioGroup.vm.$emit('update:value', 'sample')
    expect(wrapper.text()).toContain('接口样例')

    await radioGroup.vm.$emit('update:value', 'natural')
    expect(wrapper.text()).toContain('自然语言')
  })

  it('auto-selects first module when moduleId prop is null and shows precise input hint instead of false module warning', async () => {
    getModulesMock.mockResolvedValueOnce([
      {
        id: 11,
        name: '接口测试',
        children: [{ id: 12, name: '登录认证', children: [] }],
      },
    ])
    generateMock.mockResolvedValueOnce({
      project_id: 1,
      module_id: 11,
      drafts: [],
      source: {
        config_id: 1,
        provider: 'openai_responses',
        model_name: 'deepseek-v4.1-flash',
        endpoint_count: 0,
        mock_rule_ids: [],
        generated_at: new Date().toISOString(),
      },
      warnings: [],
    })

    const wrapper = mount(AIGenerateDrawer, {
      props: {
        open: true,
        projectId: 1,
        moduleId: null,
      },
      global: {
        plugins: [i18n],
        stubs: {
          ADrawer: drawerStub,
          ACard: passthrough('ACard'),
          ACollapse: passthrough('ACollapse'),
          ACollapsePanel: passthrough('ACollapsePanel'),
          ASpace: passthrough('ASpace'),
          ATag: passthrough('ATag'),
          ARadioGroup: passthrough('ARadioGroup'),
          ARadio: passthrough('ARadio'),
          AAlert: passthrough('AAlert'),
          ATextarea: passthrough('ATextarea'),
          AButton: passthrough('AButton'),
          ASelect: passthrough('ASelect'),
          ASelectOption: passthrough('ASelectOption'),
          AInputNumber: passthrough('AInputNumber'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          ARow: passthrough('ARow'),
          ACol: passthrough('ACol'),
        },
      },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      targetModuleId?: number
      userRequirement: string
      handleGenerate: () => Promise<void>
    }
    expect(getModulesMock).toHaveBeenCalledWith(1)
    expect(vm.targetModuleId).toBe(11)
    expect(wrapper.text()).not.toContain('需要先选择模块')
    expect(wrapper.find('[data-testid="ai-generate-disabled-reason"]').text()).toContain('业务需求')

    vm.userRequirement = '登录失败重试'
    await flushPromises()
    expect(wrapper.find('[data-testid="ai-generate-disabled-reason"]').exists()).toBe(false)

    await vm.handleGenerate()
    expect(generateMock).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 1,
        module_id: 11,
        user_requirement: '登录失败重试',
      }),
    )
  })

  it('adapts input layout for web/android types, applies scenario presets, and removes single draft cleanly', async () => {
    getModulesMock.mockResolvedValueOnce([{ id: 11, name: '页面功能', children: [] }])
    const wrapper = mount(AIGenerateDrawer, {
      props: {
        open: true,
        projectId: 1,
        moduleId: null,
      },
      global: {
        plugins: [i18n],
        stubs: {
          ADrawer: drawerStub,
          ACard: passthrough('ACard'),
          ACollapse: passthrough('ACollapse'),
          ACollapsePanel: passthrough('ACollapsePanel'),
          ASpace: passthrough('ASpace'),
          ATag: passthrough('ATag'),
          ARadioGroup: passthrough('ARadioGroup'),
          ARadio: passthrough('ARadio'),
          AAlert: passthrough('AAlert'),
          ATextarea: passthrough('ATextarea'),
          AButton: defineComponent({
            name: 'AButton',
            props: ['disabled', 'loading'],
            emits: ['click'],
            setup(props, { slots, emit, attrs }) {
              return () => h('button', { ...attrs, disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
            },
          }),
          ASelect: passthrough('ASelect'),
          ASelectOption: passthrough('ASelectOption'),
          AInputNumber: passthrough('AInputNumber'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          ARow: passthrough('ARow'),
          ACol: passthrough('ACol'),
          ATable: passthrough('ATable'),
          AModal: passthrough('AModal'),
          AInput: passthrough('AInput'),
        },
      },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      caseType: string
      sourceType: string
      userRequirement: string
      drafts: Array<{ name: string; case_type: string; priority: string; case_level: string; steps: unknown[] }>
      selectedDraftKeys: string[]
      removeDraftByRowKey: (rowKey?: string) => void
    }
    vm.caseType = 'web'
    await flushPromises()
    expect(vm.sourceType).toBe('natural')

    await wrapper.find('[data-testid="ai-preset-web_login"]').trigger('click')
    expect(vm.userRequirement).toContain('覆盖账号密码正确登录跳转到控制台首页')

    vm.drafts = [
      { name: '草稿1', case_type: 'web', priority: 'P1', case_level: 'core', steps: [] },
      { name: '草稿2', case_type: 'web', priority: 'P2', case_level: 'regression', steps: [] },
    ]
    vm.selectedDraftKeys = ['0', '1']
    vm.removeDraftByRowKey('0')
    expect(vm.drafts.map((d) => d.name)).toEqual(['草稿2'])
    expect(vm.selectedDraftKeys).toEqual(['0'])
    wrapper.unmount()
  })
})
