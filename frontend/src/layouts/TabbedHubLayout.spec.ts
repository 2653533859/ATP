import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, onMounted, onUnmounted } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import TabbedHubLayout from './TabbedHubLayout.vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: { role: 'admin' } }) }))
vi.mock('@/runtimeMode', () => ({ supportsFeature: () => true }))

describe('TabbedHubLayout', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('preserves project_id when switching hub tabs and remounts child when project_id changes on the same tab', async () => {
    let mountCount = 0
    let unmountCount = 0
    const ChildView = defineComponent({
      name: 'HubChildStub',
      setup() {
        onMounted(() => {
          mountCount += 1
        })
        onUnmounted(() => {
          unmountCount += 1
        })
        return () => h('div', { 'data-testid': 'hub-child' }, `mounts:${mountCount}`)
      },
    })

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/system',
          component: TabbedHubLayout,
          meta: { hubId: 'project-settings' },
          children: [
            { path: 'environments', name: 'environments', component: ChildView },
            { path: 'global-variables', name: 'global-variables', component: ChildView },
            { path: 'notifications', name: 'notifications', component: ChildView },
          ],
        },
      ],
    })

    await router.push('/system/environments?project_id=3')
    await router.isReady()

    const Host = defineComponent({
      render: () => h(RouterView),
    })

    const wrapper = mount(Host, {
      global: {
        plugins: [router],
        stubs: {
          Transition: defineComponent({
            name: 'TransitionStub',
            setup: (_props, { slots }) => () => slots.default?.(),
          }),
        },
      },
    })
    await flushPromises()

    expect(mountCount).toBe(1)
    expect(unmountCount).toBe(0)

    // Same tab, different project_id -> child key changes and remounts the view
    await router.push('/system/environments?project_id=7')
    await flushPromises()

    expect(mountCount).toBe(2)
    expect(unmountCount).toBe(1)

    // Clicking another hub tab preserves the active project_id in query
    const tabs = wrapper.findAll('button[role="tab"]')
    expect(tabs).toHaveLength(3)
    await tabs[1].trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/system/global-variables')
    expect(router.currentRoute.value.query.project_id).toBe('7')
    expect(mountCount).toBe(3)
    expect(unmountCount).toBe(2)

    wrapper.unmount()
  })
})
