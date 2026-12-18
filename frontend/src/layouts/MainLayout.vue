<template>
  <RouterView v-if="isStandaloneMirror" :key="projectContextKey" />
  <a-layout v-else class="app-layout" style="min-height: 100dvh">
    <!-- 侧边栏 -->
    <a-layout-sider
      v-model:collapsed="collapsed"
      collapsible
      :trigger="null"
      :width="232"
      :theme="siderTheme"
      class="app-sider"
    >
      <div class="sider-inner">
        <div class="brand" :class="{ 'brand-collapsed': collapsed }">
          <div class="brand-logo"><BrandLogoMark :size="30" /></div>
          <div class="brand-text" :aria-hidden="collapsed">
            <span class="brand-name">{{ t('layout.sider_title_full') }}</span>
          </div>
        </div>
        <div class="sider-menu-scroll">
          <a-menu
            :selectedKeys="selectedKeys"
            :openKeys="openKeys"
            :theme="siderTheme"
            mode="inline"
            :inline-indent="18"
            class="app-menu"
            @openChange="onMenuOpenChange"
            @click="onMenuClick"
          >
            <a-sub-menu key="workbench">
              <template #icon><DashboardOutlined /></template>
              <template #title>{{ t('menu.groups.workbench') }}</template>
              <a-menu-item key="/dashboard">{{ t('menu.workbench.home') }}</a-menu-item>
              <a-menu-item key="/workbench/todos">
                <span class="menu-item-with-badge">
                  <span>{{ t('menu.workbench.todos') }}</span>
                  <a-badge v-if="workbenchTodoCount > 0" :count="workbenchTodoCount" :overflow-count="99" />
                </span>
              </a-menu-item>
              <a-menu-item key="/projects">{{ t('menu.workbench.projects') }}</a-menu-item>
              <a-menu-item key="/tasks">
                <span class="menu-item-with-badge">
                  <span>{{ t('menu.workbench.tasks') }}</span>
                  <a-badge v-if="activeTaskCount > 0" :count="activeTaskCount" :overflow-count="99" />
                </span>
              </a-menu-item>
            </a-sub-menu>

            <a-sub-menu key="test-capabilities">
              <template #icon><PlayCircleOutlined /></template>
              <template #title>{{ t('menu.groups.test_capabilities') }}</template>
              <a-menu-item key="/api-workbench">{{ t('menu.capabilities.api') }}</a-menu-item>
              <a-menu-item key="/mobile-special/workbench">{{ t('menu.capabilities.app') }}</a-menu-item>
              <a-menu-item key="/ui-workbench">{{ t('menu.capabilities.ui') }}</a-menu-item>
              <a-menu-item v-if="supportsFeature('performance')" key="/performance-workbench">{{ t('menu.capabilities.performance') }}</a-menu-item>
            </a-sub-menu>

            <a-sub-menu key="test-assets">
              <template #icon><AppstoreOutlined /></template>
              <template #title>{{ t('menu.groups.test_assets_new') }}</template>
              <a-menu-item key="/cases">{{ t('menu.assets.cases') }}</a-menu-item>
              <a-menu-item v-if="supportsFeature('plans') || supportsFeature('suites')" key="/plans">{{ t('menu.assets.plans_and_suites') }}</a-menu-item>
              <a-menu-item key="/system/datasets">{{ t('menu.system.datasets') }}</a-menu-item>
              <a-menu-item v-if="supportsFeature('defects')" key="/bugs">{{ t('menu.assets.bugs') }}</a-menu-item>
              <a-menu-item v-if="canAccess(['admin', 'engineer'])" key="/system/bug-trackers">{{ t('menu.system.bug_trackers') }}</a-menu-item>
              <a-menu-item key="/reports">{{ t('menu.assets.reports') }}</a-menu-item>
            </a-sub-menu>

            <a-sub-menu key="intelligence-center">
              <template #icon><ApiOutlined /></template>
              <template #title>{{ t('menu.groups.intelligence_center') }}</template>
              <a-menu-item key="/hermes">{{ t('menu.intelligence.hermes') }}</a-menu-item>
              <a-menu-item v-if="supportsFeature('ai_generation') || canAccess(['admin'])" key="/ai-workbench">{{ t('menu.intelligence.ai_hub') }}</a-menu-item>
              <a-menu-item key="/requirements">{{ t('menu.intelligence.requirements_knowledge') }}</a-menu-item>
            </a-sub-menu>

            <a-sub-menu v-if="canAccess(['admin', 'engineer'])" key="system-center">
              <template #icon><SettingOutlined /></template>
              <template #title>{{ t('menu.groups.system_center') }}</template>
              <a-menu-item key="/system/environments">{{ t('hub.settings.group_project') }}</a-menu-item>
              <a-menu-item key="/system/config">{{ t('hub.settings.group_platform') }}</a-menu-item>
              <a-menu-item v-if="canAccess(['admin'])" key="/system/ai-llm-configs">{{ t('menu.system.ai_llm_configs') }}</a-menu-item>
              <a-menu-item v-if="canAccess(['admin'])" key="/system/users">{{ t('menu.system_center.governance') }}</a-menu-item>
              <a-menu-item key="/system/toolbox">{{ t('menu.system_center.remote_ops') }}</a-menu-item>
            </a-sub-menu>
          </a-menu>
        </div>

        <!-- 侧边栏底部精简 Web 录制 Worker 状态条 -->
        <div v-if="!collapsed" class="sider-footer">
          <a-popover placement="topLeft" trigger="hover">
            <template #content>
              <div class="worker-popover-card">
                <div class="worker-status-header">
                  <span>{{ t('layout.worker.title') }}</span>
                  <span :class="['worker-badge', `worker-badge-${workerState}`]">
                    {{ t(`layout.worker.states.${workerState}`) }}
                  </span>
                </div>
                <div class="worker-progress">
                  <div class="worker-progress-bar" :style="{ width: `${workerAvailabilityPercent}%` }"></div>
                </div>
                <div class="worker-meta">
                  <span>{{ workerNodeSummary }}</span>
                  <span>{{ t('layout.worker.queue', { count: activeTaskCount }) }}</span>
                </div>
              </div>
            </template>
            <button type="button" class="worker-compact-bar" @click="navTo('/ui-workbench')">
              <span class="worker-indicator">
                <span :class="['status-dot', `status-dot-${workerState}`]"></span>
                <span>{{ t('layout.worker.title') }}</span>
              </span>
              <span :class="['worker-badge', `worker-badge-${workerState}`]">
                {{ t(`layout.worker.states.${workerState}`) }}
              </span>
            </button>
          </a-popover>
        </div>
      </div>
    </a-layout-sider>

    <a-layout>
      <!-- 顶栏 -->
      <a-layout-header class="app-header">
        <div class="header-left">
          <a-button type="text" class="collapse-btn" :aria-label="t('layout.toggle_navigation')" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
            <MenuUnfoldOutlined v-if="collapsed" />
            <MenuFoldOutlined v-else />
          </a-button>
          <a-breadcrumb class="header-breadcrumb">
            <a-breadcrumb-item v-for="key in breadcrumbKeys" :key="key">{{ t(key) }}</a-breadcrumb-item>
          </a-breadcrumb>
          <a-dropdown v-if="routeProjectScope !== 'platform'" @openChange="handleProjectDropdownOpenChange">
            <button type="button" class="project-context cursor-pointer" :disabled="projectOptionsLoading">
              <span class="project-name">{{ globalProjectName }}</span>
              <DownOutlined class="project-context-arrow" />
            </button>
            <template #overlay>
              <a-menu :selectedKeys="projectMenuSelectedKeys" @click="handleGlobalProjectSelect">
                <a-menu-item v-if="routeProjectScope === 'cross'" key="__all__">
                  {{ allProjectsMenuLabel }}
                </a-menu-item>
                <a-menu-divider v-if="routeProjectScope === 'cross' && projectOptions.length" />
                <a-menu-item v-for="project in projectOptions" :key="project.id">{{ project.name }}</a-menu-item>
                <a-menu-item v-if="!projectOptions.length" key="empty" disabled>{{ t('common.no_data') }}</a-menu-item>
              </a-menu>
            </template>
          </a-dropdown>
          <span v-else class="project-scope-badge">{{ platformScopeLabel }}</span>
        </div>

        <!-- 顶部搜索与全局指令面板触发器 -->
        <div class="header-center">
          <button type="button" class="quick-search-trigger" @click="openQuickSearch">
            <SearchOutlined class="search-icon" />
            <span class="search-placeholder">{{ t('layout.quick_search.trigger') }}</span>
            <span class="search-kbd">{{ searchShortcut }}</span>
          </button>
        </div>

        <div class="header-right">
          <a-popover v-if="isClientMode" placement="bottomRight" trigger="hover">
            <template #content>
              <div style="min-width: 260px; font-size: 12px; line-height: 1.8">
                <div style="font-weight: 600; margin-bottom: 6px">{{ t('layout.desktop_client.title') }}</div>
                <div>{{ t('layout.desktop_client.client_id') }}: <code>{{ clientInfo?.client_id || '-' }}</code></div>
                <div>{{ t('layout.desktop_client.machine') }}: {{ clientInfo?.machine_name || '-' }}</div>
                <div>{{ t('layout.desktop_client.server_url') }}: {{ clientInfo?.server_url || '-' }}</div>
                <div>{{ t('layout.desktop_client.local_devices') }}: {{ localDeviceCount }}</div>
                <div>{{ t('layout.desktop_client.outbox_pending') }}: {{ clientInfo?.pending_outbox_count ?? 0 }}</div>
                <div style="margin-top: 8px; display: flex; gap: 8px">
                  <a-button size="small" type="primary" :loading="clientSyncing" @click="syncLocalDevicesNow()">
                    {{ t('layout.desktop_client.sync_now') }}
                  </a-button>
                  <a-button v-if="isElectronDesktop" size="small" @click="openServerSwitchDialog()">
                    {{ t('layout.desktop_client.switch_server') }}
                  </a-button>
                </div>
              </div>
            </template>
            <a-tag :color="clientInfo?.connected === false ? 'orange' : 'green'" style="cursor: pointer">
              {{
                clientInfo?.connected === false
                  ? t('layout.desktop_client.badge_offline')
                  : t('layout.desktop_client.badge', { count: localDeviceCount })
              }}
            </a-tag>
          </a-popover>
          <a-tooltip :title="t('layout.theme_toggle')">
            <a-button type="text" class="icon-btn" :aria-label="t('layout.theme_toggle')" @click="themeStore.toggle($event)">
              <BulbFilled v-if="isDark" />
              <BulbOutlined v-else />
            </a-button>
          </a-tooltip>
          <a-select
            :value="currentLocale"
            size="small"
            style="width: 104px"
            :aria-label="currentLocale === 'en-US' ? 'Language' : '界面语言'"
            :options="localeOptions"
            @change="onLocaleChange"
          />
          <a-dropdown placement="bottomRight">
            <button type="button" class="user-chip">
              <a-avatar size="small" class="user-avatar">{{ userInitial }}</a-avatar>
              <span class="user-details">
                <span class="user-name">{{ auth.user?.username }}</span>
                <span v-if="auth.user?.username !== auth.user?.role" class="user-role">{{ auth.user?.role || t('layout.role_engineer') }}</span>
              </span>
              <DownOutlined class="user-caret" />
            </button>
            <template #overlay>
              <a-menu>
                <a-menu-item key="account" @click="router.push('/account')">
                  <UserOutlined />
                  <span>{{ t('account.menu') }}</span>
                </a-menu-item>
                <a-menu-item v-if="canAccess(['admin'])" key="users" @click="router.push('/system/users')">
                  <UserOutlined />
                  <span>{{ t('menu.system.users') }}</span>
                </a-menu-item>
                <a-menu-item key="logout" @click="handleLogout">
                  <LogoutOutlined />
                  <span>{{ t('common.logout') }}</span>
                </a-menu-item>
              </a-menu>
            </template>
          </a-dropdown>
        </div>
      </a-layout-header>

      <!-- 内容区 -->
      <a-layout-content class="app-content">
        <a-alert
          v-if="prototypeDataEnabled"
          class="prototype-data-alert"
          type="warning"
          show-icon
          banner
          :message="t('layout.prototype_data_warning')"
        />
        <div class="content-card">
          <RouterView v-slot="{ Component, route: currentRoute }">
            <Transition name="atp-page" mode="out-in">
              <component :is="Component" v-if="Component" :key="routeTransitionKey(currentRoute)" />
            </Transition>
          </RouterView>
        </div>
      </a-layout-content>
    </a-layout>

    <!-- 快捷指令模态框 -->
    <a-modal
      v-model:open="quickSearchOpen"
      :footer="null"
      :closable="false"
      width="600px"
      class="quick-search-modal"
    >
      <div class="quick-search-box" @keydown="onQuickSearchKeydown">
        <div class="quick-search-input-wrap">
          <SearchOutlined class="quick-search-icon" />
          <a-input
            ref="quickSearchInputRef"
            v-model:value="searchQuery"
            :placeholder="t('layout.quick_search.input_placeholder')"
            :bordered="false"
            class="quick-search-input"
          />
          <button type="button" class="quick-search-esc" @click="quickSearchOpen = false">ESC</button>
        </div>
        <div ref="quickSearchListRef" class="quick-nav-scroll">
          <template v-if="!searchQuery.trim()">
            <div v-if="recentQuickItems.length" class="quick-nav-section">
              <div class="quick-nav-title">{{ t('layout.quick_search.recent_title') }}</div>
              <div class="quick-nav-list">
                <button
                  v-for="(item, idx) in recentQuickItems"
                  :key="`recent-${item.path}`"
                  type="button"
                  class="quick-nav-item"
                  :class="{ 'is-active': activeSearchIndex === idx }"
                  @mouseenter="activeSearchIndex = idx"
                  @click="navTo(item.path)"
                >
                  <HistoryOutlined />
                  <span>{{ t(item.titleKey) }}</span>
                  <span class="quick-nav-hint">{{ formatQuickItemHint(item) }}</span>
                </button>
              </div>
            </div>
            <div class="quick-nav-section">
              <div class="quick-nav-title">{{ t('layout.quick_search.section_title') }}</div>
              <div class="quick-nav-list">
                <button
                  v-for="(item, idx) in pinnedQuickItems"
                  :key="item.path"
                  type="button"
                  class="quick-nav-item"
                  :class="{ 'is-active': activeSearchIndex === recentQuickItems.length + idx }"
                  @mouseenter="activeSearchIndex = recentQuickItems.length + idx"
                  @click="navTo(item.path)"
                >
                  <ThunderboltFilled v-if="item.path === '/hermes'" style="color: var(--c-ai);" />
                  <AppstoreOutlined v-else />
                  <span>{{ t(item.titleKey) }}</span>
                  <span class="quick-nav-hint">{{ formatQuickItemHint(item) }}</span>
                </button>
              </div>
            </div>
          </template>

          <div v-else class="quick-nav-section">
            <div class="quick-nav-title">{{ t('layout.quick_search.all_matches_title') }}</div>
            <div v-if="filteredQuickItems.length" class="quick-nav-list">
              <button
                v-for="(item, idx) in filteredQuickItems"
                :key="item.path"
                type="button"
                class="quick-nav-item"
                :class="{ 'is-active': activeSearchIndex === idx }"
                @mouseenter="activeSearchIndex = idx"
                @click="navTo(item.path)"
              >
                <AppstoreOutlined />
                <span>{{ t(item.titleKey) }}</span>
                <span class="quick-nav-hint">{{ formatQuickItemHint(item) }}</span>
              </button>
            </div>
            <div v-else class="quick-nav-empty">{{ t('layout.quick_search.empty_matches') }}</div>
            <div class="quick-nav-list quick-nav-fallback">
              <button
                type="button"
                class="quick-nav-item"
                :class="{ 'is-active': activeSearchIndex === filteredQuickItems.length }"
                @mouseenter="activeSearchIndex = filteredQuickItems.length"
                @click="executeSearch"
              >
                <SearchOutlined />
                <span>{{ t('layout.quick_search.search_cases_action', { keyword: searchQuery.trim() }) }}</span>
                <span class="quick-nav-hint">/cases</span>
              </button>
            </div>
          </div>
        </div>
        <div class="quick-search-footer">{{ t('layout.quick_search.footer_hint') }}</div>
      </div>
    </a-modal>
  </a-layout>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter, useRoute, type RouteLocationNormalizedLoaded } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  PlayCircleOutlined,
  SettingOutlined,
  AppstoreOutlined,
  DashboardOutlined,
  ApiOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  BulbOutlined,
  BulbFilled,
  DownOutlined,
  LogoutOutlined,
  UserOutlined,
  ThunderboltFilled,
  SearchOutlined,
  HistoryOutlined,
} from '@ant-design/icons-vue'
import { message } from 'ant-design-vue'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { useClientApp } from '@/composables/useClientApp'
import BrandLogoMark from '@/components/common/BrandLogoMark.vue'
import { useVisiblePolling } from '@/composables/useVisiblePolling'
import { getLocale, setLocale, type SupportedLocale } from '@/locales'
import { hasAnyRole, type UserRole } from '@/utils/permissions'
import {
  PROJECTS_CHANGED_EVENT,
  clearProjectSelectionLocation,
  projectContextRenderKey,
  projectIdFromQuery,
  projectSelectionLocation,
  readBusinessProjectScope,
  readLastProjectId,
  rememberBusinessProjectScope,
  rememberLastProjectId,
  resolveRouteProjectScope,
} from '@/utils/projectContext'
import { projectApi, webRecordingApi, workbenchApi, type ProjectItem, type WebRecordingWorkersResponse } from '@/api'
import { supportsFeature } from '@/runtimeMode'
import {
  getBreadcrumbKeys,
  getMenuOpenKeys,
  getRouteTitleKey,
  getSelectedMenuKey,
  resolveAccordionOpenKeys,
} from './navigation'
import {
  filterQuickSearchItems,
  getVisibleQuickSearchItems,
  readRecentQuickSearchPaths,
  recordRecentQuickSearchPath,
  type QuickSearchItem,
} from './quickSearch'

const router = useRouter()
const {
  clientInfo,
  clientSyncing,
  isClientMode,
  isElectronDesktop,
  localDeviceCount,
  refreshClientInfo,
  syncLocalDevicesNow,
  openServerSwitchDialog,
} = useClientApp()
const route = useRoute()
const auth = useAuthStore()
const isStandaloneMirror = computed(
  () =>
    route.query.standaloneMirror === '1' ||
    (typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('standaloneMirror') === '1'),
)
const themeStore = useThemeStore()
const { t } = useI18n()
const prototypeDataEnabled = import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true'

const workbenchTodoCount = ref(0)
const activeTaskCount = ref(0)
const workerStatus = ref<WebRecordingWorkersResponse | null>(null)
const workerStatusLoading = ref(true)
const projectOptions = ref<ProjectItem[]>([])
const projectOptionsLoading = ref(false)
// 标签页隐藏时暂停，上一轮未结束时不叠加请求
const workbenchPolling = useVisiblePolling(
  () => Promise.all([refreshWorkbenchSummary(), refreshWorkerStatus()]),
  30_000,
)

const collapsed = ref(false)
let desktopCollapsed: boolean | undefined

function syncSidebarWidth() {
  if (typeof window.matchMedia !== 'function') return
  const narrow = window.matchMedia('(max-width: 768px)').matches
  if (narrow && desktopCollapsed === undefined) {
    desktopCollapsed = collapsed.value
    collapsed.value = true
  } else if (!narrow && desktopCollapsed !== undefined) {
    collapsed.value = desktopCollapsed
    desktopCollapsed = undefined
  }
}

const selectedKeys = computed(() => [getSelectedMenuKey(route.path)])
const openKeys = ref<string[]>(getMenuOpenKeys(route.path))

// 快捷搜索状态
const quickSearchOpen = ref(false)
const searchQuery = ref('')
const quickSearchInputRef = ref()
const quickSearchListRef = ref<HTMLElement | null>(null)
const activeSearchIndex = ref(0)
const recentQuickPaths = ref<string[]>(readRecentQuickSearchPaths())

const quickSearchContext = computed(() => ({
  role: auth.user?.role,
  supportsFeature,
}))

const visibleQuickItems = computed(() => getVisibleQuickSearchItems(quickSearchContext.value))

const recentQuickItems = computed(() =>
  recentQuickPaths.value
    .map((path) => visibleQuickItems.value.find((item) => item.path === path))
    .filter((item): item is QuickSearchItem => Boolean(item)),
)

const pinnedQuickItems = computed(() => filterQuickSearchItems('', t, quickSearchContext.value))
const filteredQuickItems = computed(() => filterQuickSearchItems(searchQuery.value, t, quickSearchContext.value))

type QuickSearchEntry = { type: 'route'; path: string } | { type: 'case-search' }

const selectableQuickEntries = computed<QuickSearchEntry[]>(() => {
  if (!searchQuery.value.trim()) {
    return [...recentQuickItems.value, ...pinnedQuickItems.value].map((item) => ({
      type: 'route' as const,
      path: item.path,
    }))
  }
  const entries: QuickSearchEntry[] = filteredQuickItems.value.map((item) => ({
    type: 'route' as const,
    path: item.path,
  }))
  entries.push({ type: 'case-search' })
  return entries
})

function formatQuickItemHint(item: QuickSearchItem): string {
  return item.parentKey ? `${t(item.groupKey)} › ${t(item.parentKey)}` : t(item.groupKey)
}

type WorkerState = 'checking' | 'ready' | 'degraded' | 'unavailable' | 'local'

const workerState = computed<WorkerState>(() => {
  const status = workerStatus.value
  if (!status) return workerStatusLoading.value ? 'checking' : 'unavailable'
  if (status.mode !== 'worker') return 'local'
  if (status.ready && status.available_count > 0) return 'ready'
  if (status.registered_count > 0) return 'degraded'
  return 'unavailable'
})

const workerAvailabilityPercent = computed(() => {
  const status = workerStatus.value
  if (!status) return 0
  if (status.mode !== 'worker') return 100
  if (!status.registered_count) return 0
  return Math.round(Math.min(status.available_count / status.registered_count, 1) * 100)
})

const workerNodeSummary = computed(() => {
  const status = workerStatus.value
  if (!status) return t('layout.worker.checking_detail')
  if (status.mode !== 'worker') return t('layout.worker.local_mode')
  return t('layout.worker.nodes', {
    available: status.available_count,
    registered: status.registered_count,
  })
})

function openQuickSearch() {
  recentQuickPaths.value = readRecentQuickSearchPaths()
  searchQuery.value = ''
  activeSearchIndex.value = 0
  quickSearchOpen.value = true
  nextTick(() => {
    quickSearchInputRef.value?.focus?.()
  })
}

function isAccessibleProjectId(projectId: number | undefined): projectId is number {
  return Boolean(
    projectId &&
      (projectOptions.value.length === 0 || projectOptions.value.some((project) => project.id === projectId)),
  )
}

function targetRouteLocation(targetPath: string) {
  const targetScope = resolveRouteProjectScope(targetPath)
  if (targetScope === 'platform') {
    return targetPath
  }
  const currentScope = resolveRouteProjectScope(route.path)
  const currentProjectId =
    currentScope === 'platform'
      ? undefined
      : projectIdFromQuery(route.query.project_id ?? route.params.projectId)
  if (currentProjectId) {
    return { path: targetPath, query: { project_id: String(currentProjectId) } }
  }
  const userId = auth.user?.id
  if (targetScope === 'cross') {
    if (currentScope === 'cross') {
      return targetPath
    }
    const rememberedScope = readBusinessProjectScope(userId)
    if (rememberedScope?.mode === 'project' && isAccessibleProjectId(rememberedScope.projectId)) {
      return { path: targetPath, query: { project_id: String(rememberedScope.projectId) } }
    }
    return targetPath
  }
  const restoredProjectId = readLastProjectId(userId)
  return isAccessibleProjectId(restoredProjectId)
    ? { path: targetPath, query: { project_id: String(restoredProjectId) } }
    : targetPath
}

function navTo(path: string) {
  quickSearchOpen.value = false
  void router.push(targetRouteLocation(path))
}

function executeSearch() {
  const keyword = searchQuery.value.trim()
  if (keyword) {
    quickSearchOpen.value = false
    const query: Record<string, string> = { keyword }
    const currentScope = resolveRouteProjectScope(route.path)
    const projectId =
      currentScope === 'platform'
        ? readLastProjectId(auth.user?.id)
        : projectIdFromQuery(route.query.project_id ?? route.params.projectId)
    if (projectId) query.project_id = String(projectId)
    void router.push({ path: '/cases', query })
  }
}

function onQuickSearchKeydown(e: KeyboardEvent) {
  if (e.isComposing) return
  const total = selectableQuickEntries.value.length
  if (!total) return
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    activeSearchIndex.value = (activeSearchIndex.value + 1) % total
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    activeSearchIndex.value = (activeSearchIndex.value - 1 + total) % total
  } else if (e.key === 'Enter') {
    e.preventDefault()
    const target = selectableQuickEntries.value[activeSearchIndex.value] ?? selectableQuickEntries.value[0]
    if (!target) return
    if (target.type === 'route') navTo(target.path)
    else executeSearch()
  }
}

watch(searchQuery, () => {
  activeSearchIndex.value = 0
})

watch(activeSearchIndex, () => {
  void nextTick(() => {
    const activeEl = quickSearchListRef.value?.querySelector?.('.quick-nav-item.is-active')
    if (activeEl && 'scrollIntoView' in activeEl) {
      ;(activeEl as HTMLElement).scrollIntoView({ block: 'nearest' })
    }
  })
})

// 键盘监听 ⌘+K / Ctrl+K
function onGlobalKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    if (quickSearchOpen.value) {
      quickSearchOpen.value = false
    } else {
      openQuickSearch()
    }
  }
}

function onMenuOpenChange(nextOpenKeys: unknown[]) {
  openKeys.value = resolveAccordionOpenKeys(openKeys.value, nextOpenKeys.map(String))
}

watch(() => route.path, (path) => {
  if (!collapsed.value) {
    const activeKeys = getMenuOpenKeys(path)
    if (activeKeys.length) {
      openKeys.value = activeKeys
    }
  }
  recentQuickPaths.value = recordRecentQuickSearchPath(path)
}, { immediate: true })

watch(collapsed, (isCollapsed) => {
  openKeys.value = isCollapsed ? [] : getMenuOpenKeys(route.path)
})

async function refreshWorkbenchSummary() {
  try {
    const projectId =
      routeProjectScope.value === 'platform'
        ? undefined
        : projectIdFromQuery(route.query.project_id ?? route.params.projectId)
    const summary = await workbenchApi.overview({
      ...(projectId ? { project_id: projectId } : {}),
      todo_limit: 1,
      task_limit: 1,
    })
    workbenchTodoCount.value = summary.counts.total_todos ?? 0
    activeTaskCount.value = summary.counts.active_tasks ?? 0
  } catch {
    // 侧栏徽标是辅助信息，聚合接口失败时不打断当前页面。
    workbenchTodoCount.value = 0
    activeTaskCount.value = 0
  }
}
async function refreshWorkerStatus() {
  workerStatusLoading.value = true
  try {
    workerStatus.value = await webRecordingApi.workers()
  } catch {
    workerStatus.value = null
  } finally {
    workerStatusLoading.value = false
  }
}

onMounted(() => {
  if (isStandaloneMirror.value) {
    workerStatusLoading.value = false
    return
  }
  syncSidebarWidth()
  window.addEventListener('resize', syncSidebarWidth)
  void refreshProjectOptions()
  void refreshWorkbenchSummary()
  void refreshWorkerStatus()
  workbenchPolling.start()
  if (isClientMode.value) {
    void refreshClientInfo()
  }
  window.addEventListener('keydown', onGlobalKeydown)
  window.addEventListener(PROJECTS_CHANGED_EVENT, onProjectsChanged)
})

onBeforeUnmount(() => {
  workbenchPolling.stop()
  window.removeEventListener('resize', syncSidebarWidth)
  window.removeEventListener('keydown', onGlobalKeydown)
  window.removeEventListener(PROJECTS_CHANGED_EVENT, onProjectsChanged)
})

const isDark = computed(() => themeStore.mode === 'dark')
const searchShortcut = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ K' : 'Ctrl K'
const siderTheme = computed<'light' | 'dark'>(() => (themeStore.mode === 'dark' ? 'dark' : 'light'))
const userInitial = computed(() => (auth.user?.username?.[0] ?? '?').toUpperCase())

function canAccess(roles: UserRole[]) {
  return hasAnyRole(auth.user?.role, roles)
}

const routeTitleKey = computed(() => {
  return getRouteTitleKey(route.path, route.meta.menuTitleKey)
})

const breadcrumbKeys = computed(() => getBreadcrumbKeys(route.path, routeTitleKey.value))

const activeProjectId = computed(() => {
  const projectId = route.query.project_id ?? route.params.projectId
  return projectId ? String(projectId) : ''
})
const routeProjectScope = computed(() => resolveRouteProjectScope(route.path))
const projectContextKey = computed(() => projectContextRenderKey(route))

function routeTransitionKey(currentRoute: RouteLocationNormalizedLoaded): string {
  for (let i = currentRoute.matched.length - 1; i >= 0; i -= 1) {
    const hubId = currentRoute.matched[i]?.meta?.hubId
    if (typeof hubId === 'string' && hubId.length > 0) {
      return `hub:${hubId}`
    }
  }
  return projectContextRenderKey(currentRoute)
}
const globalProjectName = computed(() => {
  const selected = projectOptions.value.find((project) => String(project.id) === activeProjectId.value)
  if (selected) return selected.name
  if (activeProjectId.value) return `项目 #${activeProjectId.value}`
  return routeProjectScope.value === 'cross' ? t('dashboard.all_projects') : t('layout.project_unselected')
})
const platformScopeLabel = computed(() => (currentLocale.value === 'en-US' ? 'Platform' : '平台范围'))
const allProjectsMenuLabel = computed(() =>
  currentLocale.value === 'en-US' ? 'All projects (Cross-project)' : '全部项目（跨项目）',
)
const projectMenuSelectedKeys = computed<Array<string | number>>(() => {
  if (routeProjectScope.value === 'cross' && !activeProjectId.value) {
    return ['__all__']
  }
  const numericId = Number(activeProjectId.value)
  return Number.isInteger(numericId) && numericId > 0 ? [numericId] : []
})

let projectOptionsSeq = 0
let projectOptionsInFlight: Promise<void> | null = null

async function refreshProjectOptions(silent = false) {
  if (projectOptionsInFlight) return projectOptionsInFlight
  const seq = ++projectOptionsSeq
  if (!silent && projectOptions.value.length === 0) {
    projectOptionsLoading.value = true
  }
  const task = (async () => {
    try {
      const list = await projectApi.list()
      if (seq === projectOptionsSeq) {
        projectOptions.value = Array.isArray(list) ? list : []
      }
    } catch {
      if (!silent || projectOptions.value.length === 0) {
        projectOptions.value = []
      }
    } finally {
      if (seq === projectOptionsSeq) {
        projectOptionsLoading.value = false
      }
      projectOptionsInFlight = null
    }
  })()
  projectOptionsInFlight = task
  return task
}

function handleProjectDropdownOpenChange(open: boolean) {
  if (open) {
    void refreshProjectOptions(true)
  }
}

function onProjectsChanged() {
  void refreshProjectOptions(true)
}

watch(activeProjectId, (nextId) => {
  if (isStandaloneMirror.value || !nextId) return
  if (!projectOptions.value.some((project) => String(project.id) === nextId)) {
    void refreshProjectOptions(true)
  }
})

watch([activeProjectId, routeProjectScope], () => {
  if (isStandaloneMirror.value) return
  void refreshWorkbenchSummary()
})

let previousRouteScope = resolveRouteProjectScope(route.path)

watch(
  () => [route.path, route.query.project_id, route.params.projectId] as const,
  ([nextPath, queryProjectId, paramProjectId]) => {
    if (isStandaloneMirror.value) return
    const nextScope = resolveRouteProjectScope(nextPath)
    const currentProjectId = projectIdFromQuery(queryProjectId ?? paramProjectId)
    const userId = auth.user?.id
    if (nextScope !== 'platform') {
      if (currentProjectId) {
        rememberLastProjectId(currentProjectId, userId)
        rememberBusinessProjectScope({ mode: 'project', projectId: currentProjectId }, userId)
      } else if (previousRouteScope === 'platform') {
        if (nextScope === 'single') {
          const rememberedId = readLastProjectId(userId)
          if (isAccessibleProjectId(rememberedId)) {
            void router.replace(projectSelectionLocation(route, rememberedId)).catch(() => undefined)
          }
        } else if (nextScope === 'cross') {
          const rememberedScope = readBusinessProjectScope(userId)
          if (rememberedScope?.mode === 'project' && isAccessibleProjectId(rememberedScope.projectId)) {
            void router.replace(projectSelectionLocation(route, rememberedScope.projectId)).catch(() => undefined)
          }
        }
      } else if (nextScope === 'cross') {
        rememberBusinessProjectScope({ mode: 'all' }, userId)
      }
    }
    previousRouteScope = nextScope
  },
  { immediate: true },
)

async function handleGlobalProjectSelect(info: { key: string | number }) {
  const userId = auth.user?.id
  if (info.key === '__all__') {
    if (routeProjectScope.value === 'cross') {
      rememberBusinessProjectScope({ mode: 'all' }, userId)
    }
    if (!activeProjectId.value) return
    await router.push(clearProjectSelectionLocation(route))
    message.success(currentLocale.value === 'en-US' ? 'Switched to all projects' : '已切换至全部项目')
    return
  }
  const projectId = Number(info.key)
  const project = projectOptions.value.find((item) => item.id === projectId)
  if (!project || String(projectId) === activeProjectId.value) return
  rememberLastProjectId(projectId, userId)
  rememberBusinessProjectScope({ mode: 'project', projectId }, userId)
  await router.push(projectSelectionLocation(route, projectId))
  message.success(t('layout.project_switched', { name: project.name }))
}

function onMenuClick({ key }: { key: string | number }) {
  let targetPath = String(key)
  if (targetPath === '/plans' && !supportsFeature('plans') && supportsFeature('suites')) {
    targetPath = '/suites'
  } else if (targetPath === '/ai-workbench' && !supportsFeature('ai_generation') && canAccess(['admin'])) {
    targetPath = '/system/ai-healing-stats'
  }
  void router.push(targetRouteLocation(targetPath))
}

async function handleLogout() {
  await auth.logout()
  router.push({ name: 'login' })
}

const currentLocale = computed<SupportedLocale>(() => getLocale())

const localeOptions = computed(() => [
  { label: t('lang.zh'), value: 'zh-CN' },
  { label: t('lang.en'), value: 'en-US' },
])

// a-select @change 的参数类型是 SelectValue；此处选项只会是两个受支持的 locale
function onLocaleChange(value: unknown) {
  setLocale(value as SupportedLocale)
}
</script>

<style scoped>
.app-sider {
  background: var(--c-sider-bg);
  border-right: 1px solid var(--c-sider-border);
  height: 100dvh;
  position: sticky;
  top: 0;
  left: 0;
  z-index: 20;
  transition:
    width var(--duration-base) var(--ease-spring),
    background-color var(--duration-base) var(--ease-standard),
    border-color var(--duration-base) var(--ease-standard);
}

.sider-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.sider-menu-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: thin;
  scrollbar-color: var(--c-sider-border) transparent;
}

.sider-menu-scroll::-webkit-scrollbar {
  width: 5px;
}

.sider-menu-scroll::-webkit-scrollbar-thumb {
  background: var(--c-sider-border);
  border-radius: 999px;
}

.sider-menu-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.brand {
  flex-shrink: 0;
  height: 56px;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-4);
  border-bottom: 1px solid var(--c-sider-border);
  overflow: hidden;
  transition: padding var(--duration-base) var(--ease-spring);
}
.brand-collapsed {
  padding: 0;
  gap: 0;
  justify-content: center;
}
.brand-logo {
  width: 30px;
  height: 30px;
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.brand-text {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  opacity: 1;
  transform: translateX(0);
  transition:
    opacity var(--duration-fast) var(--ease-standard),
    transform var(--duration-base) var(--ease-spring);
}
.brand-collapsed .brand-text {
  width: 0;
  opacity: 0;
  transform: translateX(-8px);
  overflow: hidden;
  pointer-events: none;
}
.brand-name {
  font-size: 16px;
  font-weight: 600;
  white-space: nowrap;
  color: var(--c-sider-text-active);
  letter-spacing: -0.02em;
}


.app-menu {
  background: transparent;
  border-inline-end: none !important;
  padding: 14px 8px;
}

.app-menu :deep(.ant-menu-sub.ant-menu-inline) {
  background: transparent;
}
.app-menu :deep(.ant-menu-submenu-open > .ant-menu-submenu-title) {
  color: var(--c-sider-text-active);
}
.app-menu :deep(.ant-menu-submenu-title .anticon) {
  color: var(--c-sider-accent);
  font-size: 17px;
}
.menu-item-with-badge {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  gap: 8px;
}

.menu-item-with-badge > span:first-child {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.menu-item-with-badge :deep(.ant-badge-count) {
  box-shadow: none;
  font-size: 11px;
}
.app-menu :deep(.ant-menu-item),
.app-menu :deep(.ant-menu-submenu-title) {
  border-radius: var(--radius-sm);
  margin-block: 2px;
  transition: background-color var(--duration-fast) var(--ease-spring), color var(--duration-fast) var(--ease-spring);
}
.app-menu :deep(.ant-menu-submenu > .ant-menu-submenu-title) {
  color: var(--c-sider-text);
  font-weight: 500;
  font-size: 14px;
}
.app-menu :deep(.ant-menu-item) {
  color: var(--c-sider-text);
  font-size: 14px;
  height: 36px;
  line-height: 36px;
}
.app-menu :deep(.ant-menu-item:hover),
.app-menu :deep(.ant-menu-submenu-title:hover) {
  color: var(--c-sider-text-active) !important;
  background-color: var(--c-sider-hover) !important;
}
.app-menu :deep(.ant-menu-item-selected) {
  background-color: var(--c-sider-active-bg) !important;
  color: var(--c-sider-text-active) !important;
  font-weight: 600;
  box-shadow: none;
}

/* 侧栏底部精简 Worker 状态条 */
.sider-footer {
  flex-shrink: 0;
  padding: 10px 12px;
  border-top: 1px solid var(--c-sider-border);
  background: transparent;
}
.worker-compact-bar {
  width: 100%;
  border: 1px solid transparent;
  background: transparent;
  border-radius: var(--radius-sm);
  padding: 8px 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  font-size: 12px;
  font-weight: 500;
  color: var(--c-sider-text);
  cursor: pointer;
  font-family: inherit;
  transition: border-color 0.15s var(--ease-spring), background-color 0.15s var(--ease-spring);
}
.worker-compact-bar:hover {
  border-color: var(--c-sider-border);
  background: var(--c-sider-hover);
}
.worker-popover-card {
  width: 210px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.worker-status-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: var(--c-text-secondary);
}
.worker-indicator {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 9999px;
  background: var(--c-success);
}
.status-dot-checking {
  background: var(--c-warning);
}
.status-dot-degraded {
  background: var(--c-warning);
}
.status-dot-unavailable {
  background: var(--c-error);
}
.status-dot-local {
  background: var(--c-info);
}
.worker-badge {
  flex-shrink: 0;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 500;
  padding: 1px 7px;
  border-radius: var(--radius-xs);
  background: var(--c-success-soft);
  color: var(--c-success);
}
.worker-badge-checking,
.worker-badge-degraded {
  background: var(--c-warning-soft);
  color: var(--c-warning);
}
.worker-badge-unavailable {
  background: var(--c-error-soft);
  color: var(--c-error);
}
.worker-badge-local {
  background: var(--c-info-soft);
  color: var(--c-info);
}
.worker-progress {
  width: 100%;
  height: 4px;
  border-radius: 999px;
  background: var(--c-bg-muted);
  overflow: hidden;
}
.worker-progress-bar {
  height: 100%;
  background: var(--c-primary);
  border-radius: 999px;
}
.worker-meta {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--c-text-tertiary);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

/* 顶栏（极简微透吸顶 48px） */
.app-header {
  position: sticky;
  top: 0;
  z-index: 15;
  height: 48px;
  padding: 0 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--c-header-bg);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--c-border);
  transition:
    background-color var(--duration-base) var(--ease-standard),
    border-color var(--duration-base) var(--ease-standard);
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-breadcrumb {
  min-width: 0;
}
.header-breadcrumb :deep(.ant-breadcrumb-link) {
  color: var(--c-text-secondary);
  font-size: 13px;
}
.header-breadcrumb :deep(li:last-child .ant-breadcrumb-link) {
  color: var(--c-text);
  font-weight: 600;
}
.project-context {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: min(16vw, 220px);
  min-width: 0;
  padding: 0 10px;
  height: 28px;
  font: inherit;
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--c-text-secondary);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
}
.project-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.project-context:hover {
  background: var(--c-bg-subtle);
}
.project-context:disabled {
  cursor: progress;
  opacity: 0.65;
}
.project-context-arrow {
  margin-left: 4px;
  color: var(--c-text-tertiary);
  font-size: 10px;
}
.project-scope-badge {
  display: inline-flex;
  align-items: center;
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  line-height: 1.4;
  color: var(--c-text-tertiary);
  background: transparent;
  border: 1px dashed var(--c-border);
  border-radius: var(--radius-sm);
  white-space: nowrap;
  flex-shrink: 0;
  user-select: none;
}
.prototype-data-alert {
  margin: 12px 16px 0;
}
.collapse-btn {
  font-size: 16px;
  color: var(--c-text-secondary);
  border-radius: var(--radius-sm);
}

/* 快捷搜索框 */
.header-center {
  flex: 1;
  max-width: 380px;
  margin: 0 16px;
  min-width: 0;
  display: flex;
}
.quick-search-trigger {
  width: 100%;
  height: 30px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  box-shadow: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  transition:
    border-color var(--duration-fast) var(--ease-spring),
    box-shadow var(--duration-fast) var(--ease-spring),
    background-color var(--duration-fast) var(--ease-spring);
  font: inherit;
  text-align: left;
}
.quick-search-trigger:hover {
  background: var(--c-bg-elevated);
  border-color: var(--c-primary-border-hover);
  box-shadow: none;
}
.search-icon {
  font-size: 13px;
  color: var(--c-text-tertiary);
  margin-right: 8px;
}
.search-placeholder {
  font-size: 13px;
  color: var(--c-text-tertiary);
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.search-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 20px;
  min-width: 28px;
  box-sizing: border-box;
  padding: 0 5px;
  font-size: 10px;
  line-height: 1;
  font-family: var(--font-sans);
  border-radius: 4px;
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-secondary);
  opacity: 0.8;
  white-space: nowrap;
  flex-shrink: 0;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.icon-btn {
  font-size: 16px;
  color: var(--c-text-secondary);
  border-radius: var(--radius-sm);
}

.user-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px 4px 4px;
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  font: inherit;
  background: transparent;
  cursor: pointer;
  transition:
    background-color var(--duration-fast) var(--ease-spring),
    border-color var(--duration-fast) var(--ease-spring);
}
.user-chip:hover {
  background: var(--c-bg-subtle);
  border-color: transparent;
}
.user-avatar {
  background: var(--c-text);
  color: var(--c-bg-body);
  font-weight: 600;
  font-size: 12px;
}
.user-details {
  display: flex;
  flex-direction: column;
  text-align: left;
  line-height: 1.25;
}
.user-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text);
}
.user-role {
  font-size: 12px;
  color: var(--c-text-tertiary);
}
.user-caret {
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.app-content {
  min-width: 0;
  padding: var(--space-4);
  background: var(--c-bg-body);
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: calc(100dvh - 48px);
}
.content-card {
  min-width: 0;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

/* 快捷搜索模态框 */
.quick-search-box {
  display: flex;
  flex-direction: column;
}
.quick-search-input-wrap {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--c-border);
}
.quick-search-icon {
  font-size: 18px;
  color: var(--c-primary);
  margin-right: 12px;
}
.quick-search-input {
  font-size: 14px;
  flex: 1;
}
.quick-search-esc {
  border: 0;
  font: inherit;
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--c-bg-subtle);
  color: var(--c-text-tertiary);
  cursor: pointer;
}
.quick-nav-scroll {
  max-height: 380px;
  overflow-y: auto;
}
.quick-nav-section {
  padding: 12px 16px;
}
.quick-nav-section + .quick-nav-section {
  padding-top: 4px;
}
.quick-nav-title {
  font-size: 11px;
  font-weight: 600;
  color: var(--c-text-tertiary);
  margin-bottom: 8px;
}
.quick-nav-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.quick-nav-fallback {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--c-border-subtle);
}
.quick-nav-empty {
  padding: 14px 8px;
  font-size: 12px;
  color: var(--c-text-tertiary);
  text-align: center;
}
.quick-nav-item {
  width: 100%;
  border: 0;
  background: transparent;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: var(--radius-md);
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text);
  cursor: pointer;
  transition:
    background-color var(--duration-fast) var(--ease-standard),
    color var(--duration-fast) var(--ease-standard);
  font-family: inherit;
  text-align: left;
}
.quick-nav-item:hover,
.quick-nav-item.is-active {
  background: var(--c-bg-subtle);
}
.quick-nav-item.is-active {
  color: var(--c-primary);
}
.quick-nav-hint {
  margin-left: auto;
  font-size: 11px;
  color: var(--c-text-tertiary);
  white-space: nowrap;
}
.quick-search-footer {
  padding: 8px 16px;
  border-top: 1px solid var(--c-border-subtle);
  font-size: 11px;
  color: var(--c-text-tertiary);
  text-align: right;
}

.project-context:focus-visible,
.user-chip:focus-visible,
.worker-compact-bar:focus-visible,
.quick-search-trigger:focus-visible,
.quick-search-esc:focus-visible,
.quick-nav-item:focus-visible {
  outline: 2px solid var(--c-primary);
  outline-offset: 2px;
}

@media (min-width: 769px) and (max-width: 1120px) {
  .header-breadcrumb, .user-details, .search-kbd {
    display: none;
  }
  .header-right {
    gap: 4px;
  }
}
@media (max-width: 768px) {
  .app-layout,
  .app-layout :deep(.ant-layout) {
    min-width: 0;
  }

  .app-sider {
    position: fixed;
    inset: 56px auto 0 0;
    z-index: 25;
    height: calc(100vh - 56px);
    box-shadow: var(--shadow-lg);
  }

  .app-sider.ant-layout-sider-collapsed {
    transform: translateX(-100%);
    box-shadow: none;
    min-width: 240px !important;
    width: 240px !important;
    flex: 0 0 240px !important;
  }

  .app-header {
    height: 56px;
    min-height: 56px;
    z-index: 30;
    padding: 8px 12px;
    gap: 8px;
  }

  .header-breadcrumb {
    max-width: 42vw;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .header-center {
    display: none;
  }

  .header-breadcrumb :deep(.ant-breadcrumb-separator) {
    margin-inline: 4px;
  }

  .project-context {
    max-width: 28vw;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .header-right {
    min-width: 0;
    flex-shrink: 0;
    gap: 4px;
  }

  .header-left {
    min-width: 0;
    flex: 1;
  }

  .header-right .icon-btn {
    width: 32px;
    padding-inline: 0;
  }

  .header-right :deep(.ant-select) {
    width: 76px !important;
  }

  .user-chip {
    padding-right: 4px;
  }

  .user-details,
  .user-caret {
    display: none;
  }

  .app-content {
    padding: 12px;
    min-height: calc(100dvh - 56px);
  }

  .content-card {
    min-height: calc(100vh - 80px);
  }
}
@media (max-width: 600px) {
  .header-breadcrumb {
    display: none;
  }
  .project-context {
    max-width: 36vw;
  }
  .project-scope-badge {
    display: none;
  }
}
</style>
