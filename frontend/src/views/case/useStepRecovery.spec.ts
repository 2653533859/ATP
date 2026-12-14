import { mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useStepRecovery } from './useStepRecovery'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))

function editor() {
  const scope = reactive({ user: 1, project: 2, id: 3, recording: 4 })
  const content = reactive({
    name: '订单',
    moduleId: 7,
    steps: [{ action: 'fill', name: '输入', params: { value: 'private-text', selector: '#name', token: 'private-key' } }],
  })
  let recovery!: ReturnType<typeof useStepRecovery>
  const wrapper = mount(defineComponent({
    setup() {
      recovery = useStepRecovery({
        platform: 'web', scope: () => scope, active: () => true,
        content: () => content, apply: snapshot => Object.assign(content, snapshot),
      })
      return () => h('div')
    },
  }))
  recovery.begin('v1')
  return { scope, content, recovery, wrapper }
}

describe('useStepRecovery', () => {
  afterEach(() => {
    sessionStorage.clear()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('redacts input overrides and iOS previews without mutating selectors or live values', () => {
    const { content, recovery, wrapper } = editor()
    const platform_overrides = {
      ios: { strategy: 'predicate', value: 'label == "username"', text: 'private-ios' },
      android: { _action: 'assert_text', text: '欢迎' },
    }
    Object.assign(content.steps[0], {
      action: 'input', name: '输入 label == "username" private-ios', platform_overrides,
      ios_preview: { action: 'input', params: { text: 'private-ios' } },
    })
    const click = {
      action: 'click', name: '点击', params: { value: '', selector: '#name', token: '' },
      platform_overrides: { ios: { _action: 'input', text: 'private-override' } },
    }
    content.steps.push(click)
    recovery.begin('v1')
    content.name = '只修改名称'
    recovery.flush()
    const raw = sessionStorage.getItem(sessionStorage.key(0)!)!
    expect(raw).not.toContain('private-')
    const [first, second] = JSON.parse(raw).steps
    expect(first.platform_overrides.ios).toEqual({ strategy: 'predicate', value: 'label == "username"', text: '' })
    expect(first.name).toContain('label == "username"')
    expect(first.name).not.toContain('private-ios')
    expect(first.platform_overrides.android.text).toBe('欢迎')
    expect(second.platform_overrides.ios.text).toBe('')
    expect(platform_overrides.ios.text).toBe('private-ios')
    wrapper.unmount()
  })

  it('delays autosave, redacts inputs and scopes recovery by account, project, case, recording and version', async () => {
    vi.useFakeTimers()
    const { content, scope, recovery, wrapper } = editor()
    content.name = '订单提交'
    await nextTick()
    expect(sessionStorage.length).toBe(0)
    await vi.advanceTimersByTimeAsync(800)
    const key = sessionStorage.key(0)!
    expect(sessionStorage.getItem(key)).not.toContain('private-')
    expect(content.steps[0].params.value).toBe('private-text')
    for (const field of ['user', 'project', 'id', 'recording'] as const) {
      scope[field]++
      recovery.begin('v1')
      expect(recovery.pending.value).toBeUndefined()
      scope[field]--
    }
    content.name = '旧名称'
    recovery.begin('v1')
    expect(recovery.pending.value?.filtered).toBe(true)
    recovery.restore()
    expect(content.name).toBe('订单提交')
    expect(content.steps[0].params.value).toBe('')
    recovery.flush()
    recovery.begin('v2')
    expect(recovery.pending.value).toBeUndefined()
    expect(sessionStorage.getItem(key)).toBeNull()
    wrapper.unmount()
  })

  it('flushes on interrupted navigation, prompts before leaving and clears only after saving', async () => {
    const { content, recovery, wrapper } = editor()
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    content.name = '改动'
    await nextTick()
    expect(recovery.leave()).toBe(false)
    expect(sessionStorage.length).toBe(1)
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    recovery.saved()
    expect(sessionStorage.length).toBe(0)
    expect(recovery.leave()).toBe(true)
    wrapper.unmount()
  })
})
