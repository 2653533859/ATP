import { flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import IosCaseFields from './IosCaseFields.vue'
import { createIosForm } from './protocolForms'

const { recordingFrame } = vi.hoisted(() => ({ recordingFrame: vi.fn() }))
vi.mock('@/api', () => ({ iosApi: { recordingFrame } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/composables/useClientApp', () => ({ useClientApp: () => ({ isClientMode: true }) }))

function editor() {
  const config = reactive({ ...createIosForm(), udid: 'phone' })
  const wrapper = mount(IosCaseFields, {
    props: { config },
    global: { stubs: Object.fromEntries(
      ['AAlert', 'ARow', 'ACol', 'AFormItem', 'AButton', 'ACheckbox', 'AInput', 'ATextarea', 'ASpace']
        .map(name => [name, { template: '<div><slot /></div>' }]),
    ) },
  })
  return { wrapper, config }
}

const frame = { width: 400, height: 800, png: 'cG5n', controls: [{ name: 'Login', x: 30, y: 20, width: 20, height: 40 }] }

describe('iOS frame recording', () => {
  it('appends semantic clicks, taps and swipes using logical points and preserves invalid edits', async () => {
    recordingFrame.mockResolvedValueOnce(frame)
    const { wrapper, config } = editor()
    const vm = wrapper.vm as any
    await vm.captureFrame()
    const image = { setPointerCapture: vi.fn(), getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 400 }) }
    const pointer = (clientX: number, clientY: number) => ({ currentTarget: image, clientX, clientY, isPrimary: true, button: 0 })
    vm.begin(pointer(20, 20))
    vm.finish(pointer(20, 20))
    vm.begin(pointer(75, 25))
    vm.finish(pointer(75, 25))
    vm.begin(pointer(10, 150))
    vm.finish(pointer(10, 30))
    expect(JSON.parse(config.steps_text)).toMatchObject([
      { action: 'click', params: { strategy: 'accessibility_id', value: 'Login' } },
      { action: 'tap', params: { x: 150, y: 50 } },
      { action: 'swipe', params: { x: 20, y: 300, to_x: 20, to_y: 60 } },
    ])
    config.steps_text = '[{'
    vm.begin(pointer(10, 10))
    vm.finish(pointer(10, 10))
    expect(config.steps_text).toBe('[{')
    expect(vm.error).toBe('case_form.ios.steps_invalid')
    wrapper.unmount()
  })

  it('discards a frame received after a device switch', async () => {
    let finish!: (value: typeof frame) => void
    recordingFrame.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const { wrapper, config } = editor()
    const vm = wrapper.vm as any
    void vm.captureFrame()
    config.udid = 'other'
    await flushPromises()
    finish(frame)
    await flushPromises()
    expect(wrapper.find('img').exists()).toBe(false)
    wrapper.unmount()
  })
})
