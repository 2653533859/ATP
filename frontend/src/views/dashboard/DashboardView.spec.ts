import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetClientInfoState, setClientInfoState } from '@/composables/useClientApp'
import { dashboardDateKey } from '@/utils/dashboardView'
import DashboardView from './DashboardView.vue'

const {
  caseList,
  dashboardAlertEvents,
  projectList,
  routeQuery,
  routerPush,
  routerReplace,
  runList,
  statisticsOverview,
  statisticsPassRateTrend,
  storageAlert,
  themeMode,
  toolboxOverview,
  userRole,
  userSettingGet,
  userSettingUpdate,
} = vi.hoisted(() => ({
  caseList: vi.fn(),
  dashboardAlertEvents: vi.fn(),
  projectList: vi.fn(),
  routeQuery: { value: {} as Record<string, string> },
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  runList: vi.fn(),
  statisticsOverview: vi.fn(),
  statisticsPassRateTrend: vi.fn(),
  storageAlert: vi.fn(),
  themeMode: { value: 'light' as 'light' | 'dark' },
  toolboxOverview: vi.fn(),
  userRole: { value: 'admin' as string },
  userSettingGet: vi.fn(),
  userSettingUpdate: vi.fn(),
}))

const reactiveRouteQuery = ref<Record<string, string>>({})
Object.defineProperty(routeQuery, 'value', {
  configurable: true,
  get: () => reactiveRouteQuery.value,
  set: (next: Record<string, string>) => {
    reactiveRouteQuery.value = next
  },
})

vi.mock('vue-router', () => ({
  useRoute: () => ({
    get query() {
      return reactiveRouteQuery.value
    },
  }),
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }) }))
// 该视图只读取当前用户角色来决定是否展示服务状态卡，按本文件既有风格直接替掉 store，
// 而不是为一个字段引入 Pinia。
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: userRole.value } }) }))
vi.mock('@/stores/theme', async () => {
  const { ref } = await import('vue')
  const modeRef = ref<'light' | 'dark'>(themeMode.value)
  return {
    useThemeStore: () => ({
      get mode() {
        return modeRef.value
      },
      setMode: (next: 'light' | 'dark') => {
        modeRef.value = next
        themeMode.value = next
      },
    }),
    __setMockThemeMode: (next: 'light' | 'dark') => {
      modeRef.value = next
      themeMode.value = next
    },
  }
})
vi.mock('vue-echarts', () => ({ default: defineComponent({ name: 'VChart', setup: () => () => h('div', { 'data-test': 'chart' }) }) }))
vi.mock('vuedraggable', () => ({ default: defineComponent({ name: 'Draggable', setup: (_p, { slots }) => () => h('div', slots.default?.({ element: { key: 'pass_rate_trend', visible: true }, index: 0 })) }) }))
vi.mock('@/components/dashboard/LazyChartCard.vue', () => ({
  default: defineComponent({ name: 'LazyChartCard', emits: ['visible'], setup: (_p, { slots, emit }) => () => h('section', { 'data-test': 'lazy-card', onClick: () => emit('visible') }, slots.default?.()) }),
}))
vi.mock('@/utils/chartTheme', async () => {
  const { computed } = await import('vue')
  const themeMod = await import('@/stores/theme')
  return {
    useChartTheme: () => {
      const store = themeMod.useThemeStore()
      return { chartTheme: computed(() => (store.mode === 'dark' ? 'atp-dark' : 'atp-light')) }
    },
  }
})
vi.mock('@/api', () => ({
  caseApi: { list: caseList },
  dashboardAlertApi: { listEvents: dashboardAlertEvents },
  projectApi: { list: projectList },
  runApi: { list: runList },
  statisticsApi: {
    overview: statisticsOverview,
    passRateTrend: statisticsPassRateTrend,
    durationTrend: vi.fn().mockResolvedValue([]),
    failureTop: vi.fn().mockResolvedValue([]),
    executorTop: vi.fn().mockResolvedValue([]),
    triggerTypeStats: vi.fn().mockResolvedValue([]),
    planTrend: vi.fn().mockResolvedValue([]),
    suiteTrend: vi.fn().mockResolvedValue([]),
    caseTypeDistribution: vi.fn().mockResolvedValue([]),
    exportCsv: vi.fn(),
  },
  storageApi: { getAlert: storageAlert },
  remoteToolboxApi: { overview: toolboxOverview },
  userSettingsApi: { get: userSettingGet, update: userSettingUpdate },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

function mountDashboard() {
  return mount(DashboardView, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: defineComponent({ name: 'AButton', emits: ['click'], setup: (_p, { slots, emit }) => () => h('button', { onClick: () => emit('click') }, slots.default?.()) }),
        ACard: passthrough('ACard'),
        ACheckbox: passthrough('ACheckbox'),
        ACol: passthrough('ACol'),
        ADropdown: passthrough('ADropdown'),
        AEmpty: passthrough('AEmpty'),
        AMenu: passthrough('AMenu'),
        AMenuItem: passthrough('AMenuItem'),
        AModal: passthrough('AModal'),
        ARow: passthrough('ARow'),
        ASegmented: passthrough('ASegmented'),
        ASelect: passthrough('ASelect'),
        ASkeleton: passthrough('ASkeleton'),
        ASpace: passthrough('ASpace'),
        ASpin: passthrough('ASpin'),
        ATag: passthrough('ATag'),
        AlertOutlined: true,
        ArrowRightOutlined: true,
        CheckCircleOutlined: true,
        ClockCircleOutlined: true,
        DashboardOutlined: true,
        DownloadOutlined: true,
        ExclamationCircleOutlined: true,
        FileSearchOutlined: true,
        PlayCircleOutlined: true,
        ProfileOutlined: true,
        RightOutlined: true,
        SettingOutlined: true,
        ThunderboltOutlined: true,
      },
    },
  })
}

enableAutoUnmount(afterEach)

beforeEach(async () => {
  vi.clearAllMocks()
  localStorage.clear()
  routeQuery.value = {}
  userRole.value = 'admin'
  const themeMod = (await import('@/stores/theme')) as unknown as { __setMockThemeMode?: (m: 'light' | 'dark') => void }
  themeMod.__setMockThemeMode?.('light')
  projectList.mockResolvedValue([{ id: 10, name: 'Core' }])
  statisticsOverview.mockResolvedValue({ total_cases: 4, pending_reviews: 12, total_runs: 8, pass_rate: 75, recent_runs_7d: 3 })
  statisticsPassRateTrend.mockResolvedValue([{ date: '2026-07-11', total: 5, passed: 4, rate: 80 }])
  storageAlert.mockResolvedValue({ alert: null })
  dashboardAlertEvents.mockResolvedValue([])
  caseList.mockResolvedValue([{ id: 1 }])
  runList.mockResolvedValue({ items: [{ id: 99, case_id: 1, status: 'failed', created_at: '2026-07-11T01:00:00Z', duration_ms: 123 }] })
  userSettingGet.mockResolvedValue(null)
  userSettingUpdate.mockResolvedValue({})
  toolboxOverview.mockResolvedValue({
    status: 'ok',
    checked_at: '2026-07-11T01:00:00Z',
    checks: [
      { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1, resources: [] },
      { key: 'redis', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1, resources: [] },
    ],
  })
})

describe('DashboardView mount', () => {
  it('loads first-screen metrics and workbench data', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(statisticsOverview).toHaveBeenCalledWith({ project_id: undefined, days: 30 })
    expect(statisticsPassRateTrend).toHaveBeenCalled()
    expect(runList).toHaveBeenCalledWith({ page: 1, page_size: 5 })
    expect(wrapper.text()).toContain('8')
    expect(wrapper.text()).toContain('75.0')
  })

  it('scopes pending review counts, overview and recent runs to the same project and type', async () => {
    const wrapper = mountDashboard()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.dashboardScope = 'project'
    vm.projectId = 10
    vm.caseType = 'web'
    await flushPromises()
    expect(statisticsOverview).toHaveBeenLastCalledWith({ project_id: 10, case_type: 'web', days: 30 })
    expect(runList).toHaveBeenLastCalledWith({ project_id: 10, case_type: 'web', page: 1, page_size: 5 })
    expect(caseList).not.toHaveBeenCalled()
    expect(vm.workbench.pendingReviews).toBe(12)
  })

  it('opens the matching run from a table row, including zero-duration runs', async () => {
    runList.mockResolvedValue({ items: [
      { id: 101, case_id: 23, case_name: 'Check inventory', status: 'passed', duration_ms: 0 },
      { id: 102, case_id: 24, status: 'cancelled', duration_ms: null },
    ] })
    const wrapper = mountDashboard()
    await flushPromises()

    const rows = wrapper.findAll('.runs-table tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0].find('.run-link').text()).toBe('Check inventory')
    expect(rows[0].find('.run-duration').text()).toBe('0 ms')
    expect(rows[1].find('.run-link').text()).toBe('#24')
    expect(rows[1].find('.run-status').text()).toBe('cancelled')
    await rows[1].find('button').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: 102 } })
  })

  it('shares the daily trend with the counters, including after the chart becomes visible and refreshes', async () => {
    const today = dashboardDateKey()
    statisticsPassRateTrend.mockResolvedValue([{ date: today, total: 5, passed: 3, rate: 60 }])
    const wrapper = mountDashboard()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(1)
    expect(vm.workbench).toMatchObject({ todayRuns: 5, todayFailed: 2 })
    vm.onChartVisible('passRate')
    await flushPromises()
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(1)
    statisticsPassRateTrend.mockResolvedValue([{ date: today, total: 8, passed: 8, rate: 100 }])
    await vm.refreshDashboard()
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(2)
    expect(vm.workbench).toMatchObject({ todayRuns: 8, todayFailed: 0 })
    wrapper.unmount()
  })

  it('keeps the daily counters independent of a weekly chart and keeps the same filters', async () => {
    routeQuery.value = { days: '180', scope: 'project', project_id: '10', case_type: 'web' }
    statisticsPassRateTrend.mockImplementation(async ({ aggregate }) => [
      { date: dashboardDateKey(), total: aggregate === 'weekly' ? 30 : 4, passed: 3, rate: 75 },
    ])
    const wrapper = mountDashboard()
    await flushPromises()
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(2)
    expect(statisticsPassRateTrend).toHaveBeenCalledWith({ days: 1, project_id: 10, case_type: 'web', aggregate: 'daily' })
    expect((wrapper.vm as any).workbench).toMatchObject({ todayRuns: 4, todayFailed: 1 })
    wrapper.unmount()
  })

  it('distinguishes a zero pass rate from unavailable data', async () => {
    statisticsOverview.mockResolvedValue({ total_cases: 5, pending_reviews: 0, total_runs: 4, pass_rate: 0, recent_runs_7d: 4 })
    const wrapper = mountDashboard()
    await flushPromises()
    expect(wrapper.findAll('.workbench-card-value')[3].text()).toBe('0.0%')

    statisticsOverview.mockRejectedValue(new Error('offline'))
    const unavailable = mountDashboard()
    await flushPromises()
    expect(unavailable.findAll('.workbench-card-value')[3].text()).toBe('—')
    expect(unavailable.find('.workbench-verdict-warning').exists()).toBe(true)
  })

  it('navigates to runs from the workbench card', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    await wrapper.findAll('button').find((button) => button.text().includes('dashboard.workbench.open_runs'))!.trigger('click')

    expect(routerPush).toHaveBeenCalledWith({ name: 'runs' })
  })

  it('exposes iOS in the case type filter when iOS cases are supported', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.caseTypeOptions).toEqual(expect.arrayContaining([
      expect.objectContaining({ value: 'ios', label: 'dashboard.case_types.ios' }),
    ]))
  })
})

describe('DashboardView workbench verdict', () => {
  it('rolls today and the chart over at Beijing midnight while the dashboard stays open', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.setSystemTime(new Date('2026-12-27T15:59:59.900Z'))
    statisticsPassRateTrend.mockResolvedValue([
      { date: '2026-12-27', total: 25, passed: 25, rate: 100 },
      { date: '2026-12-28', total: 44, passed: 43, rate: 97.73 },
    ])
    const wrapper = mountDashboard()
    try {
      await flushPromises()
      const vm = wrapper.vm as any
      expect(vm.workbench).toMatchObject({ todayRuns: 25, todayFailed: 0 })
      await vi.advanceTimersByTimeAsync(100)
      await flushPromises()
      expect(vm.workbench).toMatchObject({ todayRuns: 44, todayFailed: 1 })
      expect(vm.passRateOption.xAxis.data.at(-1)).toBe('2026-12-28')
      expect(vm.workbenchVerdict.tone).toBe('error')
      wrapper.unmount()
      const calls = statisticsPassRateTrend.mock.calls.length
      await vi.advanceTimersByTimeAsync(86400000)
      expect(statisticsPassRateTrend).toHaveBeenCalledTimes(calls)
    } finally {
      if (wrapper.exists()) wrapper.unmount()
      vi.useRealTimers()
    }
  })

  it('reports a healthy platform when nothing needs attention', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    expect((wrapper.vm as any).workbenchVerdict).toEqual({ tone: 'ok', text: 'dashboard.workbench.verdict_ok' })
  })

  it("leads with today's failures instead of the healthy verdict", async () => {
    const today = dashboardDateKey()
    statisticsPassRateTrend.mockResolvedValue([{ date: today, total: 5, passed: 3, rate: 60 }])

    const wrapper = mountDashboard()
    await flushPromises()

    expect((wrapper.vm as any).workbenchVerdict).toEqual({
      tone: 'error',
      text: 'dashboard.workbench.verdict_failed',
    })
  })

  it('does not claim the platform is healthy when workbench data fails to load', async () => {
    // 最近执行不可用时，即使今日没有失败也不能给出正常结论。
    statisticsPassRateTrend.mockResolvedValue([])
    runList.mockRejectedValue(new Error('boom'))

    const wrapper = mountDashboard()
    await flushPromises()

    expect((wrapper.vm as any).workbenchVerdict).toEqual({
      tone: 'warning',
      text: 'dashboard.workbench.verdict_unavailable',
    })
  })

  it('keeps confirmed failures visible when the recent runs request fails', async () => {
    statisticsPassRateTrend.mockResolvedValue([{ date: dashboardDateKey(), total: 44, passed: 43, rate: 97.73 }])
    runList.mockRejectedValueOnce(new Error('runs unavailable'))
    const wrapper = mountDashboard()
    await flushPromises()
    expect(wrapper.findAll('.workbench-card-value').slice(0, 2).map(item => item.text())).toEqual(['44', '1'])
    expect(wrapper.find('.workbench-verdict').text()).toBe('dashboard.workbench.verdict_failed')
    expect(wrapper.find('.runs-table').exists()).toBe(false)
  })

  it('retains recent runs and shows unavailable counters when the shared daily trend fails', async () => {
    statisticsPassRateTrend.mockRejectedValueOnce(new Error('trend unavailable'))
    const wrapper = mountDashboard()
    await flushPromises()
    expect(wrapper.findAll('.workbench-card-value').slice(0, 2).map(item => item.text())).toEqual(['—', '—'])
    expect(wrapper.find('.workbench-verdict').text()).toBe('dashboard.workbench.verdict_unavailable')
    expect(wrapper.find('.runs-table').text()).toContain('99')
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(1)
  })

  it('shows counts before slow runs and alerts arrive, without a premature verdict', async () => {
    routeQuery.value = { scope: 'project', project_id: '10' }
    statisticsPassRateTrend.mockResolvedValue([{ date: dashboardDateKey(), total: 7, passed: 7, rate: 100 }])
    let finishAlerts!: (value: unknown[]) => void
    let finishRuns!: (value: { items: unknown[] }) => void
    dashboardAlertEvents.mockImplementationOnce(() => new Promise(resolve => { finishAlerts = resolve }))
    runList.mockImplementationOnce(() => new Promise(resolve => { finishRuns = resolve }))
    const wrapper = mountDashboard()
    await flushPromises()
    expect(wrapper.findAll('.workbench-card-value').map(item => item.text())).toEqual(['7', '0', '12', '75.0%'])
    expect(wrapper.find('.workbench-verdict').exists()).toBe(false)
    finishRuns({ items: [] })
    await flushPromises()
    expect(wrapper.find('.workbench-verdict').exists()).toBe(false)
    finishAlerts([])
    await flushPromises()
    expect(wrapper.find('.workbench-verdict').text()).toBe('dashboard.workbench.verdict_ok')
  })

  it('ignores late results and clears the previous alerts as soon as the project changes', async () => {
    routeQuery.value = { scope: 'project', project_id: '10' }
    projectList.mockResolvedValue([{ id: 10, name: 'Core' }, { id: 20, name: 'Next' }])
    dashboardAlertEvents.mockResolvedValueOnce([{ id: 17 }])
    let finishTrend!: (value: unknown[]) => void
    statisticsPassRateTrend.mockImplementationOnce(() => new Promise(resolve => { finishTrend = resolve }))
    const wrapper = mountDashboard()
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.dashboardAlertEvents).toHaveLength(1)
    let finishAlerts!: (value: unknown[]) => void
    dashboardAlertEvents.mockImplementationOnce(() => new Promise(resolve => { finishAlerts = resolve }))
    statisticsPassRateTrend.mockResolvedValue([{ date: dashboardDateKey(), total: 4, passed: 4, rate: 100 }])
    routeQuery.value = { scope: 'project', project_id: '20' }
    await flushPromises()
    expect(vm.dashboardAlertEvents).toEqual([])
    finishAlerts([])
    await flushPromises()
    finishTrend([{ date: dashboardDateKey(), total: 20, passed: 1, rate: 5 }])
    await flushPromises()
    expect(vm.workbench).toMatchObject({ todayRuns: 4, todayFailed: 0 })
    expect(vm.workbenchVerdict.tone).toBe('ok')
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(2)
  })
})

describe('DashboardView service status', () => {
  describe('desktop registration', () => {
    const missing = (key: string) => ({ key, category: 'execution', status: 'warning', code: 'no_worker', resources: [] })
    const waiting = { status: 'degraded', checks: [missing('android_worker'), missing('adb')] }
    const ready = { status: 'ok', checks: waiting.checks.map(check => ({ ...check, status: 'ok', code: 'online' })) }
    const local = { is_client: true, connected: true, adb_available: true, last_sync_at: null }
    const probe = vi.fn()
    let wrapper: ReturnType<typeof mountDashboard>

    beforeEach(() => {
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      setClientInfoState(local)
      probe.mockReset().mockResolvedValue({ ok: true, json: async () => local })
      vi.stubGlobal('fetch', probe)
      toolboxOverview.mockResolvedValue(waiting)
    })

    afterEach(() => {
      if (wrapper?.exists()) wrapper.unmount()
      resetClientInfoState()
      vi.unstubAllGlobals()
      vi.useRealTimers()
    })

    it('keeps the first heartbeat pending and refreshes the overview in place after registration', async () => {
      wrapper = mountDashboard()
      await flushPromises()
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_syncing')
      expect(wrapper.text()).not.toContain('dashboard.workbench.verdict_services')
      expect(wrapper.text()).not.toContain('remote_toolbox.status.warning')
      await vi.advanceTimersByTimeAsync(13000)
      expect(toolboxOverview).toHaveBeenCalledTimes(1)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_syncing')

      probe.mockResolvedValue({ ok: true, json: async () => ({ ...local, last_sync_at: '2026-12-25T09:31:32Z' }) })
      toolboxOverview.mockResolvedValue(ready)
      await vi.advanceTimersByTimeAsync(3000)
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_ok')
      expect(wrapper.findAll('.service-state-ok')).toHaveLength(2)
      const probes = probe.mock.calls.length
      await vi.advanceTimersByTimeAsync(60000)
      expect(probe).toHaveBeenCalledTimes(probes)
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
    })

    it('keeps unrelated failures visible during startup and never invents a successful check', async () => {
      toolboxOverview.mockResolvedValue({
        status: 'error',
        checks: [...waiting.checks, { key: 'redis', status: 'error', code: 'unreachable' }],
      })
      wrapper = mountDashboard()
      await flushPromises()
      expect(wrapper.find('.service-state-error').exists()).toBe(true)
      expect((wrapper.vm as any).degradedServiceCount).toBe(1)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_services')
      await vi.advanceTimersByTimeAsync(31000)
      expect(wrapper.findAll('.service-state-warning')).toHaveLength(2)
      expect((wrapper.vm as any).degradedServiceCount).toBe(3)
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
    })

    it('uses a neutral verdict while the initial service check is still in flight', async () => {
      toolboxOverview.mockImplementationOnce(() => new Promise(() => {}))
      wrapper = mountDashboard()
      await flushPromises()
      expect(wrapper.find('.workbench-verdict').text()).toBe('dashboard.workbench.verdict_checking')
      expect(wrapper.find('.workbench-verdict-warning').exists()).toBe(false)
    })

    it('shows the last server warning at the deadline even if confirmation is still in flight', async () => {
      wrapper = mountDashboard()
      await flushPromises()
      toolboxOverview.mockImplementationOnce(() => new Promise(() => {}))
      probe.mockResolvedValue({ ok: true, json: async () => ({ ...local, last_sync_at: '2026-12-25T09:31:32Z' }) })
      await vi.advanceTimersByTimeAsync(3000)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_syncing')
      await vi.advanceTimersByTimeAsync(27000)
      expect(wrapper.findAll('.service-state-warning')).toHaveLength(2)
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
    })

    it('keeps a persistent server warning after the local heartbeat succeeds', async () => {
      probe.mockResolvedValue({ ok: true, json: async () => ({ ...local, last_sync_at: '2026-12-25T09:31:32Z' }) })
      wrapper = mountDashboard()
      await flushPromises()
      await vi.advanceTimersByTimeAsync(3000)
      expect(wrapper.findAll('.service-state-warning')).toHaveLength(2)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_services')
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
    })

    it('stops waiting on a sync error and reports an unavailable confirmation without prototype data', async () => {
      vi.stubEnv('VITE_ENABLE_PROTOTYPE_DATA', 'true')
      try {
        wrapper = mountDashboard()
        await flushPromises()
        probe.mockResolvedValue({ ok: true, json: async () => ({ ...local, last_error: 'offline' }) })
        toolboxOverview.mockRejectedValueOnce(new Error('offline'))
        await vi.advanceTimersByTimeAsync(3000)
        expect(wrapper.text()).toContain('dashboard.workbench.verdict_unavailable')
        expect(wrapper.find('.service-state-ok').exists()).toBe(false)
        expect(toolboxOverview).toHaveBeenCalledTimes(2)
      } finally {
        vi.unstubAllEnvs()
      }
    })

    it.each([
      ['android_worker', 'registry_unreachable'],
      ['adb', 'adb_capability_missing'],
      ['web_worker', 'no_worker'],
    ])('does not delay a %s check with code %s', async (key, code) => {
      toolboxOverview.mockResolvedValue({ status: 'degraded', checks: [{ ...missing(key), code }] })
      wrapper = mountDashboard()
      await flushPromises()
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_services')
      await vi.advanceTimersByTimeAsync(31000)
      expect(probe).not.toHaveBeenCalled()
      expect(toolboxOverview).toHaveBeenCalledOnce()
    })

    it('leaves a failed probe on the real warning after a bounded wait', async () => {
      probe.mockImplementation(() => new Promise(() => {}))
      wrapper = mountDashboard()
      await flushPromises()
      await vi.advanceTimersByTimeAsync(31000)
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_services')
      expect(toolboxOverview).toHaveBeenCalledTimes(2)
      expect(probe).toHaveBeenCalledTimes(1)
    })

    it('stops waiting on unmount even if a local probe completes later', async () => {
      let release!: (value: unknown) => void
      probe.mockImplementation(() => new Promise(resolve => { release = resolve }))
      wrapper = mountDashboard()
      await flushPromises()
      await vi.advanceTimersByTimeAsync(3000)
      expect(probe).toHaveBeenCalledOnce()
      wrapper.unmount()
      release({ ok: true, json: async () => ({ ...local, last_sync_at: '2026-12-25T09:31:32Z' }) })
      await vi.advanceTimersByTimeAsync(60000)
      expect(toolboxOverview).toHaveBeenCalledOnce()
      expect(probe).toHaveBeenCalledOnce()
    })

    it.each([
      ['browser', null],
      ['disconnected client', { ...local, connected: false, last_error: 'offline' }],
      ['already registered client', { ...local, last_sync_at: '2026-12-25T09:31:32Z' }],
    ] as const)('does not delay a real no-worker warning for a %s', async (_, info) => {
      setClientInfoState(info)
      wrapper = mountDashboard()
      await flushPromises()
      expect(wrapper.text()).toContain('dashboard.workbench.verdict_services')
      await vi.advanceTimersByTimeAsync(31000)
      expect(toolboxOverview).toHaveBeenCalledOnce()
      expect(probe).not.toHaveBeenCalled()
    })
  })

  it.each([[toolboxOverview], [dashboardAlertEvents], [statisticsOverview]])('does not infer health from an unavailable source', async (request) => {
    request.mockRejectedValue(new Error('offline'))
    const wrapper = mountDashboard()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.dashboardScope = 'project'
    vm.projectId = 10
    await flushPromises()
    expect(vm.workbenchVerdict.text).toBe('dashboard.workbench.verdict_unavailable')
  })

  it('sorts unhealthy services first and keeps every check visible', async () => {
    toolboxOverview.mockResolvedValue({
      status: 'degraded',
      checked_at: '2026-07-11T01:00:00Z',
      checks: [
        { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1, resources: [] },
        { key: 'adb', category: 'execution', status: 'error', code: 'unreachable', latency_ms: 2, resources: [] },
        { key: 'redis', category: 'infrastructure', status: 'warning', code: 'timeout', latency_ms: 3, resources: [] },
      ],
    })

    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.serviceChecks.map((check: { key: string }) => check.key)).toEqual(['adb', 'redis', 'postgres'])
    expect(vm.degradedServiceCount).toBe(2)
    expect(wrapper.text()).toContain('dashboard.workbench.services_title')
  })

  it('degrades the verdict when services are not ready but nothing has failed', async () => {
    toolboxOverview.mockResolvedValue({
      status: 'degraded',
      checked_at: '2026-07-11T01:00:00Z',
      checks: [
        { key: 'adb', category: 'execution', status: 'warning', code: 'adb_capability_missing', latency_ms: 1, resources: [] },
      ],
    })

    const wrapper = mountDashboard()
    await flushPromises()

    expect((wrapper.vm as any).workbenchVerdict).toEqual({
      tone: 'warning',
      text: 'dashboard.workbench.verdict_services',
    })
  })

  it('keeps the card empty instead of raising when the toolbox endpoint fails', async () => {
    toolboxOverview.mockRejectedValue(new Error('403'))

    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.serviceChecks).toEqual([])
    expect(vm.serviceOverviewStatus).toBeNull()
    expect(wrapper.text()).toContain('dashboard.workbench.services_unavailable')
  })

  it('hides the card from roles without remote toolbox access', async () => {
    // /remote-toolbox/overview 是 require_engineer，tester 会拿到 403，不该发这个请求。
    userRole.value = 'tester'

    const wrapper = mountDashboard()
    await flushPromises()

    expect(toolboxOverview).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('dashboard.workbench.services_title')
  })

  it('does not echo a PUT update when loading saved remote dashboard layout on mount', async () => {
    userSettingGet.mockResolvedValue({
      key: 'dashboard.layout',
      value: {
        items: [{ key: 'pass_rate_trend', visible: true, span: 12 }],
        version: 1,
      },
    })

    mountDashboard()
    await flushPromises()

    expect(userSettingUpdate).not.toHaveBeenCalled()
  })
})

describe('DashboardView W01 improvements', () => {
  it('labels the selected time period on the pass rate card and chart title', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    expect(wrapper.find('[data-testid="pass-rate-period"]').text()).toBe('dashboard.last_30_days')
    const vm = wrapper.vm as any
    expect(vm.chartDefinitions.pass_rate_trend.title).toContain('dashboard.last_30_days')

    vm.days = 7
    await flushPromises()
    expect(wrapper.find('[data-testid="pass-rate-period"]').text()).toBe('dashboard.last_7_days')
    expect(vm.chartDefinitions.pass_rate_trend.title).toContain('dashboard.last_7_days')
  })

  it('prefers case_name over case_code and falls back to case_code then case_id', async () => {
    runList.mockResolvedValue({
      items: [
        { id: 201, case_id: 11, case_name: 'Login Smoke', case_code: 'API-011', status: 'passed', duration_ms: 120 },
        { id: 202, case_id: 12, case_code: 'API-012', status: 'failed', duration_ms: 240 },
        { id: 203, case_id: 13, status: 'passed', duration_ms: 80 },
      ],
    })
    const wrapper = mountDashboard()
    await flushPromises()

    const links = wrapper.findAll('.runs-table tbody .run-link').map((node) => node.text())
    expect(links).toEqual(['Login Smoke', 'API-012', '#13'])
  })

  it('maps zero-run dates to null instead of 0% pass rate while preserving real 0% failures', async () => {
    const today = dashboardDateKey()
    const yesterday = dashboardDateKey(Date.now() - 86400000)
    statisticsPassRateTrend.mockResolvedValue([
      { date: yesterday, total: 0, passed: 0, rate: 0 },
      { date: today, total: 3, passed: 0, rate: 0 },
    ])

    const wrapper = mountDashboard()
    await flushPromises()
    const vm = wrapper.vm as any
    const option = vm.passRateOption
    const lineSeries = option.series[0]
    const barSeries = option.series[1]
    const yIdx = option.xAxis.data.indexOf(yesterday)
    const tIdx = option.xAxis.data.indexOf(today)

    expect(lineSeries.connectNulls).toBe(false)
    expect(lineSeries.data[yIdx]).toBeNull()
    expect(barSeries.data[yIdx]).toBe(0)
    expect(lineSeries.data[tIdx]).toBe(0)
    expect(barSeries.data[tIdx]).toBe(3)
    // Gap-filled dates with zero runs must also map to null
    expect(lineSeries.data.filter((val: number | null) => val === null).length).toBeGreaterThan(1)
  })

  it('opens run detail on Enter/Space on table rows and preserves filters across navigation', async () => {
    routeQuery.value = { days: '7', case_type: 'web', scope: 'project', project_id: '10', aggregate: 'weekly' }
    runList.mockResolvedValue({
      items: [
        { id: 301, case_id: 31, case_name: 'Checkout flow', status: 'passed', duration_ms: 450 },
        { id: 302, case_id: 32, case_code: 'WEB-032', status: 'failed', duration_ms: 880 },
      ],
    })
    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    expect(vm.days).toBe(7)
    expect(vm.caseType).toBe('web')
    expect(vm.dashboardScope).toBe('project')
    expect(vm.projectId).toBe(10)
    expect(vm.aggregate).toBe('weekly')
    expect(statisticsOverview).toHaveBeenCalledWith({ project_id: 10, days: 7, case_type: 'web' })

    const rows = wrapper.findAll('.runs-table tbody tr')
    await rows[0].trigger('keydown.enter')
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: 301 }, query: { project_id: '10' } })

    routerPush.mockClear()
    await rows[1].trigger('keydown.space')
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: 302 }, query: { project_id: '10' } })

    vm.days = 90
    await flushPromises()
    expect(routerReplace).toHaveBeenCalledWith({
      query: expect.objectContaining({
        days: '90',
        case_type: 'web',
        scope: 'project',
        project_id: '10',
        aggregate: 'weekly',
      }),
    })
  })

  it('uses effectiveProjectId in empty CTA and refreshes all dashboard panels from empty Refresh button', async () => {
    statisticsOverview.mockResolvedValue({ total_cases: 0, pending_reviews: 0, total_runs: 0, pass_rate: 0, recent_runs_7d: 0 })

    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    vm.projectId = 10
    await flushPromises()
    expect(vm.dashboardScope).toBe('global')
    expect(vm.projectId).toBe(10)
    expect(vm.effectiveProjectId).toBeUndefined()

    const goCasesBtn = wrapper.findAll('.empty-state button').find((btn) => btn.text() === 'dashboard.go_cases')
    expect(goCasesBtn).toBeDefined()
    await goCasesBtn!.trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'cases' })

    // Simulate a loaded chart so refreshDashboard also refreshes loaded charts
    vm.onChartVisible('duration')
    statisticsOverview.mockClear()
    statisticsPassRateTrend.mockClear()
    runList.mockClear()

    const refreshBtn = wrapper.findAll('.empty-state button').find((btn) => btn.text() === 'common.refresh')
    expect(refreshBtn).toBeDefined()
    await refreshBtn!.trigger('click')
    await flushPromises()

    expect(statisticsOverview).toHaveBeenCalledTimes(1)
    expect(statisticsPassRateTrend).toHaveBeenCalledTimes(1)
    expect(runList).toHaveBeenCalledTimes(1)
  })

  it('shows project_name alongside case_name on recent runs and hides specific project in global header scope', async () => {
    localStorage.setItem('atp:dashboard:scope', 'global')
    localStorage.setItem('atp:dashboard:project_id', '10')
    routeQuery.value = { project_id: '10' }
    runList.mockResolvedValue({
      items: [
        {
          id: 401,
          case_id: 41,
          case_name: 'Payment Flow',
          case_code: 'PAY-041',
          project_id: 10,
          project_name: 'Core',
          status: 'passed',
          duration_ms: 210,
        },
      ],
    })

    const wrapper = mountDashboard()
    await flushPromises()

    const scopeBadge = wrapper.get('[data-testid="dashboard-scope-badge"]')
    expect(scopeBadge.attributes('data-scope')).toBe('global')
    expect(scopeBadge.text()).toContain('dashboard.scope_global_label')
    expect(scopeBadge.text()).not.toContain('Core')
    // Strips stale project_id carried into global dashboard route
    expect(routerReplace).toHaveBeenCalledWith({ query: {} })

    const row = wrapper.get('.runs-table tbody tr')
    expect(row.find('.run-link').text()).toBe('Payment Flow')
    expect(row.find('.run-project-tag').text()).toBe('Core')
    expect(row.find('.run-code-sub').text()).toBe('PAY-041 · #41')
    await row.find('button').trigger('click')
    expect(routerPush).toHaveBeenCalledWith({ name: 'run-detail', params: { runId: 401 }, query: { project_id: '10' } })
  })

  it('enhances run volume bar contrast in dark mode and preserves filters across remount', async () => {
    const wrapper = mountDashboard()
    await flushPromises()

    const vm = wrapper.vm as any
    const lightColor = vm.passRateOption.series[1].itemStyle.color

    const themeMod = (await import('@/stores/theme')) as unknown as { __setMockThemeMode: (m: 'light' | 'dark') => void }
    themeMod.__setMockThemeMode('dark')
    await flushPromises()

    const darkColor = vm.passRateOption.series[1].itemStyle.color
    expect(darkColor).not.toBe(lightColor)
    expect(darkColor).toContain('0.48')

    // Change filters and remount without query params (simulating returning from detail/menu)
    vm.dashboardScope = 'project'
    vm.projectId = 10
    vm.days = 7
    vm.caseType = 'web'
    await flushPromises()
    wrapper.unmount()

    routeQuery.value = {}
    const remounted = mountDashboard()
    await flushPromises()
    const remountedVm = remounted.vm as any
    expect(remountedVm.dashboardScope).toBe('project')
    expect(remountedVm.projectId).toBe(10)
    expect(remountedVm.days).toBe(7)
    expect(remountedVm.caseType).toBe('web')
  })

  it('syncs dashboard scope and data when header project switcher updates route query', async () => {
    localStorage.clear()
    reactiveRouteQuery.value = {}
    const wrapper = mountDashboard()
    await flushPromises()
    expect(statisticsOverview).toHaveBeenLastCalledWith({ project_id: undefined, days: 30 })

    reactiveRouteQuery.value = { scope: 'project', project_id: '10' }
    await flushPromises()

    const vm = wrapper.vm as unknown as { dashboardScope: string; projectId?: number }
    expect(vm.dashboardScope).toBe('project')
    expect(vm.projectId).toBe(10)
    expect(statisticsOverview).toHaveBeenLastCalledWith({ project_id: 10, days: 30 })

    reactiveRouteQuery.value = {}
    await flushPromises()

    expect(vm.dashboardScope).toBe('global')
    expect(statisticsOverview).toHaveBeenLastCalledWith({ project_id: undefined, days: 30 })
  })
})
