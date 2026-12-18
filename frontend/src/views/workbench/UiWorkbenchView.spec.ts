import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import UiWorkbenchView from './UiWorkbenchView.vue'
import type { RecordingRecordItem, WebRecordingStep } from '@/api'
import { loadLocalRecordingDraft, saveLocalRecordingDraft } from '@/utils/recordingDraft'

const {
  baselineList,
  caseGet,
  caseList,
  caseRun,
  elementList,
  environmentList,
  moduleList,
  pageObjectList,
  projectList,
  recordingRecordDelete,
  recordingRecordList,
  routerPush,
  routerReplace,
  routeQuery,
  runList,
  workerStatus,
} = vi.hoisted(() => ({
  baselineList: vi.fn(),
  caseGet: vi.fn(),
  caseList: vi.fn(),
  caseRun: vi.fn(),
  elementList: vi.fn(),
  environmentList: vi.fn(),
  moduleList: vi.fn(),
  pageObjectList: vi.fn(),
  projectList: vi.fn(),
  recordingRecordDelete: vi.fn(),
  recordingRecordList: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  routeQuery: { project_id: '1', module_id: '7' } as Record<string, string>,
  runList: vi.fn(),
  workerStatus: vi.fn(),
}))

const reactiveRouteQuery = reactive(routeQuery)

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: reactiveRouteQuery }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@ant-design/icons-vue', () => ({
  CheckCircleOutlined: true,
  DesktopOutlined: true,
  EyeOutlined: true,
  HistoryOutlined: true,
  LeftOutlined: () => null,
  PlayCircleOutlined: true,
  PlusOutlined: true,
  ReloadOutlined: true,
  RightOutlined: () => null,
  SettingOutlined: true,
  VideoCameraOutlined: true,
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { role: 'admin' } }),
}))
vi.mock('@/api', () => ({
  caseApi: { get: caseGet, list: caseList, run: caseRun },
  environmentApi: { list: environmentList },
  projectApi: { getModules: moduleList, list: projectList },
  recordingRecordApi: { delete: recordingRecordDelete, list: recordingRecordList },
  runApi: { list: runList },
  webAssetsApi: { listElements: elementList, listPageObjects: pageObjectList },
  webRecordingApi: { workers: workerStatus },
  webVisualApi: { listBaselines: baselineList },
}))

const passthrough = (name: string) => defineComponent({
  name,
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: passthrough('AButton'),
  ACol: passthrough('ACol'),
  AEmpty: passthrough('AEmpty'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputNumber: passthrough('AInputNumber'),
  AInputSearch: passthrough('AInputSearch'),
  AModal: passthrough('AModal'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATag: passthrough('ATag'),
  ATooltip: passthrough('ATooltip'),
  ModuleTree: passthrough('ModuleTree'),
  RecordingHistoryDrawer: passthrough('RecordingHistoryDrawer'),
  WebCaseDrawer: passthrough('WebCaseDrawer'),
  WebRecorderModal: passthrough('WebRecorderModal'),
  CheckCircleOutlined: true,
  DesktopOutlined: true,
  EyeOutlined: true,
  HistoryOutlined: true,
  LeftOutlined: passthrough('LeftOutlined'),
  PlayCircleOutlined: true,
  PlusOutlined: true,
  ReloadOutlined: true,
  RightOutlined: passthrough('RightOutlined'),
  SettingOutlined: true,
  VideoCameraOutlined: true,
}

const webCase = {
  id: 51,
  name: '登录流程',
  case_code: 'WEB-001',
  summary: '打开页面并登录',
  case_type: 'web',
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

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  reactiveRouteQuery.project_id = '1'
  reactiveRouteQuery.module_id = '7'
  projectList.mockResolvedValue([{ id: 1, name: '核心项目', current_user_role: 'owner' }])
  moduleList.mockResolvedValue([{ id: 7, name: '登录模块', project_id: 1, parent_id: null, sort_order: 1, created_at: '', children: [] }])
  caseList.mockResolvedValue([webCase, { ...webCase, id: 52, case_type: 'api', name: '接口用例' }])
  caseGet.mockResolvedValue({ ...webCase, config: { browser: 'chromium', steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test' } }] } })
  runList.mockResolvedValue({ items: [{ id: 700, case_id: 51, status: 'passed', trace_id: 'trace-1', created_at: '2026-08-24T10:00:00Z', duration_ms: 420, result_summary: {}, steps: [], case_name: '登录流程' }], total: 1, page: 1, page_size: 100 })
  elementList.mockResolvedValue([{ id: 12, name: '登录按钮', locator: { strategy: 'role', value: 'button' }, fallback_locators: [], version: 1, project_id: 1, created_at: '', updated_at: '' }])
  pageObjectList.mockResolvedValue([])
  baselineList.mockResolvedValue([])
  recordingRecordList.mockResolvedValue([])
  workerStatus.mockResolvedValue({ mode: 'worker', ready: true, workers: [], registered_count: 1, available_count: 1 })
  environmentList.mockResolvedValue([{ id: 9, name: 'QA' }])
  caseRun.mockResolvedValue({ id: 701 })
  routerPush.mockResolvedValue(undefined)
  routerReplace.mockResolvedValue(undefined)
})

function mountWorkbench() {
  return mount(UiWorkbenchView, { global: { stubs: globalStubs } })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((nextResolve) => { resolve = nextResolve })
  return { promise, resolve }
}

describe('UiWorkbenchView', () => {
  it('loads only Web cases and connects the selected case to detail data', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(caseList).toHaveBeenCalledWith(expect.objectContaining({ project_id: 1, module_id: 7, case_type: 'web' }))
    expect((wrapper.vm as unknown as { webCases: unknown[] }).webCases).toHaveLength(1)
    expect((wrapper.vm as unknown as { selectedCaseId: number | null }).selectedCaseId).toBe(51)
    expect(caseGet).toHaveBeenCalledWith(51)
    expect((wrapper.vm as unknown as { assetCount: number }).assetCount).toBe(1)

    wrapper.unmount()
  })

  it('chooses a project environment before starting the selected Web case', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      runSelectedCase: () => Promise<void>
      confirmRun: () => Promise<void>
      runEnvId: number | null
    }
    await vm.runSelectedCase()
    expect(environmentList).toHaveBeenCalledWith(1)
    expect(caseRun).not.toHaveBeenCalled()

    vm.runEnvId = 9
    await vm.confirmRun()
    expect(caseRun).toHaveBeenCalledWith(51, { env_id: 9 })
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: 701 }, query: { project_id: '1' } })
    wrapper.unmount()
  })

  it('runs the saved Web case by ID even when the visible module excludes it', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    caseGet.mockImplementation(async id => ({ ...webCase, id, module_id: id === 88 ? 8 : 7, config: {} }))
    const vm = wrapper.vm as unknown as {
      handleCaseSaved: (id: number, keep: boolean, draft: undefined, project: number) => Promise<void>
      selectedCaseId: number
      confirmRun: () => Promise<void>
    }
    await vm.handleCaseSaved(88, false, undefined, 1)
    expect(caseGet).toHaveBeenCalledWith(88)
    expect(vm.selectedCaseId).toBe(51)
    await vm.confirmRun()
    expect(caseRun).toHaveBeenCalledWith(88, expect.any(Object))
    wrapper.unmount()
  })

  it('does not launch a filtered saved case that is not ready', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    caseGet.mockImplementation(async id => ({ ...webCase, id, is_ready_for_execution: id !== 88, config: {} }))
    const vm = wrapper.vm as unknown as {
      handleCaseSaved: (id: number, keep: boolean, draft: undefined, project: number) => Promise<void>
      runModalOpen: boolean
    }
    await vm.handleCaseSaved(88, false, undefined, 1)
    expect(vm.runModalOpen).toBe(false)
    expect(caseRun).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('keeps an unrelated local recording draft when saving a regular case', async () => {
    const draft = saveLocalRecordingDraft({
      kind: 'web', projectId: 1, updatedAt: 'local-draft',
      steps: [{ action: 'click', name: '录制步骤', params: { selector: '#submit' } }],
    })
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as { handleCaseSaved: (id: number) => void }
    vm.handleCaseSaved(51)
    await flushPromises()

    expect(loadLocalRecordingDraft(1, 'web')).toEqual(draft)
    wrapper.unmount()
  })

  it('turns a recording result into a new Web case draft', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      handleRecorded: (steps: WebRecordingStep[], assetIds: number[]) => void
      handleRecorderClose: () => void
      caseDrawerOpen: boolean
      initialCaseSteps: WebRecordingStep[]
    }
    const steps = [{ action: 'click', name: '点击登录', params: { selector: '#login' } }]
    vm.handleRecorded(steps, [12])
    vm.handleRecorderClose()

    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.initialCaseSteps).toEqual(steps)
    wrapper.unmount()
  })

  it('reacts to top-bar route.query.project_id switches and clears state when cleared without an in-page project selector', async () => {
    projectList.mockResolvedValue([
      { id: 1, name: '核心项目', current_user_role: 'owner' },
      { id: 2, name: '扩展项目', current_user_role: 'owner' },
    ])
    const wrapper = mountWorkbench()
    await flushPromises()
    const vm = wrapper.vm as unknown as {
      selectedProjectId: number | null
      webCases: unknown[]
      recentRuns: unknown[]
      elements: unknown[]
      pageObjects: unknown[]
      baselines: unknown[]
      workerStatus: unknown
    }

    expect(wrapper.find('.project-select-dropdown').exists()).toBe(false)

    moduleList.mockResolvedValueOnce([{ id: 17, name: '项目二模块', project_id: 2, parent_id: null, sort_order: 1, created_at: '', children: [] }])
    caseList.mockResolvedValueOnce([{ ...webCase, id: 88, project_id: 2, module_id: 17, name: '项目二用例' }])
    reactiveRouteQuery.project_id = '2'
    await flushPromises()

    expect(vm.selectedProjectId).toBe(2)
    expect(moduleList).toHaveBeenCalledWith(2, 'web')
    expect(caseList).toHaveBeenCalledWith(expect.objectContaining({ project_id: 2, module_id: undefined, case_type: 'web' }))

    reactiveRouteQuery.project_id = ''
    await flushPromises()

    expect(vm.selectedProjectId).toBeNull()
    expect(vm.webCases).toHaveLength(0)
    expect(vm.recentRuns).toHaveLength(0)
    expect(vm.elements).toHaveLength(0)
    expect(vm.pageObjects).toHaveLength(0)
    expect(vm.baselines).toHaveLength(0)
    expect(vm.workerStatus).toBeNull()
    expect(wrapper.find('.project-empty').exists()).toBe(true)
    wrapper.unmount()
  })

  it('does not let stale run history replace the latest module', async () => {
    const firstCases = deferred<typeof webCase[]>()
    const secondCases = deferred<typeof webCase[]>()
    const firstRuns = deferred<{ items: Array<Record<string, unknown>>; total: number; page: number; page_size: number }>()
    const secondRuns = deferred<{ items: Array<Record<string, unknown>>; total: number; page: number; page_size: number }>()
    caseList.mockReset()
    caseList
      .mockImplementationOnce(() => firstCases.promise)
      .mockImplementationOnce(() => secondCases.promise)
    runList.mockReset()
    runList
      .mockImplementationOnce(() => firstRuns.promise)
      .mockImplementationOnce(() => secondRuns.promise)
    caseGet.mockImplementation(async (caseId: number) => ({ ...webCase, id: caseId, config: { steps: [] } }))

    const wrapper = mountWorkbench()
    await flushPromises()
    firstCases.resolve([webCase])
    await flushPromises()
    expect(runList).toHaveBeenCalledTimes(1)

    const vm = wrapper.vm as unknown as {
      handleModuleSelect: (moduleId: number | null) => Promise<void>
      recentRuns: Array<{ id: number; case_id: number }>
      selectedCaseDetail: { id: number } | null
    }
    const latestLoad = vm.handleModuleSelect(8)
    await flushPromises()
    secondCases.resolve([{ ...webCase, id: 52, name: '最新页面用例' }])
    await flushPromises()
    secondRuns.resolve({
      items: [{ id: 2, case_id: 52, status: 'passed', created_at: '2026-08-24T10:00:00Z' }],
      total: 1,
      page: 1,
      page_size: 100,
    })
    await latestLoad
    firstRuns.resolve({
      items: [{ id: 1, case_id: 51, status: 'failed', created_at: '2026-08-24T09:00:00Z' }],
      total: 1,
      page: 1,
      page_size: 100,
    })
    await flushPromises()

    expect(vm.recentRuns).toEqual([{ id: 2, case_id: 52, status: 'passed', created_at: '2026-08-24T10:00:00Z' }])
    expect(vm.selectedCaseDetail?.id).toBe(52)
    wrapper.unmount()
  })

  it('hydrates recoverable Web draft and Trace/HAR links after reload and restores into case creation', async () => {
    const serverDraft: RecordingRecordItem = {
      id: 88,
      project_id: 1,
      owner_id: 1,
      kind: 'web',
      source: 'workbench',
      session_id: 'sess-88',
      title: 'Web 录制 · demo.local',
      status: 'draft',
      target_url: 'https://demo.local/login',
      browser: 'chromium',
      device_id: null,
      device_serial: null,
      case_id: null,
      steps: [
        { action: 'goto', name: '打开页面', params: { url: 'https://demo.local/login' } },
        { action: 'assert_url_contains', name: '断言登录页', params: { expected: '/login' } },
      ],
      asset_ids: [12],
      steps_count: 2,
      assertion_count: 1,
      artifacts: {
        trace: {
          kind: 'trace',
          filename: 'trace.zip',
          content_type: 'application/zip',
          size: 1024,
          object_name: 'traces/recordings/1/sess-88/trace.zip',
          url: 'https://minio.local/trace.zip?sig=1',
        },
        har: {
          kind: 'har',
          filename: 'network.har',
          content_type: 'application/json',
          size: 512,
          object_name: 'reports/recordings/1/sess-88/network.har',
          url: 'https://minio.local/network.har?sig=2',
        },
      },
      summary: {},
      created_at: '2026-11-13T08:00:00Z',
      updated_at: '2026-11-13T08:01:00Z',
    }
    recordingRecordList.mockResolvedValue([serverDraft])

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      webDraftCount: number
      recoverableDraftBanner: {
        id: number | null
        traceUrl: string | null
        harUrl: string | null
        stepsCount: number
      } | null
      restoreRecoverableDraft: () => void
      handleCaseSaved: () => void
      caseDrawerOpen: boolean
      initialCaseSteps: WebRecordingStep[]
      initialCaseAssetIds: number[]
      activeRecordingRecordId: number | null
    }

    expect(recordingRecordList).toHaveBeenCalledWith({ project_id: 1, kind: 'web', limit: 30 })
    expect(vm.webDraftCount).toBe(1)
    expect(vm.recoverableDraftBanner?.id).toBe(88)
    expect(vm.recoverableDraftBanner?.traceUrl).toBe('https://minio.local/trace.zip?sig=1')
    expect(vm.recoverableDraftBanner?.harUrl).toBe('https://minio.local/network.har?sig=2')

    vm.restoreRecoverableDraft()
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.initialCaseSteps).toHaveLength(2)
    expect(vm.initialCaseAssetIds).toEqual([12])
    expect(vm.activeRecordingRecordId).toBe(88)

    vm.handleCaseSaved()
    expect(vm.caseDrawerOpen).toBe(false)
    expect(vm.activeRecordingRecordId).toBeNull()
    wrapper.unmount()
  })

  it('falls back to localStorage draft when backend has no unsaved Web records', async () => {
    saveLocalRecordingDraft({
      kind: 'web',
      projectId: 1,
      title: '本地草稿',
      targetUrl: 'https://local.test/app?token=secret',
      steps: [{ action: 'click', name: '点击提交', params: { selector: '#submit' } }],
    })
    recordingRecordList.mockResolvedValue([])

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      webDraftCount: number
      recoverableDraftBanner: { title: string; stepsCount: number } | null
    }
    expect(vm.webDraftCount).toBe(1)
    expect(vm.recoverableDraftBanner?.stepsCount).toBe(1)
    wrapper.unmount()
  })

  it('uses source="assets" for baseline capture, drops unsafe artifact URLs, and avoids hijacking saved history on restore', async () => {
    localStorage.clear()
    recordingRecordList.mockResolvedValue([
      {
        id: 61,
        project_id: 1,
        kind: 'web',
        source: 'assets',
        session_id: 'baseline-1',
        title: '基线截图录制',
        status: 'stopped',
        target_url: 'https://example.test/home',
        browser: 'chromium',
        case_id: null,
        steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test/home' } }],
        steps_count: 1,
        assertion_count: 0,
        asset_ids: [],
        artifacts: {
          trace: {
            kind: 'trace',
            filename: 't.zip',
            content_type: 'application/zip',
            size: 10,
            url: 'javascript:alert(1)',
          },
        },
        summary: {},
        created_at: '',
        updated_at: '',
      },
      {
        id: 62,
        project_id: 1,
        kind: 'web',
        source: 'workbench',
        session_id: 'workbench-62',
        title: '工作台含不安全链接草稿',
        status: 'draft',
        target_url: 'https://example.test/login',
        browser: 'chromium',
        case_id: null,
        steps: [{ action: 'goto', name: '打开登录页', params: { url: 'https://example.test/login' } }],
        steps_count: 1,
        assertion_count: 0,
        asset_ids: [],
        artifacts: {
          trace: {
            kind: 'trace',
            filename: 't.zip',
            content_type: 'application/zip',
            size: 10,
            url: 'javascript:alert(1)',
          },
          har: {
            kind: 'har',
            filename: 'net.har',
            content_type: 'application/json',
            size: 20,
            url: 'https://minio.local/net.har',
          },
        },
        summary: {},
        created_at: '',
        updated_at: '',
      },
    ])

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      webDraftCount: number
      activeRecordingRecordId: number | null
      recoverableDraftBanner: { id: number; traceUrl: string | null; harUrl: string | null } | null
      openRecorder: (mode: 'case' | 'baseline') => void
    }
    expect(vm.webDraftCount).toBe(1)
    expect(vm.recoverableDraftBanner?.id).toBe(62)
    expect(vm.recoverableDraftBanner?.traceUrl).toBeNull()
    expect(vm.recoverableDraftBanner?.harUrl).toBe('https://minio.local/net.har')

    const baselineRecorder = wrapper.findComponent({ name: 'WebRecorderModal' })
    vm.openRecorder('baseline')
    await wrapper.vm.$nextTick()
    expect(baselineRecorder.attributes('source')).toBe('assets')

    baselineRecorder.vm.$emit('stopped', {
      id: 'baseline-sess-1',
      status: 'stopped',
      source: 'assets',
      start_url: 'https://example.test/home',
      browser: 'chromium',
      steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test/home' } }],
      asset_ids: [],
      recording_record_id: 99,
    })
    await flushPromises()
    expect(vm.activeRecordingRecordId).toBeNull()
    expect(localStorage.length).toBe(0)

    const historyDrawer = wrapper.findComponent({ name: 'RecordingHistoryDrawer' })
    expect(historyDrawer.vm.$attrs['can-modify'] ?? historyDrawer.vm.$attrs.canModify).toBe(true)
    historyDrawer.vm.$emit('restore', {
      id: 777,
      project_id: 1,
      kind: 'web',
      source: 'workbench',
      session_id: 'saved-777',
      title: '已保存历史录制',
      status: 'saved',
      target_url: 'https://example.test/done',
      browser: 'chromium',
      case_id: 45,
      steps: [{ action: 'goto', name: '打开目标页', params: { url: 'https://example.test/done' } }],
      steps_count: 1,
      assertion_count: 0,
      asset_ids: [],
      artifacts: {},
      summary: {},
      created_at: '',
      updated_at: '',
    })
    await flushPromises()
    expect(vm.activeRecordingRecordId).toBeNull()
    wrapper.unmount()
  })

  it('passes project_id to runApi.list and keeps drawer open when handleCaseSaved receives keepOpen=true', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    expect(runList).toHaveBeenCalledWith({ project_id: 1, case_type: 'web', module_id: 7, page: 1, page_size: 100 })
    const vm = wrapper.vm as unknown as {
      caseDrawerOpen: boolean
      handleCaseSaved: (id?: number, keepOpen?: boolean) => void
    }
    vm.caseDrawerOpen = true
    vm.handleCaseSaved(101, true)
    expect(vm.caseDrawerOpen).toBe(true)

    vm.handleCaseSaved(101, false)
    expect(vm.caseDrawerOpen).toBe(false)
    wrapper.unmount()
  })

  it('routes Web execution to desktop client when Chromium is available and switches to server when selected or unavailable', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'win-web-client-1',
      web_playwright_available: true,
    })
    caseRun.mockResolvedValue({ id: 901 })

    const wrapper = mountWorkbench()
    await flushPromises()

    await wrapper.find('[data-testid="web-execution-target-select"]').exists()
    const vm = wrapper.vm as unknown as {
      webExecutionTarget: 'auto' | 'server'
      runSelectedCase: () => Promise<void>
      confirmRun: () => Promise<void>
    }
    expect(vm.webExecutionTarget).toBe('auto')
    await vm.runSelectedCase()
    await vm.confirmRun()
    expect(caseRun).toHaveBeenLastCalledWith(51, {
      execution_target: 'auto',
      client_id: 'win-web-client-1',
    })

    // User manually switches back to server
    vm.webExecutionTarget = 'server'
    await vm.runSelectedCase()
    await vm.confirmRun()
    expect(caseRun).toHaveBeenLastCalledWith(51, {
      execution_target: 'server',
      client_id: 'win-web-client-1',
    })

    // If local Chromium becomes unavailable, auto-switches to server
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'win-web-client-1',
      web_playwright_available: false,
    })
    vm.webExecutionTarget = 'auto'
    await vm.runSelectedCase()
    await vm.confirmRun()
    expect(caseRun).toHaveBeenLastCalledWith(51, {
      execution_target: 'server',
      client_id: 'win-web-client-1',
    })

    resetClientInfoState()
    wrapper.unmount()
  })

  it('opens WebCaseDrawer directly after recording even when no module is selected and supports discarding draft', async () => {
    recordingRecordList.mockResolvedValue([
      {
        id: 88,
        project_id: 1,
        kind: 'web',
        source: 'workbench',
        session_id: 'sess-88',
        title: '待处理录制草稿',
        status: 'draft',
        target_url: 'https://example.test/home',
        browser: 'chromium',
        case_id: null,
        steps: [{ action: 'goto', name: '打开首页', params: { url: 'https://example.test/home' } }],
        steps_count: 1,
        assertion_count: 0,
        asset_ids: [],
        artifacts: {},
        summary: {},
        created_at: '',
        updated_at: '',
      },
    ])
    recordingRecordDelete.mockResolvedValue({})

    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedModuleId: number | null
      caseDrawerOpen: boolean
      caseDrawerModuleId: number | null
      recoverableDraftBanner: { id: number | null; moduleId: number | null } | null
      openCreateCase: () => void
      handleRecorded: (steps: WebRecordingStep[], assetIds: number[], recordingRecordId?: number | null, browser?: string) => void
      handleRecorderClose: () => void
      handleCaseDrawerClose: () => void
      discardRecoverableDraft: () => Promise<void>
    }

    // Creating a new case directly from "All Cases" resolves a valid default module without mutating the filter
    vm.selectedModuleId = null
    vm.openCreateCase()
    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.caseDrawerModuleId).toBe(7)
    expect(vm.selectedModuleId).toBeNull()
    vm.handleCaseDrawerClose()
    expect(vm.caseDrawerOpen).toBe(false)

    vm.handleRecorded(
      [{ action: 'goto', name: '访问首页', params: { url: 'https://example.test' } }],
      [],
      88,
      'chromium',
    )
    vm.handleRecorderClose()

    expect(vm.caseDrawerOpen).toBe(true)
    expect(vm.caseDrawerModuleId).toBe(7)
    expect(vm.selectedModuleId).toBeNull()

    // Closing the drawer after saving a new moduleId in localStorage must refresh the banner's moduleId
    saveLocalRecordingDraft({
      kind: 'web',
      projectId: 1,
      moduleId: 7,
      recordId: 88,
      steps: [{ action: 'goto', name: '访问首页', params: { url: 'https://example.test' } }],
    })
    vm.handleCaseDrawerClose()
    expect(vm.recoverableDraftBanner?.moduleId).toBe(7)

    // Failed backend delete must abort discard and preserve local draft
    recordingRecordDelete.mockRejectedValueOnce(new Error('network down'))
    await vm.discardRecoverableDraft()
    expect(recordingRecordDelete).toHaveBeenCalledWith(88)
    expect(vm.recoverableDraftBanner?.id).toBe(88)
    expect(loadLocalRecordingDraft(1, 'web')).not.toBeNull()

    // Successful delete removes both server draft and local draft
    recordingRecordDelete.mockResolvedValueOnce({})
    await vm.discardRecoverableDraft()
    expect(vm.recoverableDraftBanner).toBeNull()
    expect(loadLocalRecordingDraft(1, 'web')).toBeNull()
    wrapper.unmount()
  })

  it('toggles collapse/expand on the right observation rail and preserves module rail and asset links', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const grid = wrapper.get('.studio-grid')
    const toggleBtn = wrapper.get('[data-test="toggle-observe-rail"]')
    expect(grid.classes()).not.toContain('is-observe-collapsed')
    expect(toggleBtn.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('.observe-metric-row').exists()).toBe(true)
    expect(wrapper.find('.module-rail .asset-links').exists()).toBe(true)

    await toggleBtn.trigger('click')
    expect(grid.classes()).toContain('is-observe-collapsed')
    expect(wrapper.get('.observe-rail').classes()).toContain('is-collapsed')
    expect(toggleBtn.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('.observe-metric-row').exists()).toBe(false)
    expect(wrapper.find('.observe-collapsed-summary').exists()).toBe(true)
    expect(wrapper.find('.module-rail .asset-links').exists()).toBe(true)
    expect(localStorage.getItem('atp:ui-workbench:observe-rail-collapsed:v1')).toBe('true')

    await toggleBtn.trigger('click')
    expect(grid.classes()).not.toContain('is-observe-collapsed')
    expect(toggleBtn.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('.observe-metric-row').exists()).toBe(true)
    expect(localStorage.getItem('atp:ui-workbench:observe-rail-collapsed:v1')).toBe('false')
    wrapper.unmount()
  })

  it('allows resetting case search when filtered cases are empty', async () => {
    const wrapper = mountWorkbench()
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      keyword: string
      searchCases: () => void
    }
    caseList.mockResolvedValueOnce([])
    vm.keyword = 'missing-case'
    vm.searchCases()
    await flushPromises()

    const resetBtn = wrapper.get('[data-test="clear-case-search-btn"]')
    caseList.mockResolvedValueOnce([webCase])
    await resetBtn.trigger('click')
    await flushPromises()

    expect(vm.keyword).toBe('')
    expect(wrapper.find('.case-list').exists()).toBe(true)
    wrapper.unmount()
  })
})
