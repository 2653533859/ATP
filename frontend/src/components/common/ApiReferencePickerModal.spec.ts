import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import ApiReferencePickerModal from './ApiReferencePickerModal.vue'

vi.mock('ant-design-vue', () => ({
  message: { success: vi.fn(), warning: vi.fn() },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const modalStub = defineComponent({
  name: 'AModal',
  props: ['open'],
  setup: (props, { slots }) => () => (props.open ? h('div', { class: 'modal-stub' }, [slots.default?.(), slots.footer?.()]) : null),
})

const treeStub = defineComponent({
  name: 'ATree',
  props: ['treeData'],
  emits: ['select'],
  setup(props, { slots, emit }) {
    return () =>
      h(
        'div',
        { class: 'tree-stub' },
        (props.treeData as Array<Record<string, unknown>>).flatMap((group) =>
          ((group.children as Array<Record<string, unknown>>) || []).map((leaf) =>
            h(
              'button',
              {
                class: 'tree-leaf-btn',
                'data-path': String(leaf.path || ''),
                onClick: () => emit('select', [leaf.key], { node: { dataRef: leaf } }),
              },
              slots.title ? slots.title({ dataRef: leaf }) : String(leaf.title),
            ),
          ),
        ),
      )
  },
})

const globalStubs = {
  AModal: modalStub,
  ATabs: passthrough('ATabs'),
  ATabPane: passthrough('ATabPane'),
  AInputSearch: passthrough('AInputSearch'),
  AInput: defineComponent({
    name: 'AInput',
    props: ['value'],
    emits: ['update:value'],
    setup: (props, { emit }) => () =>
      h('input', { value: props.value, onInput: (e: Event) => emit('update:value', (e.target as HTMLInputElement).value) }),
  }),
  ATree: treeStub,
  AEmpty: passthrough('AEmpty'),
  ASpace: passthrough('ASpace'),
  AButton: defineComponent({
    name: 'AButton',
    props: ['disabled'],
    emits: ['click'],
    setup: (props, { slots, emit }) => () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
  }),
}

describe('ApiReferencePickerModal', () => {
  it('picks scalar upstream response field and blocks object container in textOnly mode', async () => {
    const wrapper = mount(ApiReferencePickerModal, {
      props: {
        open: true,
        textOnly: true,
        upstreamSources: [
          {
            stepUid: 's1',
            stepIndex: 0,
            stepName: '登录接口',
            fields: [
              { path: '$.data', displayValue: '{对象}', valueType: 'object' },
              { path: '$.data.token', displayValue: 'abc-123', valueType: 'string' },
            ],
            extractions: [],
          },
        ],
      },
      global: { stubs: globalStubs },
    })

    const containerBtn = wrapper.find('[data-path="$.data"]')
    await containerBtn.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('仅支持文本或单个标量值')

    const tokenBtn = wrapper.find('[data-path="$.data.token"]')
    await tokenBtn.trigger('click')
    await flushPromises()
    const applyBtn = wrapper.findAll('button').find((b) => b.text().includes('引用此字段'))
    expect(applyBtn).toBeTruthy()
    await applyBtn!.trigger('click')

    const selected = wrapper.emitted('select') as Array<[Record<string, unknown>]>
    expect(selected[0][0]).toEqual({
      kind: 'step_field',
      token: '{{step1_token}}',
      stepUid: 's1',
      path: '$.data.token',
      suggestedVarName: 'step1_token',
    })
  })
})
