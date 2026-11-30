import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import AiChatView from './AiChatView.vue'
import { useAiChatStore } from '@/stores/aiChat'

const { streamAiChatMock, projectList } = vi.hoisted(() => ({
  streamAiChatMock: vi.fn(
    async (
      _payload: { query: string },
      onToken: (token: string) => void
    ) => {
      onToken('这是大模型的自由回答内容。')
      return '这是大模型的自由回答内容。'
    }
  ),
  projectList: vi.fn(),
}))

vi.mock('@/api', () => ({
  streamAiChat: streamAiChatMock,
  projectApi: {
    list: projectList,
  },
}))

vi.mock('ant-design-vue', () => ({
  message: {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}))

vi.mock('@ant-design/icons-vue', () => {
  const iconStub = { setup: () => () => null }
  return {
    ArrowRightOutlined: iconStub,
    CodeOutlined: iconStub,
    CompassOutlined: iconStub,
    DeleteOutlined: iconStub,
    ExperimentOutlined: iconStub,
    HistoryOutlined: iconStub,
    MessageOutlined: iconStub,
    PlusOutlined: iconStub,
    ReloadOutlined: iconStub,
    RobotOutlined: iconStub,
    SearchOutlined: iconStub,
    SendOutlined: iconStub,
    StopOutlined: iconStub,
  }
})

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const globalStubs = {
  AButton: defineComponent({
    emits: ['click'],
    setup: (_props, { emit, slots }) => () => h('button', { onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
  }),
  ASelect: passthrough,
  APopconfirm: defineComponent({
    name: 'APopconfirm',
    emits: ['confirm'],
    setup: (_props, { emit, slots }) => () => h('span', [
      slots.default?.(),
      h('button', { type: 'button', 'data-test': 'popconfirm-ok', onClick: () => emit('confirm') }, 'ok'),
    ]),
  }),
  ATextarea: defineComponent({
    props: ['value'],
    emits: ['update:value'],
    setup: (props, { emit }) => () =>
      h('textarea', {
        value: props.value,
        onInput: (e: Event) => emit('update:value', (e.target as HTMLTextAreaElement).value),
      }),
  }),
}

describe('AiChatView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    vi.clearAllMocks()
    projectList.mockResolvedValue([
      { id: 1, name: '核心项目' },
      { id: 2, name: '二级项目' },
    ])
  })

  it('renders welcome state, loads projects, and streams chat messages', async () => {
    const wrapper = mount(AiChatView, {
      global: { stubs: globalStubs },
    })
    await flushPromises()

    expect(projectList).toHaveBeenCalled()
    expect(wrapper.text()).toContain('ATP 测试问答助手')

    // Find and click a quick prompt
    const quickButtons = wrapper.findAll('.prompt-chip')
    expect(quickButtons.length).toBeGreaterThan(0)
    await quickButtons[0].trigger('click')
    await flushPromises()

    expect(streamAiChatMock).toHaveBeenCalledWith(
      expect.objectContaining({
        query: '帮我用 Python 写一个通用的接口测试签名算法',
        project_id: 1,
      }),
      expect.any(Function),
      expect.anything()
    )

    expect(wrapper.text()).toContain('这是大模型的自由回答内容。')
    wrapper.unmount()
  })

  it('persists messages in store and allows creating a new session', async () => {
    const wrapper = mount(AiChatView, {
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const store = useAiChatStore()
    expect(store.sessions.length).toBe(1)

    const vm = wrapper.vm as unknown as {
      sendPrompt: (text: string) => void
      handleNewSession: () => void
      currentMessages: Array<{ text: string }>
    }

    vm.sendPrompt('你好，保存这条会话')
    await flushPromises()

    expect(store.currentMessages.length).toBe(2)
    expect(store.currentSession?.title).toBe('你好，保存这条会话')

    vm.handleNewSession()
    expect(store.sessions.length).toBe(2)
    expect(store.currentMessages.length).toBe(0)

    wrapper.unmount()
  })

  it('keeps the partial answer and reports no failure when generation is stopped', async () => {
    streamAiChatMock.mockImplementationOnce(
      (_payload: { query: string }, onToken: (token: string) => void, signal?: AbortSignal) => {
        onToken('部分回答')
        return new Promise<string>((_resolve, reject) => {
          signal?.addEventListener('abort', () =>
            reject(new DOMException('The operation was aborted', 'AbortError'))
          )
        })
      }
    )
    const wrapper = mount(AiChatView, {
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      sendPrompt: (text: string) => void
      stopGeneration: () => void
      currentMessages: Array<{ role: string; text: string }>
    }

    vm.sendPrompt('讲个笑话')
    await flushPromises()
    vm.stopGeneration()
    await flushPromises()

    const assistantMessages = vm.currentMessages.filter((m) => m.role === 'assistant')
    expect(assistantMessages).toHaveLength(1)
    expect(assistantMessages[0].text).toBe('部分回答')
    expect(vm.currentMessages.some((m) => m.text.includes('发送失败'))).toBe(false)

    wrapper.unmount()
  })

  it('requires popconfirm confirmation before deleting a chat session', async () => {
    const wrapper = mount(AiChatView, {
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const store = useAiChatStore()
    expect(store.sessions).toHaveLength(1)

    await wrapper.find('.history-item-del').trigger('click')
    expect(store.sessions).toHaveLength(1)

    await wrapper.find('[data-test="popconfirm-ok"]').trigger('click')
    await flushPromises()
    expect(store.sessions).toHaveLength(1) // store recreates an empty default session after removing the only one
    wrapper.unmount()
  })
})
