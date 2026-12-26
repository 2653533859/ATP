import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import GroupRecoveryPanel from './GroupRecoveryPanel.vue'

const { state, cancel, confirm } = vi.hoisted(() => ({
  state: vi.fn(), cancel: vi.fn(), confirm: vi.fn(),
}))
vi.mock('@/api', () => ({ groupExecutionApi: { state, cancel } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key, te: () => true }) }))
vi.mock('ant-design-vue', () => ({
  Modal: { confirm }, message: { success: vi.fn(), error: vi.fn() },
}))

const running = {
  kind: 'suite', run_id: 29, run_status: 'running', can_cancel: true,
  revision: 'a'.repeat(64), reason: 'running', children: [], requires_reconciliation: false,
}

function panel() {
  return mount(GroupRecoveryPanel, {
    props: { kind: 'suite', runId: 29, runStatus: 'running', active: true },
    global: {
      stubs: {
        ASpace: { template: '<div><slot /></div>' },
        AButton: { template: '<button><slot /></button>' },
        AAlert: true, ADescriptions: true, ADescriptionsItem: true, ATag: true,
      },
    },
  })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
  state.mockResolvedValue(running)
})
afterEach(() => {
  vi.useRealTimers()
  vi.resetAllMocks()
})

describe('执行状态与恢复', () => {
  it('完成后通知父列表刷新并停止查询', async () => {
    const wrapper = panel()
    await flushPromises()
    expect(state).toHaveBeenCalledWith('suite', 29)
    state.mockResolvedValue({ ...running, run_status: 'passed', can_cancel: false, reason: 'terminal' })
    await vi.advanceTimersByTimeAsync(12000)
    expect(state).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('changed')).toHaveLength(1)
    expect(wrapper.findAll('button')).toHaveLength(1)
    wrapper.unmount()
  })

  it.each([403, 404])('HTTP %i 时停止重复查询，保留手动刷新', async status => {
    state.mockRejectedValueOnce({ status })
    const wrapper = panel()
    await flushPromises()
    await vi.advanceTimersByTimeAsync(12000)
    expect(state).toHaveBeenCalledOnce()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('button')).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(3000)
    expect(state).toHaveBeenCalledTimes(3)
    wrapper.unmount()
  })

  it('收起行后丢弃在途结果且不会重新轮询', async () => {
    let resolve!: (value: typeof running) => void
    state.mockReturnValueOnce(new Promise(done => { resolve = done }))
    const wrapper = panel()
    await wrapper.setProps({ active: false })
    resolve(running)
    await flushPromises()
    await vi.advanceTimersByTimeAsync(9000)
    expect(state).toHaveBeenCalledOnce()
    expect(wrapper.findAll('button')).toHaveLength(1)
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(state).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('取消需确认当前运行身份，旧确认框不能取消新记录', async () => {
    const wrapper = panel()
    await flushPromises()
    await wrapper.findAll('button')[1].trigger('click')
    const stale = confirm.mock.calls[0][0]
    state.mockResolvedValue({ ...running, run_id: 30, revision: 'b'.repeat(64) })
    await wrapper.setProps({ runId: 30 })
    await flushPromises()
    await stale.onOk()
    expect(cancel).not.toHaveBeenCalled()
    await wrapper.findAll('button')[1].trigger('click')
    cancel.mockResolvedValue({ requested: true, pending: false })
    state.mockResolvedValue({ ...running, run_id: 30, can_cancel: false, reason: 'cancelling' })
    await confirm.mock.calls[1][0].onOk()
    await flushPromises()
    expect(cancel).toHaveBeenCalledWith('suite', 30, 'b'.repeat(64))
    expect(wrapper.findAll('button')).toHaveLength(1)
    wrapper.unmount()
  })
})
