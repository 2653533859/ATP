import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import WebCaseDrawer from './WebCaseDrawer.vue'
import CaseDatasetBinding from '@/components/common/CaseDatasetBinding.vue'
import type { CaseSummaryItem, ModuleTreeItem } from '@/api'
import { useAuthStore } from '@/stores/auth'
import {
  loadLastWebCaseModuleId,
  loadLocalRecordingDraft,
  saveLastWebCaseModuleId,
  saveLocalRecordingDraft,
} from '@/utils/recordingDraft'

const {
  caseCreate,
  caseGet,
  caseUpdate,
  assetList,
  pageObjectList,
  storageStateList,
  datasetList,
  projectGetModules,
  recordingRecordCreate,
  recordingRecordUpdate,
  scriptGet,
  scriptSaveContent,
  scriptGetRequirements,
  scriptSaveRequirements,
  versionList,
  warning,
  success,
} = vi.hoisted(() => ({
  caseCreate: vi.fn(),
  caseGet: vi.fn(),
  caseUpdate: vi.fn(),
  assetList: vi.fn(),
  pageObjectList: vi.fn(),
  storageStateList: vi.fn(),
  datasetList: vi.fn(),
  projectGetModules: vi.fn(),
  recordingRecordCreate: vi.fn(),
  recordingRecordUpdate: vi.fn(),
  scriptGet: vi.fn(),
  scriptSaveContent: vi.fn(),
  scriptGetRequirements: vi.fn(),
  scriptSaveRequirements: vi.fn(),
  versionList: vi.fn(),
  warning: vi.fn(),
  success: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string) => key,
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: { warning, success, error: vi.fn(), info: vi.fn() },
}))

vi.mock('@/api', () => ({
  caseApi: { create: caseCreate, get: caseGet, update: caseUpdate },
  datasetApi: { list: datasetList, listVersions: versionList },
  projectApi: { getModules: projectGetModules },
  recordingRecordApi: { create: recordingRecordCreate, update: recordingRecordUpdate },
  scriptApi: {
    get: scriptGet,
    upload: vi.fn(),
    saveContent: scriptSaveContent,
    getRequirements: scriptGetRequirements,
    saveRequirements: scriptSaveRequirements,
  },
  webAssetsApi: { listElements: assetList, listPageObjects: pageObjectList, listStorageStates: storageStateList },
}))

vi.mock('@/components/common/LowcodeStepEditor.vue', () => ({
  default: defineComponent({
    name: 'LowcodeStepEditor',
    props: ['modelValue'],
    emits: ['update:modelValue', 'resume-recording'],
    setup(_props, { emit, slots }) {
      return () => h('div', [slots.actions?.(), h('button', {
        'data-test': 'add-web-step',
        onClick: () => emit('update:modelValue', [{
          action: 'goto',
          name: '打开登录页',
          params: { url: 'https://example.test/login' },
        }]),
      }, 'add web step')])
    },
  }),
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
            'data-test': 'import-web-history',
            onClick: () =>
              emit('restore', {
                id: 99,
                project_id: 11,
                owner_id: 1,
                kind: 'web',
                source: 'workbench',
                session_id: 'sess-99',
                title: '导入的登录草稿',
                status: 'draft',
                target_url: 'https://example.test/login',
                browser: 'chromium',
                case_id: null,
                steps: [
                  { action: 'goto', name: '打开登录页', params: { url: 'https://example.test/login' } },
                  { action: 'assert_text_contains', name: '断言标题', params: { expected: '登录' } },
                ],
                asset_ids: [15],
                steps_count: 2,
                assertion_count: 1,
                artifacts: {},
                summary: {},
                created_at: '',
                updated_at: '',
              }),
          },
          'import web history',
        )
    },
  }),
}))
vi.mock('@/components/common/WebRecorderModal.vue', () => ({
  default: defineComponent({
    name: 'WebRecorderModal',
    props: ['open', 'replaySteps', 'initialUrl', 'source'],
    emits: ['close', 'stopped', 'recorded'],
    setup: () => () => h('div'),
  }),
}))
vi.mock('@/components/common/GeneratedScriptModal.vue', () => ({ default: defineComponent({ name: 'GeneratedScriptModal', setup: () => () => h('div') }) }))
vi.mock('@/components/common/MonacoEditor.vue', () => ({ default: defineComponent({ name: 'MonacoEditor', setup: () => () => h('div') }) }))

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

const draftUserId = 127

function mountDrawer(editCase: { id: number } | null = null, draft: Record<string, unknown> = {}) {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: draftUserId, username: 'tester', email: '', role: 'editor' }
  return mount(WebCaseDrawer, {
    props: { open: true, moduleId: 7, projectId: 11, editCase: editCase as CaseSummaryItem | null, ...draft },
    global: {
      plugins: [pinia],
      stubs: {
        AButton: buttonStub,
        ACheckbox: passthrough('ACheckbox'),
        ACollapse: passthrough('ACollapse'),
        ACollapsePanel: passthrough('ACollapsePanel'),
        ADrawer: drawerStub,
        AEmpty: passthrough('AEmpty'),
        AModal: passthrough('AModal'),
        AForm: formStub,
        AFormItem: passthrough('AFormItem'),
        AAlert: passthrough('AAlert'),
        ACol: passthrough('ACol'),
        ADivider: passthrough('ADivider'),
        AInput: passthrough('AInput'),
        AInputNumber: passthrough('AInputNumber'),
        ARadioButton: passthrough('ARadioButton'),
        ARadioGroup: passthrough('ARadioGroup'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ASelectOption: passthrough('ASelectOption'),
        ASpace: passthrough('ASpace'),
        ASwitch: passthrough('ASwitch'),
        ATag: passthrough('ATag'),
        ATextarea: passthrough('ATextarea'),
        ATreeSelect: passthrough('ATreeSelect'),
        ATooltip: passthrough('ATooltip'),
        AUpload: passthrough('AUpload'),
        ASpin: passthrough('ASpin'),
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
  assetList.mockResolvedValue([])
  pageObjectList.mockResolvedValue([])
  datasetList.mockResolvedValue([])
  projectGetModules.mockResolvedValue([])
  versionList.mockResolvedValue([
    { version: 3, row_count: 3 },
    { version: 2, row_count: 2 },
  ])
  caseCreate.mockResolvedValue({ id: 101 })
  caseGet.mockReset()
  caseUpdate.mockResolvedValue({})
  scriptGet.mockReset().mockResolvedValue({ exists: false, content: '' })
  scriptGetRequirements.mockReset().mockResolvedValue({ exists: false, content: '' })
  localStorage.clear()
  sessionStorage.clear()
  recordingRecordCreate.mockResolvedValue({ id: 901 })
  recordingRecordUpdate.mockResolvedValue({ id: 901 })
})

describe('WebCaseDrawer low-code flow', () => {
  it('blocks saves while edit details load and does not wait for script assets', async () => {
    const steps = [{ action: 'assert_text', name: '标题', params: { text: 'Welcome' } }]
    let resolveDetail: (detail: unknown) => void = () => undefined
    caseGet.mockReturnValueOnce(new Promise((resolve) => { resolveDetail = resolve }))
    assetList.mockReturnValueOnce(new Promise(() => {}))
    const wrapper = mountDrawer({ id: 101 })

    const save = () => wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')!
    expect(caseGet).toHaveBeenCalledExactlyOnceWith(101)
    expect(save().attributes()).toHaveProperty('disabled')
    await save().trigger('click')
    expect(caseCreate).not.toHaveBeenCalled()
    expect(caseUpdate).not.toHaveBeenCalled()

    resolveDetail({ id: 101, name: '登录用例', config: { steps } })
    await flushPromises()
    expect(save().attributes()).not.toHaveProperty('disabled')
    await save().trigger('click')
    await flushPromises()
    expect(caseUpdate).toHaveBeenCalledExactlyOnceWith(101, expect.objectContaining({
      config: expect.objectContaining({ steps }),
    }))
    expect(caseCreate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('rejects missing or whitespace assertion text before saving', async () => {
    const wrapper = mountDrawer(null, {
      initialSteps: [{ action: 'assert_text', name: '待补断言', params: { text: '  ' } }],
    })
    const save = wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')!
    await save.trigger('click')
    await flushPromises()
    expect(warning).toHaveBeenCalledWith('case.drawer.web.msg.assert_text_required')
    expect(caseCreate).not.toHaveBeenCalled()

    wrapper.findComponent({ name: 'LowcodeStepEditor' }).vm.$emit('update:modelValue', [
      { action: 'assert_text', name: '已补断言', params: { text: '{{WELCOME_TEXT}}' } },
    ])
    await save.trigger('click')
    await flushPromises()
    expect(caseCreate).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('keeps extended execution settings when saving a low-code case', async () => {
    const variant = {
      browser: 'firefox',
      viewport: { width: 1024, height: 768 },
      device: 'QA device',
      locale: 'en-GB',
      device_scale_factor: 1.5,
    }
    caseGet.mockResolvedValueOnce({
      id: 101,
      name: '浏览器矩阵',
      dataset_id: 31,
      config: {
        _ai_generated: true,
        user_agent: 'QA browser',
        dataset_prepare_actions: [{ action: 'setup' }],
        browser_matrix: [variant],
        steps: [{ action: 'goto', name: '打开网页', params: { url: 'https://example.test' } }],
      },
    })
    const wrapper = mountDrawer({ id: 101 })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')!.trigger('click')
    await flushPromises()
    expect(caseUpdate).toHaveBeenCalledWith(101, expect.objectContaining({
      config: expect.objectContaining({
        _ai_generated: true,
        user_agent: 'QA browser',
        dataset_prepare_actions: [{ action: 'setup' }],
        browser_matrix: [variant],
      }),
    }))
    wrapper.unmount()
  })

  it('warns and removes historical browser matrix and storage state settings for script execution', async () => {
    caseGet.mockResolvedValueOnce({
      id: 101,
      name: '脚本用例',
      config: {
        script_path: 'scripts/cases/101/script.py',
        browser_matrix: [{ browser: 'firefox' }],
        save_storage_state: 'login',
        use_storage_state: 'previous-login',
        locale: 'en-US',
      },
    })
    const wrapper = mountDrawer({ id: 101 })
    await flushPromises()
    expect(wrapper.find('[message="case.drawer.web.script_mode_config_warning"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('case.drawer.web.matrix_label')
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')!.trigger('click')
    await flushPromises()

    const config = caseUpdate.mock.calls[0][1].config
    expect(config).toMatchObject({ script_path: 'scripts/cases/101/script.py', locale: 'en-US' })
    expect(config).not.toHaveProperty('browser_matrix')
    expect(config).not.toHaveProperty('save_storage_state')
    expect(config).not.toHaveProperty('use_storage_state')
    wrapper.unmount()
  })

  it('prevents a config save from racing with a new script version', async () => {
    const source = 'def test_case(page): pass'
    const originalPath = 'scripts/cases/101/versions/old/script.py'
    const savedPath = 'scripts/cases/101/versions/new/script.py'
    caseGet.mockResolvedValueOnce({ id: 101, name: '脚本用例', config: { script_path: originalPath } })
    scriptGet.mockResolvedValueOnce({ exists: true, content: source, script_path: originalPath })
    let finishScriptSave: (result: unknown) => void = () => undefined
    scriptSaveContent.mockReturnValueOnce(new Promise((resolve) => { finishScriptSave = resolve }))
    const wrapper = mountDrawer({ id: 101 })
    await flushPromises()

    const saveConfig = () => wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')!
    const saveScript = wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_script')!
    await saveScript.trigger('click')
    expect(scriptSaveContent).toHaveBeenCalledExactlyOnceWith(101, source)
    expect(saveConfig().attributes()).toHaveProperty('disabled')
    await saveConfig().trigger('click')
    expect(caseUpdate).not.toHaveBeenCalled()

    finishScriptSave({ script_path: savedPath, size: source.length })
    await flushPromises()
    expect(saveConfig().attributes()).not.toHaveProperty('disabled')
    await saveConfig().trigger('click')
    await flushPromises()
    expect(caseUpdate).toHaveBeenCalledExactlyOnceWith(101, expect.objectContaining({
      config: expect.objectContaining({ script_path: savedPath }),
      preserve_script_files: true,
    }))
    wrapper.unmount()
  })

  it('replays all existing steps from the toolbar and appends intentional repeated actions', async () => {
    const click = { action: 'click', name: '增加', params: { selector: '#add' } }
    const steps = [{ action: 'goto', name: '购物车', params: { url: 'https://example.test/cart' } }, click]
    const wrapper = mountDrawer(null, { initialSteps: steps })
    await wrapper.findAll('button').find(button => button.text() === 'case.studio.resume')!.trigger('click')
    const recorder = wrapper.findComponent({ name: 'WebRecorderModal' })
    expect(recorder.props()).toMatchObject({ open: true, initialUrl: 'https://example.test/cart', replaySteps: steps, source: 'resume' })
    recorder.vm.$emit('recorded', [click, click])
    await wrapper.vm.$nextTick()
    expect(wrapper.findComponent({ name: 'LowcodeStepEditor' }).props('modelValue')).toEqual([...steps, click, click])
    wrapper.unmount()
  })

  it('preserves the original resume step when recording contains only a duplicate navigation', async () => {
    const steps = [
      { action: 'goto', name: '打开登录页', params: { url: 'https://example.test/login' } },
      { action: 'click', name: '点击登录', params: { selector: 'button' } },
    ]
    const wrapper = mountDrawer(null, { initialSteps: steps })
    const editor = wrapper.findComponent({ name: 'LowcodeStepEditor' })
    editor.vm.$emit('resume-recording', 1)
    await wrapper.vm.$nextTick()
    const recorder = wrapper.findComponent({ name: 'WebRecorderModal' })
    recorder.vm.$emit('stopped', { recording_record_id: 99, start_url: 'https://example.test/login' })
    recorder.vm.$emit('recorded', [steps[0]], [21], 99)
    await wrapper.vm.$nextTick()
    expect(warning).toHaveBeenCalledWith('case.drawer.web.recorder.resume_no_replacement')
    expect(editor.props('modelValue')).toEqual(steps)
    expect(loadLocalRecordingDraft(11, 'web', draftUserId)).toBeNull()

    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')!.trigger('click')
    await flushPromises()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('does not associate a stopped recording or remove another draft when saving existing steps', async () => {
    const steps = [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }]
    const draft = saveLocalRecordingDraft({ kind: 'web', projectId: 11, recordId: 201, steps }, draftUserId)
    const wrapper = mountDrawer(null, { initialSteps: steps })
    const recorder = wrapper.findComponent({ name: 'WebRecorderModal' })
    recorder.vm.$emit('stopped', { recording_record_id: 202, asset_ids: [21] })
    recorder.vm.$emit('close')
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')!.trigger('click')
    await flushPromises()
    expect(caseCreate).toHaveBeenCalledOnce()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    expect(loadLocalRecordingDraft(11, 'web', draftUserId)).toMatchObject({
      recordId: 201,
      updatedAt: draft?.updatedAt,
    })
    wrapper.unmount()
  })

  it('clears the imported recording draft when its steps are saved', async () => {
    const steps = [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }]
    const wrapper = mountDrawer(null, { initialBrowser: 'firefox' })
    const recorder = wrapper.findComponent({ name: 'WebRecorderModal' })
    recorder.vm.$emit('stopped', { recording_record_id: 99, start_url: 'https://example.test', asset_ids: [21] })
    recorder.vm.$emit('recorded', steps, [21], 99)
    await wrapper.vm.$nextTick()
    const timestamp = loadLocalRecordingDraft(11, 'web', draftUserId)?.updatedAt
    expect(timestamp).toBeTruthy()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')!.trigger('click')
    await flushPromises()
    expect(caseCreate).toHaveBeenCalledWith(expect.objectContaining({
      config: expect.objectContaining({ browser: 'firefox', steps }),
    }))
    expect(recordingRecordUpdate).toHaveBeenCalledExactlyOnceWith(99, { status: 'saved', case_id: 101 })
    expect(loadLocalRecordingDraft(11, 'web', draftUserId)).toBeNull()
    expect(wrapper.emitted('saved')).toEqual([[101, false, { recordingRecordId: 99, localDraftUpdatedAt: timestamp }]])
    wrapper.unmount()
  })

  it('preserves a newer local draft written while an older one was being saved', async () => {
    const steps = [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }]
    const oldTimestamp = new Date(Date.now() - 120_000).toISOString()
    const newTimestamp = new Date(Date.now() - 60_000).toISOString()
    saveLocalRecordingDraft({ kind: 'web', projectId: 11, recordId: 99, steps, updatedAt: newTimestamp }, draftUserId)
    const wrapper = mountDrawer(null, { initialSteps: steps, recordingRecordId: 99, initialDraftUpdatedAt: oldTimestamp })
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')!.trigger('click')
    await flushPromises()
    expect(recordingRecordUpdate).toHaveBeenCalledOnce()
    expect(loadLocalRecordingDraft(11, 'web', draftUserId)?.updatedAt).toBe(newTimestamp)
    expect(wrapper.emitted('saved')).toEqual([[101, false, { recordingRecordId: 99, localDraftUpdatedAt: oldTimestamp }]])
    wrapper.unmount()
  })

  it('hydrates a recorded draft into a new web case', async () => {
    const wrapper = mountDrawer(null, {
      initialName: '录制登录流程',
      initialDescription: '由浏览器录制生成',
      initialSteps: [{ action: 'goto', name: '打开登录页', params: { url: 'https://example.test/login' } }],
    })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')?.trigger('click')
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(expect.objectContaining({
      name: '录制登录流程',
      description: '由浏览器录制生成',
      config: expect.objectContaining({
        steps: [{ action: 'goto', name: '打开登录页', params: { url: 'https://example.test/login' } }],
      }),
    }))
  })

  it('creates a web case with the steps emitted by the low-code editor', async () => {
    const wrapper = mountDrawer()
    await flushPromises()

    wrapper.findComponent(CaseDatasetBinding).vm.$emit('update:modelValue', {
      datasetId: 31,
      datasetVersion: 2,
      strictSchema: true,
      strategy: 'fixed_count',
      fixedCount: 3,
      seed: 7,
      maxIterations: 10,
      combinationFields: [],
      redactFields: ['token'],
    })

    await wrapper.find('[data-test="add-web-step"]').trigger('click')
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.create_case')?.trigger('click')
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(expect.objectContaining({
      case_type: 'web',
      module_id: 7,
      dataset_id: 31,
      dataset_version: 2,
      config: expect.objectContaining({
        dataset_strict_schema: true,
        dataset_strategy: 'fixed_count',
        dataset_fixed_count: 3,
        dataset_seed: 7,
        dataset_max_iterations: 10,
        dataset_redact_fields: ['token'],
        browser: 'chromium',
        steps: [{
          action: 'goto',
          name: '打开登录页',
          params: { url: 'https://example.test/login' },
        }],
      }),
    }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
    expect(warning).not.toHaveBeenCalled()
  })

  it('loads existing low-code steps and persists them when editing', async () => {
    caseGet.mockResolvedValue({
      id: 101,
      name: '登录冒烟',
      description: '',
      tags: [],
      priority: 'P1',
      case_level: 'smoke',
      config: {
        browser: 'firefox',
        headless: false,
        steps: [{ action: 'assert_text', name: '校验标题', params: { text: 'Welcome' } }],
      },
    })

    const wrapper = mountDrawer({ id: 101 })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')?.trigger('click')
    await flushPromises()

    expect(caseUpdate).toHaveBeenCalledWith(101, expect.objectContaining({
      priority: 'P1',
      case_level: 'smoke',
      config: expect.objectContaining({
        browser: 'firefox',
        headless: false,
        steps: [{ action: 'assert_text', name: '校验标题', params: { text: 'Welcome' } }],
      }),
    }))
    expect(wrapper.emitted('saved')).toHaveLength(1)
  })

  it('preserves a dataset binding when editing a web case', async () => {
    caseGet.mockResolvedValue({
      id: 101,
      name: 'dataset case',
      description: '',
      tags: [],
      priority: 'P1',
      case_level: 'smoke',
      dataset_id: 31,
      dataset_version: 2,
      config: { steps: [{ action: 'goto', name: 'open', params: { url: 'https://example.test' } }], dataset_strategy: 'random' },
    })
    const wrapper = mountDrawer({ id: 101 })
    await flushPromises()
    await wrapper.findAll('button').find((button) => button.text() === 'case.drawer.save_config')?.trigger('click')
    await flushPromises()

    expect(caseUpdate).toHaveBeenCalledWith(101, expect.objectContaining({
      dataset_id: 31,
      dataset_version: 2,
      config: expect.objectContaining({ dataset_strategy: 'random' }),
    }))
  })

  it('imports steps from RecordingHistoryDrawer and marks the linked record saved on case creation', async () => {
    const wrapper = mountDrawer(null)
    await flushPromises()

    await wrapper.get('[data-test="import-web-history"]').trigger('click')
    await flushPromises()

    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('case.drawer.create_case'))
    await saveBtn?.trigger('click')
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        name: '导入的登录草稿',
        config: expect.objectContaining({
          steps: expect.arrayContaining([
            expect.objectContaining({ action: 'goto' }),
            expect.objectContaining({ action: 'assert_text_contains' }),
          ]),
        }),
      }),
    )
    expect(recordingRecordUpdate).toHaveBeenCalledWith(99, { status: 'saved', case_id: 101 })
  })

  it('preserves unsaved steps as a backend and local draft when closing without saving', async () => {
    const wrapper = mountDrawer(null)
    await flushPromises()

    await wrapper.get('[data-test="add-web-step"]').trigger('click')
    await flushPromises()

    await wrapper.findAll('button').find((b) => b.text() === 'case.studio.stash')!.trigger('click')
    await flushPromises()

    expect(caseCreate).not.toHaveBeenCalled()
    expect(recordingRecordCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 11,
        kind: 'web',
        source: 'case_drawer',
        status: 'draft',
        steps: [expect.objectContaining({ action: 'goto' })],
      }),
    )
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('imports a saved case-linked history record without mutating or hijacking it on cancel, edit+close, or save', async () => {
    const savedRecord = {
      id: 555,
      project_id: 11,
      kind: 'web',
      source: 'workbench',
      session_id: 'saved-555',
      title: '已保存历史录制',
      status: 'saved',
      target_url: 'https://example.test/home',
      browser: 'chromium',
      case_id: 42,
      steps: [
        { action: 'goto', name: '打开首页', params: { url: 'https://example.test/home' } },
        { action: 'assert_text_contains', name: '断言首页', params: { expected: '首页' } },
      ],
      asset_ids: [15],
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

    await wrapper1.get('[data-test="add-web-step"]').trigger('click')
    await cancelBtn1?.trigger('click')
    await flushPromises()
    expect(recordingRecordUpdate).not.toHaveBeenCalled()
    expect(recordingRecordCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 11,
        kind: 'web',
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

  it('preserves requirements_path, isolates requirements load errors, and falls back to step 1 goto URL on resume', async () => {
    caseGet.mockResolvedValueOnce({
      id: 201,
      name: '带依赖用例',
      description: '',
      tags: [],
      priority: 'P1',
      case_level: 'core',
      config: {
        browser: 'chromium',
        script_path: 'scripts/cases/201/test_case.py',
        requirements_path: 'scripts/cases/201/requirements.txt',
      },
    })
    scriptGet.mockResolvedValueOnce({ exists: true, content: 'def test_ok(page): pass' })
    scriptGetRequirements.mockRejectedValueOnce(new Error('requirements timeout'))

    const wrapper = mountDrawer({ id: 201 })
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.scriptContent).toBe('def test_ok(page): pass')
    expect(vm.requirementsContent).toBe('')

    await wrapper.findAll('button').find((b) => b.text() === 'case.drawer.save_config')?.trigger('click')
    await flushPromises()
    expect(caseUpdate).toHaveBeenCalledWith(
      201,
      expect.objectContaining({
        config: expect.objectContaining({
          requirements_path: 'scripts/cases/201/requirements.txt',
        }),
      }),
    )

    // Empty browser_matrix must be rejected
    vm.editMode = 'lowcode'
    vm.lowcodeSteps = [{ action: 'goto', name: '首步导航', params: { url: 'https://portal.example.test' } }]
    vm.matrixEnabled = true
    await wrapper.vm.$nextTick()
    expect(vm.matrixVariants).toHaveLength(1)
    vm.matrixVariants = []
    await vm.handleSave()
    expect(warning).toHaveBeenCalledWith('case.drawer.web.matrix_hint')

    // Step 1 resume (index=0) falls back to step 0 URL rather than example.com
    vm.handleResumeRecording(0)
    expect(vm.resumeStartUrl).toBe('https://portal.example.test')
    wrapper.unmount()
  })

  it('loads saved web storage states into dropdown options when opening drawer', async () => {
    storageStateList.mockResolvedValueOnce([
      { name: 'admin_state', size: 256, updated_at: '2026-12-02T09:00:00Z', object_name: 'storage-states/projects/11/admin_state.json' },
    ])
    const wrapper = mountDrawer(null)
    await flushPromises()
    const vm = wrapper.vm as unknown as { storageStateOptions: Array<{ value: string; label: string }> }
    expect(storageStateList).toHaveBeenCalledWith(11)
    expect(vm.storageStateOptions[0].value).toBe('admin_state')
    wrapper.unmount()
  })

  it('defaults module from remembered choice when moduleId is null, allows switching module, and remembers saved module', async () => {
    saveLastWebCaseModuleId(11, 22, draftUserId)
    const modules: ModuleTreeItem[] = [
      { id: 10, name: '模块A', project_id: 11, sort_order: 1, created_at: '', children: [] },
      { id: 22, name: '模块B', project_id: 11, sort_order: 2, created_at: '', children: [] },
    ]
    const wrapper = mountDrawer(null, {
      moduleId: null,
      modules,
      initialName: '录制的新用例',
      initialSteps: [{ action: 'goto', name: '访问首页', params: { url: 'https://example.test' } }],
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      form: { moduleId: number | null; name: string }
      handleSave: () => Promise<void>
    }
    expect(vm.form.moduleId).toBe(22)

    vm.form.moduleId = 10
    await vm.handleSave()
    await flushPromises()

    expect(caseCreate).toHaveBeenCalledWith(expect.objectContaining({ module_id: 10 }))
    expect(loadLastWebCaseModuleId(11, draftUserId)).toBe(10)
    wrapper.unmount()
  })

  it('renders module selector in edit mode and submits updated module_id', async () => {
    const modules: ModuleTreeItem[] = [
      { id: 10, name: '登录模块', project_id: 11, sort_order: 1, created_at: '', children: [] },
      { id: 22, name: '订单模块', project_id: 11, sort_order: 2, created_at: '', children: [] },
    ]
    projectGetModules.mockResolvedValueOnce(modules)
    caseGet.mockResolvedValueOnce({
      id: 301,
      name: 'Web 订单回归',
      description: '',
      module_id: 10,
      tags: [],
      priority: 'P1',
      case_level: 'core',
      steps: [],
      config: {
        browser: 'chromium',
        headless: true,
        steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }],
      },
    })
    caseUpdate.mockResolvedValueOnce({ id: 301 })

    const wrapper = mountDrawer({ id: 301 }, { moduleId: 7 })
    await flushPromises()

    expect(projectGetModules).toHaveBeenCalledWith(11)
    expect(wrapper.find('[data-testid="web-case-module-select"]').exists()).toBe(true)
    const vm = wrapper.vm as unknown as {
      form: { moduleId: number | null }
      moduleTreeSelectData: Array<{ value: number; title: string }>
      handleSave: () => Promise<void>
    }
    expect(vm.form.moduleId).toBe(10)
    expect(vm.moduleTreeSelectData.map((node) => [node.value, node.title])).toEqual([
      [10, '登录模块'],
      [22, '订单模块'],
    ])

    vm.form.moduleId = 22
    await vm.handleSave()
    await flushPromises()

    expect(caseUpdate).toHaveBeenCalledWith(301, expect.objectContaining({ module_id: 22 }))
    wrapper.unmount()
  })

  it('includes general modules such as 广播机构 and excludes api/app modules when creating a web case', async () => {
    const modules: ModuleTreeItem[] = [
      { id: 129, name: '页面功能', module_type: 'web', project_id: 11, sort_order: 1, created_at: '', children: [] },
      { id: 130, name: '广播机构', module_type: 'general', project_id: 11, sort_order: 2, created_at: '', children: [] },
      { id: 131, name: '接口分组', module_type: 'api', project_id: 11, sort_order: 3, created_at: '', children: [] },
      { id: 132, name: '移动端分组', module_type: 'app', project_id: 11, sort_order: 4, created_at: '', children: [] },
    ]
    projectGetModules.mockResolvedValueOnce(modules)

    const wrapper = mountDrawer(null, { moduleId: null })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      moduleTreeSelectData: Array<{ value: number; title: string }>
    }
    expect(projectGetModules).toHaveBeenCalledWith(11)
    expect(vm.moduleTreeSelectData.map((node) => [node.value, node.title])).toEqual([
      [129, '页面功能'],
      [130, '广播机构'],
    ])
    wrapper.unmount()
  })

  it('loads module options in edit mode so saved module_id maps to its name and stays populated after clearing', async () => {
    const modules: ModuleTreeItem[] = [
      { id: 129, name: '页面功能', module_type: 'web', project_id: 11, sort_order: 1, created_at: '', children: [] },
      { id: 130, name: '广播机构', module_type: 'general', project_id: 11, sort_order: 2, created_at: '', children: [] },
      { id: 131, name: '接口分组', module_type: 'api', project_id: 11, sort_order: 3, created_at: '', children: [] },
    ]
    projectGetModules.mockResolvedValueOnce(modules)
    caseGet.mockResolvedValueOnce({
      id: 401,
      name: 'GM-01',
      description: '',
      module_id: 129,
      tags: [],
      priority: 'P1',
      case_level: 'core',
      steps: [],
      config: {
        browser: 'chromium',
        headless: true,
        steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }],
      },
    })

    const wrapper = mountDrawer({ id: 401 }, { moduleId: null })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      form: { moduleId: number | null }
      moduleTreeSelectData: Array<{ value: number; title: string }>
    }
    expect(vm.form.moduleId).toBe(129)
    expect(vm.moduleTreeSelectData.map((node) => [node.value, node.title])).toEqual([
      [129, '页面功能'],
      [130, '广播机构'],
    ])

    vm.form.moduleId = null
    await flushPromises()
    expect(vm.moduleTreeSelectData.map((node) => node.title)).toEqual(['页面功能', '广播机构'])
    wrapper.unmount()
  })
})
