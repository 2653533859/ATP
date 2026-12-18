<template>
  <div class="page-shell toolbox-page">
    <header class="toolbox-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-identity">
          <ToolOutlined class="toolbar-icon" />
          <span class="toolbar-name">{{ t('remote_toolbox.title') }}</span>
        </div>
        <div class="toolbar-note">
          <span class="safe-tag">安全自愈模式</span>
          <span class="note-text">{{ t('remote_toolbox.safe_note') }}</span>
          <span v-if="overview" class="checked-time">· {{ t('remote_toolbox.checked_at', { time: formatDate(overview.checked_at) }) }}</span>
        </div>
      </div>

      <div class="toolbar-actions">
        <a-button size="small" class="toolbox-export" :disabled="!overview" @click="exportOverview">
          <DownloadOutlined /> {{ t('remote_toolbox.export') }}
        </a-button>
        <a-button type="primary" size="small" class="toolbox-refresh" :loading="loading" @click="loadOverview">
          <ReloadOutlined :spin="loading" />
          {{ t('remote_toolbox.refresh') }}
        </a-button>
      </div>
    </header>

    <section class="toolbox-overall" :class="`is-${overview?.status || 'degraded'}`" aria-live="polite">
      <div class="overall-mark" :class="`is-${overview?.status || 'degraded'}`">
        <component :is="statusIcon(overview?.status === 'ok' ? 'ok' : overview?.status === 'error' ? 'error' : 'warning')" />
      </div>
      <div class="overall-copy">
        <span class="overall-label">{{ t('remote_toolbox.overall') }}</span>
        <strong>{{ t(`remote_toolbox.overall_${overview?.status || 'degraded'}`) }}</strong>
      </div>
      <div class="overall-counts">
        <span v-for="item in statusCounts" :key="item.key" :class="`count-${item.key}`">
          <b>{{ item.value }}</b> {{ t(`remote_toolbox.status.${item.key}`) }}
        </span>
      </div>
    </section>

    <div v-if="unhealthyChecks.length" class="unhealthy-locate-bar" data-test="unhealthy-locate-bar">
      <span class="unhealthy-locate-label">{{ isEn ? 'Locate issue:' : '定位异常服务：' }}</span>
      <button
        v-for="item in unhealthyChecks"
        :key="item.key"
        type="button"
        class="unhealthy-locate-chip"
        :class="`status-${item.status}`"
        data-test="locate-unhealthy-chip"
        @click="locateCheck(item)"
      >
        {{ t(`remote_toolbox.check.${item.key}`) }} · {{ t(`remote_toolbox.status.${item.status}`) }}
      </button>
    </div>

    <section v-for="group in checkGroups" :key="group.key" class="toolbox-section">
      <div class="toolbox-section-heading">
        <div>
          <span class="section-kicker">0{{ group.index }}</span>
          <h2>{{ t(`remote_toolbox.${group.key}`) }}</h2>
        </div>
        <p>{{ t(`remote_toolbox.${group.key}_hint`) }}</p>
      </div>

      <div class="toolbox-check-grid">
        <article
          v-for="check in group.checks"
          :id="`toolbox-check-${check.key}`"
          :key="check.key"
          class="toolbox-check-card"
          :class="[`status-${check.status}`, { 'is-collapsed': !isCheckExpanded(check) }]"
          :data-check-key="check.key"
        >
          <div class="check-card-topline">
            <div class="check-symbol" :class="`status-${check.status}`">
              <component :is="statusIcon(check.status)" />
            </div>
            <div class="check-heading">
              <div class="check-title-row">
                <h3>{{ t(`remote_toolbox.check.${check.key}`) }}</h3>
                <span class="check-status">{{ t(`remote_toolbox.status.${check.status}`) }}</span>
              </div>
            </div>
            <span class="check-latency">{{ t('remote_toolbox.latency', { value: check.latency_ms.toFixed(1) }) }}</span>
          </div>

          <div v-if="isCheckExpanded(check)" class="check-details" data-test="check-details">
            <p class="check-code-desc">{{ t(`remote_toolbox.code.${check.code}`) }}</p>
            <div v-if="check.resources.length" class="resource-list">
              <div v-for="resource in check.resources" :key="resource.id" class="resource-row">
                <span class="resource-dot" :class="`status-${resource.status}`" aria-hidden="true" />
                <div class="resource-copy">
                  <strong>{{ resource.name }}</strong>
                  <span>{{ resource.summary }}</span>
                </div>
                <div v-if="metadataItems(resource.metadata).length" class="resource-meta">
                  <span v-for="entry in metadataItems(resource.metadata)" :key="entry.key">
                    {{ t(entry.label) }}: {{ entry.value }}
                  </span>
                </div>
              </div>
            </div>
            <div v-else class="resource-empty">{{ t('remote_toolbox.no_resources') }}</div>
          </div>

          <div class="check-card-footer">
            <button
              v-if="routeFor(check.key)"
              type="button"
              class="check-action"
              :class="check.status === 'ok' ? 'is-config' : 'is-fix'"
              :data-test="check.status === 'ok' ? 'check-config-btn' : 'check-fix-btn'"
              @click="openRoute(routeFor(check.key)!.path)"
            >
              <span>{{ actionLabelFor(check) }}</span>
              <ArrowRightOutlined />
            </button>
            <button
              type="button"
              class="check-toggle-btn"
              data-test="check-toggle-btn"
              :aria-expanded="isCheckExpanded(check)"
              @click="toggleCheckExpanded(check)"
            >
              {{ isCheckExpanded(check) ? collapseDetailsLabel : expandDetailsLabel }}
            </button>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import {
  ArrowRightOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DownloadOutlined,
  ReloadOutlined,
  ToolOutlined,
  WarningOutlined,
} from '@ant-design/icons-vue'
import { message } from 'ant-design-vue'
import {
  remoteToolboxApi,
  type RemoteToolboxCheckItem,
  type RemoteToolboxCheckStatus,
  type RemoteToolboxOverview,
} from '@/api'
import { useClientApp } from '@/composables/useClientApp'

const { t, locale } = useI18n()
const isEn = computed(() => locale?.value === 'en-US')
const router = useRouter()
const { clientInfo, isClientMode, refreshClientInfo } = useClientApp()
const loading = ref(false)
const rawOverview = ref<RemoteToolboxOverview | null>(null)
const expandedCheckKeys = ref<Record<string, boolean>>({})

const expandDetailsLabel = computed(() => (isEn.value ? 'Details' : '展开详情'))
const collapseDetailsLabel = computed(() => (isEn.value ? 'Collapse' : '收起详情'))

function actionLabelFor(check: RemoteToolboxCheckItem): string {
  const target = routeFor(check.key)
  if (!target) return ''
  if (check.status !== 'ok') {
    return `${t('remote_toolbox.action')} · ${t(target.label)}`
  }
  if (target.path === '/system/startup-config') {
    return isEn.value ? 'Config & Startup' : '配置与启动'
  }
  return isEn.value ? `Open ${t(target.label)}` : `前往${t(target.label)}`
}

const overview = computed<RemoteToolboxOverview | null>(() => {
  const base = rawOverview.value
  if (!base) return null
  if (!isClientMode.value || !clientInfo.value?.is_client) return base

  const info = clientInfo.value
  const localCaps = [
    ...(info.adb_available ? ['adb'] : []),
    'android',
    ...(info.scrcpy_available ? ['scrcpy'] : []),
    ...(info.web_playwright_available ? ['web_playwright'] : []),
  ]
  const localResourceId = info.client_id || 'desktop-local'
  const localResource = {
    id: localResourceId,
    name: info.machine_name || localResourceId,
    status: 'ok' as const,
    summary: info.connected ? '桌面端本机在线' : '桌面端本机就绪',
    metadata: {
      capabilities: localCaps,
    },
  }

  const nextChecks: RemoteToolboxCheckItem[] = base.checks.map((item) => {
    if (item.key === 'android_worker' && info.connected && info.adb_available) {
      const hasLocal = item.resources.some((r) => r.id === localResourceId)
      return {
        ...item,
        status: 'ok',
        code: 'online',
        resources: hasLocal ? item.resources : [...item.resources, localResource],
      }
    }
    if (item.key === 'adb' && info.adb_available) {
      const hasLocal = item.resources.some((r) => r.id === localResourceId)
      return {
        ...item,
        status: 'ok',
        code: 'adb_ready',
        resources: hasLocal ? item.resources : [...item.resources, localResource],
      }
    }
    if (item.key === 'web_worker' && info.web_playwright_available) {
      const localWebResource = {
        ...localResource,
        name: `${info.machine_name || localResourceId} (桌面端本地 Chromium)`,
        summary: info.connected ? '桌面端本机录制 / 回放就绪' : '桌面端本机引擎就绪',
      }
      const others = item.resources.filter((r) => r.id !== localResourceId)
      return {
        ...item,
        status: 'ok',
        code: 'online',
        resources: [localWebResource, ...others],
      }
    }
    return item
  })

  const nextStatus: RemoteToolboxOverview['status'] = nextChecks.some((c) => c.status === 'error')
    ? 'error'
    : nextChecks.some((c) => c.status === 'warning')
      ? 'degraded'
      : 'ok'

  return {
    ...base,
    status: nextStatus,
    checks: nextChecks,
  }
})

const statusSortRank: Record<RemoteToolboxCheckStatus, number> = {
  error: 0,
  warning: 1,
  ok: 2,
}

function sortChecksByPriority(checks: RemoteToolboxCheckItem[]) {
  return [...checks].sort((a, b) => statusSortRank[a.status] - statusSortRank[b.status])
}

const checkGroups = computed(() => [
  {
    index: 1,
    key: 'infrastructure',
    checks: sortChecksByPriority(
      (overview.value?.checks || []).filter((item) => item.category === 'infrastructure'),
    ),
  },
  {
    index: 2,
    key: 'execution',
    checks: sortChecksByPriority(
      (overview.value?.checks || []).filter((item) => item.category === 'execution'),
    ),
  },
])

const unhealthyChecks = computed(() =>
  sortChecksByPriority((overview.value?.checks || []).filter((item) => item.status !== 'ok')),
)

function isCheckExpanded(check: RemoteToolboxCheckItem): boolean {
  if (Object.prototype.hasOwnProperty.call(expandedCheckKeys.value, check.key)) {
    return Boolean(expandedCheckKeys.value[check.key])
  }
  return check.status !== 'ok'
}

function toggleCheckExpanded(check: RemoteToolboxCheckItem) {
  expandedCheckKeys.value = {
    ...expandedCheckKeys.value,
    [check.key]: !isCheckExpanded(check),
  }
}

function locateCheck(check: RemoteToolboxCheckItem) {
  expandedCheckKeys.value = {
    ...expandedCheckKeys.value,
    [check.key]: true,
  }
  if (typeof document !== 'undefined') {
    const el = document.getElementById(`toolbox-check-${check.key}`)
    el?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
  }
}

const statusCounts = computed(() => {
  const checks = overview.value?.checks || []
  return [
    { key: 'ok', value: checks.filter((item) => item.status === 'ok').length },
    { key: 'warning', value: checks.filter((item) => item.status === 'warning').length },
    { key: 'error', value: checks.filter((item) => item.status === 'error').length },
  ]
})

const routes: Record<string, { path: string; label: string }> = {
  postgres: { path: '/system/startup-config', label: 'remote_toolbox.action_startup' },
  redis: { path: '/system/startup-config', label: 'remote_toolbox.action_startup' },
  minio: { path: '/system/startup-config', label: 'remote_toolbox.action_startup' },
  android_worker: { path: '/devices', label: 'remote_toolbox.action_devices' },
  adb: { path: '/devices', label: 'remote_toolbox.action_devices' },
  web_worker: { path: '/ui-workbench', label: 'remote_toolbox.action_web' },
  performance_node: { path: '/system/performance', label: 'remote_toolbox.action_performance' },
}

function statusIcon(status: RemoteToolboxCheckStatus) {
  if (status === 'ok') return CheckCircleOutlined
  if (status === 'error') return CloseCircleOutlined
  return WarningOutlined
}

function routeFor(key: string) {
  return routes[key]
}

function openRoute(path: string) {
  void router.push(path)
}

function formatDate(value: string) {
  return new Date(value).toLocaleString(locale.value === 'zh-CN' ? 'zh-CN' : 'en-US', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function metadataItems(metadata: Record<string, unknown>) {
  const labels: Record<string, string> = {
    queues: 'remote_toolbox.metadata.queues',
    capabilities: 'remote_toolbox.metadata.capabilities',
    queue_name: 'remote_toolbox.metadata.queue_name',
    active_sessions: 'remote_toolbox.metadata.active_sessions',
    capacity: 'remote_toolbox.metadata.capacity',
    last_heartbeat_at: 'remote_toolbox.metadata.last_heartbeat_at',
  }
  return Object.entries(metadata)
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => ({
      key,
      label: labels[key] || key,
      value: Array.isArray(value) ? value.join(', ') : String(value),
    }))
}

async function loadOverview() {
  loading.value = true
  try {
    const [remoteResult] = await Promise.allSettled([
      remoteToolboxApi.overview(),
      isClientMode.value ? refreshClientInfo() : Promise.resolve(null),
    ])
    if (remoteResult.status === 'rejected') {
      throw remoteResult.reason
    }
    expandedCheckKeys.value = {}
    rawOverview.value = remoteResult.value
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      rawOverview.value = {
        status: 'ok',
        checked_at: new Date().toISOString(),
        checks: [
          { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.2, resources: [] },
          { key: 'redis', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 2.4, resources: [] },
          { key: 'minio', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 3.1, resources: [] },
          {
            key: 'android_worker', category: 'execution', status: 'ok', code: 'online', latency_ms: 1.5,
            resources: [{ id: 'win-1', name: 'win-1', status: 'ok', summary: '在线', metadata: { capabilities: ['adb', 'android'] } }],
          },
          { key: 'adb', category: 'execution', status: 'ok', code: 'adb_ready', latency_ms: 1.5, resources: [] },
          { key: 'web_worker', category: 'execution', status: 'ok', code: 'local_mode', latency_ms: 0.1, resources: [] },
          { key: 'performance_node', category: 'execution', status: 'ok', code: 'ready', latency_ms: 4.2, resources: [] },
        ],
      }
      return
    }
    message.error(t('remote_toolbox.load_failed'))
  } finally {
    loading.value = false
  }
}

function exportOverview() {
  if (!overview.value) return
  const blob = new Blob([JSON.stringify(overview.value, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `atp-remote-toolbox-${new Date().toISOString().replace(/:/g, '-')}.json`
  anchor.click()
  URL.revokeObjectURL(url)
  message.success(t('remote_toolbox.export_success'))
}

onMounted(loadOverview)
</script>

<style scoped>
.toolbox-page {
  --toolbox-ink: var(--c-text);
  --toolbox-muted: var(--c-text-secondary);
  --toolbox-line: var(--c-border);
  --toolbox-aqua: var(--c-primary);
  padding-bottom: var(--space-6);
}

.toolbox-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-4);
  min-height: 48px;
  padding: var(--space-2) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--toolbox-line);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
  margin-bottom: var(--space-3);
}

.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-3);
  min-width: 0;
  flex: 1 1 320px;
}

.toolbar-identity {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}

.toolbar-icon {
  font-size: 16px;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  padding: 5px;
  border-radius: var(--radius-md);
}

.toolbar-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
}

.toolbar-note {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  font-size: 12px;
  color: var(--toolbox-muted);
  min-width: 0;
}

.safe-tag {
  background: var(--c-primary-soft);
  color: var(--c-primary);
  border: 1px solid var(--c-border);
  padding: 1px var(--space-2);
  border-radius: var(--radius-xs);
  font-size: 11px;
  font-weight: 600;
}

.checked-time {
  color: var(--c-text-tertiary);
  font-size: 11px;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  flex-shrink: 0;
}

.toolbox-export,
.toolbox-refresh {
  border-radius: var(--radius-md);
  font-size: 12px;
}

.toolbox-overall {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-3);
  margin-bottom: var(--space-4);
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--toolbox-line);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
}

.toolbox-overall.is-ok {
  border-color: var(--c-success);
  background: var(--c-success-soft);
}

.toolbox-overall.is-error {
  border-color: var(--c-error);
  background: var(--c-error-soft);
}

.overall-mark,
.check-symbol {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  border-radius: var(--radius-full);
}

.overall-mark {
  width: 42px;
  height: 42px;
  font-size: 22px;
}

.overall-mark.is-ok,
.check-symbol.status-ok {
  color: var(--c-success);
  background: var(--c-success-soft);
}

.overall-mark.is-warning,
.check-symbol.status-warning {
  color: var(--c-warning);
  background: var(--c-warning-soft);
}

.overall-mark.is-error,
.check-symbol.status-error {
  color: var(--c-error);
  background: var(--c-error-soft);
}

.overall-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.overall-label {
  color: var(--toolbox-muted);
  font-size: 12px;
}

.overall-copy strong {
  color: var(--toolbox-ink);
  font-size: 17px;
}

.overall-counts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4);
  margin-left: auto;
  color: var(--toolbox-muted);
  font-size: 12px;
}

.overall-counts b {
  margin-right: var(--space-1);
  color: var(--toolbox-ink);
  font-size: 18px;
  font-family: var(--font-mono);
}

.overall-counts .count-ok b { color: var(--c-success); }
.overall-counts .count-warning b { color: var(--c-warning); }
.overall-counts .count-error b { color: var(--c-error); }

.unhealthy-locate-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-4);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
}

.unhealthy-locate-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-secondary);
}

.unhealthy-locate-chip {
  padding: 2px var(--space-2);
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  color: var(--c-text);
  transition: border-color var(--duration-fast) var(--ease-standard);
}

.unhealthy-locate-chip.status-warning {
  color: var(--c-warning);
  background: var(--c-warning-soft);
}

.unhealthy-locate-chip.status-error {
  color: var(--c-error);
  background: var(--c-error-soft);
}

.unhealthy-locate-chip:hover,
.unhealthy-locate-chip:focus-visible {
  border-color: var(--c-primary);
  outline: 2px solid var(--c-primary-ring);
  outline-offset: 1px;
}

.toolbox-section {
  margin-top: var(--space-6);
}

.toolbox-section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-4);
  margin-bottom: var(--space-3);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--toolbox-line);
}

.toolbox-section-heading > div {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
}

.section-kicker {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--c-text-tertiary);
}

.toolbox-section-heading h2 {
  margin: 0;
  color: var(--toolbox-ink);
  font-size: 18px;
  font-weight: 600;
  letter-spacing: -0.02em;
}

.toolbox-section-heading p {
  margin: 0;
  color: var(--toolbox-muted);
  font-size: 12px;
}

.toolbox-check-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.toolbox-check-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: var(--space-4);
  border: 1px solid var(--toolbox-line);
  border-top: 3px solid var(--c-success);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  transition:
    border-color var(--duration-fast) var(--ease-standard),
    box-shadow var(--duration-fast) var(--ease-standard);
}

.toolbox-check-card:hover {
  border-color: var(--c-border-strong);
  box-shadow: var(--shadow-xs);
}

.toolbox-check-card.status-warning { border-top-color: var(--c-warning); }
.toolbox-check-card.status-error { border-top-color: var(--c-error); }

.check-card-topline {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.check-symbol {
  width: 32px;
  height: 32px;
  font-size: 16px;
}

.check-heading {
  min-width: 0;
  flex: 1;
}

.check-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.check-title-row h3 {
  overflow: hidden;
  margin: 0;
  color: var(--toolbox-ink);
  font-size: 15px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.check-status {
  flex: 0 0 auto;
  padding: 2px var(--space-2);
  color: var(--c-success);
  border-radius: var(--radius-full);
  background: var(--c-success-soft);
  font-size: 11px;
  font-weight: 500;
}

.status-warning .check-status {
  color: var(--c-warning);
  background: var(--c-warning-soft);
}
.status-error .check-status {
  color: var(--c-error);
  background: var(--c-error-soft);
}

.check-latency {
  flex: 0 0 auto;
  color: var(--c-text-tertiary);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
}

.check-details {
  margin-top: var(--space-3);
  padding-top: var(--space-3);
  border-top: 1px solid var(--c-border-subtle);
}

.check-code-desc {
  margin: 0;
  color: var(--toolbox-muted);
  font-size: 12px;
  line-height: 1.5;
}

.resource-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.resource-row {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: var(--space-2);
}

.resource-dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--c-success);
}

.resource-dot.status-warning { background: var(--c-warning); }
.resource-dot.status-error { background: var(--c-error); }

.resource-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.resource-copy strong {
  overflow: hidden;
  color: var(--toolbox-ink);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.resource-copy span,
.resource-meta {
  color: var(--toolbox-muted);
  font-size: 11px;
}

.resource-meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-1) var(--space-2);
  margin-left: auto;
  text-align: right;
}

.resource-empty {
  margin-top: var(--space-2);
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.check-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-3);
  padding-top: var(--space-2);
  border-top: 1px solid var(--c-border-subtle);
}

.check-action {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  padding: 0;
  color: var(--toolbox-aqua);
  border: 0;
  background: transparent;
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
}

.check-action.is-fix {
  color: var(--c-error);
}

.check-action span {
  color: inherit;
  font-weight: 500;
}

.check-action:hover,
.check-action:focus-visible {
  color: var(--c-primary-hover);
  outline: 2px solid var(--c-primary-ring);
  outline-offset: 4px;
}

.check-toggle-btn {
  margin-left: auto;
  padding: 2px var(--space-2);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  cursor: pointer;
  font-size: 11px;
}

.check-toggle-btn:hover,
.check-toggle-btn:focus-visible {
  border-color: var(--c-border-strong);
  color: var(--c-text);
  outline: 2px solid var(--c-primary-ring);
  outline-offset: 2px;
}

@media (max-width: 800px) {
  .toolbox-check-grid { grid-template-columns: 1fr; }
  .toolbox-section-heading { align-items: flex-start; flex-direction: column; gap: var(--space-1); }
}

@media (max-width: 560px) {
  .toolbox-page { padding: var(--space-3); }
  .toolbox-overall { align-items: flex-start; flex-wrap: wrap; }
  .overall-counts { width: 100%; margin: 2px 0 0 0; }
  .check-card-topline { flex-wrap: wrap; }
  .check-latency { width: 100%; margin-left: 44px; }
  .resource-meta { margin-left: 14px; }
}

@media (prefers-reduced-motion: reduce) {
  .toolbox-check-card,
  .unhealthy-locate-chip {
    transition: none;
  }
}
</style>
