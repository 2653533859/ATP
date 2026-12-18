import { defineComponent, h } from 'vue'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN'
import enUS from '@/locales/en-US'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAiChatStore } from '@/stores/aiChat'

import HermesAssistantView from './HermesAssistantView.vue'

const {
  caseList,
  defectList,
  executeAiChatAction,
  projectList,
  reportOverview,
  routerPush,
  streamAiChat,
  taskList,
} = vi.hoisted(() => ({
  caseList: vi.fn(),
  defectList: vi.fn(),
  executeAiChatAction: vi.fn(),
  projectList: vi.fn(),
  reportOverview: vi.fn(),
  routerPush: vi.fn(),
  streamAiChat: vi.fn(),
  taskList: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: { project_id: '1' } }),
  useRouter: () => ({ push: routerPush }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  caseApi: { list: caseList },
  reportApi: { overview: reportOverview },
  defectApi: { list: defectList },
  workbenchApi: { tasks: taskList },
}))
vi.mock('@/api/aiChat', () => ({
  streamAiChat,
  executeAiChatAction,
}))

const ButtonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean, loading: Boolean },
  emits: ['click'],
  setup(props, { slots, emit }) {
    return () =>
      h('button', { type: 'button', disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
  },
})

const SelectStub = defineComponent({
  name: 'ASelect',
  props: ['value', 'options'],
  emits: ['update:value', 'change'],
  setup(props, { emit }) {
    return () =>
      h(
        'select',
        {
          value: props.value ?? '',
          onChange: (e: Event) => {
            const raw = (e.target as HTMLSelectElement).value
            const next = raw ? Number(raw) : undefined
            emit('update:value', next)
            emit('change', next)
          },
        },
        (props.options || []).map((opt: { label: string; value: number }) =>
          h('option', { value: opt.value }, opt.label),
        ),
      )
  },
})

function mountView(locale = 'zh-CN') {
  return mount(HermesAssistantView, {
    global: {
      plugins: [createI18n({ legacy: false, locale, messages: { 'zh-CN': zhCN, 'en-US': enUS } })],
      stubs: {
        HermesDraftDrawer: true,
        'a-button': ButtonStub,
        'a-popconfirm': defineComponent({
          name: 'APopconfirm',
          emits: ['confirm'],
          setup: (_props, { emit, slots }) => () => h('span', [
            slots.default?.(),
            h('button', { type: 'button', 'data-test': 'popconfirm-ok', onClick: () => emit('confirm') }, 'ok'),
          ]),
        }),
        'a-select': SelectStub,
        'a-tag': { template: '<span><slot /></span>' },
        'a-empty': { props: ['description'], template: '<div>{{ description }}</div>' },
        CloseOutlined: true,
        RobotOutlined: true,
        HistoryOutlined: true,
        DashboardOutlined: true,
        PlusOutlined: true,
        MessageOutlined: true,
        DeleteOutlined: true,
        UserOutlined: true,
        SendOutlined: true,
        ReloadOutlined: true,
      },
    },
  })
}

describe('HermesAssistantView', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
    vi.clearAllMocks()

    projectList.mockResolvedValue([{ id: 1, name: '支付网关项目' }])
    caseList.mockResolvedValue([{ id: 10, name: '登录验证' }, { id: 11, name: '下单支付' }])
    reportOverview.mockResolvedValue({ total_runs: 20, pass_rate: 85.0 })
    defectList.mockResolvedValue({ total: 2, items: [] })
    taskList.mockResolvedValue({
      items: [{ task_type: 'case', run_id: 42, name: '下单支付超时', status: 'failed' }],
    })
  })

  it('renders English prompts and sends the localized failure prompt', async () => {
    streamAiChat.mockResolvedValue('Done')
    const wrapper = mountView('en-US')
    await flushPromises()
    expect(wrapper.text()).toContain('Recent failures')
    expect(wrapper.find('textarea').attributes('placeholder')).toContain('Ask about this project')
    await wrapper.find('.failure-item').trigger('click')
    await flushPromises()
    expect(streamAiChat.mock.calls[0][0].query).toContain('Analyze why run #42')
    wrapper.unmount()
  })

  it('switches languages in place while preserving the active chat and its history', async () => {
    streamAiChat.mockResolvedValue('Done')
    const wrapper = mountView()
    await flushPromises()
    const store = useAiChatStore()
    store.createSession('支付回归', 1)
    store.appendMessage('user', '查询上周结果')
    await wrapper.get('.topbar-toggle').trigger('click')
    await wrapper.get('.history-item:not(.active)').trigger('click')
    const activeId = store.currentSessionId
    const titles = () => wrapper.findAll('.history-title').map((title) => title.text())
    expect(titles()).toEqual(['支付回归', '新对话'])
    expect(wrapper.get('.quick-chip-text').text()).toBe(zhCN.hermes.project_overview)

    wrapper.vm.$i18n.locale = 'en-US'
    await flushPromises()
    expect(store.currentSessionId).toBe(activeId)
    expect(titles()).toEqual(['支付回归', 'New chat'])
    expect(wrapper.get('textarea').attributes('placeholder')).toBe(enUS.hermes.project_prompt)
    expect(wrapper.get('.quick-chip-text').text()).toBe(enUS.hermes.project_overview)
    await wrapper.get('.quick-chip').trigger('click')
    await flushPromises()
    expect(streamAiChat.mock.calls[0][0].query).toBe(enUS.hermes.project_overview)

    wrapper.vm.$i18n.locale = 'zh-CN'
    await flushPromises()
    expect(wrapper.get('textarea').attributes('placeholder')).toBe(zhCN.hermes.project_prompt)
    expect(store.currentSessionId).toBe(activeId)
    expect(store.currentMessages.map((message) => message.text)).toEqual([enUS.hermes.project_overview, 'Done'])
    await wrapper.get('.history-item:not(.active)').trigger('click')
    expect(wrapper.get('.message-list').text()).toContain('查询上周结果')
    wrapper.unmount()
  })

  it('loads project snapshot and renders failure tasks', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(projectList).toHaveBeenCalled()
    expect(caseList).toHaveBeenCalledWith({ project_id: 1 })
    expect(wrapper.text()).toContain('85.0%')
    expect(wrapper.text()).toContain('下单支付超时')
  })

  it('streams project-aware response with tool events and executes confirmed action', async () => {
    streamAiChat.mockImplementation(async (_payload, onToken, _signal, callbacks) => {
      callbacks?.onToolEvent?.({ tool: 'failed_tasks', label: '失败任务', summary: '1 条' })
      callbacks?.onReasoning?.('先核对失败运行日志')
      callbacks?.onActionProposal?.({
        action: 'run_case',
        title: '执行测试用例 #11',
        summary: '验证下单支付流程',
        params: { case_id: 11 },
      })
      onToken('已查询失败记录，建议重新执行用例 #11。')
      return '已查询失败记录，建议重新执行用例 #11。'
    })
    executeAiChatAction.mockResolvedValue({
      ok: true,
      action: 'run_case',
      message: '已触发执行用例 #11（运行 ID: #99）',
      resource_id: 99,
      route: '/runs/99',
    })

    const wrapper = mountView()
    await flushPromises()

    await wrapper.find('.failure-item').trigger('click')
    await flushPromises()

    expect(streamAiChat).toHaveBeenCalled()
    expect(wrapper.text()).toContain('失败任务 · 1 条')
    expect(wrapper.text()).toContain('先核对失败运行日志')
    expect(wrapper.text()).toContain('执行测试用例 #11')

    const confirmBtn = wrapper.findAll('button').find((b) => b.text().includes('确认执行'))
    expect(confirmBtn).toBeTruthy()
    await confirmBtn!.trigger('click')
    await flushPromises()

    expect(executeAiChatAction).toHaveBeenCalledWith({
      project_id: 1,
      action: 'run_case',
      params: { case_id: 11 },
    })
    expect(wrapper.text()).toContain('已触发执行用例 #11')
  })

  it('blocks a proposal after switching projects and lets the author retry a failed action', async () => {
    projectList.mockResolvedValue([{ id: 1, name: 'A' }, { id: 2, name: 'B' }])
    streamAiChat.mockImplementation(async (_payload, _onToken, _signal, callbacks) => {
      callbacks.onActionProposal({ action: 'run_case', title: '执行', params: { case_id: 11 } })
      return '执行建议'
    })
    executeAiChatAction.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ message: 'done' })
    const wrapper = mountView()
    await flushPromises()
    await wrapper.get('.failure-item').trigger('click')
    await flushPromises()
    await wrapper.get('select').setValue('2')
    await wrapper.get('.action-card button').trigger('click')
    expect(executeAiChatAction).not.toHaveBeenCalled()
    await wrapper.get('select').setValue('1')
    await wrapper.get('.action-card button').trigger('click')
    await flushPromises()
    await wrapper.get('.action-card button').trigger('click')
    await flushPromises()
    expect(executeAiChatAction).toHaveBeenCalledTimes(2)
    expect(wrapper.get('.action-done').text()).toContain('done')
    wrapper.unmount()
  })

  it('requires popconfirm confirmation before deleting a Hermes session', async () => {
    const wrapper = mountView()
    await flushPromises()
    const store = useAiChatStore()
    store.createSession('Session 2')
    await wrapper.get('.topbar-toggle').trigger('click')
    expect(store.sessions).toHaveLength(2)

    await wrapper.find('.history-del').trigger('click')
    expect(store.sessions).toHaveLength(2)

    await wrapper.find('[data-test="popconfirm-ok"]').trigger('click')
    await flushPromises()
    expect(store.sessions).toHaveLength(1)
    wrapper.unmount()
  })

  it('aborts active stream when deleting streaming session and prevents duplicate confirmAction clicks', async () => {
    let capturedSignal: AbortSignal | undefined
    streamAiChat.mockImplementationOnce(async (_payload, _onToken, signal) => {
      capturedSignal = signal
      return new Promise(() => {})
    })

    const wrapper = mountView()
    await flushPromises()
    await wrapper.get('.topbar-toggle').trigger('click')

    const vm = wrapper.vm as unknown as {
      inputText: string
      handleSend: () => Promise<void>
      confirmAction: (msg: any) => Promise<void>
    }
    vm.inputText = '触发流式'
    void vm.handleSend()
    await flushPromises()
    expect(capturedSignal?.aborted).toBe(false)

    await wrapper.find('[data-test="popconfirm-ok"]').trigger('click')
    await flushPromises()
    expect(capturedSignal?.aborted).toBe(true)

    let resolveAction!: (val: unknown) => void
    executeAiChatAction.mockImplementationOnce(() => new Promise((r) => { resolveAction = r }))
    const proposalMsg = {
      id: 'm-1',
      role: 'assistant' as const,
      text: 'ok',
      time: '12:00:00',
      actionProposal: { action: 'run_case' as const, title: 'Run', summary: 'Run', params: { case_id: 1 }, status: 'pending' as const },
    }
    const p1 = vm.confirmAction(proposalMsg)
    const p2 = vm.confirmAction(proposalMsg)
    expect(executeAiChatAction).toHaveBeenCalledTimes(1)
    resolveAction({ ok: true, action: 'run_case', message: 'done', resource_id: 1, route: '/runs/1' })
    await Promise.all([p1, p2])
    expect(proposalMsg.actionProposal.status).toBe('executed')
    wrapper.unmount()
  })

  it('merges duplicate top metrics, collapses project snapshot, and keeps composer usable', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.find('.metric-pills').exists()).toBe(false)
    expect(wrapper.find('[data-test="project-snapshot-pane"]').exists()).toBe(true)
    expect(wrapper.find('textarea.composer-input').attributes('disabled')).toBeUndefined()

    await wrapper.get('[data-test="snapshot-collapse"]').trigger('click')
    expect(wrapper.find('[data-test="project-snapshot-pane"]').exists()).toBe(false)

    await wrapper.get('[data-test="snapshot-toggle"]').trigger('click')
    expect(wrapper.find('[data-test="project-snapshot-pane"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('syncs session and snapshot scope when switching projects or general sessions', async () => {
    projectList.mockResolvedValue([{ id: 1, name: 'A' }, { id: 2, name: 'B' }])
    const wrapper = mountView()
    await flushPromises()
    const store = useAiChatStore()
    expect(store.currentSession?.projectId).toBe(1)

    caseList.mockResolvedValueOnce([{ id: 99, name: 'B用例' }])
    reportOverview.mockResolvedValueOnce({ total_runs: 0, pass_rate: 0 })
    defectList.mockResolvedValueOnce({ total: 0, items: [] })
    taskList.mockResolvedValueOnce({ items: [] })

    await wrapper.get('select').setValue('2')
    await flushPromises()
    expect(store.currentSession?.projectId).toBe(2)
    expect(wrapper.find('[data-test="project-snapshot-pane"]').text()).toContain('—')

    store.createSession('通用会话', undefined)
    await wrapper.get('[data-test="history-toggle"]').trigger('click')
    await wrapper.get('.history-item').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="project-snapshot-pane"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('does not persist executing status, guards stream resolve after stopStreaming, and guards loadProjectSnapshot with snapshotSeq', async () => {
    const auth = (await import('@/stores/auth')).useAuthStore()
    auth.user = { id: 5, username: 'qa', email: 'qa@example.com', role: 'engineer' }
    const wrapper = mountView()
    await flushPromises()
    const store = useAiChatStore()
    const vm = wrapper.vm as any

    let resolveStream!: (val: string) => void
    streamAiChat.mockImplementationOnce(() => new Promise((r) => { resolveStream = r }))
    vm.inputText = '流式测试'
    const sendPromise = vm.handleSend()
    await flushPromises()
    const msgCountBeforeStop = store.currentMessages.length
    vm.stopStreaming()
    resolveStream('late output after stop')
    await sendPromise
    expect(store.currentMessages).toHaveLength(msgCountBeforeStop)

    let resolveAction!: (val: unknown) => void
    executeAiChatAction.mockImplementationOnce(() => new Promise((r) => { resolveAction = r }))
    const msg = store.appendMessage('assistant', '建议执行')!
    msg.actionProposal = { action: 'run_case', title: 'Run', summary: 'Run', params: { case_id: 1 }, status: 'pending', projectId: 1 }
    const actionPromise = vm.confirmAction(msg)
    expect(msg.actionProposal?.status).toBe('executing')
    expect(localStorage.getItem('atp_ai_chat_sessions:5')).not.toContain('"executing"')
    resolveAction({ ok: true, action: 'run_case', message: 'done', resource_id: 1, route: '/runs/1' })
    await actionPromise
    expect(localStorage.getItem('atp_ai_chat_sessions:5')).toContain('"executed"')

    let resolveCases1!: (val: unknown) => void
    let resolveCases2!: (val: unknown) => void
    caseList
      .mockImplementationOnce(() => new Promise((r) => { resolveCases1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveCases2 = r }))
    const snap1 = vm.loadProjectSnapshot()
    const snap2 = vm.loadProjectSnapshot()
    resolveCases2([{ id: 1 }, { id: 2 }, { id: 3 }])
    await snap2
    resolveCases1([{ id: 1 }])
    await snap1
    expect(vm.casesCount).toBe(3)
    wrapper.unmount()
  })

  it('collapses failed-runs block by default when failed count is 0 and expands on toggle', async () => {
    taskList.mockResolvedValueOnce({ items: [] })
    const wrapper = mountView()
    await flushPromises()

    const toggle = wrapper.get('[data-test="failures-toggle"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-test="failures-body"]').exists()).toBe(false)

    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-test="failures-body"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="failures-body"]').text()).toContain('暂无失败任务')
    wrapper.unmount()
  })
})
