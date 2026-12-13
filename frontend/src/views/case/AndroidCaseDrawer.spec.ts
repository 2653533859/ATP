import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { deviceApi } from '@/api'
import AndroidCaseDrawer from './AndroidCaseDrawer.vue'
import CaseDatasetBinding from '@/components/common/CaseDatasetBinding.vue'

const {
  caseCreate,
  caseGet,
  caseUpdate,
  casePrecheck,
  casePrecheckDraft,
  deviceList,
  apkList,
  datasetList,
  projectGetModules,
  recordingRecordCreate,
  recordingRecordUpdate,
  versionList,
  generateAndroidSteps,
  autofillIos,
  exportAutojs,
} = vi.hoisted(() => ({
  caseCreate: vi.fn(),
  caseGet: vi.fn(),
  caseUpdate: vi.fn(),
  casePrecheck: vi.fn(),
  casePrecheckDraft: vi.fn(),
  deviceList: vi.fn(),
  apkList: vi.fn(),
  datasetList: vi.fn(),
  projectGetModules: vi.fn(),
  recordingRecordCreate: vi.fn(),
  recordingRecordUpdate: vi.fn(),
  versionList: vi.fn(),
  generateAndroidSteps: vi.fn(),
  autofillIos: vi.fn(),
  exportAutojs: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: {}, query: {} }),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => key,
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: { warning: vi.fn(), success: vi.fn(), error: vi.fn(), info: vi.fn() },
}))

vi.mock('@/api', () => ({
  apkApi: { list: apkList },
  aiCaseGenerationApi: { generateAndroidSteps },
  caseApi: {
    create: caseCreate,
    get: caseGet,
    update: caseUpdate,
    precheck: casePrecheck,
    precheckAndroidDraft: casePrecheckDraft,
    autofillIos,
    exportAutojs,
  },
  deviceApi: { list: deviceList, groups: vi.fn().mockResolvedValue([]), acquireLease: vi.fn(), releaseLease: vi.fn(), heartbeatLease: vi.fn() },
  datasetApi: { list: datasetList, listVersions: versionList },
  projectApi: { getModules: projectGetModules },
  recordingRecordApi: { create: recordingRecordCreate, update: recordingRecordUpdate },
  scriptApi: { get: vi.fn(), upload: vi.fn(), saveContent: vi.fn() },
}))

vi.mock('@/components/common/RecordingHistoryDrawer.vue', () => ({
  default: defineComponent({
    name: 'RecordingHistoryDrawer',
    props: ['open'],
    emits: ['update:open', 'restore'],
    setup(_props, { emit }) {
      return () =>
        h(
          'button',
          {
            'data-test': 'import-android-history',
            onClick: () =>
              emit('restore', {
                id: 88,
                project_id: 11,
                owner_id: 1,
                kind: 'android',
                source: 'mirror',
                session_id: 'app-88',
                title: '真机录制草稿',
                status: 'draft',
                target_url: null,
                browser: null,
                device_id: 10,
                device_serial: 'emulator-5554',
                case_id: null,
                steps: [
                  { action: 'click', name: '点按登录', params: { resource_id: 'com.demo:id/login' } },
                  { action: 'assert_text_exists', name: '断言登录成功', params: { text: '欢迎' } },
                ],
                asset_ids: [],
                steps_count: 2,
                assertion_count: 1,
                artifacts: {},
                summary: {},
                created_at: '',
                updated_at: '',
              }),
          },
          'import android history',
        )
    },
  }),
}))

vi.mock('@/components/common/AndroidStepEditor.vue', () => ({
  default: defineComponent({
    name: 'AndroidStepEditor',
    props: ['modelValue'],
    emits: ['update:modelValue', 'visual-recorded'],
    setup(_props, { emit }) {
      return () => h('div', [
        h('button', {
          'data-test': 'add-android-step',
          onClick: () => emit('update:modelValue', [{
            action: 'start_app',
            name: '启动应用',
            params: { package: 'com.example.app' },
          }]),
        }, 'add android step'),
        h('button', {
          'data-test': 'visual-record-android-step',
          onClick: () => {
            const step = {
              action: 'assert_text_exists',
              name: '屏幕断言欢迎语',
              params: { text: '欢迎' },
            }
            emit('update:modelValue', [step])
            emit('visual-recorded', step)
          },
        }, 'visual record step'),
      ])
    },
  }),
}))

vi.mock('@/components/case/CaseStepEditor.vue', () => ({
  default: defineComponent({ name: 'CaseStepEditor', setup: () => () => h('div') }),
}))
vi.mock('@/components/common/GeneratedScriptModal.vue', () => ({ default: defineComponent({ name: 'GeneratedScriptModal', setup: () => () => h('div') }) }))
vi.mock('@/components/common/MonacoEditor.vue', () => ({ default: defineComponent({ name: 'MonacoEditor', setup: () => () => h('div') }) }))

vi.mock('@/utils/androidStandardSteps', () => ({
  buildAndroidStandardSteps: () => [{
    step_order: 1,
    action: 'start_app',
    description: '启动应用',
    expected_result: '应用已启动',
  }],
}))

const passthrough = (name: string) => defineComponent({
  name,
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const buttonStub = defineComponent({
  name: 'AButton',
  props: ['disabled'],
  emits: ['click'],
  setup(props, { slots, emit }) {
    return () => h('button', {
      disabled: props.disabled,
      onClick: () => emit('click'),
    }, slots.default?.())
  },
})

const drawerStub = defineComponent({
  name: 'ADrawer',
  setup(_props, { slots }) {
    return () => h('section', [slots.default?.(), slots.footer?.()])
  },
})

const formStub = defineComponent({
  name: 'AForm',
  setup(_props, { slots, expose }) {
    expose({ validate: vi.fn().mockResolvedValue(undefined) })
    return () => h('form', slots.default?.())
  },
})

function mountDrawer(editCase: { id: number } | null = null, initialSteps: Array<{ action: string; name: string; params: Record<string, unknown> }> | null = null) {
  return mount(AndroidCaseDrawer, {
    props: { open: true, moduleId: 7, projectId: 11, editCase, initialSteps, initialDeviceSerial: 'emulator-5554' },
    global: {
      stubs: {
        AButton: buttonStub,
        ACheckbox: passthrough('ACheckbox'),
        ADrawer: drawerStub,
        AForm: formStub,
        AFormItem: passthrough('AFormItem'),
        AAlert: passthrough('AAlert'),
        ABadge: passthrough('ABadge'),
        ACol: passthrough('ACol'),
        ADivider: passthrough('ADivider'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        AInputSearch: passthrough('AInputSearch'),
        AList: passthrough('AList'),
        AListItem: passthrough('AListItem'),
        AListItemMeta: passthrough('AListItemMeta'),
        AModal: passthrough('AModal'),
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        ASwitch: passthrough('ASwitch'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        AUpload: passthrough('AUpload'),
        CheckCircleOutlined: true,
        CodeOutlined: true,
        HistoryOutlined: true,
        UploadOutlined: true,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  deviceList.mockResolvedValue([])
  apkList.mockResolvedValue([])
  datasetList.mockResolvedValue([])
  projectGetModules.mockResolvedValue([{ id: 7, name: '默认模块', children: [] }])
  versionList.mockResolvedValue([
    { version: 3, row_count: 3 },
    { version: 2, row_count: 2 },
  ])
  caseCreate.mockResolvedValue({ id: 201 })
  caseUpdate.mockResolvedValue({})
  recordingRecordCreate.mockResolvedValue({ id: 801 })
  recordingRecordUpdate.mockResolvedValue({ id: 801 })
})

describe('AndroidCaseDrawer low-code flow', () => {
  it('keeps the drawer open if neither local nor remote storage can retain a draft', async () => {
    const wrapper = mountDrawer()
    await flushPromises()
    await wrapper.get('[data-test="add-android-step"]').trigger('click')
    recordingRecordCreate.mockRejectedValueOnce(new Error('offline'))
    const quota = vi.spyOn(localStorage, 'setItem').mockImplementation(() => { throw new Error('quota') })
    try {
      await (wrapper.vm as unknown as { handleClose(): Promise<void> }).handleClose()
      expect(recordingRecordCreate).toHaveBeenCalled()
      expect(wrapper.emitted('close')).toBeUndefined()
    } finally {
      quota.mockRestore()
      wrapper.unmount()
    }
  })

  it('ignores a delayed heartbeat failure from the previous device', async () => {
    const wrapper = mountDrawer()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      editorLease: { device_id: number; lease_token: string }
      ownsEditorLease: boolean
      heartbeatEditorLease(): Promise<void>
    }
    vm.editorLease = { device_id: 1, lease_token: 'old' }
    vm.ownsEditorLease = true
    vi.mocked(deviceApi.heartbeatLease).mockRejectedValueOnce(new Error('expired'))
    const pending = vm.heartbeatEditorLease()
    vm.editorLease = { device_id: 2, lease_token: 'new' }
    await pending
    expect(vm.editorLease.lease_token).toBe('new')
    wrapper.unmount()
  })

  it('loads mirror recordings as an editable draft without creating a case', async () => {
    const draft = [{ action: 'click', name: '镜像点击', params: { x: 12, y: 34 } }]
    const wrapper = mountDrawer(null, draft)
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as { lowcodeSteps: typeof draft; cfg: { device_serial?: string } }
    expect(vm.lowcodeSteps).toEqual(draft)
    expect(vm.cfg.device_serial).toBe('emulator-5554')
    expect(caseCreate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('creates an Android case with low-code and generated standard steps', async () => {
    const wrapper = mountDrawer()
    await flushPromises()

    wrapper.findComponent(CaseDatasetBinding).vm.$emit('update:modelValue', {
      datasetId: 41,
      datasetVersion: 3,
      strictSchema: false,
      strategy: 'sequential',
      fixedCount: null,
      seed: null,
      maxIterations: 1000,
      combinationFields: [],
      redactFields: [],
    })

    await wrapper.find('[data-test="add-android-step"]').trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')?.trigger('click')
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(expect.objectContaining({
      case_type: 'android',
      module_id: 7,
      dataset_id: 41,
      dataset_version: 3,
      steps: [{
        step_order: 1,
        action: 'start_app',
        description: '启动应用',
        expected_result: '应用已启动',
      }],
      config: expect.objectContaining({
        dataset_strategy: 'sequential',
        steps: [{
          action: 'start_app',
          name: '启动应用',
          params: { package: 'com.example.app' },
        }],
      }),
    }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('preserves a dataset binding when editing an Android case', async () => {
    caseGet.mockResolvedValue({
      id: 201,
      name: 'dataset case',
      summary: 'dataset case',
      description: '',
      tags: [],
      priority: 'P1',
      case_level: 'smoke',
      automation_status: 'auto',
      preconditions: [],
      postconditions: [],
      steps: [{ step_order: 1, action: 'start_app', description: 'start', expected_result: 'started' }],
      dataset_id: 41,
      dataset_version: 3,
      config: {
        steps: [{ action: 'start_app', name: 'start', params: { package: 'com.example.app' } }],
        dataset_strategy: 'pairwise',
      },
    })
    const wrapper = mountDrawer({ id: 201 })
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')?.trigger('click')
    await flushPromises()

    expect(caseUpdate).toHaveBeenCalledWith(201, expect.objectContaining({
      dataset_id: 41,
      dataset_version: 3,
      config: expect.objectContaining({ dataset_strategy: 'pairwise' }),
    }))
  })

  it('preserves an existing device and low-code configuration when editing', async () => {
    caseGet.mockResolvedValue({
      id: 201,
      name: '启动冒烟',
      summary: '启动冒烟',
      description: '',
      tags: [],
      priority: 'P1',
      case_level: 'smoke',
      automation_status: 'auto',
      steps: [{ step_order: 1, action: 'start_app', description: '启动应用', expected_result: '应用已启动' }],
      config: {
        device_serial: 'emulator-5554',
        timeout: 180,
        steps: [{ action: 'start_app', name: '启动应用', params: { package: 'com.example.app' } }],
      },
    })

    const wrapper = mountDrawer({ id: 201 })
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')?.trigger('click')
    await flushPromises()

    expect(caseUpdate).toHaveBeenCalledWith(201, expect.objectContaining({
      priority: 'P1',
      case_level: 'smoke',
      config: expect.objectContaining({
        device_serial: 'emulator-5554',
        timeout: 180,
        steps: [{ action: 'start_app', name: '启动应用', params: { package: 'com.example.app' } }],
      }),
    }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('triggers execution precheck for android case draft and displays results', async () => {
    casePrecheckDraft.mockResolvedValue({
      ok: true,
      device_serial: 'emulator-5554',
      platform: 'android',
      summary: {
        total_steps: 1,
        passed_steps: 1,
        failed_steps: 0,
        warning_steps: 0,
        has_blocking_issue: false,
      },
      items: [
        {
          scope: 'step',
          status: 'PASS',
          code: 'STEP_OK',
          message: '步骤有效',
          suggestion: '无',
          step_index: 1,
        },
      ],
    })

    const wrapper = mountDrawer(null, [{ action: 'click', name: '点按', params: { text: '确定' } }])
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const buttons = wrapper.findAll('button')
    const precheckBtn = buttons.find((btn) => btn.text().includes('case.drawer.android.precheck_btn'))
    expect(precheckBtn).toBeDefined()
    await precheckBtn?.trigger('click')
    await flushPromises()

    expect(casePrecheckDraft).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 11,
        device_serial: 'emulator-5554',
        steps: expect.arrayContaining([
          expect.objectContaining({ action: 'click' }),
        ]),
      }),
    )
  })

  it('imports steps from RecordingHistoryDrawer and marks the record saved when created', async () => {
    const wrapper = mountDrawer()
    await flushPromises()

    await wrapper.get('[data-test="import-android-history"]').trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')?.trigger('click')
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        name: '真机录制草稿',
        config: expect.objectContaining({
          device_serial: 'emulator-5554',
          steps: expect.arrayContaining([
            expect.objectContaining({ action: 'click' }),
            expect.objectContaining({ action: 'assert_text_exists' }),
          ]),
        }),
      }),
    )
    expect(recordingRecordUpdate).toHaveBeenCalledWith(88, { status: 'saved', case_id: 201 })
  })

  it('persists visual-editor recorded steps as a backend and local draft when closing without saving', async () => {
    const wrapper = mountDrawer()
    await flushPromises()

    await wrapper.get('[data-test="visual-record-android-step"]').trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((button) => button.text() === 'case.studio.stash')!.trigger('click')
    await flushPromises()

    expect(caseCreate).not.toHaveBeenCalled()
    expect(recordingRecordCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 11,
        kind: 'android',
        source: 'visual_editor',
        status: 'draft',
        steps: [expect.objectContaining({ action: 'assert_text_exists' })],
      }),
    )
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('imports a saved case-linked history record without mutating or hijacking it on cancel, edit+close, or save', async () => {
    const savedRecord = {
      id: 666,
      project_id: 11,
      kind: 'android',
      source: 'mirror',
      session_id: 'saved-app-666',
      title: '已保存真机流程',
      status: 'saved',
      device_id: 10,
      device_serial: 'emulator-5554',
      case_id: 77,
      steps: [
        { action: 'click', name: '点按登录', params: { resource_id: 'com.demo:id/login' } },
        { action: 'assert_text_exists', name: '断言欢迎', params: { text: '欢迎' } },
      ],
      asset_ids: [],
      steps_count: 2,
      assertion_count: 1,
      artifacts: {},
      summary: {},
      created_at: '',
      updated_at: '',
    }

    const wrapper1 = mountDrawer(null)
    await flushPromises()
    wrapper1.findComponent({ name: 'RecordingHistoryDrawer' }).vm.$emit('restore', savedRecord)
    await flushPromises()

    const cancelBtn1 = wrapper1.findAll('button').find((b) => b.text().includes('common.cancel'))
    await cancelBtn1?.trigger('click')
    await flushPromises()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    expect(recordingRecordCreate).not.toHaveBeenCalled()

    await wrapper1.get('[data-test="add-android-step"]').trigger('click')
    await cancelBtn1?.trigger('click')
    await flushPromises()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    expect(recordingRecordCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 11,
        kind: 'android',
        status: 'draft',
      }),
    )
    wrapper1.unmount()

    vi.clearAllMocks()
    const wrapper2 = mountDrawer(null)
    await flushPromises()
    wrapper2.findComponent({ name: 'RecordingHistoryDrawer' }).vm.$emit('restore', savedRecord)
    await flushPromises()

    const createBtn = wrapper2.findAll('button').find((b) => b.text() === 'case.drawer.create_case')
    await createBtn?.trigger('click')
    await flushPromises()
    expect(caseCreate).toHaveBeenCalled()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    wrapper2.unmount()
  })

  it('calls generateAndroidSteps and appends lowcode steps when AI generation is confirmed', async () => {
    generateAndroidSteps.mockResolvedValueOnce({
      project_id: 11,
      source: 'heuristic',
      warnings: [],
      steps: [
        { action: 'start_app', name: '启动应用', params: { package: 'com.demo.app' } },
        { action: 'click', name: '点击登录', params: { text: '登录' } },
      ],
    })
    const wrapper = mountDrawer(null)
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      aiStepsPrompt: string
      handleGenerateAiSteps: () => Promise<void>
      lowcodeSteps: Array<{ action: string; name: string }>
    }
    vm.aiStepsPrompt = '启动应用并点击登录'
    await vm.handleGenerateAiSteps()
    await flushPromises()

    expect(generateAndroidSteps).toHaveBeenCalledWith(
      expect.objectContaining({ project_id: 11, prompt: '启动应用并点击登录' }),
    )
    expect(vm.lowcodeSteps.map((s) => s.action)).toEqual(['start_app', 'click'])
    wrapper.unmount()
  })

  it('previews ios autofill steps/warnings, creates ios case, and exports autojs bundle', async () => {
    autofillIos.mockResolvedValueOnce({
      source_case_id: 301,
      summary: { total: 2, ready_count: 1, converted_count: 2, excluded_count: 0, blocker_count: 1 },
      blockers: [{ step_index: 2, step_name: '长按', action: 'long_click', reason: '需调整' }],
      warnings: ['步骤 1 使用坐标回退'],
      ios_steps: [{ action: 'tap', name: '点按钮', params: { x: 10, y: 20 } }],
    })
    autofillIos.mockResolvedValueOnce({
      source_case_id: 301,
      summary: { total: 2, ready_count: 1, converted_count: 2, excluded_count: 0, blocker_count: 0 },
      blockers: [],
      warnings: [],
      ios_steps: [],
      created_case: { id: 902, case_code: 'IOS-902' },
    })
    exportAutojs.mockResolvedValueOnce(new Blob(['zip-bytes'], { type: 'application/zip' }))

    const wrapper = mountDrawer(null)
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      localCaseId: number | null
      iosBundleId: string
      iosAutofillPreview: { warnings: string[]; ios_steps: Array<{ action: string }> } | null
      loadIosAutofillPreview: () => Promise<void>
      handleCreateIosCaseFromAutofill: () => Promise<void>
      handleExportAutojs: () => Promise<void>
    }
    vm.localCaseId = 301
    vm.iosBundleId = 'com.demo.ios'
    await vm.loadIosAutofillPreview()
    expect(vm.iosAutofillPreview?.warnings).toEqual(['步骤 1 使用坐标回退'])
    expect(vm.iosAutofillPreview?.ios_steps).toHaveLength(1)

    await vm.handleCreateIosCaseFromAutofill()
    expect(autofillIos).toHaveBeenLastCalledWith(301, { ios_bundle_id: 'com.demo.ios', create_ios_case: true })

    const createObj = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:zip')
    const revokeObj = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    await vm.handleExportAutojs()
    expect(exportAutojs).toHaveBeenCalledWith(301)
    createObj.mockRestore()
    revokeObj.mockRestore()
    wrapper.unmount()
  })

  it('preserves error_strategy/retry_count in AI steps and blocks empty iOS case creation', async () => {
    generateAndroidSteps.mockResolvedValueOnce({
      project_id: 11,
      source: 'llm',
      warnings: ['步骤 1 缺包名'],
      steps: [
        { action: 'click', name: '重试点击', params: { text: '确认' }, error_strategy: 'continue', retry_count: 2 },
      ],
    })
    autofillIos.mockResolvedValueOnce({
      source_case_id: 302,
      summary: { total: 1, ready_count: 0, converted_count: 0, excluded_count: 1, blocker_count: 1 },
      blockers: [{ step_index: 1, step_name: '仅安卓', action: 'grant_permission', reason: '不支持' }],
      warnings: [],
      ios_steps: [],
    })

    const wrapper = mountDrawer(null)
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      aiStepsPrompt: string
      handleGenerateAiSteps: () => Promise<void>
      lowcodeSteps: Array<Record<string, unknown>>
      localCaseId: number | null
      loadIosAutofillPreview: () => Promise<void>
      handleCreateIosCaseFromAutofill: () => Promise<void>
    }
    vm.aiStepsPrompt = '点确认'
    await vm.handleGenerateAiSteps()
    expect(vm.lowcodeSteps[0]).toEqual(
      expect.objectContaining({ error_strategy: 'continue', retry_count: 2 }),
    )

    vm.localCaseId = 302
    await vm.loadIosAutofillPreview()
    autofillIos.mockClear()
    await vm.handleCreateIosCaseFromAutofill()
    expect(autofillIos).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('reuses parent externalLeaseToken without re-acquiring or releasing and strips stale script_path in lowcode mode', async () => {
    deviceList.mockResolvedValue([
      { id: 10, serial: 'emulator-5554', brand: 'Google', model: 'Pixel 7', status: 'online' },
    ])
    caseGet.mockResolvedValueOnce({
      id: 405,
      name: '旧混合用例',
      summary: '摘要',
      description: '',
      module_id: 7,
      tags: [],
      priority: 'P1',
      case_level: 'core',
      automation_status: 'auto',
      preconditions: [],
      postconditions: [],
      steps: [{ step_no: 1, action: '点击', test_data: null, expected_result: '成功', is_key_step: true, remarks: null }],
      config: {
        device_id: 10,
        device_serial: 'emulator-5554',
        steps: [{ action: 'click', name: '点击', params: { text: 'OK' } }],
        script_path: 'tests/stale.py',
      },
    })
    const wrapper = mount(AndroidCaseDrawer, {
      props: {
        open: true,
        moduleId: 7,
        projectId: 11,
        editCase: { id: 405 },
        externalLeaseToken: 'parent-lease-xyz',
        externalLeaseDeviceId: 10,
      },
      global: {
        stubs: {
          AButton: buttonStub,
          ACheckbox: passthrough('ACheckbox'),
          ADrawer: drawerStub,
          AForm: formStub,
          AFormItem: passthrough('AFormItem'),
          AAlert: passthrough('AAlert'),
          ABadge: passthrough('ABadge'),
          ACol: passthrough('ACol'),
          ADivider: passthrough('ADivider'),
          AInput: passthrough('AInput'),
          AInputNumber: passthrough('AInputNumber'),
          AInputSearch: passthrough('AInputSearch'),
          AList: passthrough('AList'),
          AListItem: passthrough('AListItem'),
          AListItemMeta: passthrough('AListItemMeta'),
          AModal: passthrough('AModal'),
          ARadioButton: passthrough('ARadioButton'),
          ARadioGroup: passthrough('ARadioGroup'),
          ARow: passthrough('ARow'),
          ASelect: passthrough('ASelect'),
          ASelectOption: passthrough('ASelectOption'),
          ASpace: passthrough('ASpace'),
          ASpin: passthrough('ASpin'),
          ASwitch: passthrough('ASwitch'),
          ATag: passthrough('ATag'),
          ATextarea: passthrough('ATextarea'),
          AUpload: passthrough('AUpload'),
          CheckCircleOutlined: true,
          CodeOutlined: true,
          HistoryOutlined: true,
          UploadOutlined: true,
        },
      },
    })
    await wrapper.setProps({ open: false })
    await wrapper.setProps({ open: true })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      editorLease: { lease_token?: string } | null
      buildConfig: () => Record<string, unknown>
      handleSave: () => Promise<void>
    }
    expect(vm.editorLease?.lease_token).toBe('parent-lease-xyz')
    expect(vm.buildConfig().script_path).toBeUndefined()

    await vm.handleSave()
    expect(caseUpdate).toHaveBeenCalledWith(405, expect.objectContaining({ preserve_script_files: false }))
    expect(caseUpdate.mock.calls[0][1].config).not.toHaveProperty('script_path')
    wrapper.unmount()
  })
})
