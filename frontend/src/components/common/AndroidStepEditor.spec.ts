import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AndroidStepEditor from './AndroidStepEditor.vue'

const {
  packages,
  refreshPackages,
  screenshot,
  tap,
  uiTarget,
  uiAnchors,
  uiHierarchy,
  cropVisualTemplate,
  matchImagePreview,
  executeStep,
  messageWarning,
  messageSuccess,
  messageError,
} = vi.hoisted(() => ({
  packages: vi.fn(),
  refreshPackages: vi.fn(),
  screenshot: vi.fn(),
  tap: vi.fn(),
  uiTarget: vi.fn(),
  uiAnchors: vi.fn(),
  uiHierarchy: vi.fn(),
  cropVisualTemplate: vi.fn(),
  matchImagePreview: vi.fn(),
  executeStep: vi.fn(),
  messageWarning: vi.fn(),
  messageSuccess: vi.fn(),
  messageError: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { warning: messageWarning, success: messageSuccess, error: messageError },
}))
vi.mock('@/api', () => ({
  deviceApi: {
    packages,
    refreshPackages,
    screenshot,
    tap,
    uiTarget,
    uiAnchors,
    uiHierarchy,
    cropVisualTemplate,
    matchImagePreview,
    executeStep,
  },
}))

const draggableStub = defineComponent({
  name: 'draggable',
  props: ['modelValue'],
  setup(props, { slots }) {
    return () =>
      h(
        'div',
        (props.modelValue as Array<Record<string, unknown>>).map((element, index) =>
          slots.item?.({ element, index }),
        ),
      )
  },
})

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const cardStub = defineComponent({
  name: 'ACard',
  setup: (_props, { slots }) => () =>
    h('div', { class: 'a-card-stub' }, [slots.title?.(), slots.extra?.(), slots.default?.()]),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_props, { slots }) => () => h('div', { class: 'dropdown-stub' }, [slots.default?.(), slots.overlay?.()]),
})

const menuStub = defineComponent({
  name: 'AMenu',
  emits: ['click'],
  setup: (_props, { slots, emit }) => () =>
    h(
      'div',
      { class: 'menu-stub' },
      slots.default?.().map((vnode) =>
        h(vnode, {
          onClick: () => emit('click', { key: vnode.key ?? (vnode.props as Record<string, unknown> | null)?.key }),
        }),
      ),
    ),
})

const radioGroupStub = defineComponent({
  name: 'ARadioGroup',
  props: ['value', 'disabled'],
  emits: ['update:value'],
  setup: (_props, { slots, emit }) => () =>
    h(
      'div',
      { class: 'radio-group-stub' },
      slots.default?.().map((vnode) => {
        const value = (vnode.props as Record<string, unknown> | null)?.value
        return h(vnode, {
          onClick: () => emit('update:value', value),
        })
      }),
    ),
})

const globalStubs = {
  draggable: draggableStub,
  AAutoComplete: passthrough('AAutoComplete'),
  AAlert: passthrough('AAlert'),
  AButton: defineComponent({
    name: 'AButton',
    emits: ['click'],
    setup: (_props, { slots, emit, attrs }) => () =>
      h('button', { ...attrs, onClick: () => emit('click') }, slots.default?.()),
  }),
  ACard: cardStub,
  ADropdown: dropdownStub,
  AEmpty: passthrough('AEmpty'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputNumber: passthrough('AInputNumber'),
  AMenu: menuStub,
  AMenuItem: passthrough('AMenuItem'),
  ARadioButton: defineComponent({
    name: 'ARadioButton',
    props: ['value'],
    setup: (props, { slots }) => () =>
      h('button', { type: 'button', 'data-radio-value': props.value }, slots.default?.()),
  }),
  ARadioGroup: radioGroupStub,
  ARow: passthrough('ARow'),
  ACol: passthrough('ACol'),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ASwitch: passthrough('ASwitch'),
  ATag: passthrough('ATag'),
  CopyOutlined: true,
  DeviceTransportMetricsModal: defineComponent({ name: 'DeviceTransportMetricsModal', setup: () => () => h('div') }),
}

function mountEditor(deviceId: number | null = 5) {
  return mount(AndroidStepEditor, {
    props: {
      modelValue: [{ action: 'start_app', name: '启动应用', params: { package: '' } }],
      deviceId,
    },
    global: { stubs: globalStubs },
  })
}

describe('AndroidStepEditor package suggestions', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    packages.mockResolvedValue({
      device_id: 5,
      serial: '172.16.101.11:5555',
      current_package: 'com.hopesen.aiphytraining',
      current_activity: '.view.list.ExaminationListActivity',
      packages: ['com.hopesen.aiphytraining', 'com.mgtv.tv'],
      read_at: '2026-11-12T09:30:00Z',
      stale: false,
      source: 'refresh',
    })
  })

  it('合入当前选择设备的已安装包名，并标记前台应用', async () => {
    const wrapper = mountEditor(5)
    await flushPromises()

    expect(packages).toHaveBeenCalledWith(5)
    const options = wrapper.vm.packageOptions
    expect(options.map((option) => option.value)).toEqual(['com.hopesen.aiphytraining', 'com.mgtv.tv'])
    expect(options[0].label).toContain('case.android_editor.device_foreground_tag')
    wrapper.unmount()
  })

  it('未选择设备时不请求包名，读取失败时静默降级', async () => {
    const withoutDevice = mountEditor(null)
    await flushPromises()
    expect(packages).not.toHaveBeenCalled()
    withoutDevice.unmount()

    packages.mockRejectedValue(new Error('device offline'))
    const failed = mountEditor(5)
    await flushPromises()
    expect(failed.vm.devicePackages).toEqual([])
    expect(failed.find('.step-card').exists()).toBe(true)
    failed.unmount()
  })

  it('支持工具栏新增断言、按步骤插入断言及可视化点选/整屏采集断言', async () => {
    screenshot.mockResolvedValue(new Blob(['img'], { type: 'image/png' }))
    uiAnchors.mockResolvedValue({
      anchors: { text: '课程详情', resourceId: 'com.demo:id/course_title' },
    })
    uiTarget.mockResolvedValue({
      target: { text: '立即报名', resourceId: 'com.demo:id/enroll_btn' },
    })

    const wrapper = mountEditor(5)
    await flushPromises()

    await wrapper.find('.add-assert-text-btn').trigger('click')
    await wrapper.find('.add-assert-element-btn').trigger('click')
    let emitted = wrapper.emitted('update:modelValue') as Array<[Array<Record<string, unknown>>]>
    expect(emitted[0][0]).toHaveLength(2)
    expect(emitted[0][0][1]).toEqual({
      action: 'assert_text',
      name: 'case.android_editor.actions.assert_text',
      params: { text: '' },
    })
    expect(emitted[1][0][2]).toEqual({
      action: 'assert_element',
      name: 'case.android_editor.actions.assert_element',
      params: { resourceId: '' },
    })

    // 从第 1 步后方直接插入断言元素（位置 index + 1）
    const firstCardMenu = wrapper.findAll('.step-card')[0].findAll('.menu-stub > div')
    await firstCardMenu[1].trigger('click')
    emitted = wrapper.emitted('update:modelValue') as Array<[Array<Record<string, unknown>>]>
    const insertedList = emitted[emitted.length - 1][0]
    expect(insertedList[1]).toEqual({
      action: 'assert_element',
      name: 'case.android_editor.actions.assert_element',
      params: { resourceId: '' },
    })

    // 整屏采集当前屏断言
    await wrapper.find('.capture-screen-assert-btn').trigger('click')
    await flushPromises()
    expect(uiAnchors).toHaveBeenCalledWith(5)
    emitted = wrapper.emitted('update:modelValue') as Array<[Array<Record<string, unknown>>]>
    const afterAnchorCapture = emitted[emitted.length - 1][0]
    expect(afterAnchorCapture.slice(-2)).toEqual([
      {
        action: 'assert_element',
        name: '断言元素 com.demo:id/course_title',
        params: { resourceId: 'com.demo:id/course_title' },
      },
      {
        action: 'assert_text',
        name: '断言文本 课程详情',
        params: { text: '课程详情' },
      },
    ])

    // 切换为点选文本断言模式后点击截图，不触发真实 tap，仅添加 assert_text
    const originalCreateObjectUrl = URL.createObjectURL
    URL.createObjectURL = vi.fn(() => 'blob:mock-screen')
    try {
      await wrapper.setProps({ modelValue: [{ action: 'click', name: '点击', params: {} }] })
      await wrapper.vm.$nextTick()
      const screenVm = wrapper.vm as unknown as {
        refreshScreenshot: () => Promise<void>
      }
      await screenVm.refreshScreenshot()
      await flushPromises()
      const initVm = wrapper.vm as unknown as {
        refreshScreenshot: () => Promise<void>
      }
      await initVm.refreshScreenshot()
      await flushPromises()

      const img = wrapper.find('.screen-canvas img').element as HTMLImageElement
      Object.defineProperty(img, 'naturalWidth', { value: 1080 })
      Object.defineProperty(img, 'naturalHeight', { value: 1920 })
      img.getBoundingClientRect = () =>
        ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 }) as DOMRect

      await wrapper.find('[data-radio-value="assert_text"]').trigger('click')
      const canvas = wrapper.find('.screen-canvas')
      canvas.element.dispatchEvent(new MouseEvent('pointerdown', { clientX: 100, clientY: 200, bubbles: true }))
      canvas.element.dispatchEvent(new MouseEvent('pointerup', { clientX: 100, clientY: 200, bubbles: true }))
      await flushPromises()

      expect(tap).not.toHaveBeenCalled()
      expect(uiTarget).toHaveBeenCalledWith(5, { x: 200, y: 400 })
      const latest = wrapper.emitted('update:modelValue')!
      expect(latest[latest.length - 1][0]).toEqual([
        { action: 'click', name: '点击', params: {} },
        { action: 'assert_text', name: '断言文本 立即报名', params: { text: '立即报名' } },
      ])
    } finally {
      URL.createObjectURL = originalCreateObjectUrl
    }

    wrapper.unmount()
  })

  it('无语义属性时弹出快捷转图像点击并支持画布框选、OCR 与单步试跑', async () => {
    screenshot.mockResolvedValue(new Blob(['img'], { type: 'image/png' }))
    uiTarget.mockResolvedValue({
      target: null,
      fallback_bounds: { left: 100, top: 200, right: 160, bottom: 260 },
    })
    cropVisualTemplate.mockResolvedValue({
      object_name: 'visual-templates/projects/9/tpl_abc.png',
      template_sha256: 'a'.repeat(64),
      source_size: [1080, 1920],
      tap_anchor: [0.5, 0.5],
      quality_ok: true,
    })
    executeStep.mockResolvedValue({
      success: true,
      duration_ms: 88,
      data: { extracted_text: '12345' },
    })
    tap.mockResolvedValue({ success: true })

    const originalCreateObjectUrl = URL.createObjectURL
    URL.createObjectURL = vi.fn(() => 'blob:mock-screen')
    try {
      const wrapper = mount(AndroidStepEditor, {
        props: {
          modelValue: [{ action: 'extract_by_ocr', name: '读取验证码', params: { region: '', extract_rule: 'digits', save_as: 'CODE' } }],
          deviceId: 5,
          projectId: 9,
          leaseToken: 'lease-5',
        },
        global: { stubs: globalStubs },
      })
      await flushPromises()
      const initVm = wrapper.vm as unknown as {
        refreshScreenshot: () => Promise<void>
      }
      await initVm.refreshScreenshot()
      await flushPromises()

      const img = wrapper.find('.screen-canvas img').element as HTMLImageElement
      Object.defineProperty(img, 'naturalWidth', { value: 1080 })
      Object.defineProperty(img, 'naturalHeight', { value: 1920 })
      img.getBoundingClientRect = () =>
        ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 }) as DOMRect

      // 1. 触发无语义点选 -> 出现快捷图像点击浮层 -> 确认裁切生成 click_image 步骤
      const canvas = wrapper.find('.screen-canvas')
      canvas.element.dispatchEvent(new MouseEvent('pointerdown', { clientX: 65, clientY: 115, bubbles: true }))
      canvas.element.dispatchEvent(new MouseEvent('pointerup', { clientX: 65, clientY: 115, bubbles: true }))
      await flushPromises()
      expect(wrapper.find('.quick-image-prompt').exists()).toBe(true)

      const vm = wrapper.vm as unknown as {
        beginQuickImageCropFromPrompt: () => void
        confirmInlineImageCrop: () => Promise<void>
        runSingleStep: (step: Record<string, unknown>) => Promise<void>
        steps: Array<Record<string, unknown>>
      }
      vm.beginQuickImageCropFromPrompt()
      await vm.confirmInlineImageCrop()
      await flushPromises()

      expect(cropVisualTemplate).toHaveBeenCalledWith(expect.objectContaining({ project_id: 9 }))
      expect(tap).toHaveBeenCalled()
      const latest = wrapper.emitted('update:modelValue')!
      const emittedSteps = latest[latest.length - 1][0] as Array<Record<string, unknown>>
      const addedClickImage = emittedSteps[1]
      expect(addedClickImage.action).toBe('click_image')

      // 2. 单步试跑
      await vm.runSingleStep(vm.steps[0])
      expect(executeStep).toHaveBeenCalledWith(5, expect.objectContaining({ action: 'extract_by_ocr', project_id: 9 }), 'lease-5')

      // 3. 图像试算命中：兼容后端仅返回 candidates[0].box / ncc（无顶层 bbox/score）
      matchImagePreview.mockResolvedValueOnce({
        status: 'matched',
        reason: 'ok',
        candidates: [{ box: [10, 20, 110, 120], ncc: 0.942 }],
        point: [60, 70],
      })
      const vmWithPreview = wrapper.vm as unknown as {
        previewImageMatchForStep: (step: Record<string, unknown>) => Promise<void>
        matchPreviewResult: { bbox: number[]; point: number[] | null; score: number } | null
      }
      await vmWithPreview.previewImageMatchForStep({
        _key: 99,
        action: 'click_image',
        name: '点图标',
        params: { image_object_name: 'visual-templates/projects/9/tpl_abc.png' },
      })
      expect(vmWithPreview.matchPreviewResult).toEqual({
        bbox: [10, 20, 110, 120],
        point: [60, 70],
        score: 0.942,
      })

      // 4. execute_on / platform_overrides 透传保留，quality_ok=false 拦截，删步/改动作清理预览与试跑状态
      await wrapper.setProps({
        modelValue: [
          {
            action: 'click',
            name: '跨端点击',
            params: { text: 'OK' },
            execute_on: ['android'],
            platform_overrides: { android: { text: 'OK' } },
          },
        ],
      })
      await flushPromises()
      const vmActions = wrapper.vm as unknown as {
        steps: Array<Record<string, unknown>>
        onActionChange: (s: Record<string, unknown>) => void
        removeStep: (idx: number) => void
        matchPreviewResult: unknown
        stepTrialResults: Record<number, unknown>
      }
      const stepObj = vmActions.steps[0]
      const keyNum = stepObj._key as number
      vmActions.matchPreviewResult = { bbox: [1, 2, 3, 4], point: [2, 3], score: 0.9 }
      vmActions.stepTrialResults = { [keyNum]: { success: true, label: 'ok' } }
      vmActions.onActionChange(stepObj)
      const afterChange = wrapper.emitted('update:modelValue')!.slice(-1)[0][0] as Array<Record<string, unknown>>
      expect(afterChange[0].execute_on).toEqual(['android'])
      expect(afterChange[0].platform_overrides).toEqual({ android: { text: 'OK' } })
      expect(vmActions.matchPreviewResult).toBeNull()
      expect(vmActions.stepTrialResults[keyNum]).toBeUndefined()

      cropVisualTemplate.mockResolvedValueOnce({
        object_name: 'visual-templates/projects/9/bad.png',
        template_sha256: 'd'.repeat(64),
        source_size: [1080, 1920],
        tap_anchor: [0.5, 0.5],
        quality_ok: false,
      })
      await wrapper.setProps({ modelValue: [{ action: 'click_image', name: '低质图', params: {} }] })
      await flushPromises()
      vm.beginQuickImageCropFromPrompt?.()
      const boxSetter = wrapper.vm as unknown as { cropBox: { x1: number; y1: number; x2: number; y2: number } | null }
      boxSetter.cropBox = { x1: 10, y1: 10, x2: 50, y2: 50 }
      const callsBefore = cropVisualTemplate.mock.calls.length
      await vm.confirmInlineImageCrop()
      expect(cropVisualTemplate.mock.calls.length).toBe(callsBefore + 1)
      expect(messageWarning).toHaveBeenCalledWith('case.android_editor.crop_quality_warn')

      wrapper.unmount()
    } finally {
      URL.createObjectURL = originalCreateObjectUrl
    }
  })

  it('auto-loads screenshot on mount and rolls back recorded tap step if device tap fails', async () => {
    screenshot.mockResolvedValue(new Blob(['img'], { type: 'image/png' }))
    uiTarget.mockResolvedValue({ target: { text: '登录' } })
    tap.mockRejectedValueOnce(new Error('lease expired'))
    const originalCreateObjectUrl = URL.createObjectURL
    URL.createObjectURL = vi.fn(() => 'blob:auto-screen')
    try {
      const wrapper = mount(AndroidStepEditor, {
        props: {
          modelValue: [],
          deviceId: 8,
          projectId: 9,
          leaseToken: 'lease-8',
        },
        global: { stubs: globalStubs },
      })
      await flushPromises()
      expect(screenshot).toHaveBeenCalledWith(8)

      const img = wrapper.find('.screen-canvas img').element as HTMLImageElement
      Object.defineProperty(img, 'naturalWidth', { value: 1080 })
      Object.defineProperty(img, 'naturalHeight', { value: 1920 })
      img.getBoundingClientRect = () =>
        ({ left: 0, top: 0, width: 540, height: 960, right: 540, bottom: 960 }) as DOMRect

      const canvas = wrapper.find('.screen-canvas')
      canvas.element.dispatchEvent(new MouseEvent('pointerdown', { clientX: 100, clientY: 200, bubbles: true }))
      canvas.element.dispatchEvent(new MouseEvent('pointerup', { clientX: 100, clientY: 200, bubbles: true }))
      await flushPromises()

      const vm = wrapper.vm as unknown as { steps: Array<Record<string, unknown>> }
      expect(tap).toHaveBeenCalledTimes(1)
      expect(vm.steps).toEqual([])
      expect(wrapper.emitted('visual-recorded')).toBeFalsy()
      wrapper.unmount()
    } finally {
      URL.createObjectURL = originalCreateObjectUrl
    }
  })

  it('reports the first failure once and never reports success after a failed run', async () => {
    screenshot.mockResolvedValue(new Blob(['img'], { type: 'image/png' }))
    executeStep.mockResolvedValueOnce({ success: false, error: 'not found' })
    const wrapper = mount(AndroidStepEditor, {
      props: {
        modelValue: [
          { action: 'click', name: '步骤1', params: { text: '登录' } },
          { action: 'assert_text', name: '步骤2', params: { text: '欢迎' } },
        ],
        deviceId: 5, projectId: 1, leaseToken: 'lease-5',
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    await wrapper.get('[data-test="run-from-step-btn"]').trigger('click')
    await flushPromises()
    expect(executeStep).toHaveBeenCalledTimes(1)
    expect(messageError).toHaveBeenCalledWith('case.editing.fail')
    expect(messageSuccess).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('supports quick-action insert, duplicate, disable toggle, collapse, and runFromStep skipping disabled steps', async () => {
    screenshot.mockResolvedValue(new Blob(['img'], { type: 'image/png' }))
    executeStep.mockResolvedValue({ success: true, duration_ms: 120, data: {} })
    const wrapper = mount(AndroidStepEditor, {
      props: {
        modelValue: [
          { action: 'click', name: '步骤1', params: { text: '跳过我' } },
          { action: 'click', name: '步骤2', disabled: true, params: { text: '禁用' } },
          { action: 'assert_text', name: '步骤3', params: { text: '成功' } },
        ],
        deviceId: 5,
        projectId: 1,
      },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    // 从第 2 步（disabled）触发续跑 -> 自动跳过第 2 步，只执行第 3 步
    const runFromBtns = wrapper.findAll('[data-test="run-from-step-btn"]')
    await runFromBtns[1].trigger('click')
    await flushPromises()
    expect(executeStep).toHaveBeenCalledTimes(1)
    expect(executeStep).toHaveBeenCalledWith(5, expect.objectContaining({ action: 'assert_text' }), undefined)

    // 复制第 1 步
    await wrapper.findAll('[data-test="duplicate-step-btn"]')[0].trigger('click')
    let emitted = wrapper.emitted('update:modelValue')!.slice(-1)[0][0] as Array<Record<string, unknown>>
    expect(emitted).toHaveLength(4)
    expect(emitted[1].name).toBe('步骤1 副本')

    // 禁用第 1 步
    await wrapper.findAll('[data-test="toggle-disable-step-btn"]')[0].trigger('click')
    emitted = wrapper.emitted('update:modelValue')!.slice(-1)[0][0] as Array<Record<string, unknown>>
    expect(emitted[0].disabled).toBe(true)

    // 快捷插入动作
    await wrapper.find('.quick-strip-btn').trigger('click')
    emitted = wrapper.emitted('update:modelValue')!.slice(-1)[0][0] as Array<Record<string, unknown>>
    expect(emitted[emitted.length - 1].action).toBe('start_app')

    // 全部折叠/展开
    await wrapper.find('[data-test="toggle-collapse-all"]').trigger('click')
    expect(wrapper.find('.step-body-content').exists()).toBe(false)
    await wrapper.find('[data-test="toggle-collapse-all"]').trigger('click')
    expect(wrapper.find('.step-body-content').exists()).toBe(true)

    wrapper.unmount()
  })
})
