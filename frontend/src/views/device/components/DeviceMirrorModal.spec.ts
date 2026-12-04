import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { createI18n } from 'vue-i18n'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import DeviceMirrorModal from './DeviceMirrorModal.vue'
import DeviceMirrorStage from './DeviceMirrorStage.vue'
import type { DeviceItem } from '@/api'
import zhCN from '@/locales/zh-CN'
import { isWebCodecsSupported } from '@/composables/useWebCodecsDecoder'

const {
  screenshotMock,
  keyeventMock,
  inputTextMock,
  messageWarning,
  messageSuccess,
  tapMock,
  uiTargetMock,
  uiAnchorsMock,
  acquireLeaseMock,
  heartbeatLeaseMock,
  releaseLeaseMock,
  uiHierarchyMock,
  transportMetricsMock,
  resetTransportMetricsMock,
  cropVisualTemplateMock,
  packagesMock,
  refreshPackagesMock,
  executeStepMock,
} = vi.hoisted(() => ({
  screenshotMock: vi.fn(),
  keyeventMock: vi.fn(),
  inputTextMock: vi.fn(),
  messageWarning: vi.fn(),
  messageSuccess: vi.fn(),
  tapMock: vi.fn(),
  uiTargetMock: vi.fn(),
  uiAnchorsMock: vi.fn(),
  acquireLeaseMock: vi.fn(),
  heartbeatLeaseMock: vi.fn(),
  releaseLeaseMock: vi.fn(),
  uiHierarchyMock: vi.fn(),
  transportMetricsMock: vi.fn(),
  resetTransportMetricsMock: vi.fn(),
  cropVisualTemplateMock: vi.fn(),
  packagesMock: vi.fn(),
  refreshPackagesMock: vi.fn(),
  executeStepMock: vi.fn(),
}))

vi.mock('ant-design-vue', () => ({
  message: { warning: messageWarning, success: messageSuccess, error: vi.fn() },
}))

vi.mock('@/api', () => ({
  deviceApi: {
    screenshot: screenshotMock,
    keyevent: keyeventMock,
    inputText: inputTextMock,
    tap: tapMock,
    swipe: vi.fn(),
    uiTarget: uiTargetMock,
    uiAnchors: uiAnchorsMock,
    uiHierarchy: uiHierarchyMock,
    transportMetrics: transportMetricsMock,
    resetTransportMetrics: resetTransportMetricsMock,
    cropVisualTemplate: cropVisualTemplateMock,
    packages: packagesMock,
    refreshPackages: refreshPackagesMock,
    executeStep: executeStepMock,
    reconnectStream: vi.fn(),
    acquireLease: acquireLeaseMock,
    heartbeatLease: heartbeatLeaseMock,
    releaseLease: releaseLeaseMock,
  },
}))

vi.mock('@/composables/useWebCodecsDecoder', () => ({
  isWebCodecsSupported: vi.fn(() => true),
  useWebCodecsDecoder: vi.fn(() => ({
    push: vi.fn(),
    destroy: vi.fn(),
  })),
}))

const modalStub = defineComponent({
  name: 'AModal',
  props: ['open', 'title', 'width', 'maskClosable', 'keyboard'],
  emits: ['cancel', 'update:open'],
  setup(props, { slots, emit }) {
    return () =>
      props.open
        ? h(
            'div',
            {
              class: 'ant-modal',
              'data-title': props.title,
              'data-width': props.width,
              'data-mask-closable': String(props.maskClosable),
              'data-keyboard': String(props.keyboard),
            },
            [
              h('div', { class: 'ant-modal-title' }, slots.title ? slots.title() : props.title),
              h('button', { class: 'modal-close', onClick: () => emit('cancel') }, 'close'),
              slots.default?.(),
            ],
          )
        : null
  },
})

const alertStub = defineComponent({
  name: 'AAlert',
  props: ['message', 'description', 'type'],
  setup: (props, { slots }) => () =>
    h('div', { class: 'alert-stub' }, [props.message, props.description, slots.action?.()]),
})

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

function mountStage(props: {
  open: boolean
  device: any
  projectId?: number | null
  recordable?: boolean
  leaseToken?: string
}) {
  const i18n = createI18n({
    legacy: false,
    locale: 'zh-CN',
    messages: { 'zh-CN': zhCN },
    missingWarn: false,
    fallbackWarn: false,
  })
  return mount(DeviceMirrorStage, {
    props,
    global: {
      plugins: [i18n],
      stubs: {
        ATooltip: passthrough('ATooltip'),
        ASpin: passthrough('ASpin'),
        ASwitch: passthrough('ASwitch'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARadioButton: passthrough('ARadioButton'),
        ATag: passthrough('ATag'),
        ASpace: passthrough('ASpace'),
        ATable: passthrough('ATable'),
        AEmpty: passthrough('AEmpty'),
        ACheckbox: passthrough('ACheckbox'),
        AAlert: alertStub,
        AInput: passthrough('AInput'),
        AButton: passthrough('AButton'),
        APopover: passthrough('APopover'),
        AModal: modalStub,
      },
    },
  })
}

function mountModal(props: {
  open: boolean
  device: any
  projectId?: number | null
  recordable?: boolean
  leaseToken?: string
}) {
  // 组件文案走 i18n，这里挂真实的 zh-CN 语言包，断言仍按界面中文文本写。
  const i18n = createI18n({
    legacy: false,
    locale: 'zh-CN',
    messages: { 'zh-CN': zhCN },
    missingWarn: false,
    fallbackWarn: false,
  })
  return mount(DeviceMirrorModal, {
    props,
    global: {
      plugins: [i18n],
      stubs: {
        AModal: modalStub,
        ATooltip: passthrough('ATooltip'),
        ASpin: passthrough('ASpin'),
        ASwitch: defineComponent({
          name: 'ASwitch',
          props: ['checked', 'disabled'],
          emits: ['update:checked'],
          setup(props, { emit }) {
            return () =>
              h('input', {
                type: 'checkbox',
                class: 'auto-assert-switch',
                checked: props.checked,
                disabled: props.disabled,
                onChange: (e: Event) => emit('update:checked', (e.target as HTMLInputElement).checked),
              })
          },
        }),
        ARadioGroup: passthrough('ARadioGroup'),
        ARadioButton: passthrough('ARadioButton'),
        ATag: passthrough('ATag'),
        ASpace: passthrough('ASpace'),
        ATable: passthrough('ATable'),
        AEmpty: passthrough('AEmpty'),
        ACheckbox: defineComponent({
          name: 'ACheckbox',
          props: ['checked', 'disabled'],
          emits: ['update:checked'],
          setup(props, { emit, slots }) {
            return () =>
              h('label', [
                h('input', {
                  type: 'checkbox',
                  class: 'mirror-sensitive-checkbox',
                  checked: props.checked,
                  disabled: props.disabled,
                  onChange: (e: Event) => emit('update:checked', (e.target as HTMLInputElement).checked),
                }),
                slots.default?.(),
              ])
          },
        }),
        AAlert: alertStub,
        AInput: defineComponent({
          name: 'AInput',
          props: ['value', 'type', 'disabled'],
          emits: ['update:value', 'pressEnter'],
          setup: (p, { emit }) => () =>
            h('input', {
              class: 'quick-input',
              type: p.type || 'text',
              value: p.value,
              disabled: p.disabled,
              onInput: (e: any) => emit('update:value', e.target.value),
              onKeydown: (e: KeyboardEvent) => {
                if (e.key === 'Enter') emit('pressEnter')
              },
            }),
        }),
        AButton: defineComponent({
          name: 'AButton',
          emits: ['click'],
          setup: (_p, { slots, emit }) => () => h('button', { onClick: () => emit('click') }, slots.default?.()),
        }),
      },
    },
  })
}

describe('DeviceMirrorModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(isWebCodecsSupported).mockReturnValue(true)
    screenshotMock.mockResolvedValue(new Blob(['img'], { type: 'image/jpeg' }))
    tapMock.mockResolvedValue({})
    uiTargetMock.mockResolvedValue({ target: { resourceId: 'com.example:id/login' } })
    uiAnchorsMock.mockResolvedValue({ anchors: null })
    acquireLeaseMock.mockResolvedValue({ lease_token: 'auto-test-lease', ttl_seconds: 600 })
    heartbeatLeaseMock.mockResolvedValue({ lease_token: 'auto-test-lease' })
    releaseLeaseMock.mockResolvedValue(true)
    packagesMock.mockResolvedValue({ device_id: 1, serial: 'DEV-1', current_package: null, current_activity: null, packages: [], read_at: null, stale: false })
    refreshPackagesMock.mockResolvedValue({ status: 'queued', device_id: 1, serial: 'DEV-1' })
    executeStepMock.mockResolvedValue({ success: true })
  })

  afterEach(() => {
    vi.clearAllTimers()
    vi.useRealTimers()
  })

  it('records a successful mirror tap as an editable locator step', async () => {
    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'device-lease' })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      refreshMirror: () => Promise<void>
      startRecording: () => void
      finishRecording: () => Promise<void>
    }
    await vm.refreshMirror()
    await flushPromises()
    const image = wrapper.find('.mirror-img')
    expect(image.exists()).toBe(true)
    Object.defineProperty(image.element, 'naturalWidth', { value: 1080 })
    Object.defineProperty(image.element, 'naturalHeight', { value: 1920 })
    image.element.getBoundingClientRect = () => ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 } as DOMRect)

    vm.startRecording()
    await image.trigger('mousedown', { clientX: 100, clientY: 200 })
    await image.trigger('mouseup', { clientX: 100, clientY: 200 })
    await flushPromises()
    await vm.finishRecording()

    expect(uiTargetMock).toHaveBeenCalledWith(1, { x: 200, y: 400 })
    expect(tapMock).toHaveBeenCalledWith(1, { x: 200, y: 400 }, 'device-lease')
    expect(wrapper.emitted('recorded')?.[0]?.[0]).toEqual([{
      action: 'click', name: '镜像点击',
      params: expect.objectContaining({ x: 200, y: 400, resourceId: 'com.example:id/login' }),
    }])
    wrapper.unmount()
  })

  it('auto-appends screen assertions when finishing recording and degrades cleanly if uiAnchors fails', async () => {
    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    uiAnchorsMock.mockResolvedValueOnce({
      anchors: { text: '工作台', resourceId: 'com.example:id/home', packageName: 'com.example' },
    })
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'device-lease' })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      refreshMirror: () => Promise<void>
      startRecording: () => void
      finishRecording: () => Promise<void>
      autoAssert: boolean
    }
    await vm.refreshMirror()
    await flushPromises()
    const image = wrapper.find('.mirror-img')
    Object.defineProperty(image.element, 'naturalWidth', { value: 1080 })
    Object.defineProperty(image.element, 'naturalHeight', { value: 1920 })
    image.element.getBoundingClientRect = () => ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 } as DOMRect)

    vm.startRecording()
    await image.trigger('mousedown', { clientX: 100, clientY: 200 })
    await image.trigger('mouseup', { clientX: 100, clientY: 200 })
    await flushPromises()
    await vm.finishRecording()

    expect(uiAnchorsMock).toHaveBeenCalledWith(1)
    expect(wrapper.emitted('recorded')?.[0]?.[0]).toEqual([
      expect.objectContaining({ action: 'click' }),
      { action: 'assert_element', name: '断言元素 com.example:id/home', params: { resourceId: 'com.example:id/home' } },
      { action: 'assert_text', name: '断言文本 工作台', params: { text: '工作台' } },
    ])
    wrapper.unmount()

    // 即使 uiAnchors 请求异常也不阻断保存录制步骤
    uiAnchorsMock.mockRejectedValueOnce(new Error('timeout'))
    const fallbackWrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'device-lease' })
    await flushPromises()
    const fallbackVm = fallbackWrapper.vm as unknown as {
      refreshMirror: () => Promise<void>
      startRecording: () => void
      finishRecording: () => Promise<void>
    }
    await fallbackVm.refreshMirror()
    await flushPromises()
    const fallbackImg = fallbackWrapper.find('.mirror-img')
    Object.defineProperty(fallbackImg.element, 'naturalWidth', { value: 1080 })
    Object.defineProperty(fallbackImg.element, 'naturalHeight', { value: 1920 })
    fallbackImg.element.getBoundingClientRect = () =>
      ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 } as DOMRect)

    fallbackVm.startRecording()
    await fallbackImg.trigger('mousedown', { clientX: 50, clientY: 100 })
    await fallbackImg.trigger('mouseup', { clientX: 50, clientY: 100 })
    await flushPromises()
    await fallbackVm.finishRecording()

    expect(fallbackWrapper.emitted('recorded')?.[0]?.[0]).toEqual([expect.objectContaining({ action: 'click' })])
    fallbackWrapper.unmount()
  })

  it('picks assertions on screen without tapping device when pickAssertMode is enabled', async () => {
    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    uiTargetMock.mockResolvedValueOnce({ target: { text: '登录成功', resourceId: 'com.example:id/welcome' } })
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'device-lease' })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      refreshMirror: () => Promise<void>
      startRecording: () => void
      finishRecording: () => Promise<void>
      autoAssert: boolean
    }
    await vm.refreshMirror()
    await flushPromises()
    const image = wrapper.find('.mirror-img')
    Object.defineProperty(image.element, 'naturalWidth', { value: 1080 })
    Object.defineProperty(image.element, 'naturalHeight', { value: 1920 })
    image.element.getBoundingClientRect = () => ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 } as DOMRect)

    vm.autoAssert = false
    vm.startRecording()
    await wrapper.vm.$nextTick()
    await wrapper.find('.pick-assert-btn').trigger('click')
    await image.trigger('mousedown', { clientX: 120, clientY: 220 })
    await image.trigger('mouseup', { clientX: 120, clientY: 220 })
    await flushPromises()
    await vm.finishRecording()

    expect(tapMock).not.toHaveBeenCalled()
    expect(uiTargetMock).toHaveBeenCalledWith(1, { x: 240, y: 440 })
    expect(uiAnchorsMock).not.toHaveBeenCalled()
    expect(wrapper.emitted('recorded')?.[0]?.[0]).toEqual([
      { action: 'assert_text', name: '断言文本 登录成功', params: { text: '登录成功' } },
    ])
    wrapper.unmount()
  })

  it('keeps failed mirror actions out of the recorded draft', async () => {
    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    tapMock.mockRejectedValueOnce(new Error('device disconnected'))
    const wrapper = mountModal({ open: true, device, recordable: true })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      refreshMirror: () => Promise<void>
      startRecording: () => void
      finishRecording: () => Promise<void>
    }
    await vm.refreshMirror()
    await flushPromises()
    const image = wrapper.find('.mirror-img')
    image.element.getBoundingClientRect = () => ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 } as DOMRect)
    vm.startRecording()
    await image.trigger('mousedown', { clientX: 100, clientY: 200 })
    await image.trigger('mouseup', { clientX: 100, clientY: 200 })
    await flushPromises()
    await vm.finishRecording()

    expect(wrapper.emitted('recorded')).toBeUndefined()
    wrapper.unmount()
  })

  it('maps live canvas positions to device coordinates and screen size', async () => {
    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    const wrapper = mountModal({ open: true, device })
    await flushPromises()
    const canvas = wrapper.find('.mirror-canvas').element as HTMLCanvasElement
    canvas.width = 1080
    canvas.height = 1920
    canvas.getBoundingClientRect = () => ({ left: 10, top: 20, width: 540, height: 960, right: 550, bottom: 980 } as DOMRect)
    const vm = wrapper.vm as unknown as { getCanvasCoords: (event: MouseEvent) => Record<string, number> }

    expect(vm.getCanvasCoords(new MouseEvent('mousedown', { clientX: 110, clientY: 220 })))
      .toEqual({ x: 200, y: 400, w: 1080, h: 1920 })
    wrapper.unmount()
  })

  it('renders modal with device title and navigation controls', async () => {
    const device = {
      id: 1,
      serial: '172.16.102.167:5555',
      brand: 'rockchip',
      model: 'rk3588',
      name: 'rk3588',
      resolution: '2160x3840',
      status: 'online',
    }

    const wrapper = mountModal({ open: true, device })
    await flushPromises()

    const modal = wrapper.find('.ant-modal')
    expect(modal.exists()).toBe(true)
    expect(wrapper.find('.ant-modal-title').text()).toContain('rk3588')
    expect(wrapper.find('.header-status-tag').text()).toBe('在线')

    // 检查快捷导航栏按钮（Back, Home, Recents, Power, Vol+, Vol-）
    const navButtons = wrapper.findAll('.nav-key-btn')
    expect(navButtons.length).toBe(6)

    wrapper.unmount()
  })

  it('sends keyevent when navigation button is clicked', async () => {
    const device = {
      id: 2,
      serial: 'SN123456',
      brand: 'HUAWEI',
      model: 'BZH5-W00',
      name: 'BZH5-W00',
      resolution: '2560x1600',
      status: 'online',
    }

    const wrapper = mountModal({ open: true, device, leaseToken: 'device-lease' })
    await flushPromises()

    const navButtons = wrapper.findAll('.nav-key-btn')
    // Click Home button (index 1, keycode 3)
    await navButtons[1].trigger('click')
    await flushPromises()

    expect(keyeventMock).toHaveBeenCalledWith(2, 3, 'device-lease')

    wrapper.unmount()
  })

  it('auto-acquires interactive lease when opened without leaseToken and releases on close', async () => {
    const device = {
      id: 5,
      serial: 'b01ac8cb',
      brand: 'OPPO',
      model: 'OPPO R11',
      resolution: '1080x1920',
      status: 'online',
    }

    const wrapper = mountModal({ open: true, device })
    await flushPromises()

    expect(acquireLeaseMock).toHaveBeenCalledTimes(1)
    expect(acquireLeaseMock).toHaveBeenCalledWith(5, {
      ttl_seconds: 90,
      owner_label: '投屏控制',
    })
    expect(wrapper.find('.ant-modal-title').text()).toContain('设备投屏 · OPPO R11')
    expect(wrapper.find('.header-lease-tag').text()).toContain('控制权已生效')

    const navButtons = wrapper.findAll('.nav-key-btn')
    await navButtons[0].trigger('click')
    await flushPromises()

    expect(keyeventMock).toHaveBeenCalledWith(5, 4, 'auto-test-lease')

    await wrapper.find('.modal-close').trigger('click')
    await flushPromises()

    expect(releaseLeaseMock).toHaveBeenCalledWith(5, 'auto-test-lease')
    wrapper.unmount()
  })

  it('releases a lease that arrives after the modal was closed and never starts the heartbeat', async () => {
    vi.useFakeTimers()
    const device = { id: 11, serial: 'DEV-11', status: 'online' }
    let resolveAcquire: (value: { lease_token: string }) => void = () => {}
    acquireLeaseMock.mockReturnValueOnce(new Promise((resolve) => { resolveAcquire = resolve }))

    const wrapper = mountModal({ open: true, device })
    await flushPromises()
    expect(acquireLeaseMock).toHaveBeenCalledTimes(1)

    await wrapper.setProps({ open: false })
    expect(releaseLeaseMock).not.toHaveBeenCalled()

    resolveAcquire({ lease_token: 'late-lease' })
    await flushPromises()

    expect(releaseLeaseMock).toHaveBeenCalledTimes(1)
    expect(releaseLeaseMock).toHaveBeenCalledWith(11, 'late-lease')
    expect((wrapper.vm as unknown as { hasControlLease: boolean }).hasControlLease).toBe(false)

    await vi.advanceTimersByTimeAsync(60_000)
    expect(heartbeatLeaseMock).not.toHaveBeenCalled()
    expect(acquireLeaseMock).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('releases the previous device lease by its own id before acquiring one for the switched device', async () => {
    vi.useFakeTimers()
    const first = { id: 21, serial: 'DEV-21', status: 'online' }
    const second = { id: 22, serial: 'DEV-22', status: 'online' }
    acquireLeaseMock
      .mockResolvedValueOnce({ lease_token: 'lease-21' })
      .mockResolvedValueOnce({ lease_token: 'lease-22' })

    const wrapper = mountModal({ open: true, device: first })
    await flushPromises()
    expect(acquireLeaseMock).toHaveBeenCalledWith(21, expect.objectContaining({ ttl_seconds: 90 }))

    await wrapper.setProps({ device: second as unknown as DeviceItem })
    await flushPromises()

    expect(releaseLeaseMock).toHaveBeenCalledTimes(1)
    expect(releaseLeaseMock).toHaveBeenCalledWith(21, 'lease-21')
    expect(acquireLeaseMock).toHaveBeenCalledTimes(2)
    expect(acquireLeaseMock).toHaveBeenLastCalledWith(22, expect.objectContaining({ ttl_seconds: 90 }))

    await wrapper.findAll('.nav-key-btn')[0].trigger('click')
    await flushPromises()
    expect(keyeventMock).toHaveBeenCalledWith(22, 4, 'lease-22')

    // 心跳只为新设备的新租约续期，旧 token 不再出现。
    await vi.advanceTimersByTimeAsync(25_000)
    expect(heartbeatLeaseMock).toHaveBeenCalledTimes(1)
    expect(heartbeatLeaseMock).toHaveBeenCalledWith(22, 'lease-22', 90)
    wrapper.unmount()
  })

  it('discards an in-flight lease for the old device and re-acquires for the device switched to meanwhile', async () => {
    const first = { id: 31, serial: 'DEV-31', status: 'online' }
    const second = { id: 32, serial: 'DEV-32', status: 'online' }
    let resolveFirst: (value: { lease_token: string }) => void = () => {}
    acquireLeaseMock
      .mockReturnValueOnce(new Promise((resolve) => { resolveFirst = resolve }))
      .mockResolvedValueOnce({ lease_token: 'lease-32' })

    const wrapper = mountModal({ open: true, device: first })
    await flushPromises()
    await wrapper.setProps({ device: second as unknown as DeviceItem })
    await flushPromises()
    // 第一次申请仍在途，第二台设备的申请尚未发出。
    expect(acquireLeaseMock).toHaveBeenCalledTimes(1)

    resolveFirst({ lease_token: 'lease-31' })
    await flushPromises()

    expect(releaseLeaseMock).toHaveBeenCalledWith(31, 'lease-31')
    expect(acquireLeaseMock).toHaveBeenCalledTimes(2)
    expect(acquireLeaseMock).toHaveBeenLastCalledWith(32, expect.objectContaining({ ttl_seconds: 90 }))

    await wrapper.findAll('.nav-key-btn')[0].trigger('click')
    await flushPromises()
    expect(keyeventMock).toHaveBeenCalledWith(32, 4, 'lease-32')
    wrapper.unmount()
  })

  it('shows the lease conflict reason inline instead of only a toast', async () => {
    const device = { id: 6, serial: 'DEV-6', brand: 'OPPO', model: 'OPPO R11', status: 'online' }
    // http 拦截器把 409 的 detail 作为字符串拒绝，而不是 axios 错误对象。
    acquireLeaseMock.mockRejectedValueOnce('设备已被“自动化用例执行”占用，预计 1 分 30 秒 后释放')

    const wrapper = mountModal({ open: true, device })
    await flushPromises()

    const alert = wrapper.find('.mirror-lease-alert')
    expect(alert.exists()).toBe(true)
    expect(alert.text()).toContain('自动化用例执行')
    expect(alert.text()).toContain('1 分 30 秒')
    expect(wrapper.find('.header-lease-tag').text()).toContain('只读模式')
    wrapper.unmount()
  })

  it('offers to take over the caller’s own leftover lease', async () => {
    const device = { id: 7, serial: 'DEV-7', brand: 'OPPO', model: 'OPPO R11', status: 'busy' }
    acquireLeaseMock.mockRejectedValueOnce('设备已被“android-case-editor”占用，预计 1 分 20 秒后释放')

    const wrapper = mountModal({ open: true, device })
    await flushPromises()

    const takeover = wrapper
      .findAll('.mirror-lease-alert button')
      .find((button) => button.text().includes('接管我自己的租约'))
    expect(takeover).toBeTruthy()

    await takeover!.trigger('click')
    await flushPromises()

    expect(acquireLeaseMock).toHaveBeenLastCalledWith(7, {
      ttl_seconds: 90,
      owner_label: '投屏控制',
      takeover_own: true,
    })
    wrapper.unmount()
  })

  it('emits update:open false and close event when cancelled', async () => {
    const device = {
      id: 1,
      serial: 'DEV-1',
      brand: 'Google',
      model: 'Pixel',
      status: 'online',
    }

    const wrapper = mountModal({ open: true, device })
    await flushPromises()

    await wrapper.find('.modal-close').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('update:open')).toBeTruthy()
    expect(wrapper.emitted('update:open')![0]).toEqual([false])
    expect(wrapper.emitted('close')).toBeTruthy()

    wrapper.unmount()
  })

  it('shows a failed screenshot and retries only when requested', async () => {
    vi.useFakeTimers()
    const device = { id: 1, serial: 'DEV-1', status: 'online' }
    screenshotMock.mockRejectedValueOnce(new Error('unavailable'))
    const wrapper = mountModal({ open: true, device })
    const vm = wrapper.vm as unknown as { closeScrcpyStream: () => void; startMirrorPolling: () => void; refreshMirror: () => Promise<boolean>; retryScreenshot: () => Promise<void> }
    vm.closeScrcpyStream()
    vm.startMirrorPolling()
    await vm.refreshMirror()
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[role="alert"]').text()).toContain('无法获取设备画面')
    await vi.advanceTimersByTimeAsync(2000)
    expect(screenshotMock).toHaveBeenCalledTimes(1)
    await vm.retryScreenshot()
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.find('.mirror-img').exists()).toBe(true)
    expect(screenshotMock).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('explains that the live stream needs a secure origin when WebCodecs is unavailable', async () => {
    vi.mocked(isWebCodecsSupported).mockReturnValue(false)
    const device = { id: 1, serial: 'DEV-1', brand: 'OPPO', model: 'OPPO R11', resolution: '1080x1920', status: 'online' }
    const wrapper = mountModal({ open: true, device, leaseToken: 'device-lease' })
    await flushPromises()
    const vm = wrapper.vm as unknown as { refreshMirror: () => Promise<void> }
    await vm.refreshMirror()
    await flushPromises()

    const pill = wrapper.find('.stream-status-pill')
    await vi.waitFor(() => expect(pill.text()).toContain('实时流需 HTTPS 或 localhost 访问'))
    expect(pill.text()).toContain('截图降级模式')
    wrapper.unmount()
  })

  it('sends a keepalive DELETE lease request on pagehide and skips duplicate unmount release', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true })
    vi.stubGlobal('fetch', fetchMock)
    try {
      const device = { id: 9, serial: 'DEV-9', status: 'online' }
      const wrapper = mountModal({ open: true, device })
      await flushPromises()

      expect(acquireLeaseMock).toHaveBeenCalledTimes(1)
      window.dispatchEvent(new Event('pagehide'))

      expect(fetchMock).toHaveBeenCalledWith(
        '/api/v1/devices/9/lease',
        expect.objectContaining({
          method: 'DELETE',
          keepalive: true,
          credentials: 'include',
          body: JSON.stringify({ lease_token: 'auto-test-lease' }),
        }),
      )

      wrapper.unmount()
      expect(releaseLeaseMock).not.toHaveBeenCalled()
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('emits draft-captured when closing while recording steps, but not after explicit discard', async () => {
    const device = { id: 2, serial: 'DEV-DRAFT', brand: 'Pixel', model: '8', status: 'online' }
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'lease-1' })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      startRecording: () => void
      discardRecording: () => void
      handleClose: () => void
      recordedSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
    }

    vm.startRecording()
    vm.recordedSteps.push({ action: 'tap', name: '点击登录', params: { x: 10, y: 20 } })
    vm.handleClose()

    expect(wrapper.emitted('draft-captured')?.[0]?.[0]).toEqual([
      { action: 'tap', name: '点击登录', params: { x: 10, y: 20 } },
    ])
    expect(wrapper.emitted('draft-captured')?.[0]?.[1]).toEqual(device)

    vm.startRecording()
    vm.recordedSteps.push({ action: 'tap', name: '被丢弃步骤', params: { x: 1, y: 2 } })
    vm.discardRecording()
    vm.handleClose()

    expect(wrapper.emitted('draft-captured')).toHaveLength(1)
    wrapper.unmount()
  })

  it('masks sensitive quick text in recorded draft while sending plaintext to device and resets on discard', async () => {
    inputTextMock.mockResolvedValue({ ok: true })
    const device = { id: 2, serial: 'DEV-SEC', brand: 'Pixel', model: '8', status: 'online' }
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'lease-sec' })
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      startRecording: () => void
      discardRecording: () => void
      recordedSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
    }

    vm.startRecording()
    const checkbox = wrapper.find('.mirror-sensitive-checkbox')
    const input = wrapper.find('.quick-input')
    expect(input.attributes('type')).toBe('text')

    await checkbox.setValue(true)
    expect(input.attributes('type')).toBe('password')

    await input.setValue('MySecretPwd!99')
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()

    expect(inputTextMock).toHaveBeenCalledWith(2, 'MySecretPwd!99', 'lease-sec')
    expect(vm.recordedSteps).toEqual([
      { action: 'input', name: '输入敏感值（请手动填写）', params: { text: '', sensitive: true } },
    ])

    vm.discardRecording()
    await wrapper.vm.$nextTick()
    expect((checkbox.element as HTMLInputElement).checked).toBe(false)
    expect(input.attributes('type')).toBe('text')
    wrapper.unmount()
  })

  it('routes worker-owned devices to device-scoped Scrcpy WebSocket relay while preserving local Scrcpy path', async () => {
    vi.useFakeTimers()
    const OriginalWebSocket = globalThis.WebSocket
    const wsInstances: Array<{ url: string; sent: string[]; onmessage: ((e: any) => void) | null; onclose: (() => void) | null; onerror: (() => void) | null }> = []
    class FakeWS {
      static OPEN = 1
      readyState = 1
      binaryType = 'arraybuffer'
      onopen: (() => void) | null = null
      onclose: (() => void) | null = null
      onerror: (() => void) | null = null
      onmessage: ((e: any) => void) | null = null
      sent: string[] = []
      url: string
      constructor(url: string) {
        this.url = url
        wsInstances.push(this)
      }
      send(data: string) {
        this.sent.push(data)
      }
      close() {}
    }
    globalThis.WebSocket = FakeWS as unknown as typeof WebSocket
    try {
      const workerWrapper = mountModal({
        open: true,
        device: { id: 11, serial: 'DEV-WIN-A', worker_id: 'win-a', status: 'online' },
        leaseToken: 'lease-worker',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()
      expect(wsInstances.some((ws) => ws.url.includes('/ws/scrcpy/devices/11') && ws.url.includes('lease_token=lease-worker'))).toBe(true)

      const workerWs = wsInstances[0]
      workerWs.onmessage?.({ data: JSON.stringify({ type: 'metadata', width: 1080, height: 2340 }) } as any)
      await workerWrapper.vm.$nextTick()
      expect((workerWrapper.vm as unknown as { realResolution: { w: number; h: number } }).realResolution).toEqual({ w: 1080, h: 2340 })

      // 模拟中继断开时，平滑退回截图轮询兜底。
      workerWs.onerror?.()
      await flushPromises()
      expect(workerWrapper.find('.mirror-img').exists()).toBe(true)
      workerWrapper.unmount()

      const localWrapper = mountModal({
        open: true,
        device: { id: 12, serial: 'DEV-LOCAL', worker_id: 'local', status: 'online' },
        leaseToken: 'lease-local',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()
      expect(wsInstances.some((ws) => ws.url.includes('/ws/scrcpy/DEV-LOCAL'))).toBe(true)
      localWrapper.unmount()
    } finally {
      globalThis.WebSocket = OriginalWebSocket
    }
  })

  it('reconnects stream via deviceApi.reconnectStream and attaches lease_token to WS control commands', async () => {
    vi.useFakeTimers()
    const OriginalWebSocket = globalThis.WebSocket
    const wsInstances: Array<{ url: string; sent: string[] }> = []
    class FakeWS {
      static OPEN = 1
      readyState = 1
      binaryType = 'arraybuffer'
      onopen: (() => void) | null = null
      onclose: (() => void) | null = null
      onerror: (() => void) | null = null
      onmessage: ((e: any) => void) | null = null
      sent: string[] = []
      url: string
      constructor(url: string) {
        this.url = url
        wsInstances.push(this)
      }
      send(data: string) {
        this.sent.push(data)
      }
      close() {}
    }
    globalThis.WebSocket = FakeWS as unknown as typeof WebSocket
    const { deviceApi } = await import('@/api')
    const reconnectSpy = vi.mocked(deviceApi.reconnectStream)
    reconnectSpy.mockResolvedValue({ status: 'ok', mode: 'worker_relay', device_id: 21, serial: 'DEV-R11' })

    try {
      const wrapper = mountModal({
        open: true,
        device: { id: 21, serial: 'DEV-R11', worker_id: 'worker-local', status: 'online' },
        leaseToken: 'lease-21',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()
      expect(wsInstances).toHaveLength(1)

      const vm = wrapper.vm as unknown as {
        isScrcpyLive: boolean
        sendKeyEvent: (keycode: number) => Promise<void>
        handleReconnectStream: () => Promise<void>
      }
      vm.isScrcpyLive = true
      await vm.sendKeyEvent(3)
      expect(JSON.parse(wsInstances[0].sent[0])).toEqual({
        type: 'key',
        keycode: 3,
        lease_token: 'lease-21',
      })

      await vm.handleReconnectStream()
      await flushPromises()
      expect(reconnectSpy).toHaveBeenCalledWith(21, true)
      expect(wsInstances).toHaveLength(2)
      expect(wsInstances[1].url).toContain('/ws/scrcpy/devices/21')
      wrapper.unmount()
    } finally {
      globalThis.WebSocket = OriginalWebSocket
    }
  })

  it('disables mask and ESC keyboard closing to prevent accidental dismissal while mirroring', () => {
    const wrapper = mountModal({
      open: true,
      device: { id: 30, serial: 'DEV-LOCK-CLOSE', status: 'online' },
      leaseToken: 'lease-30',
    })
    const modal = wrapper.find('.ant-modal')
    expect(modal.attributes('data-mask-closable')).toBe('false')
    expect(modal.attributes('data-keyboard')).toBe('false')
    wrapper.unmount()
  })

  it('queries uiTarget for locator properties when recording a scrcpy tap', async () => {
    vi.useFakeTimers()
    const OriginalWebSocket = globalThis.WebSocket
    const sentFrames: string[] = []
    class FakeWS {
      static OPEN = 1
      readyState = 1
      binaryType = 'arraybuffer'
      onopen: (() => void) | null = null
      onclose: (() => void) | null = null
      onerror: (() => void) | null = null
      onmessage: ((e: any) => void) | null = null
      constructor(_url: string) {
        setTimeout(() => this.onopen?.(), 0)
      }
      send(data: string) {
        sentFrames.push(data)
      }
      close() {}
    }
    globalThis.WebSocket = FakeWS as unknown as typeof WebSocket
    uiTargetMock.mockResolvedValueOnce({ target: { resourceId: 'com.demo:id/submit', text: '提交' } })

    try {
      const wrapper = mountModal({
        open: true,
        device: { id: 1, serial: 'DEV-SCRCPY-REC', status: 'online' },
        recordable: true,
        leaseToken: 'lease-rec',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()

      const vm = wrapper.vm as unknown as {
        isScrcpyLive: boolean
        startRecording: () => void
        recordedSteps: Array<{ action: string; params: Record<string, unknown> }>
        onCanvasMouseDown: (e: MouseEvent) => void
        onWindowMouseUp: (e: MouseEvent) => Promise<void>
      }
      // Prepare fake canvas bounds cleanly by triggering recording and stubbing rect
      const canvasEl = wrapper.find('canvas').element as HTMLCanvasElement
      canvasEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 720, height: 1280 } as DOMRect)
      vm.isScrcpyLive = true
      vm.startRecording()
      vm.onCanvasMouseDown(new MouseEvent('mousedown', { clientX: 100, clientY: 200 }))
      await vm.onWindowMouseUp(new MouseEvent('mouseup', { clientX: 100, clientY: 200 }))
      await flushPromises()

      expect(uiTargetMock).toHaveBeenCalled()
      expect(sentFrames.some((f) => f.includes('"type":"touch"'))).toBe(true)
      expect(vm.recordedSteps).toHaveLength(1)
      expect(vm.recordedSteps[0].params.resourceId).toBe('com.demo:id/submit')
      wrapper.unmount()
    } finally {
      globalThis.WebSocket = OriginalWebSocket
    }
  })

  it('loads transport metrics modal and hover hierarchy nodes on toggle', async () => {
    uiHierarchyMock.mockResolvedValue({
      nodes: [
        {
          bounds: { left: 10, top: 20, right: 200, bottom: 100 },
          text: '登录按钮',
          resourceId: 'com.demo:id/btn_login',
          clickable: true,
          isLeaf: true,
        },
      ],
    })
    transportMetricsMock.mockResolvedValue({
      serial: 'DEV-METRICS',
      operations: { screenshot: { count: 4, failures: 0, timeouts: 0, bytes: 8192, dropped: 0, max_queue_depth: 0, sample_count: 4, p50_ms: 42, p95_ms: 68, updated_at: 1 } },
    })

    const wrapper = mountModal({
      open: true,
      device: { id: 1, serial: 'DEV-METRICS', status: 'online' },
      recordable: true,
      leaseToken: 'lease-m',
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      handleHoverToggle: (checked: boolean) => void
      hierarchyNodes: Array<Record<string, unknown>>
      transportMetricsOpen: boolean
    }
    vm.handleHoverToggle(true)
    await flushPromises()
    expect(uiHierarchyMock).toHaveBeenCalledWith(1)
    expect(vm.hierarchyNodes).toHaveLength(1)

    await wrapper.find('.transport-metrics-btn').trigger('click')
    await flushPromises()
    expect(vm.transportMetricsOpen).toBe(true)
    expect(transportMetricsMock).toHaveBeenCalledWith(1)
    wrapper.unmount()
  })

  it('keeps physicalResolution across scaled stream metadata and forces lossless PNG crop when surface is scaled', async () => {
    const OriginalWebSocket = globalThis.WebSocket
    let lastWs = null as MetadataWs | null
    class MetadataWs {
      binaryType = 'arraybuffer'
      onmessage: ((e: { data: unknown }) => void) | null = null
      onclose: (() => void) | null = null
      constructor() {
        lastWs = this
      }
      close() {}
      send() {}
    }
    globalThis.WebSocket = MetadataWs as unknown as typeof WebSocket
    vi.useFakeTimers()

    try {
      const wrapper = mountModal({
        open: true,
        device: { id: 1, serial: 'DEV-PHYS', resolution: '1080x2400', status: 'online' },
        projectId: 5,
        recordable: true,
        leaseToken: 'lease-p',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()

      lastWs?.onmessage?.({ data: JSON.stringify({ type: 'metadata', width: 360, height: 800 }) })
      const vm = wrapper.vm as unknown as {
        realResolution: { w: number; h: number }
        isScrcpyLive: boolean
        openCropModal: () => void
        captureCurrentMirrorDataUrl: () => string | null
        cropModalContext: { snapshotDataUrl?: string | null } | null
      }
      expect(vm.realResolution).toEqual({ w: 1080, h: 2400 })

      // Landscape rotation swaps physical dimensions instead of shrinking to 800x360
      lastWs?.onmessage?.({ data: JSON.stringify({ type: 'metadata', width: 800, height: 360 }) })
      expect(vm.realResolution).toEqual({ w: 2400, h: 1080 })

      // Scaled canvas or JPEG polling returns null so AndroidImageCropModal grabs lossless PNG
      const canvasEl = wrapper.find('canvas').element as HTMLCanvasElement
      canvasEl.width = 800
      canvasEl.height = 360
      vm.isScrcpyLive = true
      expect(vm.captureCurrentMirrorDataUrl()).toBeNull()

      vm.openCropModal()
      expect(vm.cropModalContext?.snapshotDataUrl).toBeNull()
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
      globalThis.WebSocket = OriginalWebSocket
    }
  })

  it('resolves uiTarget with physical coordinates BEFORE dispatching TOUCH_UP during scrcpy recording', async () => {
    vi.useFakeTimers()
    const OriginalWebSocket = globalThis.WebSocket
    const eventOrder: string[] = []
    class OrderWs {
      static OPEN = 1
      readyState = 1
      binaryType = 'arraybuffer'
      onopen: (() => void) | null = null
      onclose: (() => void) | null = null
      onerror: (() => void) | null = null
      onmessage: ((e: { data: unknown }) => void) | null = null
      constructor() {
        setTimeout(() => this.onopen?.(), 0)
      }
      send(data: string) {
        if (data.includes('"action":1')) {
          eventOrder.push('ws_touch_up')
        }
      }
      close() {}
    }
    globalThis.WebSocket = OrderWs as unknown as typeof WebSocket
    uiTargetMock.mockImplementationOnce(async () => {
      eventOrder.push('ui_target')
      return { target: { text: '去结算' } }
    })

    try {
      const wrapper = mountModal({
        open: true,
        device: { id: 1, serial: 'DEV-SCALED', resolution: '1080x2400', status: 'online' },
        recordable: true,
        leaseToken: 'lease-order',
      })
      await vi.advanceTimersByTimeAsync(80)
      await flushPromises()

      const vm = wrapper.vm as unknown as {
        isScrcpyLive: boolean
        startRecording: () => void
        recordedSteps: Array<{ action: string; params: Record<string, unknown> }>
        onCanvasMouseDown: (e: MouseEvent) => void
        onWindowMouseUp: (e: MouseEvent) => Promise<void>
      }
      const canvasEl = wrapper.find('canvas').element as HTMLCanvasElement
      canvasEl.width = 540
      canvasEl.height = 1200
      canvasEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 540, height: 1200 } as DOMRect)
      vm.isScrcpyLive = true
      vm.startRecording()
      vm.onCanvasMouseDown(new MouseEvent('mousedown', { clientX: 270, clientY: 600 }))
      await vm.onWindowMouseUp(new MouseEvent('mouseup', { clientX: 270, clientY: 600 }))
      await flushPromises()

      expect(eventOrder).toEqual(['ui_target', 'ws_touch_up'])
      expect(uiTargetMock).toHaveBeenCalledWith(1, { x: 540, y: 1200 })
      expect(vm.recordedSteps[0].params.x).toBe(540)
      expect(vm.recordedSteps[0].params.y).toBe(1200)
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
      globalThis.WebSocket = OriginalWebSocket
    }
  })

  it('supports editing recorded steps (insert wait, reorder, delete), locking inspector nodes, and launching apps', async () => {
    uiHierarchyMock.mockResolvedValue({
      nodes: [
        {
          bounds: { left: 40, top: 80, right: 240, bottom: 160 },
          text: '立即登录',
          resourceId: 'com.demo:id/login_btn',
          className: 'android.widget.Button',
        },
      ],
    })
    packagesMock.mockResolvedValue({
      device_id: 1,
      serial: 'DEV-1',
      current_package: 'com.demo.app',
      current_activity: '.MainActivity',
      packages: ['com.demo.app', 'com.android.settings'],
      read_at: null,
      stale: false,
    })

    const device = { id: 1, serial: 'DEV-1', brand: 'Google', model: 'Pixel', resolution: '1080x1920', status: 'online' }
    const wrapper = mountModal({ open: true, device, recordable: true, leaseToken: 'lease-edit' })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      autoAssert: boolean
      rightPanelOpen: boolean
      rightTab: string
      lockedNode: { text?: string; resourceId?: string } | null
      startRecording: () => void
      insertWaitStep: () => void
      moveRecordedStep: (index: number, delta: -1 | 1) => void
      removeRecordedStep: (index: number) => void
      finishRecording: () => Promise<void>
      handleHoverToggle: (checked: boolean) => void
      recordedSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
    }

    expect(vm.rightPanelOpen).toBe(true)
    expect(vm.rightTab).toBe('record')
    vm.autoAssert = false
    vm.startRecording()
    vm.insertWaitStep()
    expect(vm.recordedSteps).toHaveLength(1)

    // Switch to Apps tab and launch com.demo.app while recording
    await wrapper.find('[data-testid="mirror-tab-apps"]').trigger('click')
    await flushPromises()
    expect(packagesMock).toHaveBeenCalledWith(1)
    await wrapper.find('[data-testid="pkg-launch-btn"]').trigger('click')
    await flushPromises()
    expect(executeStepMock).toHaveBeenCalledWith(
      1,
      { action: 'start_app', params: { package: 'com.demo.app' }, project_id: undefined },
      'lease-edit',
    )
    expect(vm.recordedSteps.map((s) => s.action)).toEqual(['wait', 'start_app'])

    // Switch back to Record tab, reorder and delete wait step
    await wrapper.find('[data-testid="mirror-tab-record"]').trigger('click')
    vm.moveRecordedStep(1, -1)
    expect(vm.recordedSteps.map((s) => s.action)).toEqual(['start_app', 'wait'])
    vm.removeRecordedStep(1)
    expect(vm.recordedSteps.map((s) => s.action)).toEqual(['start_app'])

    // Switch to Inspector tab, load hierarchy, and click to lock node
    await wrapper.find('[data-testid="mirror-tab-inspector"]').trigger('click')
    vm.handleHoverToggle(true)
    await flushPromises()
    await wrapper.find('[data-testid="inspector-node-item"]').trigger('click')
    expect(vm.lockedNode?.resourceId).toBe('com.demo:id/login_btn')

    // Collapse right panel narrows modal width
    await wrapper.find('.panel-toggle-btn').trigger('click')
    expect(vm.rightPanelOpen).toBe(false)

    await vm.finishRecording()
    expect(wrapper.emitted('recorded')?.[0]?.[0]).toEqual([
      { action: 'start_app', name: '启动 com.demo.app', params: { package: 'com.demo.app' } },
    ])
    wrapper.unmount()
  })

  it('detects remote client_owned devices cleanly without polling screenshot in a loop and supports static mode', async () => {
    const clientDevice = {
      id: 5719,
      serial: 'b01ac8cb',
      model: 'OPPO R11',
      status: 'online',
      connection_mode: 'client_owned',
      client_id: 'desktop-c291b42e1154',
      worker_id: 'client:desktop-c291b42e1154',
    }
    const wrapper = mountModal({ open: true, device: clientDevice })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      previewMode: 'live' | 'static'
      refreshMirror: () => Promise<boolean>
    }
    expect(wrapper.find('.alert-stub').text()).toContain('desktop-c291b42e1154')
    expect(screenshotMock).not.toHaveBeenCalled()

    vm.previewMode = 'static'
    await flushPromises()
    expect(await vm.refreshMirror()).toBe(false)
    wrapper.unmount()
  })

  it('defaults inline stage to auto scale mode and caps screen height to available viewport', async () => {
    const originalInnerHeight = window.innerHeight
    const wrapper = mountStage({
      open: true,
      device: { id: 5719, serial: 'b01ac8cb', model: 'OPPO R11', resolution: '1080x1920', status: 'online' },
    })
    await flushPromises()

    const shellEl = wrapper.find('.mirror-stage-shell').element as HTMLElement
    shellEl.getBoundingClientRect = () => ({ top: 150, left: 0, right: 900, bottom: 780, width: 900, height: 630 } as DOMRect)

    Object.defineProperty(window, 'innerHeight', { configurable: true, writable: true, value: 900 })
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    // 900 - 150 - 12 - (44 + 34 + 74) = 586px (nav buttons moved into side rail)
    expect(wrapper.find('.mirror-canvas').attributes('style') || '').toContain('max-height: 586px')
    expect(wrapper.find('.mirror-nav-bar').exists()).toBe(false)
    expect(wrapper.findAll('.mirror-side-rail .nav-key-btn')).toHaveLength(6)

    Object.defineProperty(window, 'innerHeight', { configurable: true, writable: true, value: 680 })
    window.dispatchEvent(new Event('resize'))
    await flushPromises()
    // Keeps at least 440px comfortable floor instead of shrinking below 400px
    expect(wrapper.find('.mirror-canvas').attributes('style') || '').toContain('max-height: 440px')
    expect(wrapper.emitted('layout-change')?.[0]?.[0]).toMatchObject({ scaleMode: 'auto' })

    Object.defineProperty(window, 'innerHeight', { configurable: true, writable: true, value: originalInnerHeight })
    wrapper.unmount()
  })
})
