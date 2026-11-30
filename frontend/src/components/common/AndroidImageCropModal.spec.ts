import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AndroidImageCropModal from './AndroidImageCropModal.vue'
import DeviceTransportMetricsModal from './DeviceTransportMetricsModal.vue'

const { screenshot, cropVisualTemplate, transportMetrics, resetTransportMetrics, messageWarning } = vi.hoisted(() => ({
  screenshot: vi.fn(),
  cropVisualTemplate: vi.fn(),
  transportMetrics: vi.fn(),
  resetTransportMetrics: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: messageWarning },
}))
vi.mock('@/api', () => ({
  deviceApi: { screenshot, cropVisualTemplate, transportMetrics, resetTransportMetrics },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup: (props, { slots, emit }) => () =>
    h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.()),
})

beforeEach(() => {
  vi.clearAllMocks()
})

describe('AndroidImageCropModal & DeviceTransportMetricsModal', () => {
  it('reuses pre-tap snapshot data URL and rejects boxes smaller than 12px', async () => {
    cropVisualTemplate.mockResolvedValue({
      object_name: 'visual-templates/projects/4/t1.png',
      template_sha256: 'b'.repeat(64),
      source_size: [1080, 1920],
      tap_anchor: [0.5, 0.5],
    })

    const wrapper = mount(AndroidImageCropModal, {
      props: {
        open: true,
        deviceId: 2,
        projectId: 4,
        initialPoint: { x: 100, y: 200 },
        initialImageDataUrl: 'data:image/png;base64,ZmFrZS1wbmc=',
      },
      global: {
        stubs: {
          AModal: passthrough('AModal'),
          ASpin: passthrough('ASpin'),
        },
      },
    })
    await flushPromises()
    expect(screenshot).not.toHaveBeenCalled()

    const vm = wrapper.vm as unknown as {
      selection: { x1: number; y1: number; x2: number; y2: number } | null
      confirmCrop: () => Promise<void>
    }
    vm.selection = { x1: 10, y1: 10, x2: 15, y2: 15 }
    await vm.confirmCrop()
    expect(messageWarning).toHaveBeenCalledWith('case.android_editor.crop_too_small')
    expect(cropVisualTemplate).not.toHaveBeenCalled()

    vm.selection = { x1: 80, y1: 180, x2: 140, y2: 240 }
    await vm.confirmCrop()
    expect(cropVisualTemplate).toHaveBeenCalledWith(
      expect.objectContaining({ project_id: 4, screenshot_base64: 'ZmFrZS1wbmc=', x1: 80, y2: 240 }),
    )
    expect(wrapper.emitted('cropped')).toHaveLength(1)
    wrapper.unmount()
  })

  it('loads link metrics and disables reset button when canModify is false', async () => {
    transportMetrics.mockResolvedValue({
      serial: 'EMU-TM',
      operations: { screenshot: { count: 2, failures: 0, p50_ms: 30, p95_ms: 45, bytes: 2048 } },
    })

    const wrapper = mount(DeviceTransportMetricsModal, {
      props: { open: true, deviceId: 3, serial: 'EMU-TM', canModify: false },
      global: {
        stubs: {
          AModal: passthrough('AModal'),
          ASpace: passthrough('ASpace'),
          ASpin: passthrough('ASpin'),
          ATable: passthrough('ATable'),
          AEmpty: passthrough('AEmpty'),
          AButton: buttonStub,
        },
      },
    })
    await flushPromises()
    expect(transportMetrics).toHaveBeenCalledWith(3)

    const buttons = wrapper.findAll('button')
    const resetBtn = buttons.find((b) => b.text() === 'device.mirror_modal.transport_metrics_reset')
    expect(resetBtn?.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('blocks low-quality crop templates and clears modal & metrics state on close', async () => {
    cropVisualTemplate.mockResolvedValue({
      object_name: 'visual-templates/projects/4/low.png',
      template_sha256: 'c'.repeat(64),
      source_size: [1080, 1920],
      tap_anchor: [0.5, 0.5],
      quality_ok: false,
    })

    const cropWrapper = mount(AndroidImageCropModal, {
      props: {
        open: true,
        deviceId: 2,
        projectId: 4,
        initialImageDataUrl: 'data:image/png;base64,ZmFrZS1wbmc=',
      },
      global: { stubs: { AModal: passthrough('AModal'), ASpin: passthrough('ASpin') } },
    })
    await flushPromises()
    const cropVm = cropWrapper.vm as unknown as {
      selection: { x1: number; y1: number; x2: number; y2: number } | null
      confirmCrop: () => Promise<void>
      onPointerCancel: (e: PointerEvent) => void
    }
    cropVm.selection = { x1: 10, y1: 10, x2: 40, y2: 40 }
    await cropVm.confirmCrop()
    expect(messageWarning).toHaveBeenCalledWith('case.android_editor.crop_quality_warn')
    expect(cropWrapper.emitted('cropped')).toBeUndefined()

    const releaseMock = vi.fn()
    cropVm.onPointerCancel({
      pointerId: 1,
      currentTarget: { releasePointerCapture: releaseMock } as unknown as EventTarget,
    } as unknown as PointerEvent)
    expect(releaseMock).toHaveBeenCalledWith(1)

    await cropWrapper.setProps({ open: false })
    await flushPromises()
    expect(cropVm.selection).toBeNull()
    cropWrapper.unmount()

    let resolveMetrics!: (v: unknown) => void
    transportMetrics.mockImplementationOnce(() => new Promise((r) => { resolveMetrics = r }))
    const tmWrapper = mount(DeviceTransportMetricsModal, {
      props: { open: true, deviceId: 3, serial: 'EMU-TM', canModify: true },
      global: {
        stubs: {
          AModal: passthrough('AModal'),
          ASpace: passthrough('ASpace'),
          ASpin: passthrough('ASpin'),
          ATable: passthrough('ATable'),
          AEmpty: passthrough('AEmpty'),
          AButton: buttonStub,
        },
      },
    })
    await flushPromises()
    await tmWrapper.setProps({ open: false })
    await flushPromises()
    const tmVm = tmWrapper.vm as unknown as { loading: boolean }
    expect(tmVm.loading).toBe(false)
    resolveMetrics({ serial: 'EMU-TM', operations: {} })
    await flushPromises()
    tmWrapper.unmount()
  })
})
