import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, getCurrentInstance, h, inject, reactive, ref } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import MainLayout from './MainLayout.vue'
import { readBusinessProjectScope, rememberBusinessProjectScope } from '@/utils/projectContext'

const { projectList, workbenchOverview, webWorkers, messageSuccess } = vi.hoisted(() => ({
  projectList: vi.fn(),
  workbenchOverview: vi.fn(),
  webWorkers: vi.fn(),
  messageSuccess: vi.fn(),
}))

const authState = reactive({
  user: { id: 101, username: 'tester', role: 'admin' } as { id: number; username: string; role: string } | null,
  logout: vi.fn(),
})

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string, params?: Record<string, unknown>) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => authState,
}))
vi.mock('@/stores/theme', () => ({
  useThemeStore: () => ({ mode: 'light', toggle: vi.fn() }),
}))
vi.mock('@/composables/useClientApp', () => ({
  useClientApp: () => ({
    clientInfo: ref(null),
    clientSyncing: ref(false),
    isClientMode: ref(false),
    isElectronDesktop: ref(false),
    localDeviceCount: ref(0),
    refreshClientInfo: vi.fn(),
    syncLocalDevicesNow: vi.fn(),
    openServerSwitchDialog: vi.fn(),
  }),
}))
vi.mock('@/composables/useVisiblePolling', () => ({
  useVisiblePolling: () => ({ start: vi.fn(), stop: vi.fn() }),
}))
vi.mock('@/locales', () => ({
  getLocale: () => 'zh-CN',
  setLocale: vi.fn(),
}))
vi.mock('@/runtimeMode', () => ({
  supportsFeature: () => true,
}))
vi.mock('ant-design-vue', () => ({
  message: { success: messageSuccess, error: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  workbenchApi: { overview: workbenchOverview },
  webRecordingApi: { workers: webWorkers },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const menuStub = defineComponent({
  name: 'AMenu',
  props: ['selectedKeys', 'openKeys'],
  emits: ['click', 'openChange'],
  setup: (_props, { attrs, slots }) => {
    return () => h('div', { ...attrs, 'data-test': attrs.class ?? 'menu' }, slots.default?.())
  },
  provide() {
    return {
      emitMenuClick: (key: string | number) => this.$emit('click', { key }),
    }
  },
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  setup(_props, { slots }) {
    const instance = getCurrentInstance()
    const emitMenuClick = inject<((key: string | number) => void) | null>('emitMenuClick', null)
    const menuKey = instance?.vnode.key as string | number | undefined
    return () =>
      h(
        'button',
        {
          type: 'button',
          'data-menu-key': menuKey !== undefined && menuKey !== null ? String(menuKey) : '',
          onClick: () => {
            if (menuKey !== undefined && menuKey !== null && emitMenuClick) {
              emitMenuClick(menuKey)
            }
          },
        },
        slots.default?.(),
      )
  },
})

const stubs = {
  ALayout: passthrough('ALayout'),
  ALayoutSider: passthrough('ALayoutSider'),
  ALayoutHeader: passthrough('ALayoutHeader'),
  ALayoutContent: passthrough('ALayoutContent'),
  AMenu: menuStub,
  ASubMenu: passthrough('ASubMenu'),
  AMenuItem: menuItemStub,
  AMenuDivider: true,
  ADropdown: defineComponent({
    name: 'ADropdown',
    setup: (_props, { slots }) => () => h('div', [slots.default?.(), slots.overlay?.()]),
  }),
  ABreadcrumb: passthrough('ABreadcrumb'),
  ABreadcrumbItem: passthrough('ABreadcrumbItem'),
  ABadge: true,
  APopover: passthrough('APopover'),
  ATag: passthrough('ATag'),
  ATooltip: passthrough('ATooltip'),
  AButton: defineComponent({
    name: 'AButton',
    emits: ['click'],
    setup: (_props, { attrs, slots, emit }) => () =>
      h('button', { type: 'button', ...attrs, onClick: () => emit('click') }, slots.default?.()),
  }),
  ASelect: passthrough('ASelect'),
  AAvatar: passthrough('AAvatar'),
  AAlert: passthrough('AAlert'),
  AModal: true,
  AInput: true,
  BrandLogoMark: true,
  Transition: defineComponent({
    name: 'TransitionStub',
    setup: (_props, { slots }) => () => slots.default?.(),
  }),
  DashboardOutlined: true,
  PlayCircleOutlined: true,
  AppstoreOutlined: true,
  ApiOutlined: true,
  SettingOutlined: true,
  MenuFoldOutlined: true,
  MenuUnfoldOutlined: true,
  BulbOutlined: true,
  BulbFilled: true,
  DownOutlined: true,
  LogoutOutlined: true,
  UserOutlined: true,
  ThunderboltFilled: true,
  SearchOutlined: true,
  HistoryOutlined: true,
}

async function createLayoutHarness(initialPath: string) {
  const PageStub = (name: string) =>
    defineComponent({
      name,
      setup: () => () => h('div', { 'data-page': name }),
    })

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/',
        component: MainLayout,
        children: [
          { path: 'dashboard', name: 'dashboard', component: PageStub('Dashboard') },
          { path: 'reports', name: 'reports', component: PageStub('Reports') },
          { path: 'cases', name: 'cases', component: PageStub('Cases') },
          { path: 'system/toolbox', name: 'system-toolbox', component: PageStub('RemoteOps') },
          { path: 'system/dashboard-alerts', name: 'system-dashboard-alerts', component: PageStub('DashboardAlerts') },
        ],
      },
    ],
  })

  await router.push(initialPath)
  await router.isReady()

  const Host = defineComponent({ render: () => h(RouterView) })
  const wrapper = mount(Host, {
    global: {
      plugins: [router],
      stubs,
    },
  })
  await flushPromises()
  return { router, wrapper }
}

describe('MainLayout project scope navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.sessionStorage.clear()
    authState.user = { id: 101, username: 'tester', role: 'admin' }
    projectList.mockResolvedValue([
      { id: 1, name: '新数字人管理后台' },
      { id: 2, name: '数字武装' },
    ])
    workbenchOverview.mockResolvedValue({ counts: { total_todos: 0, active_tasks: 0 } })
    webWorkers.mockResolvedValue({ mode: 'local', ready: true, available_count: 1, registered_count: 1 })
  })

  it('R01: restores project A when returning to Reports from Remote Ops via sidebar menu', async () => {
    const { router, wrapper } = await createLayoutHarness('/reports?project_id=1&days=7')

    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 1 })

    // Enter platform page: Remote Ops
    await wrapper.find('[data-menu-key="/system/toolbox"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/system/toolbox')
    expect(router.currentRoute.value.query.project_id).toBeUndefined()
    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 1 })

    // Return to Reports from sidebar menu -> restores project A
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBe('1')

    wrapper.unmount()
  })

  it('R02: alert rule local project B selection does not overwrite remembered business project A', async () => {
    const { router, wrapper } = await createLayoutHarness('/reports?project_id=1')

    // Navigate to Alert Rules (platform route) and simulate local project B selection
    await router.push('/system/dashboard-alerts')
    await flushPromises()
    await router.replace({ path: '/system/dashboard-alerts', query: { project_id: '2' } })
    await flushPromises()

    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 1 })

    // Visit Remote Ops, then return to Reports via menu -> restores A (1), NOT B (2)
    await wrapper.find('[data-menu-key="/system/toolbox"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBe('1')

    // Also verify direct navigation from Alert Rules with ?project_id=2 to Reports does not leak B
    await router.push('/system/dashboard-alerts?project_id=2')
    await flushPromises()
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBe('1')

    wrapper.unmount()
  })

  it('R03: explicit All Projects selection stays All Projects after visiting Remote Ops, while single routes still restore last project', async () => {
    const { router, wrapper } = await createLayoutHarness('/reports?project_id=1')

    // Explicitly switch to All Projects via top-bar project dropdown
    await wrapper.find('[data-menu-key="__all__"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBeUndefined()
    expect(readBusinessProjectScope(101)).toEqual({ mode: 'all' })

    // Visit Remote Ops, then return to Reports -> stays All Projects (no project_id)
    await wrapper.find('[data-menu-key="/system/toolbox"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBeUndefined()

    // Visiting a single-project route from Remote Ops still restores last project id (1)
    await wrapper.find('[data-menu-key="/system/toolbox"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-menu-key="/cases"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/cases')
    expect(router.currentRoute.value.query.project_id).toBe('1')

    wrapper.unmount()
  })

  it('R04: opening an explicit report link with project B overrides remembered project A', async () => {
    rememberBusinessProjectScope({ mode: 'project', projectId: 1 }, 101)
    const { router, wrapper } = await createLayoutHarness('/reports?project_id=2')

    expect(router.currentRoute.value.query.project_id).toBe('2')
    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 2 })

    // Subsequent platform -> Reports round-trip uses B
    await wrapper.find('[data-menu-key="/system/toolbox"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.query.project_id).toBe('2')
    wrapper.unmount()
  })

  it('isolates remembered business scope per authenticated user', async () => {
    rememberBusinessProjectScope({ mode: 'project', projectId: 1 }, 101)
    authState.user = { id: 202, username: 'other-user', role: 'admin' }

    const { router, wrapper } = await createLayoutHarness('/system/toolbox')
    await wrapper.find('[data-menu-key="/reports"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/reports')
    expect(router.currentRoute.value.query.project_id).toBeUndefined()
    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 1 })
    expect(readBusinessProjectScope(202)).toBeUndefined()

    await wrapper.find('[data-menu-key="2"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.project_id).toBe('2')
    expect(readBusinessProjectScope(101)).toEqual({ mode: 'project', projectId: 1 })
    expect(readBusinessProjectScope(202)).toEqual({ mode: 'project', projectId: 2 })

    wrapper.unmount()
  })
})
