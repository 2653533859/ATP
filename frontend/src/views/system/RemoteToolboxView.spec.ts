import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RemoteToolboxView from './RemoteToolboxView.vue'

const {
  overview,
  push,
  messageError,
  messageSuccess,
} = vi.hoisted(() => ({
  overview: vi.fn(),
  push: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
}))

vi.mock('@/api', () => ({
  remoteToolboxApi: { overview },
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    locale: { value: 'zh-CN' },
    t: (key: string, params?: Record<string, unknown>) => {
      if (!params) return key
      return `${key}:${JSON.stringify(params)}`
    },
  }),
}))

vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess },
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

function mountPage() {
  return mount(RemoteToolboxView, {
    global: {
      stubs: {
        AButton: passthrough,
      },
    },
  })
}

const healthyOverview = {
  status: 'degraded' as const,
  checked_at: '2026-08-24T10:00:00Z',
  checks: [
    { key: 'postgres', category: 'infrastructure' as const, status: 'ok' as const, code: 'ok', latency_ms: 1.2, resources: [] },
    { key: 'redis', category: 'infrastructure' as const, status: 'warning' as const, code: 'timeout', latency_ms: 2.4, resources: [] },
    { key: 'minio', category: 'infrastructure' as const, status: 'ok' as const, code: 'ok', latency_ms: 3.1, resources: [] },
    {
      key: 'android_worker', category: 'execution' as const, status: 'ok' as const, code: 'online', latency_ms: 1.5,
      resources: [{ id: 'win-1', name: 'win-1', status: 'ok' as const, summary: '在线', metadata: { capabilities: ['adb', 'android'] } }],
    },
    { key: 'adb', category: 'execution' as const, status: 'ok' as const, code: 'adb_ready', latency_ms: 1.5, resources: [] },
    { key: 'web_worker', category: 'execution' as const, status: 'ok' as const, code: 'local_mode', latency_ms: 0.1, resources: [] },
    { key: 'performance_node', category: 'execution' as const, status: 'warning' as const, code: 'no_node', latency_ms: 4.2, resources: [] },
  ],
}

describe('RemoteToolboxView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    overview.mockResolvedValue(healthyOverview)
  })

  it('groups checks, expands unhealthy cards by default with fix action, and collapses healthy cards with config action', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(overview).toHaveBeenCalledOnce()
    expect(wrapper.findAll('.toolbox-section')).toHaveLength(2)
    expect(wrapper.findAll('.toolbox-check-card')).toHaveLength(7)
    // Unhealthy checks (redis, performance_node) expand by default; healthy checks stay collapsed
    expect(wrapper.findAll('[data-test="check-details"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="check-fix-btn"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="check-config-btn"]')).toHaveLength(5)
    expect(wrapper.find('[data-test="unhealthy-locate-bar"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('remote_toolbox.code.timeout')
    expect(wrapper.text()).not.toContain('172.31.27.133')

    // Expanding healthy adb card reveals its details on demand
    const adbCard = wrapper.find('[data-check-key="adb"]')
    expect(adbCard.find('[data-test="check-details"]').exists()).toBe(false)
    await adbCard.find('[data-test="check-toggle-btn"]').trigger('click')
    expect(adbCard.find('[data-test="check-details"]').exists()).toBe(true)
    expect(adbCard.text()).toContain('remote_toolbox.code.adb_ready')

    await wrapper.find('.check-action').trigger('click')
    expect(push).toHaveBeenCalledWith('/system/startup-config')
    wrapper.unmount()
  })

  it('hides fix actions and shows only name, status, latency, and view config when all services are healthy', async () => {
    overview.mockResolvedValueOnce({
      status: 'ok' as const,
      checked_at: '2026-08-24T10:00:00Z',
      checks: [
        { key: 'postgres', category: 'infrastructure' as const, status: 'ok' as const, code: 'ok', latency_ms: 1.2, resources: [] },
        { key: 'redis', category: 'infrastructure' as const, status: 'ok' as const, code: 'ok', latency_ms: 2.4, resources: [] },
        { key: 'minio', category: 'infrastructure' as const, status: 'ok' as const, code: 'ok', latency_ms: 3.1, resources: [] },
        { key: 'android_worker', category: 'execution' as const, status: 'ok' as const, code: 'online', latency_ms: 1.5, resources: [] },
        { key: 'adb', category: 'execution' as const, status: 'ok' as const, code: 'adb_ready', latency_ms: 1.5, resources: [] },
        { key: 'web_worker', category: 'execution' as const, status: 'ok' as const, code: 'local_mode', latency_ms: 0.1, resources: [] },
        { key: 'performance_node', category: 'execution' as const, status: 'ok' as const, code: 'online', latency_ms: 4.2, resources: [] },
      ],
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('[data-test="unhealthy-locate-bar"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="check-details"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-test="check-fix-btn"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-test="check-config-btn"]')).toHaveLength(7)
    expect(wrapper.text()).not.toMatch(/remote_toolbox\.action(?![a-z_])/)
    expect(wrapper.text()).toContain('配置与启动')
    expect(wrapper.text()).not.toContain('查看配置')
    expect(wrapper.text()).toContain('remote_toolbox.check.postgres')
    expect(wrapper.text()).toContain('remote_toolbox.status.ok')
    expect(wrapper.text()).toContain('remote_toolbox.latency:{"value":"1.2"}')
    wrapper.unmount()
  })

  it('reports a failed refresh without replacing the last successful page state', async () => {
    const wrapper = mountPage()
    await flushPromises()
    overview.mockRejectedValueOnce(new Error('network failure'))

    await (wrapper.vm as any).loadOverview()

    expect(messageError).toHaveBeenCalledWith('remote_toolbox.load_failed')
    expect(wrapper.findAll('.toolbox-check-card')).toHaveLength(7)
    wrapper.unmount()
  })

  it('exports only the already-redacted overview payload', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const createObjectURL = vi.fn(() => 'blob:remote-toolbox')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    await (wrapper.vm as any).exportOverview()

    expect(createObjectURL).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:remote-toolbox')
    expect(messageError).not.toHaveBeenCalled()
    expect(messageSuccess).toHaveBeenCalledWith('remote_toolbox.export_success')
    click.mockRestore()
    vi.unstubAllGlobals()
    wrapper.unmount()
  })

  it('upgrades android_worker and adb cards when desktop client gateway reports local ADB ready', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'desktop-win-99',
      machine_name: 'QA-WIN-PC',
      connected: true,
      adb_available: true,
      scrcpy_available: true,
      web_playwright_available: true,
    })
    overview.mockResolvedValueOnce({
      status: 'degraded',
      checked_at: '2026-12-01T07:00:00Z',
      checks: [
        { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.0, resources: [] },
        { key: 'redis', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.0, resources: [] },
        { key: 'minio', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.0, resources: [] },
        { key: 'android_worker', category: 'execution', status: 'warning', code: 'no_worker', latency_ms: 5.0, resources: [] },
        { key: 'adb', category: 'execution', status: 'warning', code: 'no_worker', latency_ms: 5.0, resources: [] },
        { key: 'web_worker', category: 'execution', status: 'ok', code: 'online', latency_ms: 2.0, resources: [] },
        { key: 'performance_node', category: 'execution', status: 'ok', code: 'online', latency_ms: 2.0, resources: [] },
      ],
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.text()).not.toContain('remote_toolbox.code.no_worker')
    expect(wrapper.findAll('[data-test="check-fix-btn"]')).toHaveLength(0)

    await wrapper.find('[data-check-key="android_worker"] [data-test="check-toggle-btn"]').trigger('click')
    await wrapper.find('[data-check-key="adb"] [data-test="check-toggle-btn"]').trigger('click')
    await wrapper.find('[data-check-key="web_worker"] [data-test="check-toggle-btn"]').trigger('click')

    expect(wrapper.text()).toContain('QA-WIN-PC')
    expect(wrapper.text()).toContain('QA-WIN-PC (桌面端本地 Chromium)')
    expect(wrapper.text()).toContain('remote_toolbox.code.adb_ready')
    resetClientInfoState()
    wrapper.unmount()
  })

  it('does not mark android_worker ok when disconnected or adb unavailable, and isolates refreshClientInfo errors', async () => {
    const { resetClientInfoState, setClientInfoState } = await import('@/composables/useClientApp')
    setClientInfoState({
      is_client: true,
      mode: 'client',
      client_id: 'desktop-win-99',
      machine_name: 'QA-WIN-PC',
      connected: false,
      adb_available: false,
      scrcpy_available: false,
      web_playwright_available: false,
    })
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new Error('local gateway unreachable'))
    overview.mockResolvedValueOnce({
      status: 'degraded',
      checked_at: '2026-12-01T07:00:00Z',
      checks: [
        { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.0, resources: [] },
        { key: 'android_worker', category: 'execution', status: 'warning', code: 'no_worker', latency_ms: 5.0, resources: [] },
      ],
    })

    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(messageError).not.toHaveBeenCalled()
    const androidCheck = vm.overview.checks.find((c: { key: string }) => c.key === 'android_worker')
    expect(androidCheck.status).toBe('warning')
    expect(androidCheck.code).toBe('no_worker')

    fetchSpy.mockRestore()
    resetClientInfoState()
    wrapper.unmount()
  })
})
