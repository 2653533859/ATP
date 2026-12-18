<template>
  <div class="tabbed-hub-shell">
    <nav
      v-if="visibleTabs.length > 1"
      ref="tabbarRef"
      class="hub-tabbar"
      :class="{
        'is-graphite': isGraphiteHub,
        'has-indicator': Boolean(indicatorStyle.width),
      }"
      role="tablist"
      :aria-label="t(hubTitleKey)"
    >
      <div v-if="indicatorStyle.width" class="hub-indicator" :style="indicatorStyle" aria-hidden="true"></div>
      <button
        v-for="(tab, index) in visibleTabs"
        :key="tab.path"
        :ref="(el) => setTabRef(tab.path, el)"
        type="button"
        role="tab"
        class="hub-tab-btn"
        :class="{ 'is-active': activeTabPath === tab.path }"
        :aria-selected="activeTabPath === tab.path"
        :tabindex="activeTabPath === tab.path ? 0 : -1"
        @click="selectTab(tab.path)"
        @keydown="handleTabKeydown($event, index)"
      >
        <span class="hub-tab-label">{{ t(tab.labelKey) }}</span>
      </button>
    </nav>
    <div class="hub-view-body">
      <RouterView v-slot="{ Component, route: currentRoute }">
        <Transition :name="tabTransitionName" mode="out-in">
          <component :is="Component" v-if="Component" :key="projectContextRenderKey(currentRoute)" />
        </Transition>
      </RouterView>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type ComponentPublicInstance } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import { supportsFeature } from '@/runtimeMode'
import { projectContextRenderKey, projectIdFromQuery } from '@/utils/projectContext'
import {
  TABBED_HUBS,
  getVisibleHubTabs,
  matchActiveHubTab,
  type HubId,
} from './hubConfig'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { t } = useI18n()

const hubId = computed<HubId | undefined>(() => {
  for (let i = route.matched.length - 1; i >= 0; i -= 1) {
    const id = route.matched[i]?.meta?.hubId
    if (typeof id === 'string' && id in TABBED_HUBS) {
      return id as HubId
    }
  }
  return undefined
})

const hubTitleKey = computed(() => (hubId.value ? TABBED_HUBS[hubId.value].titleKey : 'layout.sider_title_full'))

const visibleTabs = computed(() => {
  if (!hubId.value) return []
  return getVisibleHubTabs(hubId.value, {
    role: auth.user?.role,
    supportsFeature,
  })
})

const isGraphiteHub = computed(() => hubId.value === 'cases' || hubId.value === 'api' || hubId.value === 'ui')
const activeTabPath = computed(() => matchActiveHubTab(visibleTabs.value, route.path))
const tabTransitionName = ref<'atp-tab-next' | 'atp-tab-prev'>('atp-tab-next')
const tabbarRef = ref<HTMLElement | null>(null)
const tabButtonMap = new Map<string, HTMLElement>()
const indicatorStyle = ref<{ width: string; height: string; transform: string }>({
  width: '',
  height: '',
  transform: '',
})
let resizeObserver: ResizeObserver | null = null

function setTabRef(path: string, el: Element | ComponentPublicInstance | null) {
  if (el instanceof HTMLElement) {
    tabButtonMap.set(path, el)
  } else {
    tabButtonMap.delete(path)
  }
}

function updateIndicator() {
  const activePath = activeTabPath.value
  const activeEl = activePath ? tabButtonMap.get(activePath) : undefined
  if (!activeEl || !activeEl.offsetWidth) {
    indicatorStyle.value = { width: '', height: '', transform: '' }
    return
  }
  const y = isGraphiteHub.value ? activeEl.offsetTop + activeEl.offsetHeight - 2 : activeEl.offsetTop
  indicatorStyle.value = {
    width: `${activeEl.offsetWidth}px`,
    height: isGraphiteHub.value ? '2px' : `${activeEl.offsetHeight}px`,
    transform: `translate3d(${activeEl.offsetLeft}px, ${y}px, 0)`,
  }
}

function handleTabKeydown(event: KeyboardEvent, index: number) {
  const tabs = visibleTabs.value
  if (tabs.length <= 1) return
  let nextIndex: number | null = null
  if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length
  else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length
  else if (event.key === 'Home') nextIndex = 0
  else if (event.key === 'End') nextIndex = tabs.length - 1
  if (nextIndex === null) return
  event.preventDefault()
  const targetTab = tabs[nextIndex]
  if (targetTab) {
    tabButtonMap.get(targetTab.path)?.focus()
  }
}

watch(activeTabPath, (nextPath, prevPath) => {
  if (nextPath && prevPath && nextPath !== prevPath) {
    const nextIdx = visibleTabs.value.findIndex((tab) => tab.path === nextPath)
    const prevIdx = visibleTabs.value.findIndex((tab) => tab.path === prevPath)
    if (nextIdx !== -1 && prevIdx !== -1) {
      tabTransitionName.value = nextIdx < prevIdx ? 'atp-tab-prev' : 'atp-tab-next'
    }
  }
  void nextTick(updateIndicator)
})

watch(visibleTabs, () => {
  void nextTick(updateIndicator)
})

onMounted(() => {
  void nextTick(updateIndicator)
  if (typeof ResizeObserver !== 'undefined' && tabbarRef.value) {
    resizeObserver = new ResizeObserver(() => updateIndicator())
    resizeObserver.observe(tabbarRef.value)
  }
  window.addEventListener('resize', updateIndicator)
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  window.removeEventListener('resize', updateIndicator)
})

function selectTab(targetPath: string) {
  if (targetPath === activeTabPath.value) return
  const projectId = projectIdFromQuery(route.query.project_id ?? route.params.projectId)
  const query = projectId ? { project_id: String(projectId) } : undefined
  void router.push(query ? { path: targetPath, query } : { path: targetPath })
}
</script>

<style scoped>
.tabbed-hub-shell {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  min-width: 0;
}

.hub-tabbar {
  position: relative;
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
  width: fit-content;
  max-width: 100%;
  padding: var(--space-1);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-xs);
  overflow: visible;
}

.hub-indicator {
  position: absolute;
  top: 0;
  left: 0;
  border-radius: var(--radius-sm);
  background: var(--c-primary-soft);
  border: 1px solid var(--c-primary-border-hover);
  pointer-events: none;
  transition:
    transform var(--duration-base) var(--ease-spring),
    width var(--duration-base) var(--ease-spring),
    height var(--duration-base) var(--ease-spring);
}

.hub-tab-btn {
  position: relative;
  z-index: 1;
  border: 0;
  background: transparent;
  padding: 7px var(--space-3);
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text-secondary);
  cursor: pointer;
  white-space: nowrap;
  transition: color var(--duration-fast) var(--ease-standard);
  font-family: inherit;
}

.hub-tab-btn:hover {
  color: var(--c-text);
}

.hub-tab-btn.is-active {
  color: var(--c-primary);
  font-weight: 600;
}

.hub-tab-btn:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

.hub-tabbar.is-graphite {
  width: 100%;
  padding: 0 clamp(0px, 2vw - 8px, 26px);
  gap: var(--space-1) var(--space-5);
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--c-border);
  border-radius: 0;
  box-shadow: none;
}
.is-graphite .hub-tab-btn {
  padding: var(--space-1) 2px var(--space-3);
  border-radius: var(--radius-xs);
  outline-offset: 2px;
}
.is-graphite .hub-tab-btn.is-active { color: var(--c-text); }
.is-graphite .hub-indicator {
  border: none;
  border-radius: 0;
  background: var(--c-text);
}
.is-graphite:not(.has-indicator) .hub-tab-btn.is-active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  background: var(--c-text);
}

@media (max-width: 640px) {
  .hub-tabbar.is-graphite {
    padding-inline: 0;
    gap: var(--space-1) var(--space-4);
  }
}

.hub-view-body {
  min-width: 0;
  flex: 1;
}
</style>
