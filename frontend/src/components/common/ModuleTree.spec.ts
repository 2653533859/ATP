import { defineComponent, h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ModuleTree from './ModuleTree.vue'

const { getModules, createModule, reorderModules, messageSuccess, messageWarning, messageError, modalConfirm } = vi.hoisted(() => ({
  getModules: vi.fn(),
  createModule: vi.fn(),
  reorderModules: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
  messageError: vi.fn(),
  modalConfirm: vi.fn(),
}))

vi.mock('@/api', () => ({
  projectApi: { getModules },
  moduleApi: {
    create: createModule,
    update: vi.fn(),
    reorder: reorderModules,
    delete: vi.fn(),
  },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))

vi.mock('ant-design-vue', () => ({
  Empty: { PRESENTED_IMAGE_SIMPLE: 'simple' },
  Modal: { confirm: modalConfirm },
  message: {
    success: messageSuccess,
    warning: messageWarning,
    error: messageError,
  },
}))

const treeStub = defineComponent({
  name: 'ATree',
  props: {
    treeData: { type: Array, default: () => [] },
    draggable: { type: Boolean, default: false },
  },
  emits: ['select', 'drop', 'update:selectedKeys'],
  setup(props, { emit, slots }) {
    const renderNodes = (nodes: any[]): any[] =>
      nodes.map((node) =>
        h('div', { class: 'stub-tree-node', 'data-node-id': node.id }, [
          slots.title?.(node),
          ...(node.children?.length ? renderNodes(node.children) : []),
        ]),
      )
    return () =>
      h(
        'div',
        {
          class: 'stub-tree',
          'data-draggable': String(props.draggable),
        },
        [
          h('button', {
            'data-test': 'emit-valid-drop',
            onClick: () =>
              emit('drop', {
                dragNode: { key: 2 },
                node: { key: 1, pos: '0-0' },
                dropPosition: 0,
                dropToGap: false,
              }),
          }),
          h('button', {
            'data-test': 'emit-invalid-drop',
            onClick: () =>
              emit('drop', {
                dragNode: { key: 1 },
                node: { key: 11, pos: '0-0-0' },
                dropPosition: 0,
                dropToGap: false,
              }),
          }),
          ...renderNodes(props.treeData as any[]),
        ],
      )
  },
})

const popconfirmStub = defineComponent({
  emits: ['confirm'],
  setup: (_props, { emit, slots }) => () =>
    h('div', [
      slots.default?.(),
      h('button', { class: 'popconfirm-ok', onClick: () => emit('confirm') }, 'ok'),
    ]),
})

const dropdownStub = defineComponent({
  setup: (_props, { slots }) => () =>
    h('div', { class: 'stub-dropdown' }, [
      slots.default?.(),
      h('div', { class: 'stub-dropdown-overlay' }, slots.overlay?.()),
    ]),
})

const menuItemStub = defineComponent({
  props: {
    disabled: { type: Boolean, default: false },
  },
  emits: ['click'],
  setup: (props, { emit, slots, attrs }) => () =>
    h(
      'button',
      {
        ...attrs,
        type: 'button',
        disabled: props.disabled || undefined,
        onClick: () => {
          if (!props.disabled) emit('click')
        },
      },
      slots.default?.(),
    ),
})

const passthrough = defineComponent({
  setup: (_props, { slots, attrs }) => () => h('div', attrs, slots.default?.()),
})

const initialTree = [
  {
    id: 1,
    name: '模块B',
    project_id: 1,
    parent_id: null,
    sort_order: 0,
    children: [{ id: 11, name: '子模块', project_id: 1, parent_id: 1, sort_order: 0, children: [] }],
  },
  { id: 2, name: '模块A', project_id: 1, parent_id: null, sort_order: 1, children: [] },
]

function mountTree(editable = true, moduleType?: 'app' | 'web' | 'api') {
  return mount(ModuleTree, {
    props: { projectId: 1, editable, moduleType },
    global: {
      stubs: {
        AButton: passthrough,
        ASpin: passthrough,
        ATooltip: passthrough,
        AEmpty: passthrough,
        ADropdown: dropdownStub,
        AMenu: passthrough,
        AMenuItem: menuItemStub,
        AMenuDivider: true,
        AModal: true,
        AInput: true,
        APopconfirm: popconfirmStub,
        ATree: treeStub,
      },
    },
  })
}

describe('ModuleTree', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getModules.mockResolvedValue(initialTree)
    reorderModules.mockResolvedValue(initialTree)
  })

  it('moves sibling modules up/down and disables boundary buttons', async () => {
    const wrapper = mountTree()
    await flushPromises()

    const firstNode = wrapper.find('[data-node-id="1"]')
    const secondNode = wrapper.find('[data-node-id="2"]')
    expect(firstNode.find('[aria-label="case.module_tree.move_up"]').attributes('disabled')).toBeDefined()
    expect(secondNode.find('[aria-label="case.module_tree.move_down"]').attributes('disabled')).toBeDefined()

    await secondNode.find('[aria-label="case.module_tree.move_up"]').trigger('click')
    await flushPromises()

    expect(reorderModules).toHaveBeenCalledWith(1, [
      { id: 2, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
    ])
    expect(messageSuccess).toHaveBeenCalledWith('case.module_tree.msg.reorder_success')
    wrapper.unmount()
  })

  it('reorders and nests on valid drop and warns on cyclic drop', async () => {
    const wrapper = mountTree()
    await flushPromises()

    await wrapper.find('[data-test="emit-invalid-drop"]').trigger('click')
    expect(messageWarning).toHaveBeenCalledWith('case.module_tree.msg.invalid_drop')
    expect(reorderModules).not.toHaveBeenCalled()

    await wrapper.find('[data-test="emit-valid-drop"]').trigger('click')
    await flushPromises()

    expect(reorderModules).toHaveBeenCalledWith(1, [
      { id: 11, parent_id: 1, sort_order: 0 },
      { id: 2, parent_id: 1, sort_order: 1 },
      { id: 1, parent_id: null, sort_order: 0 },
    ])
    wrapper.unmount()
  })

  it('sorts modules alphabetically after popconfirm and hides sort controls when read-only', async () => {
    const wrapper = mountTree(true)
    await flushPromises()

    expect(wrapper.find('.stub-tree').attributes('data-draggable')).toBe('true')
    await wrapper.find('.tree-header-actions .popconfirm-ok').trigger('click')
    await flushPromises()

    expect(reorderModules).toHaveBeenCalledWith(1, [
      { id: 2, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
      { id: 11, parent_id: 1, sort_order: 0 },
    ])
    wrapper.unmount()

    const readonlyWrapper = mountTree(false)
    await flushPromises()
    expect(readonlyWrapper.find('.stub-tree').attributes('data-draggable')).toBe('false')
    expect(readonlyWrapper.find('[aria-label="case.module_tree.sort_alpha"]').exists()).toBe(false)
    expect(readonlyWrapper.find('[aria-label="case.module_tree.move_up"]').exists()).toBe(false)
    readonlyWrapper.unmount()
  })

  it('ignores stale getModules responses and clears old tree on project switch or error', async () => {
    let resolveP1!: (value: unknown) => void
    let resolveP2!: (value: unknown) => void
    getModules
      .mockImplementationOnce(() => new Promise((r) => { resolveP1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveP2 = r }))

    const wrapper = mountTree()
    await wrapper.setProps({ projectId: 2 })
    expect(wrapper.findAll('.stub-tree-node')).toHaveLength(0)

    resolveP2([{ id: 99, name: '项目2模块', project_id: 2, parent_id: null, sort_order: 0, children: [] }])
    await flushPromises()
    expect(wrapper.find('[data-node-id="99"]').exists()).toBe(true)

    resolveP1(initialTree)
    await flushPromises()
    expect(wrapper.find('[data-node-id="99"]').exists()).toBe(true)
    expect(wrapper.find('[data-node-id="1"]').exists()).toBe(false)

    getModules.mockRejectedValueOnce(new Error('network fail'))
    await wrapper.setProps({ projectId: 3 })
    await flushPromises()
    expect(wrapper.findAll('.stub-tree-node')).toHaveLength(0)
    wrapper.unmount()
  })

  it('clears selected child module when an ancestor module is deleted', async () => {
    const wrapper = mountTree(true)
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      onSelect: (keys: number[]) => void
      handleDelete: (node: any) => Promise<void>
    }
    vm.onSelect([11])
    await vm.handleDelete(initialTree[0])
    const emittedSelects = wrapper.emitted('select') ?? []
    expect(emittedSelects[emittedSelects.length - 1]).toEqual([null])
    wrapper.unmount()
  })

  it('keeps the domain constraint when the tree contains only App modules', async () => {
    const appTree = initialTree.map(node => ({ ...node, module_type: 'app', children: [] }))
    getModules.mockResolvedValue(appTree)
    reorderModules.mockResolvedValue(appTree)
    const wrapper = mountTree(true, 'app')
    await flushPromises()
    await wrapper.find('[data-test="emit-valid-drop"]').trigger('click')
    await flushPromises()
    expect(reorderModules).toHaveBeenCalledWith(1, [
      { id: 2, parent_id: 1, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 0 },
    ], 'app')
    wrapper.unmount()
  })

  it('inherits parent types, rejects cross-domain nesting and reorders mixed roots', async () => {
    createModule.mockResolvedValue({ id: 99 })
    getModules.mockResolvedValue([
      { id: 1, name: '登录模块', module_type: 'app', project_id: 1, parent_id: null, sort_order: 0, created_at: '', children: [{ id: 11, name: '验证码', module_type: 'app', project_id: 1, parent_id: 1, sort_order: 0, created_at: '', children: [] }] },
      { id: 2, name: '订单模块', module_type: 'general', project_id: 1, parent_id: null, sort_order: 1, created_at: '', children: [] },
      { id: 3, name: '仅API模块', module_type: 'api', project_id: 1, parent_id: null, sort_order: 2, created_at: '', children: [] },
    ])
    const wrapper = mountTree(true, 'app')
    await flushPromises()
    expect(getModules).toHaveBeenCalledWith(1)
    expect(wrapper.text()).toContain('登录模块')
    expect(wrapper.text()).toContain('订单模块')
    expect(wrapper.text()).not.toContain('仅API模块')

    const vm = wrapper.vm as unknown as {
      newModuleName: string
      handleAdd: () => Promise<void>
    }
    vm.newModuleName = '我的App模块'
    await vm.handleAdd()
    expect(createModule).toHaveBeenCalledWith({
      name: '我的App模块',
      project_id: 1,
      parent_id: null,
      module_type: 'app',
    })

    await wrapper.find('[data-test="emit-valid-drop"]').trigger('click')
    await flushPromises()
    expect(messageWarning).toHaveBeenCalledWith('case.module_tree.msg.invalid_drop')
    expect(reorderModules).not.toHaveBeenCalled()

    const actions = wrapper.vm as unknown as {
      showAddModal: (parent: { id: number }) => void
      handleMove: (id: number, direction: 'up') => Promise<void>
    }
    actions.showAddModal({ id: 2 })
    vm.newModuleName = '订单子模块'
    await vm.handleAdd()
    expect(createModule).toHaveBeenLastCalledWith({
      name: '订单子模块', project_id: 1, parent_id: 2,
    })

    reorderModules.mockResolvedValueOnce([
      { id: 2, name: '订单模块', module_type: 'general', children: [] },
      { id: 3, name: '仅API模块', module_type: 'api', children: [] },
      { id: 1, name: '登录模块', module_type: 'app', children: [] },
    ])
    await actions.handleMove(2, 'up')
    expect(reorderModules).toHaveBeenCalledWith(1, [
      { id: 2, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
    ])
    expect(wrapper.text()).toContain('订单模块')
    expect(wrapper.text()).not.toContain('仅API模块')

    await wrapper.setProps({ moduleType: 'web' })
    await flushPromises()
    expect(getModules).toHaveBeenCalledWith(1)
    expect(wrapper.text()).toContain('订单模块')
    expect(wrapper.text()).not.toContain('登录模块')

    // Switching back to unscoped (undefined) must clear old domain tree before loading
    await wrapper.setProps({ moduleType: undefined, selectedModuleId: 1 })
    await flushPromises()
    expect(getModules).toHaveBeenCalledWith(1)
    expect(wrapper.text()).toContain('仅API模块')
    wrapper.unmount()
  })
})
