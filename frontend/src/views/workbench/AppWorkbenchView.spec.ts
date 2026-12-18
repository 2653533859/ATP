import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import AppWorkbenchView from './AppWorkbenchView.vue'
import type { RecordingRecordItem } from '@/api'
import { saveLocalRecordingDraft } from '@/utils/recordingDraft'

const {
  apkList,
  caseList,
  caseGet,
  casePrecheck,
  caseRun,
  deviceAcquireLease,
  deviceReleaseLease,
  deviceList,
  deviceScan,
  deviceWorkers,
  mobileListRuns,
  mobileListTasks,
  mobileTriggerTask,
  projectList,
  recordingRecordCreate,
  recordingRecordList,
  routerPush,
  routerReplace,
  runList,
} = vi.hoisted(() => ({
  apkList: vi.fn(),
  caseList: vi.fn(),
  caseGet: vi.fn(),
  casePrecheck: vi.fn(),
  caseRun: vi.fn(),
  deviceAcquireLease: vi.fn(),
  deviceReleaseLease: vi.fn(),
  deviceList: vi.fn(),
  deviceScan: vi.fn(),
  deviceWorkers: vi.fn(),
  mobileListRuns: vi.fn(),
  mobileListTasks: vi.fn(),
  mobileTriggerTask: vi.fn(),
  projectList: vi.fn(),
  recordingRecordCreate: vi.fn(),
  recordingRecordList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  runList: vi.fn(),
}))

const routeQuery = reactive<{ project_id?: string }>({ project_id: '1' })

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: routeQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  AndroidOutlined: true,
  AppstoreOutlined: true,
  CopyOutlined: true,
  DeleteOutlined: true,
  DesktopOutlined: true,
  DownOutlined: true,
  DownloadOutlined: true,
  ExclamationCircleOutlined: true,
  EyeOutlined: true,
  EditOutlined: true,
  HomeOutlined: true,
  HistoryOutlined: true,
  LeftOutlined: true,
  MinusOutlined: true,
  MobileOutlined: true,
  PlayCircleOutlined: true,
  PlusOutlined: true,
  PoweroffOutlined: true,
  ReloadOutlined: true,
  RobotOutlined: true,
  SafetyCertificateOutlined: true,
  SendOutlined: true,
  SyncOutlined: true,
  ThunderboltOutlined: true,
  ToolOutlined: true,
  WifiOutlined: true,
}))
vi.mock('@/views/device/components/DeviceMirrorStage.vue', () => ({
  default: defineComponent({
    name: 'DeviceMirrorStage',
    props: ['open', 'device', 'projectId', 'canModify', 'leaseToken', 'recordable'],
    emits: ['update:open', 'close', 'recorded', 'draft-captured'],
    setup: () => () => h('div', { class: 'device-mirror-stage-stub' }),
  }),
}))
vi.mock('@/views/case/AndroidCaseDrawer.vue', () => ({
  default: defineComponent({
    name: 'AndroidCaseDrawer',
    props: ['open', 'moduleId', 'projectId', 'editCase', 'initialSteps', 'initialDeviceSerial', 'recordingRecordId', 'allowRun'],
    emits: ['close', 'saved'],
    setup: () => () => h('div', { class: 'android-case-drawer-stub' }),
  }),
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: 'admin' } }),
}))
vi.mock('@/api', () => ({
  apkApi: { list: apkList },
  caseApi: { list: caseList, run: caseRun, get: caseGet, precheck: casePrecheck },
  deviceApi: {
    acquireLease: deviceAcquireLease,
    releaseLease: deviceReleaseLease,
    list: deviceList,
    scan: deviceScan,
    workers: deviceWorkers,
    screenshot: vi.fn(),
  },
  mobileSpecialApi: {
    listRuns: mobileListRuns,
    listTasks: mobileListTasks,
    triggerTask: mobileTriggerTask,
  },
  projectApi: { list: projectList, getModules: vi.fn().mockResolvedValue([{ id: 10, name: '默认模块' }]) },
  recordingRecordApi: { create: recordingRecordCreate, list: recordingRecordList, update: vi.fn(), get: vi.fn(), remove: vi.fn() },
  runApi: { list: runList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: passthrough('AButton'),
  ADropdown: passthrough('ADropdown'),
  AMenu: passthrough('AMenu'),
  AMenuItem: passthrough('AMenuItem'),
  AEmpty: passthrough('AEmpty'),
  AModal: passthrough('AModal'),
  ASelect: passthrough('ASelect'),
  ASpin: passthrough('ASpin'),
  ATag: passthrough('ATag'),
  ATooltip: passthrough('ATooltip'),
  RecordingHistoryDrawer: passthrough('RecordingHistoryDrawer'),
  ModuleTree: passthrough('ModuleTree'),
  AndroidOutlined: true,
  AppstoreOutlined: true,
  ExclamationCircleOutlined: true,
  EyeOutlined: true,
  HistoryOutlined: true,
  MobileOutlined: true,
  PlayCircleOutlined: true,
  ReloadOutlined: true,
  RobotOutlined: true,
  SafetyCertificateOutlined: true,
  ThunderboltOutlined: true,
  ToolOutlined: true,
}

const androidCase = {
  id: 101,
  name: 'Karing 登录',
  case_code: 'AND-001',
  summary: '打开应用并完成登录',
  case_type: 'android',
  status: 'active',
  priority: 'P1',
  case_level: 'smoke',
  review_status: 'approved',
  automation_status: 'auto',
  script_status: 'generated',
  tags: [],
  module_id: 7,
  creator_id: 1,
  is_ready_for_execution: true,
  created_at: '2026-08-24T08:00:00Z',
  updated_at: '2026-08-24T09:00:00Z',
}

const specialTask = {
  id: 9,
  name: 'Karing 稳定性巡检',
  project_id: 1,
  task_type: 'stability',
  source_type: 'apk_only',
  device_scope_type: 'single_device',
  device_id: 10,
  apk_id: 21,
  app_package: 'com.example.karing',
  config_json: { capture_replay: true },
  schedule_enabled: false,
  created_at: '2026-08-24T08:00:00Z',
  updated_at: '2026-08-24T09:00:00Z',
}

// 设备页会挂可见性监听和轮询定时器，每个用例结束都卸载，避免残留实例串扰后续用例
enableAutoUnmount(afterEach)

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  routeQuery.project_id = '1'
  projectList.mockResolvedValue([{ id: 1, name: '移动项目', current_user_role: 'owner' }])
  deviceList.mockResolvedValue([
    { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', brand: 'Google', os_version: '14', sdk_version: '34', resolution: '1080x2400', status: 'online', created_at: '', updated_at: '' },
    { id: 11, serial: 'offline-01', name: '备用机', model: 'Mi 12', brand: 'Xiaomi', os_version: '13', sdk_version: '33', status: 'offline', created_at: '', updated_at: '' },
  ])
  deviceWorkers.mockResolvedValue([{ worker_id: 'win-android-01', status: 'online', queues: ['mobile_special'], capabilities: ['adb'], updated_at: 1, expires_at: 2 }])
  apkList.mockResolvedValue([{ id: 21, project_id: 1, filename: 'karing.apk', package_name: 'com.example.karing', version_name: '1.0.0', file_size: 1024 * 1024, object_name: 'apks/21', uploaded_by: 1, created_at: '', updated_at: '' }])
  caseList.mockResolvedValue([androidCase, { ...androidCase, id: 102, case_type: 'api', name: '不应显示的接口用例' }])
  mobileListTasks.mockResolvedValue([specialTask])
  mobileListRuns.mockResolvedValue([{ id: 800, task_id: 9, task_type: 'stability', status: 'completed', device_id: 10, device_serial: 'emulator-5554', apk_id: 21, app_package: 'com.example.karing', summary_json: {}, config_snapshot: {}, trigger_type: 'manual', created_at: '2026-08-24T10:00:00Z', updated_at: '2026-08-24T10:01:00Z', task_name: 'Karing 稳定性巡检' }])
  runList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 100 })
  caseRun.mockResolvedValue({ id: 900 })
  casePrecheck.mockResolvedValue({ ok: true, device_serial: 'emulator-5554', items: [] })
  mobileTriggerTask.mockResolvedValue({ id: 901 })
  recordingRecordList.mockResolvedValue([])
  recordingRecordCreate.mockResolvedValue({ id: 77 })
  deviceAcquireLease.mockResolvedValue({ device_id: 10, owner_label: 'app-workbench', acquired_at: '', heartbeat_at: '', expires_at: '2026-08-24T11:00:00Z', lease_token: 'lease-token-123456789' })
  deviceReleaseLease.mockResolvedValue(undefined)
  routerPush.mockResolvedValue(undefined)
  routerReplace.mockResolvedValue(undefined)
})

function mountWorkbench() {
  return mount(AppWorkbenchView, { global: { stubs: globalStubs } })
}

function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void
  const promise = new Promise<T>((resolvePromise) => {
    resolve = resolvePromise
  })
  return { promise, resolve }
}

describe('AppWorkbenchView', () => {
  it('checks the selected device before starting an Android run', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as { runAndroidCase: () => Promise<void> }

    casePrecheck.mockResolvedValueOnce({ ok: true, device_serial: 'another-device', items: [] })
    await vm.runAndroidCase()
    expect(caseRun).not.toHaveBeenCalled()

    casePrecheck.mockResolvedValueOnce({ ok: false, device_serial: 'emulator-5554', items: [{ status: 'FAIL', code: 'DEVICE_OFFLINE', message: '设备离线' }] })
    await vm.runAndroidCase()
    expect(caseRun).not.toHaveBeenCalled()

    await vm.runAndroidCase()
    expect(casePrecheck).toHaveBeenCalledWith(101, { device_id: 10, device_serial: 'emulator-5554' })
    expect(caseRun).toHaveBeenCalledWith(101, { extra_vars: { device_id: 10, device_serial: 'emulator-5554' } })

    // Script mode skips lowcode precheck and offline device disables execution
    casePrecheck.mockClear()
    caseRun.mockClear()
    caseGet.mockResolvedValueOnce({ ...androidCase, config: { script_path: 'tests/test_login.py' } })
    await vm.runAndroidCase()
    expect(casePrecheck).not.toHaveBeenCalled()
    expect(caseRun).toHaveBeenCalledWith(101, { extra_vars: { device_id: 10, device_serial: 'emulator-5554' } })

    const typedVm = wrapper.vm as unknown as { selectedDeviceId: number | null; canRunAndroidCase: boolean }
    typedVm.selectedDeviceId = 11
    await flushPromises()
    expect(typedVm.canRunAndroidCase).toBe(false)
    wrapper.unmount()
  })

  it('hands recorded steps to the case draft after releasing the workbench lease', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      acquireLease: () => Promise<void>
      handleMirrorRecorded: (steps: Array<{ action: string; name: string; params: Record<string, unknown> }>) => Promise<void>
      caseDrawerOpen: boolean
    }
    await vm.acquireLease()
    await flushPromises()
    expect(wrapper.findComponent({ name: 'DeviceMirrorStage' }).props('leaseToken')).toBe('lease-token-123456789')
    await vm.handleMirrorRecorded([{ action: 'click', name: '镜像点击', params: { x: 10, y: 20 } }])
    await flushPromises()

    expect(deviceReleaseLease).toHaveBeenCalledWith(10, 'lease-token-123456789')
    expect(vm.caseDrawerOpen).toBe(true)
    const drawer = wrapper.findComponent({ name: 'AndroidCaseDrawer' })
    expect(drawer.props('initialSteps')).toEqual([{ action: 'click', name: '镜像点击', params: { x: 10, y: 20 } }])
    expect(drawer.props('initialDeviceSerial')).toBe('emulator-5554')
    wrapper.unmount()
  })

  it('retains the recorded draft when the workbench lease cannot be released', async () => {
    deviceReleaseLease.mockRejectedValueOnce(new Error('release failed'))
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      acquireLease: () => Promise<void>
      handleMirrorRecorded: (steps: Array<{ action: string; name: string; params: Record<string, unknown> }>) => Promise<void>
      caseDrawerOpen: boolean
      recordedDraftSteps: Array<{ action: string }>
    }
    await vm.acquireLease()
    await vm.handleMirrorRecorded([{ action: 'click', name: '镜像点击', params: { x: 10, y: 20 } }])

    expect(vm.caseDrawerOpen).toBe(false)
    expect(vm.recordedDraftSteps).toHaveLength(1)
    wrapper.unmount()
  })

  it('loads the Android capability assets and filters out non-Android cases', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(deviceWorkers).toHaveBeenCalledOnce()
    expect(caseList).toHaveBeenCalledWith({ project_id: 1, case_type: 'android' })
    expect((wrapper.vm as unknown as { androidCases: unknown[] }).androidCases).toHaveLength(1)
    expect((wrapper.vm as unknown as { selectedDeviceId: number | null }).selectedDeviceId).toBe(10)

    wrapper.unmount()
  })

  it('runs a special task without letting the device-pool focus override its default target', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      launchMode: 'case' | 'special'
      runSpecialTask: () => Promise<void>
      selectedSpecialTaskId: number | undefined
      launchDeviceId: number | null
    }

    vm.launchMode = 'special'
    vm.selectedSpecialTaskId = 9
    vm.launchDeviceId = null
    await vm.runSpecialTask()

    expect(mobileTriggerTask).toHaveBeenCalledWith(9, { device_id: undefined, apk_id: undefined, app_package: undefined })
    expect(routerPush).toHaveBeenCalledWith('/mobile-special/reports/901')

    wrapper.unmount()
  })

  it('passes the selected APK asset when overriding a special task launch', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      launchMode: 'case' | 'special'
      runSpecialTask: () => Promise<void>
      selectedSpecialTaskId: number | undefined
      selectedApkId: number | undefined
      launchDeviceId: number | null
    }

    vm.launchMode = 'special'
    vm.selectedSpecialTaskId = 9
    vm.selectedApkId = 21
    vm.launchDeviceId = 10
    await vm.runSpecialTask()

    expect(mobileTriggerTask).toHaveBeenCalledWith(9, {
      device_id: 10,
      apk_id: 21,
      app_package: 'com.example.karing',
    })

    wrapper.unmount()
  })

  it('does not let stale project data replace the latest project', async () => {
    const firstProjectCases = deferred<typeof androidCase[]>()
    const latestProjectCases = deferred<typeof androidCase[]>()
    caseList.mockReset()
      .mockImplementationOnce(() => firstProjectCases.promise)
      .mockImplementationOnce(() => latestProjectCases.promise)

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      androidCases: Array<{ id: number; name: string }>
      selectedProjectId: number | null
    }

    routeQuery.project_id = '2'
    await flushPromises()
    expect(caseList).toHaveBeenCalledTimes(2)

    const latestCase = { ...androidCase, id: 202, name: '最新项目用例' }
    latestProjectCases.resolve([latestCase])
    await flushPromises()

    firstProjectCases.resolve([androidCase])
    await flushPromises()

    expect(vm.selectedProjectId).toBe(2)
    expect(vm.androidCases).toEqual([latestCase])

    wrapper.unmount()
  })

  it('omits in-page project selector, reacts to top-bar route project_id, and keeps empty guidance when unselected', async () => {
    projectList.mockResolvedValueOnce([
      { id: 1, name: '移动项目', current_user_role: 'owner' },
      { id: 2, name: '新项目', current_user_role: 'owner' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(wrapper.find('.project-select-dropdown').exists()).toBe(false)
    expect(wrapper.find('.project-empty').exists()).toBe(false)

    caseList.mockClear()
    routeQuery.project_id = '2'
    await flushPromises()
    expect(caseList).toHaveBeenCalledWith({ project_id: 2, case_type: 'android' })

    routeQuery.project_id = undefined
    await flushPromises()
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    expect(wrapper.find('.project-empty').attributes('description')).toBe('app_workbench.select_project_hint')
    wrapper.unmount()
  })

  it('opens the case drawer to create a new Android case', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      caseDrawerOpen: boolean
      editingCase: unknown
      openCreateCase: () => void
    }

    expect(vm.caseDrawerOpen).toBe(false)
    vm.openCreateCase()
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.editingCase).toBeNull()

    wrapper.unmount()
  })

  it('opens the case drawer to edit the selected Android case', async () => {
    caseGet.mockResolvedValueOnce({ id: 101, name: 'Android 登录用例详情', case_type: 'android' })
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      caseDrawerOpen: boolean
      editingCase: { id: number; name: string } | null
      selectedCaseId: number | undefined
      openEditCase: () => Promise<void>
    }

    vm.selectedCaseId = 101
    await vm.openEditCase()

    expect(caseGet).toHaveBeenCalledWith(101)
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.editingCase?.id).toBe(101)
    expect(vm.editingCase?.name).toBe('Android 登录用例详情')

    wrapper.unmount()
  })

  it('closes the drawer and refreshes cases when handleCaseSaved is called', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      caseDrawerOpen: boolean
      editingCase: unknown
      handleCaseSaved: () => Promise<void>
    }

    vm.caseDrawerOpen = true
    caseList.mockClear()
    await vm.handleCaseSaved()

    expect(vm.caseDrawerOpen).toBe(false)
    expect(vm.editingCase).toBeNull()
    expect(caseList).toHaveBeenCalledWith({ project_id: 1, case_type: 'android' })

    wrapper.unmount()
  })

  it('displays the empty guidance card when there are zero Android cases', async () => {
    caseList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(wrapper.find('.case-empty-card').exists()).toBe(true)
    expect(wrapper.find('.case-empty-card').text()).toContain('app_workbench.no_cases_title')
    expect(wrapper.find('.case-empty-card').text()).toContain('app_workbench.create_first_case')

    wrapper.unmount()
  })

  it('persists a draft when DeviceMirrorStage closes mid-recording without discarding', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const mirrorModal = wrapper.findComponent({ name: 'DeviceMirrorStage' })
    const capturedSteps = [
      { action: 'click', name: '点击登录', params: { x: 120, y: 360 } },
      { action: 'assert_text_exists', name: '断言登录成功', params: { text: '欢迎' } },
    ]
    mirrorModal.vm.$emit('draft-captured', capturedSteps, { id: 10, serial: 'emulator-5554', model: 'Pixel 7' })
    await flushPromises()

    expect(recordingRecordCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        project_id: 1,
        kind: 'android',
        source: 'mirror',
        device_id: 10,
        device_serial: 'emulator-5554',
        status: 'draft',
        steps: capturedSteps,
      }),
    )
    const vm = wrapper.vm as unknown as {
      recordedDraftSteps: Array<{ action: string }>
      activeRecordingRecordId: number | null
    }
    expect(vm.recordedDraftSteps).toHaveLength(2)
    expect(vm.activeRecordingRecordId).toBe(77)
    wrapper.unmount()
  })

  it('hydrates recoverable Android draft after reload and restores into AndroidCaseDrawer', async () => {
    const serverDraft: RecordingRecordItem = {
      id: 55,
      project_id: 1,
      owner_id: 1,
      kind: 'android',
      source: 'mirror',
      session_id: 'app-55',
      title: '真机录制 · Pixel 7',
      status: 'draft',
      target_url: null,
      browser: null,
      device_id: 10,
      device_serial: 'emulator-5554',
      case_id: null,
      steps: [{ action: 'click', name: '点按登录', params: { resource_id: 'com.demo:id/login' } }],
      asset_ids: [],
      steps_count: 1,
      assertion_count: 0,
      artifacts: {},
      summary: { device_name: 'Pixel 7' },
      created_at: '2026-11-13T08:00:00Z',
      updated_at: '2026-11-13T08:01:00Z',
    }
    recordingRecordList.mockResolvedValue([serverDraft])

    const wrapper = mountWorkbench()
    await flushPromises()

    expect(recordingRecordList).toHaveBeenCalledWith({ project_id: 1, kind: 'android', limit: 30 })
    const vm = wrapper.vm as unknown as {
      appDraftCount: number
      recordedDraftSteps: Array<{ action: string }>
      activeRecordingRecordId: number | null
      caseDrawerOpen: boolean
      handleRestoreFromHistory: (record: RecordingRecordItem) => void
    }
    expect(vm.appDraftCount).toBe(1)
    expect(vm.recordedDraftSteps).toHaveLength(1)
    expect(vm.activeRecordingRecordId).toBe(55)

    vm.handleRestoreFromHistory(serverDraft)
    await flushPromises()

    expect(vm.caseDrawerOpen).toBe(true)
    const drawer = wrapper.findComponent({ name: 'AndroidCaseDrawer' })
    expect(drawer.props('recordingRecordId')).toBe(55)
    expect(drawer.props('initialSteps')).toEqual(serverDraft.steps)
    wrapper.unmount()
  })

  it('hydrates draft from localStorage fallback when backend has no unsaved App draft', async () => {
    saveLocalRecordingDraft({
      kind: 'android',
      projectId: 1,
      deviceSerial: 'emulator-5554',
      steps: [{ action: 'input_text', name: '输入账号', params: { text: 'alice' } }],
    })
    recordingRecordList.mockResolvedValue([])

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as { appDraftCount: number; recordedDraftSteps: Array<{ action: string }> }
    expect(vm.appDraftCount).toBe(1)
    expect(vm.recordedDraftSteps).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('AppWorkbenchView device status polling', () => {
  let visibility: DocumentVisibilityState = 'visible'

  beforeEach(() => {
    vi.useFakeTimers()
    visibility = 'visible'
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility })
  })

  afterEach(() => {
    vi.clearAllTimers()
    vi.useRealTimers()
    delete (document as unknown as Record<string, unknown>).visibilityState
  })

  it('refreshes device status every 15 seconds while visible and stops after unmount', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    expect(deviceList).toHaveBeenCalledTimes(1)
    expect(wrapper.findAll('.device-status-dot').map((dot) => dot.classes())).toEqual([
      expect.arrayContaining(['status-online']),
      expect.arrayContaining(['status-offline']),
    ])

    deviceList.mockResolvedValue([
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', brand: 'Google', os_version: '14', sdk_version: '34', resolution: '1080x2400', status: 'offline', created_at: '', updated_at: '' },
      { id: 11, serial: 'offline-01', name: '备用机', model: 'Mi 12', brand: 'Xiaomi', os_version: '13', sdk_version: '33', status: 'offline', created_at: '', updated_at: '' },
    ])
    await vi.advanceTimersByTimeAsync(15000)
    await flushPromises()
    expect(deviceList).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('.device-status-dot.status-offline')).toHaveLength(2)

    visibility = 'hidden'
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(60000)
    expect(deviceList).toHaveBeenCalledTimes(2)

    wrapper.unmount()
    visibility = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(60000)
    expect(deviceList).toHaveBeenCalledTimes(2)
  })

  it('refreshes recoverable draft steps after AndroidCaseDrawer closes and avoids hijacking saved history', async () => {
    const initialDraft = {
      id: 55,
      project_id: 1,
      kind: 'android',
      source: 'mirror',
      session_id: 'app-draft-55',
      title: '旧草稿',
      status: 'draft',
      device_serial: 'emulator-5554',
      case_id: null,
      steps: [{ action: 'tap', name: '旧步骤', params: { x: 10, y: 20 } }],
      steps_count: 1,
      assertion_count: 0,
      asset_ids: [],
      artifacts: {},
      summary: {},
      created_at: '',
      updated_at: '',
    }
    const updatedDraft = {
      ...initialDraft,
      steps: [
        { action: 'tap', name: '旧步骤', params: { x: 10, y: 20 } },
        { action: 'assert_text_exists', name: '新增断言', params: { text: '欢迎' } },
      ],
      steps_count: 2,
      assertion_count: 1,
    }
    recordingRecordList.mockResolvedValueOnce([initialDraft]).mockResolvedValueOnce([updatedDraft])

    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      recordedDraftSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
      openRecordedDraft: () => Promise<void>
      closeCaseDrawer: () => void
    }
    expect(vm.recordedDraftSteps).toHaveLength(1)

    await vm.openRecordedDraft()
    vm.closeCaseDrawer()
    await flushPromises()
    expect(vm.recordedDraftSteps).toHaveLength(2)
    expect(vm.recordedDraftSteps[1].name).toBe('新增断言')

    const historyDrawer = wrapper.findComponent({ name: 'RecordingHistoryDrawer' })
    historyDrawer.vm.$emit('restore', {
      id: 303,
      project_id: 1,
      kind: 'android',
      source: 'mirror',
      session_id: 'saved-303',
      title: '已保存App历史',
      status: 'saved',
      device_serial: 'emulator-5554',
      case_id: 88,
      steps: [{ action: 'tap', name: '历史步骤', params: { x: 5, y: 6 } }],
      steps_count: 1,
      assertion_count: 0,
      asset_ids: [],
      artifacts: {},
      summary: {},
      created_at: '',
      updated_at: '',
    })
    await flushPromises()

    const drawer = wrapper.findComponent({ name: 'AndroidCaseDrawer' })
    expect(drawer.props('recordingRecordId')).toBeNull()
    wrapper.unmount()
  })

  it('filters android runs on server and shows device serial from result_summary plus disabled run reason', async () => {
    runList.mockResolvedValueOnce({
      items: [
        {
          id: 950,
          case_id: 101,
          case_name: 'Karing 登录',
          status: 'passed',
          environment: null,
          result_summary: { device_serial: 'emulator-5554' },
          created_at: '2026-08-25T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
    })
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(runList).toHaveBeenCalledWith({
      project_id: 1,
      case_type: 'android',
      page: 1,
      page_size: 20,
    })
    const vm = wrapper.vm as unknown as {
      recentActivities: Array<{ key: string; device?: string | null }>
      acquireLease: () => Promise<void>
      runAndroidCaseDisabledReason: string
    }
    const caseAct = vm.recentActivities.find((item) => item.key === 'case-950')
    expect(caseAct?.device).toBe('emulator-5554')

    await vm.acquireLease()
    expect(vm.runAndroidCaseDisabledReason).toContain('释放占用')
    wrapper.unmount()
  })

  it('shows desktop built-in ADB hint when empty in client mode', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'desktop-win-1',
      local_serials: [],
    })
    deviceList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as { emptyDeviceDescription: string }
    expect(vm.emptyDeviceDescription).toContain('暂无本机 ADB 设备')
    expect(wrapper.find('.worker-status-pill').text()).toContain('内置 ADB 就绪 · 0 台')
    resetClientInfoState()
    wrapper.unmount()
  })

  it('keeps unplugged client_owned devices offline instead of forcing them online by historical client_id', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'desktop-win-1',
      local_serials: ['5CQBB26605200808'],
    })
    deviceList.mockResolvedValueOnce([
      { id: 5720, serial: '5CQBB26605200808', name: 'BZH5-W00', status: 'online', client_id: 'desktop-win-1', connection_mode: 'client_owned' },
      { id: 5719, serial: 'b01ac8cb', name: 'OPPO R11', status: 'offline', client_id: 'desktop-win-1', connection_mode: 'client_owned' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      onlineDevices: Array<{ id: number; serial: string }>
      offlineDeviceCount: number
      effectiveDeviceStatus: (device: { id: number; serial: string; status: string; client_id?: string | null }) => string
    }
    expect(vm.onlineDevices.map((d) => d.serial)).toEqual(['5CQBB26605200808'])
    expect(vm.offlineDeviceCount).toBe(1)
    expect(vm.effectiveDeviceStatus({ id: 5719, serial: 'b01ac8cb', status: 'offline', client_id: 'desktop-win-1' })).toBe('offline')
    resetClientInfoState()
    wrapper.unmount()
  })

  it('syncs desktop client ADB without hitting worker scan when no remote Celery worker is online', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        is_client: true,
        mode: 'client',
        client_id: 'desktop-win-1',
        local_serials: ['b01ac8cb'],
      }),
    })
    const originalFetch = globalThis.fetch
    globalThis.fetch = fetchMock as unknown as typeof fetch

    try {
      setClientInfoState({
        is_client: true,
        mode: 'client',
        client_id: 'desktop-win-1',
        local_serials: ['b01ac8cb'],
      })
      deviceWorkers.mockResolvedValue([])
      deviceList.mockResolvedValue([
        { id: 10, serial: 'b01ac8cb', name: 'OPPO R11', status: 'online', client_id: 'desktop-win-1', connection_mode: 'client_owned' },
      ])

      const wrapper = mountWorkbench()
      await flushPromises()
      deviceScan.mockClear()

      const vm = wrapper.vm as unknown as {
        scanDevices: () => Promise<void>
        devices: Array<{ serial: string }>
      }
      await vm.scanDevices()

      expect(fetchMock).toHaveBeenCalledWith(
        '/api/v1/client/sync-now',
        expect.objectContaining({ method: 'POST' }),
      )
      expect(deviceScan).not.toHaveBeenCalled()
      expect(vm.devices[0]?.serial).toBe('b01ac8cb')
      wrapper.unmount()
    } finally {
      resetClientInfoState()
      globalThis.fetch = originalFetch
    }
  })

  it('switches to inline mirror tab instead of opening modal and does not treat busy device as offline', async () => {
    deviceList.mockResolvedValueOnce([
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', status: 'busy', worker_id: 'local', os_version: '14', resolution: '1080x2400' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(wrapper.find('.offline-guidance').exists()).toBe(false)
    expect(wrapper.find('.focus-actions').exists()).toBe(true)

    const vm = wrapper.vm as unknown as {
      activeTab: string
      onlineDeviceCount: number
      offlineDeviceCount: number
      openPreview: () => void
    }
    expect(vm.onlineDeviceCount).toBe(1)
    expect(vm.offlineDeviceCount).toBe(0)
    expect(wrapper.find('.purge-offline-btn').exists()).toBe(false)

    vm.openPreview()
    await flushPromises()
    expect(vm.activeTab).toBe('mirror')
    const stage = wrapper.findComponent({ name: 'DeviceMirrorStage' })
    expect(stage.props('open')).toBe(true)

    stage.vm.$emit('popout')
    await flushPromises()
    expect(vm.activeTab).toBe('case')
    wrapper.unmount()
  })

  it('keeps local desktop USB device online in UI even if server snapshot transiently says offline', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    try {
      setClientInfoState({
        is_client: true,
        mode: 'client',
        client_id: 'desktop-win-3',
        local_serials: ['b01ac8cb'],
      })
      deviceList.mockResolvedValueOnce([
        {
          id: 5719,
          serial: 'b01ac8cb',
          name: 'OPPO R11',
          status: 'offline',
          connection_mode: 'client_owned',
          client_id: 'desktop-win-3',
          worker_id: 'client:desktop-win-3',
        },
      ])
      const wrapper = mountWorkbench()
      await flushPromises()
      const vm = wrapper.vm as unknown as {
        onlineDeviceCount: number
        offlineDeviceCount: number
      }
      expect(wrapper.find('.offline-guidance').exists()).toBe(false)
      expect(vm.onlineDeviceCount).toBe(1)
      expect(vm.offlineDeviceCount).toBe(0)
      wrapper.unmount()
    } finally {
      resetClientInfoState()
    }
  })

  it('deduplicates Android case creation entry points across empty, populated, and non-case tabs', async () => {
    caseList.mockResolvedValueOnce([])
    const emptyWrapper = mountWorkbench()
    await flushPromises()

    expect(emptyWrapper.find('[data-testid="header-create-android-case"]').exists()).toBe(false)
    expect(emptyWrapper.find('.case-empty-card').text()).toContain('app_workbench.create_first_case')
    emptyWrapper.unmount()

    const wrapper = mountWorkbench()
    await flushPromises()
    expect(wrapper.find('[data-testid="header-create-android-case"]').exists()).toBe(true)
    expect(wrapper.find('.case-empty-card').exists()).toBe(false)

    const vm = wrapper.vm as unknown as { switchMainTab: (tab: string) => void }
    vm.switchMainTab('special')
    await flushPromises()
    expect(wrapper.find('[data-testid="header-create-android-case"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('prioritizes onboarding guidance without conflicting offline and connecting statuses when no device is online', async () => {
    deviceList.mockResolvedValueOnce([])
    const emptyWrapper = mountWorkbench()
    await flushPromises()

    expect(emptyWrapper.find('[data-testid="device-onboarding-banner"]').exists()).toBe(true)
    expect(emptyWrapper.find('[data-testid="observe-device-onboarding"]').exists()).toBe(true)
    expect(emptyWrapper.find('[data-testid="device-pool-onboarding"]').exists()).toBe(true)
    // Initially devicePoolVisible is false, main body must NOT duplicate WiFi/ADB connect buttons
    expect(emptyWrapper.find('[data-testid="banner-device-actions"]').exists()).toBe(false)
    expect(emptyWrapper.find('[data-testid="observe-device-actions"]').exists()).toBe(false)
    expect(emptyWrapper.findAll('[data-test="toggle-device-pool"]')).toHaveLength(1)
    expect(emptyWrapper.find('[data-test="toggle-device-pool"]').text()).toContain('接入设备')
    expect(emptyWrapper.find('[data-testid="adb-status-pill"]').text()).not.toContain('接入 ↗')

    // Expanding device pool reveals centralized connection bar without triggering scan
    await emptyWrapper.find('[data-test="toggle-device-pool"]').trigger('click')
    await flushPromises()
    expect(emptyWrapper.find('[data-test="toggle-device-pool"]').text()).toContain('app_workbench.collapse_device_pool')
    expect(emptyWrapper.find('[data-testid="device-pool-connect-bar"]').text()).toContain('WiFi 连接')
    expect(emptyWrapper.find('[data-testid="device-pool-connect-bar"]').text()).toContain('远程节点')
    await emptyWrapper.find('[data-test="toggle-device-pool"]').trigger('click')
    await flushPromises()

    const emptyVm = emptyWrapper.vm as unknown as { switchMainTab: (tab: string) => void }
    emptyVm.switchMainTab('mirror')
    await flushPromises()
    expect(emptyWrapper.find('[data-testid="mirror-device-onboarding"]').exists()).toBe(true)
    expect(emptyWrapper.find('[data-testid="mirror-device-onboarding"]').text()).not.toContain('接入 WiFi / 远程节点')
    expect(emptyWrapper.findComponent({ name: 'DeviceMirrorStage' }).exists()).toBe(false)
    expect(emptyWrapper.text()).not.toContain('连接中')
    emptyWrapper.unmount()

    deviceList.mockResolvedValueOnce([
      { id: 11, serial: 'offline-01', name: '备用机', model: 'Mi 12', status: 'offline', created_at: '', updated_at: '' },
    ])
    const offlineWrapper = mountWorkbench()
    await flushPromises()
    const offlineVm = offlineWrapper.vm as unknown as { switchMainTab: (tab: string) => void }
    offlineVm.switchMainTab('mirror')
    await flushPromises()

    expect(offlineWrapper.find('[data-testid="mirror-device-onboarding"]').exists()).toBe(true)
    expect(offlineWrapper.findComponent({ name: 'DeviceMirrorStage' }).exists()).toBe(false)
    expect(offlineWrapper.find('[data-testid="mirror-device-onboarding"]').text()).toContain('离线')
    expect(offlineWrapper.text()).not.toContain('连接中')
    offlineWrapper.unmount()
  })

  it('transitions cleanly across no-device, connected, and disconnected device states while keeping pool collapse preference', async () => {
    localStorage.setItem('atp.appWorkbench.devicePoolVisible', '0')
    deviceList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      devicePoolVisible: boolean
      canRunAndroidCase: boolean
      devices: Array<Record<string, unknown>>
      selectedDeviceId: number | null
      runAndroidCaseDisabledReason: string
    }

    // 1. No-device state: single "接入设备" CTA, onboarding banner & observe onboarding visible
    expect(vm.devicePoolVisible).toBe(false)
    expect(wrapper.find('[data-testid="device-onboarding-banner"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="observe-device-onboarding"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="toggle-device-pool"]').text()).toContain('接入设备')

    // 2. Device connected (online): banner clears, observe card displays online device, execution enabled
    vm.devices = [
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', status: 'online', os_version: '14', resolution: '1080x2400' },
    ]
    vm.selectedDeviceId = 10
    await flushPromises()
    expect(wrapper.find('[data-testid="device-onboarding-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="observe-device-onboarding"]').exists()).toBe(false)
    expect(wrapper.find('.observe-device-card').text()).toContain('Pixel 7')
    expect(vm.canRunAndroidCase).toBe(true)
    expect(vm.devicePoolVisible).toBe(false)
    expect(wrapper.find('[data-test="toggle-device-pool"]').text()).toContain('app_workbench.expand_device_pool')

    // 3. Device disconnected (offline): banner & offline guidance appear, collapse preference preserved
    vm.devices = [
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', status: 'offline', os_version: '14', resolution: '1080x2400' },
    ]
    await flushPromises()
    expect(wrapper.find('[data-testid="device-onboarding-banner"]').exists()).toBe(true)
    expect(vm.canRunAndroidCase).toBe(false)
    expect(vm.runAndroidCaseDisabledReason).toContain('离线')
    expect(vm.devicePoolVisible).toBe(false)
    expect(wrapper.find('[data-test="toggle-device-pool"]').text()).toContain('app_workbench.expand_device_pool')

    // Expanding pool reveals offline guidance and persists preference
    await wrapper.find('[data-test="toggle-device-pool"]').trigger('click')
    await flushPromises()
    expect(vm.devicePoolVisible).toBe(true)
    expect(localStorage.getItem('atp.appWorkbench.devicePoolVisible')).toBe('1')
    expect(wrapper.find('.offline-guidance').exists()).toBe(true)
    wrapper.unmount()
  })

  it('lets recent runs and APK asset cards grow naturally while preserving compact module rail', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const recentCard = wrapper.find('[data-testid="recent-runs-section"]')
    const apkCard = wrapper.find('[data-testid="apk-assets-section"]')
    expect(recentCard.classes()).toContain('natural-deck-card')
    expect(apkCard.classes()).toContain('natural-deck-card')
    expect(recentCard.attributes('style') || '').not.toContain('height: 100%')
    expect(apkCard.attributes('style') || '').not.toContain('height: 100%')
    expect(wrapper.find('.app-module-rail').exists()).toBe(true)
    expect(wrapper.find('.app-rail-links').exists()).toBe(true)
    wrapper.unmount()
  })

  it('preserves device-pool collapse preference across tab switches and remounts', async () => {
    localStorage.setItem('atp.appWorkbench.devicePoolVisible', '0')
    deviceList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      devicePoolVisible: boolean
      switchMainTab: (tab: 'case' | 'mirror' | 'special' | 'agent' | 'activity' | 'assets') => void
    }
    expect(vm.devicePoolVisible).toBe(false)

    vm.switchMainTab('mirror')
    await flushPromises()
    expect(vm.devicePoolVisible).toBe(false)

    vm.switchMainTab('agent')
    await flushPromises()
    expect(vm.devicePoolVisible).toBe(false)

    await wrapper.find('[data-test="toggle-device-pool"]').trigger('click')
    expect(vm.devicePoolVisible).toBe(true)
    expect(localStorage.getItem('atp.appWorkbench.devicePoolVisible')).toBe('1')
    wrapper.unmount()

    const remounted = mountWorkbench()
    await flushPromises()
    expect((remounted.vm as unknown as { devicePoolVisible: boolean }).devicePoolVisible).toBe(true)
    remounted.unmount()
  })

  it('allows manual case creation and editing without an online device', async () => {
    deviceList.mockResolvedValueOnce([])
    caseGet.mockResolvedValueOnce({ id: 101, name: '离线可编排用例', case_type: 'android' })
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      caseDrawerOpen: boolean
      editingCase: { id: number } | null
      openCreateCase: () => void
      openEditCaseById: (id: number) => Promise<void>
    }

    vm.openCreateCase()
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.editingCase).toBeNull()

    vm.caseDrawerOpen = false
    await vm.openEditCaseById(101)
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.editingCase?.id).toBe(101)
    wrapper.unmount()
  })

  it('validates the original selected device on save-and-run and never auto-switches devices', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedDeviceId: number | null
      handleCaseSaved: (caseId?: number, runTarget?: { deviceId: number; projectId: number }) => Promise<void>
    }

    // Case 1: Original device (10) goes offline while another device (12) is online
    deviceList.mockResolvedValueOnce([
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', status: 'offline', created_at: '', updated_at: '' },
      { id: 12, serial: 'emulator-5556', name: 'Pixel 8', status: 'online', created_at: '', updated_at: '' },
    ])
    casePrecheck.mockClear()
    caseRun.mockClear()
    await vm.handleCaseSaved(101, { deviceId: 10, projectId: 1 })
    expect(casePrecheck).not.toHaveBeenCalled()
    expect(caseRun).not.toHaveBeenCalled()
    expect(vm.selectedDeviceId).toBe(10)

    // Case 2: Original device (10) disappears while device (12) is online -> never auto-switch to 12
    deviceList.mockResolvedValueOnce([
      { id: 12, serial: 'emulator-5556', name: 'Pixel 8', status: 'online', created_at: '', updated_at: '' },
    ])
    await vm.handleCaseSaved(101, { deviceId: 10, projectId: 1 })
    expect(casePrecheck).not.toHaveBeenCalled()
    expect(caseRun).not.toHaveBeenCalled()
    expect(vm.selectedDeviceId).not.toBe(12)

    // Case 3: Original device (10) is online -> runs strictly on device 10
    deviceList.mockResolvedValueOnce([
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', status: 'online', created_at: '', updated_at: '' },
      { id: 12, serial: 'emulator-5556', name: 'Pixel 8', status: 'online', created_at: '', updated_at: '' },
    ])
    caseGet.mockResolvedValueOnce({ ...androidCase, config: { steps: [{ action: 'tap', params: { x: 1, y: 1 } }] } })
    await vm.handleCaseSaved(101, { deviceId: 10, projectId: 1 })
    expect(casePrecheck).toHaveBeenCalledWith(101, { device_id: 10, device_serial: 'emulator-5554' })
    expect(caseRun).toHaveBeenCalledWith(101, { extra_vars: { device_id: 10, device_serial: 'emulator-5554' } })
    expect(vm.selectedDeviceId).toBe(10)
    wrapper.unmount()
  })

  it('retains refreshed remote workers after loadProjectData increments projectDataSequence', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      loadProjectData: () => Promise<void>
      refreshWorkers: () => Promise<void>
      workers: Array<{ worker_id: string }>
    }

    await vm.loadProjectData()
    deviceWorkers.mockResolvedValueOnce([
      { worker_id: 'win-android-01', status: 'online', queues: ['mobile_special'], capabilities: ['adb'], updated_at: 1, expires_at: 2 },
      { worker_id: 'mac-ios-02', status: 'online', queues: ['mobile_special'], capabilities: ['adb'], updated_at: 2, expires_at: 3 },
    ])
    await vm.refreshWorkers()

    expect(vm.workers.map((w) => w.worker_id)).toEqual(['win-android-01', 'mac-ios-02'])
    wrapper.unmount()
  })

  it('[P2-02 D01] renders single header device CTA and aligned offline onboarding copy without pointing to hidden left rail', async () => {
    localStorage.setItem('atp.appWorkbench.devicePoolVisible', '0')
    deviceList.mockResolvedValueOnce([])
    caseList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()

    const toggleBtn = wrapper.find('[data-test="toggle-device-pool"]')
    expect(toggleBtn.exists()).toBe(true)
    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(toggleBtn.text()).toContain('接入设备')
    expect(wrapper.find('.device-context').text()).not.toContain('app_workbench.expand_device_pool')
    expect(wrapper.find('.device-context').text()).not.toContain('接入 ↗')

    const bannerText = wrapper.find('[data-testid="device-onboarding-banner"]').text()
    const observeText = wrapper.find('[data-testid="observe-device-onboarding"]').text()
    const emptyCaseText = wrapper.find('.case-empty-card').text()
    for (const copy of [bannerText, observeText, emptyCaseText]) {
      expect(copy).toContain('暂无在线设备。可从上方接入设备，也可直接编排用例。')
      expect(copy).not.toContain('左侧设备池')
      expect(copy).not.toContain('在左侧连接')
    }
    expect(wrapper.find('[data-testid="banner-device-actions"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="observe-device-actions"]').exists()).toBe(false)

    // Manual case creation still works offline
    const vm = wrapper.vm as unknown as { caseDrawerOpen: boolean; openCreateCase: () => void }
    vm.openCreateCase()
    expect(vm.caseDrawerOpen).toBe(true)
    wrapper.unmount()
  })

  it('[P2-02 D02] supports keyboard expand/collapse without auto-connecting, centralizes pool methods, and persists across tab switches', async () => {
    localStorage.setItem('atp.appWorkbench.devicePoolVisible', '0')
    deviceList.mockResolvedValueOnce([])
    const wrapper = mountWorkbench()
    await flushPromises()

    deviceScan.mockClear()
    const toggleBtn = wrapper.find('[data-test="toggle-device-pool"]')
    expect(toggleBtn.element.tagName).toBe('BUTTON')
    expect(toggleBtn.attributes('type')).toBe('button')
    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.device-panel').attributes('style')).toContain('display: none')

    // Activate toggle button and verify pool opens without auto-scanning
    await toggleBtn.trigger('click')
    await flushPromises()
    expect(toggleBtn.attributes('aria-expanded')).toBe('true')
    expect(toggleBtn.text()).toContain('app_workbench.collapse_device_pool')
    expect(wrapper.find('.device-panel').attributes('style') || '').not.toContain('display: none')
    expect(deviceScan).not.toHaveBeenCalled()

    // Centralized connection methods are distinguishable inside expanded pool
    const poolConnectBar = wrapper.find('[data-testid="device-pool-connect-bar"]')
    expect(poolConnectBar.find('[data-testid="pool-usb-scan-btn"]').exists()).toBe(true)
    expect(poolConnectBar.find('[data-testid="pool-wifi-connect-btn"]').exists()).toBe(true)
    expect(poolConnectBar.find('[data-testid="pool-remote-node-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="device-onboarding-banner"]').text()).toContain('左侧已展开的设备池面板')

    // Switch tabs while keeping expanded state consistent
    const vm = wrapper.vm as unknown as {
      devicePoolVisible: boolean
      switchMainTab: (tab: 'case' | 'mirror' | 'special' | 'agent' | 'activity' | 'assets') => void
    }
    vm.switchMainTab('mirror')
    await flushPromises()
    expect(vm.devicePoolVisible).toBe(true)
    expect(wrapper.find('.device-panel').attributes('style') || '').not.toContain('display: none')
    expect(wrapper.find('[data-testid="mirror-device-onboarding"] .mirror-onboarding-actions').text()).toBe('返回编排用例')
    expect(wrapper.find('[data-testid="mirror-device-onboarding"]').text()).not.toContain('接入 WiFi')
    expect(wrapper.find('[data-testid="mirror-device-onboarding"]').text()).not.toContain('扫描本机 ADB')

    vm.switchMainTab('case')
    await flushPromises()
    await toggleBtn.trigger('click')
    await flushPromises()
    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.device-panel').attributes('style')).toContain('display: none')
    wrapper.unmount()
  })

  it('[P2-02 D03] distinguishes ADB ready with 0 devices from ADB unavailable with reason and recovery entry', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    try {
      setClientInfoState({
        is_client: true,
        mode: 'client',
        client_id: 'desktop-win-1',
        local_serials: [],
        adb_available: true,
      })
      deviceList.mockResolvedValueOnce([])
      deviceWorkers.mockResolvedValueOnce([])
      const wrapper = mountWorkbench()
      await flushPromises()

      const pill = wrapper.find('[data-testid="adb-status-pill"]')
      expect(pill.text()).toContain('ADB 就绪 · 0 台已连接')
      expect(pill.classes()).toContain('active')
      expect(wrapper.find('[data-testid="adb-unavailable-alert"]').exists()).toBe(false)
      expect(wrapper.find('[data-testid="pool-usb-scan-btn"]').attributes('disabled')).toBe('false')
      expect(wrapper.find('[data-testid="pool-wifi-connect-btn"]').attributes('disabled')).toBe('false')

      // Switch to ADB unavailable with no remote workers
      setClientInfoState({
        is_client: true,
        mode: 'client',
        client_id: 'desktop-win-1',
        local_serials: [],
        adb_available: false,
        last_error: '未找到 adb 可执行文件',
      })
      await flushPromises()

      expect(pill.text()).toContain('ADB 不可用')
      expect(pill.text()).toContain('未找到 adb 可执行文件')
      expect(pill.classes()).toContain('offline')
      expect(pill.text()).not.toContain('已连接')
      expect(wrapper.find('[data-testid="pool-usb-scan-btn"]').attributes('disabled')).toBe('true')
      expect(wrapper.find('[data-testid="pool-wifi-connect-btn"]').attributes('disabled')).toBe('true')

      const alert = wrapper.find('[data-testid="adb-unavailable-alert"]')
      expect(alert.exists()).toBe(true)
      expect(alert.text()).toContain('未找到 adb 可执行文件')
      expect(alert.find('[data-testid="adb-recheck-btn"]').exists()).toBe(true)
      expect(alert.find('[data-testid="adb-fallback-node-btn"]').exists()).toBe(true)
      wrapper.unmount()
    } finally {
      resetClientInfoState()
    }
  })

  it('[P2-02 D04] preserves unsaved steps, disables record/run actions, and restores when device disconnects and reconnects', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      devices: Array<Record<string, unknown>>
      selectedDeviceId: number | null
      recordedDraftSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
      canRunAndroidCase: boolean
      canMirrorSelectedDevice: boolean
      runAndroidCaseDisabledReason: string
    }

    // Device starts online with unsaved draft steps
    expect(vm.canRunAndroidCase).toBe(true)
    expect(vm.canMirrorSelectedDevice).toBe(true)
    const mirrorStage = wrapper.findComponent({ name: 'DeviceMirrorStage' })
    mirrorStage.vm.$emit('draft-captured', [{ action: 'tap', name: '未保存点击', params: { x: 10, y: 20 } }], { id: 10, serial: 'emulator-5554', model: 'Pixel 7' })
    await flushPromises()
    expect(vm.recordedDraftSteps).toHaveLength(1)

    // Device disconnects mid-edit
    vm.devices = [
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', status: 'offline', os_version: '14', resolution: '1080x2400' },
    ]
    await flushPromises()

    expect(wrapper.find('.inline-telemetry-strip').text()).toContain('0/1')
    expect(vm.canRunAndroidCase).toBe(false)
    expect(vm.canMirrorSelectedDevice).toBe(false)
    expect(vm.recordedDraftSteps).toHaveLength(1)
    expect(vm.recordedDraftSteps[0]?.name).toBe('未保存点击')
    expect(vm.runAndroidCaseDisabledReason).toContain('未保存步骤已保留')
    expect(wrapper.find('[data-testid="device-disconnect-recovery"]').exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'AndroidCaseDrawer' }).props('allowRun')).toBe(false)

    // Device reconnects: operations recover and draft steps remain intact
    vm.devices = [
      { id: 10, serial: 'emulator-5554', name: 'Pixel 7', model: 'Pixel 7', status: 'online', os_version: '14', resolution: '1080x2400' },
    ]
    await flushPromises()

    expect(wrapper.find('.inline-telemetry-strip').text()).toContain('1/1')
    expect(vm.canRunAndroidCase).toBe(true)
    expect(vm.canMirrorSelectedDevice).toBe(true)
    expect(vm.recordedDraftSteps).toHaveLength(1)
    expect(wrapper.find('[data-testid="device-disconnect-recovery"]').exists()).toBe(false)
    expect(wrapper.findComponent({ name: 'AndroidCaseDrawer' }).props('allowRun')).toBe(true)
    wrapper.unmount()
  })

  it('does not leak disconnectedRecoveryNotice when switching from a project with an online device and draft to another project', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: '项目 A', current_user_role: 'owner' },
      { id: 2, name: '项目 B', current_user_role: 'owner' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedProjectId: number | null
      disconnectedRecoveryNotice: boolean
      recordedDraftSteps: Array<{ action: string; name: string; params: Record<string, unknown> }>
      devices: Array<Record<string, unknown>>
    }
    const mirrorStage = wrapper.findComponent({ name: 'DeviceMirrorStage' })
    mirrorStage.vm.$emit(
      'draft-captured',
      [{ action: 'tap', name: '项目 A 草稿步骤', params: { x: 10, y: 20 } }],
      { id: 10, serial: 'emulator-5554', model: 'Pixel 7' },
    )
    await flushPromises()
    expect(vm.recordedDraftSteps).toHaveLength(1)

    // Switch to Project B which has 0 devices; clearing Project A devices must not trigger disconnect recovery
    deviceList.mockResolvedValueOnce([])
    routeQuery.project_id = '2'
    await flushPromises()

    expect(vm.selectedProjectId).toBe(2)
    expect(vm.disconnectedRecoveryNotice).toBe(false)
    expect(wrapper.find('[data-testid="device-disconnect-recovery"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="device-onboarding-banner"]').classes()).not.toContain('is-disconnected')

    // Busy-only device must not enable AndroidCaseDrawer allow-run
    vm.devices = [
      { id: 12, serial: 'busy-01', name: 'Busy Phone', model: 'Pixel 8', status: 'busy', os_version: '14', resolution: '1080x2400' },
    ]
    await flushPromises()
    expect(wrapper.findComponent({ name: 'AndroidCaseDrawer' }).props('allowRun')).toBe(false)
    wrapper.unmount()
  })
})
