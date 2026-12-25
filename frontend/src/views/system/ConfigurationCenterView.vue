<template>
  <div class="configuration-page">
    <header class="configuration-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-identity">
          <SettingOutlined class="toolbar-icon" />
          <h1 class="toolbar-name">{{ t('configuration_center.title') }}</h1>
        </div>
        <div class="toolbar-project">
          <label class="project-filter">
            <span class="sr-only">{{ t('configuration_center.project_filter') }}</span>
            <select :value="selectedProjectId ?? ''" class="project-select-native" @change="changeProject">
              <option value="">{{ t('configuration_center.all_projects') }}</option>
              <option v-for="project in projects" :key="project.id" :value="project.id">
                {{ project.name }}
              </option>
            </select>
          </label>
        </div>
      </div>
      <div class="toolbar-actions">
        <button class="button button-light toolbar-refresh-btn" type="button" :disabled="loading" @click="loadOverview">
          {{ t('configuration_center.refresh') }}
        </button>
      </div>
    </header>

    <div v-if="loadError" class="state-banner state-error" role="alert">
      <span class="state-mark">!</span>
      <span>{{ loadError }}</span>
      <button type="button" class="text-button" @click="loadOverview">{{ t('configuration_center.retry') }}</button>
    </div>

    <section class="metric-strip" aria-label="configuration summary" data-test="resource-overview-metrics">
      <div class="metric-cell">
        <span class="metric-label">{{ t('configuration_center.metrics.domains') }}</span>
        <strong>{{ availableSections.length }}</strong>
        <small>{{ t('configuration_center.metrics.domains_hint') }}</small>
      </div>
      <div class="metric-cell">
        <span class="metric-label">{{ t('configuration_center.metrics.resources') }}</span>
        <strong>{{ resourceCount }}</strong>
        <small>{{ t('configuration_center.metrics.resources_hint') }}</small>
      </div>
      <div class="metric-cell">
        <span class="metric-label">{{ t('configuration_center.metrics.history') }}</span>
        <strong>{{ revisions.length }}</strong>
        <small>{{ t('configuration_center.metrics.history_hint') }}</small>
      </div>
      <div class="metric-cell metric-accent">
        <span class="metric-label">{{ t('configuration_center.metrics.focus') }}</span>
        <strong>{{ selectedResource?.name || t('configuration_center.metrics.none') }}</strong>
        <small>{{ selectedResource ? statusLabel(selectedResource.status) : t('configuration_center.metrics.select_hint') }}</small>
      </div>
    </section>

    <div v-if="loading && !overview" class="loading-state" aria-live="polite">
      <span class="loading-orbit" aria-hidden="true"></span>
      {{ t('configuration_center.loading') }}
    </div>

    <template v-else>
      <nav class="narrow-step-bar" :aria-label="narrowNavAria" data-test="narrow-step-bar">
        <button
          type="button"
          class="narrow-step-pill"
          :class="{ active: narrowStep === 'domains' }"
          data-test="narrow-step-domains"
          @click="narrowStep = 'domains'"
        >
          01 {{ t('configuration_center.domain_kicker') }}
        </button>
        <span class="narrow-step-sep" aria-hidden="true">›</span>
        <button
          type="button"
          class="narrow-step-pill"
          :class="{ active: narrowStep === 'resources' }"
          data-test="narrow-step-resources"
          @click="narrowStep = 'resources'"
        >
          02 {{ t('configuration_center.resource_kicker') }}
        </button>
        <span class="narrow-step-sep" aria-hidden="true">›</span>
        <button
          type="button"
          class="narrow-step-pill"
          :class="{ active: narrowStep === 'detail' }"
          :disabled="!selectedResource"
          data-test="narrow-step-detail"
          @click="narrowStep = 'detail'"
        >
          03 {{ t('configuration_center.detail_kicker') }}
        </button>
      </nav>

      <section class="configuration-layout" :data-narrow-step="narrowStep">
        <aside class="domain-rail" aria-label="configuration domains">
          <div class="rail-heading">
            <span class="section-kicker">{{ t('configuration_center.domain_kicker') }}</span>
            <span class="rail-count">{{ availableSections.length }}</span>
          </div>
          <button
            v-for="(section, index) in sections"
            :key="section.key"
            type="button"
            class="domain-item"
            :class="{ active: section.key === selectedDomainKey, unavailable: !section.available }"
            :disabled="!section.available"
            @click="selectDomain(section.key)"
          >
            <span class="domain-index">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="domain-copy">
              <strong>{{ section.title }}</strong>
              <small>{{ section.description }}</small>
            </span>
            <span class="domain-count">{{ section.available ? section.count : '—' }}</span>
          </button>
          <div class="rail-note">
            <span class="note-dot"></span>
            {{ t('configuration_center.sensitive_note') }}
          </div>
        </aside>

        <main class="resource-pane">
          <button
            type="button"
            class="narrow-back-btn"
            data-test="narrow-back-domains"
            @click="narrowStep = 'domains'"
          >
            ← {{ backToDomainsLabel }}
          </button>
          <div class="pane-heading">
            <div>
              <p class="section-kicker">{{ t('configuration_center.resource_kicker') }}</p>
              <h2>{{ selectedSection?.title || t('configuration_center.resource_title') }}</h2>
              <p>{{ selectedSection?.description || t('configuration_center.resource_hint') }}</p>
            </div>
            <span v-if="selectedSection" class="scope-badge">
              {{ selectedSection.project_scoped ? t('configuration_center.project_scoped') : t('configuration_center.global_scope') }}
            </span>
          </div>

          <div v-if="selectedSection && !selectedSection.available" class="empty-panel">
            <span class="empty-icon">⌁</span>
            <strong>{{ t('configuration_center.unavailable_title') }}</strong>
            <p>{{ t('configuration_center.unavailable_description') }}</p>
          </div>
          <div v-else-if="!resources.length" class="empty-panel">
            <span class="empty-icon">∅</span>
            <strong>{{ t('configuration_center.empty_title') }}</strong>
            <p>{{ t('configuration_center.empty_description') }}</p>
            <button v-if="selectedSection?.route" type="button" class="button button-secondary" @click="openSource(selectedSection.route)">
              {{ t('configuration_center.open_source') }}
            </button>
          </div>
          <div v-else class="resource-list">
            <button
              v-for="resource in resources"
              :key="resourceKey(resource)"
              type="button"
              class="resource-card"
              :class="{ selected: resourceKey(resource) === selectedResourceKey }"
              @click="selectResource(resource)"
            >
              <span class="resource-state" :class="statusClass(resource.status)"></span>
              <span class="resource-main">
                <span class="resource-title-row">
                  <strong>{{ resource.name }}</strong>
                  <span class="status-chip" :class="statusClass(resource.status)">{{ statusLabel(resource.status) }}</span>
                </span>
                <span class="resource-meta">
                  <span>{{ domainLabel(resource.domain) }}</span>
                  <span v-if="resource.project_id">{{ projectName(resource.project_id) }}</span>
                  <span v-if="resource.updated_at">{{ formatDate(resource.updated_at) }}</span>
                </span>
                <span class="summary-row">
                  <span v-for="item in summaryItems(resource)" :key="item.key" class="summary-pill">
                    <small>{{ item.label }}</small>{{ item.value }}
                  </span>
                </span>
              </span>
              <span class="resource-arrow" aria-hidden="true">→</span>
            </button>
          </div>
        </main>

        <aside class="detail-pane" aria-live="polite">
          <button
            type="button"
            class="narrow-back-btn"
            data-test="narrow-back-resources"
            @click="narrowStep = 'resources'"
          >
            ← {{ backToResourcesLabel }}
          </button>
          <div v-if="!selectedResource" class="detail-empty">
            <span class="detail-number">03</span>
            <h2>{{ t('configuration_center.detail_empty_title') }}</h2>
            <p>{{ t('configuration_center.detail_empty_description') }}</p>
          </div>
          <template v-else>
            <div class="detail-heading">
              <div>
                <p class="section-kicker">{{ t('configuration_center.detail_kicker') }}</p>
                <h2>{{ selectedResource.name }}</h2>
              </div>
              <button type="button" class="icon-button" :aria-label="t('configuration_center.open_source')" @click="openSource(selectedResource.route, selectedResource)">↗</button>
            </div>
            <div class="detail-summary">
              <div><span>{{ t('configuration_center.detail_status') }}</span><strong :class="statusClass(selectedResource.status)">{{ statusLabel(selectedResource.status) }}</strong></div>
              <div><span>{{ t('configuration_center.detail_updated') }}</span><strong>{{ selectedResource.updated_at ? formatDate(selectedResource.updated_at) : t('configuration_center.not_available') }}</strong></div>
              <div><span>{{ t('configuration_center.detail_history') }}</span><strong>{{ revisions.length }}</strong></div>
            </div>

            <!-- Read-only Preview & Redacted Export Section -->
            <section class="preview-zone" data-test="preview-zone">
              <div class="timeline-heading">
                <span class="section-kicker">{{ t('configuration_center.timeline_kicker') }}</span>
                <div class="preview-zone-badges">
                  <span class="readonly-pill">{{ readOnlyPreviewBadge }}</span>
                  <span v-if="revisionsLoading" class="mini-loading">{{ t('configuration_center.loading') }}</span>
                </div>
              </div>
              <div v-if="!revisionsLoading && !revisions.length" class="history-empty">
                <strong>{{ t('configuration_center.no_history_title') }}</strong>
                <p>{{ t('configuration_center.no_history_description') }}</p>
              </div>
              <ol v-else class="revision-timeline">
                <li v-for="revision in revisions" :key="revision.id" class="revision-item" :class="{ selected: revision.id === selectedRevisionId }">
                  <button type="button" class="revision-button" @click="selectRevision(revision)">
                    <span class="timeline-dot"></span>
                    <span class="revision-copy">
                      <strong>v{{ revision.id }} · {{ revision.reason || t('configuration_center.default_reason') }}</strong>
                      <small>{{ formatDate(revision.created_at) }} · {{ t('configuration_center.revision_by', { id: revision.created_by || '—' }) }}</small>
                    </span>
                    <span class="revision-arrow">›</span>
                  </button>
                </li>
              </ol>

              <div v-if="diffLoading" class="diff-loading">{{ t('configuration_center.diff_loading') }}</div>
              <section v-else-if="diff" class="diff-card">
                <div class="diff-header">
                  <div>
                    <p class="section-kicker">{{ t('configuration_center.diff_kicker') }}</p>
                    <h3>{{ t('configuration_center.diff_title') }}</h3>
                  </div>
                  <span class="diff-state" :class="diff.changed ? 'changed' : 'same'">
                    {{ diff.changed ? t('configuration_center.changed') : t('configuration_center.unchanged') }}
                  </span>
                </div>
                <p v-if="diff.message" class="diff-message">{{ diff.message }}</p>
                <div class="diff-stats">
                  <span>{{ t('configuration_center.changed_fields', { count: diff.changed_field_count }) }}</span>
                  <span v-if="diff.sensitive_changed_field_count">{{ t('configuration_center.sensitive_fields', { count: diff.sensitive_changed_field_count }) }}</span>
                  <span>{{ diff.current_status === 'available' ? t('configuration_center.current_available') : t('configuration_center.current_missing') }}</span>
                </div>
                <div v-if="diff.impacts.length" class="impact-list">
                  <div v-for="impact in diff.impacts" :key="impact.code" class="impact-item" :class="`impact-${impact.severity}`">
                    <strong>{{ impact.title }}</strong>
                    <p>{{ impact.description }}</p>
                  </div>
                </div>
                <div v-if="diff.changes.length" class="change-list">
                  <div v-for="change in diff.changes" :key="`${change.path}-${change.change_type}`" class="change-item">
                    <code>{{ change.path }}</code>
                    <span v-if="change.sensitive" class="redacted-value">{{ t('configuration_center.redacted') }}</span>
                    <span v-else>{{ displayValue(change.before) }} → {{ displayValue(change.after) }}</span>
                  </div>
                </div>
                <p v-else class="no-change-copy">{{ t('configuration_center.no_change_detail') }}</p>
              </section>

              <div v-if="selectedRevision" class="export-preview-bar" data-test="export-preview-bar">
                <div class="export-preview-actions">
                  <button
                    type="button"
                    class="button button-secondary button-compact"
                    data-test="toggle-payload-preview"
                    @click="payloadPreviewOpen = !payloadPreviewOpen"
                  >
                    {{ payloadPreviewOpen ? hidePayloadPreviewLabel : showPayloadPreviewLabel }}
                  </button>
                  <button
                    type="button"
                    class="button button-secondary button-compact"
                    data-test="export-redacted-json"
                    @click="exportRedactedRevision"
                  >
                    {{ exportRedactedLabel }}
                  </button>
                </div>
                <pre v-if="payloadPreviewOpen" class="payload-preview-code" data-test="payload-preview-code">{{ redactedPayloadPreview }}</pre>
              </div>
            </section>

            <!-- Controlled Apply / Mutate Section (separated from read-only preview/export) -->
            <section
              v-if="selectedResource.can_manage && ((selectedResource.resource_id && isRevisionDomain(selectedResource.domain)) || selectedRevision)"
              class="apply-zone"
              data-test="apply-zone"
            >
              <div class="apply-zone-header">
                <span class="section-kicker">{{ applyZoneTitle }}</span>
              </div>
              <div v-if="selectedResource.resource_id && isRevisionDomain(selectedResource.domain)" class="snapshot-box">
                <label for="revision-reason">{{ t('configuration_center.snapshot_label') }}</label>
                <div class="snapshot-action">
                  <input id="revision-reason" v-model="revisionReason" type="text" :placeholder="t('configuration_center.snapshot_placeholder')" maxlength="512" />
                  <button type="button" class="button button-teal" :disabled="snapshotLoading" @click="createSnapshot">
                    {{ snapshotLoading ? t('configuration_center.saving') : t('configuration_center.snapshot') }}
                  </button>
                </div>
              </div>
              <div v-if="selectedRevision" class="rollback-trigger-row">
                <span class="rollback-trigger-hint">{{ rollbackActionHint }}</span>
                <button type="button" class="button button-danger" @click="openRollback">
                  {{ t('configuration_center.rollback') }}
                </button>
              </div>
            </section>
          </template>
        </aside>
      </section>
    </template>

    <nav
      v-if="governanceLinks.length"
      class="governance-strip"
      :aria-label="t('configuration_center.governance_kicker')"
      data-test="governance-strip"
    >
      <div class="governance-header">
        <span class="section-kicker">{{ t('configuration_center.governance_kicker') }}</span>
        <span class="governance-copy" :title="t('configuration_center.governance_description')">{{ compactGovernanceHint }}</span>
      </div>
      <div class="governance-links">
        <button v-for="link in governanceLinks" :key="link.path" type="button" class="governance-link" @click="openGovernance(link.path)">
          {{ t(link.labelKey) }} <span aria-hidden="true">↗</span>
        </button>
      </div>
    </nav>

    <div v-if="rollbackOpen" class="modal-backdrop" role="presentation" @click.self="rollbackOpen = false">
      <section class="rollback-modal" role="dialog" aria-modal="true" :aria-labelledby="'rollback-title'">
        <div class="modal-warning">!</div>
        <p class="section-kicker">{{ t('configuration_center.rollback_kicker') }}</p>
        <h2 id="rollback-title">{{ t('configuration_center.rollback_title') }}</h2>
        <p>{{ t('configuration_center.rollback_description', { name: selectedResource?.name || '' }) }}</p>
        <div class="rollback-source">
          <span>{{ t('configuration_center.rollback_source') }}</span>
          <strong>v{{ selectedRevision?.id }} · {{ selectedRevision ? formatDate(selectedRevision.created_at) : '' }}</strong>
        </div>
        <label class="confirmation-field">
          <span>{{ t('configuration_center.rollback_confirmation') }}</span>
          <input v-model="rollbackToken" type="text" autocomplete="off" :placeholder="t('configuration_center.rollback_placeholder')" @keyup.esc="rollbackOpen = false" />
        </label>
        <div class="modal-actions">
          <button type="button" class="button button-secondary" @click="rollbackOpen = false">{{ t('configuration_center.cancel') }}</button>
          <button type="button" class="button button-danger" :disabled="rollbackToken !== 'ROLLBACK' || rollbackLoading" @click="confirmRollback">
            {{ rollbackLoading ? t('configuration_center.rolling_back') : t('configuration_center.confirm_rollback') }}
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { message } from 'ant-design-vue'
import { SettingOutlined } from '@ant-design/icons-vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { hasAnyRole, type UserRole } from '@/utils/permissions'
import {
  configurationCenterApi,
  projectApi,
  type ConfigurationEntryItem,
  type ConfigurationRevisionDiff,
  type ConfigurationRevisionItem,
  type ConfigurationSnapshotDomain,
  type ConfigurationCenterOverview,
  type ConfigurationSectionItem,
  type ProjectItem,
} from '@/api'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const router = useRouter()
const auth = useAuthStore()
const projects = ref<ProjectItem[]>([])
const selectedProjectId = ref<number | null>(null)
const overview = ref<ConfigurationCenterOverview | null>(null)
const loading = ref(false)
const loadError = ref('')
const selectedDomainKey = ref('')
const selectedResourceKey = ref('')
const revisions = ref<ConfigurationRevisionItem[]>([])
const selectedRevisionId = ref<number | null>(null)
const diff = ref<ConfigurationRevisionDiff | null>(null)
const revisionsLoading = ref(false)
const diffLoading = ref(false)
const snapshotLoading = ref(false)
const revisionReason = ref('')
const rollbackOpen = ref(false)
const rollbackToken = ref('')
const rollbackLoading = ref(false)
const narrowStep = ref<'domains' | 'resources' | 'detail'>('resources')
const payloadPreviewOpen = ref(false)
let revisionsRequestSequence = 0
let diffRequestSequence = 0
let overviewRequestSeq = 0

const narrowNavAria = computed(() => (isEn.value ? 'Configuration steps' : '配置导航层级'))
const backToDomainsLabel = computed(() => (isEn.value ? 'Back to domains' : '返回配置域'))
const backToResourcesLabel = computed(() => (isEn.value ? 'Back to resources' : '返回资源清单'))
const readOnlyPreviewBadge = computed(() => (isEn.value ? 'Read-only preview' : '只读预览'))
const showPayloadPreviewLabel = computed(() => (isEn.value ? 'Preview redacted JSON' : '查看脱敏快照预览'))
const hidePayloadPreviewLabel = computed(() => (isEn.value ? 'Hide redacted JSON' : '收起脱敏预览'))
const exportRedactedLabel = computed(() => (isEn.value ? 'Export redacted JSON' : '导出脱敏预览'))
const applyZoneTitle = computed(() => (isEn.value ? 'Controlled Actions' : '受控变更操作'))
const rollbackActionHint = computed(() =>
  isEn.value ? 'Applies the selected revision after explicit confirmation.' : '需二次确认 ROLLBACK 后才执行回退',
)
const compactGovernanceHint = computed(() =>
  isEn.value ? 'Admin governance shortcuts' : '按原有权限跳转治理模块',
)

const governanceTargets: Array<{ path: string; labelKey: string; roles: UserRole[] }> = [
  { path: '/system/users', labelKey: 'menu.system.users', roles: ['admin'] },
  { path: '/system/audit-logs', labelKey: 'menu.system.audit_logs', roles: ['admin'] },
  { path: '/system/run-retention', labelKey: 'menu.system.run_retention', roles: ['admin'] },
  { path: '/system/dashboard-alerts', labelKey: 'menu.system.dashboard_alerts', roles: ['admin'] },
]

const governanceLinks = computed(() => governanceTargets.filter((target) => hasAnyRole(auth.user?.role, target.roles)))

const supportedRevisionDomains = new Set<ConfigurationSnapshotDomain>([
  'environment', 'global_variable', 'ai_llm', 'storage_policy', 'notification', 'performance_node',
])

const sections = computed(() => overview.value?.sections || [])
const availableSections = computed(() => sections.value.filter((section) => section.available))
const selectedSection = computed<ConfigurationSectionItem | null>(() =>
  sections.value.find((section) => section.key === selectedDomainKey.value) || availableSections.value[0] || null,
)
const resources = computed(() => selectedSection.value?.entries || [])
const selectedResource = computed<ConfigurationEntryItem | null>(() =>
  resources.value.find((resource) => resourceKey(resource) === selectedResourceKey.value) || resources.value[0] || null,
)
const resourceCount = computed(() => availableSections.value.reduce((sum, section) => sum + section.count, 0))
const selectedRevision = computed(() => revisions.value.find((revision) => revision.id === selectedRevisionId.value) || null)
const redactedPayloadPreview = computed(() =>
  selectedRevision.value ? JSON.stringify(selectedRevision.value.redacted_payload ?? {}, null, 2) : '',
)

function errorMessage(error: unknown, fallback: string) {
  if (typeof error === 'string' && error.trim()) return error
  if (error && typeof error === 'object' && 'message' in error) {
    const detail = (error as { message?: unknown }).message
    if (typeof detail === 'string' && detail.trim()) return detail
  }
  return fallback
}

function resourceKey(resource: ConfigurationEntryItem) {
  return `${resource.domain}:${resource.resource_id ?? 'global'}:${resource.project_id ?? 'all'}`
}

function projectName(projectId: number) {
  return projects.value.find((project) => project.id === projectId)?.name || `#${projectId}`
}

function domainLabel(domain: string) {
  const key = `configuration_center.domains.${domain}`
  const label = t(key)
  return label === key ? domain : label
}

function statusLabel(status: string) {
  const key = `configuration_center.status.${status}`
  const label = t(key)
  return label === key ? status : label
}

function statusClass(status: string) {
  if (['enabled', 'active', 'online', 'ok', 'healthy'].includes(status)) return 'status-good'
  if (['warning', 'degraded', 'pending'].includes(status)) return 'status-warning'
  if (['disabled', 'offline', 'missing', 'error'].includes(status)) return 'status-bad'
  return 'status-neutral'
}

function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(date)
}

function displayValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function summaryItems(resource: ConfigurationEntryItem) {
  const labels: Record<string, string> = {
    provider: t('configuration_center.summary.provider'),
    model_name: t('configuration_center.summary.model'),
    prefix: t('configuration_center.summary.prefix'),
    retention_days: t('configuration_center.summary.retention'),
    queue_name: t('configuration_center.summary.queue'),
    node_id: t('configuration_center.summary.node'),
    enabled: t('configuration_center.summary.enabled'),
    has_api_key: t('configuration_center.summary.has_api_key'),
    variable_count: t('configuration_center.summary.variable_count'),
    channel: t('configuration_center.summary.channel'),
  }
  return Object.entries(resource.summary).slice(0, 3).map(([key, value]) => ({
    key,
    label: labels[key] || key,
    value: Array.isArray(value) ? value.join(', ') : displayValue(value),
  }))
}

function isRevisionDomain(domain: string): domain is ConfigurationSnapshotDomain {
  return supportedRevisionDomains.has(domain as ConfigurationSnapshotDomain)
}

function selectDomain(domainKey: string) {
  if (selectedDomainKey.value !== domainKey) {
    selectedDomainKey.value = domainKey
    selectFirstResource()
  }
  narrowStep.value = 'resources'
}

function selectFirstResource() {
  const nextSection = selectedSection.value
  selectedResourceKey.value = nextSection?.entries[0] ? resourceKey(nextSection.entries[0]) : ''
  selectedRevisionId.value = null
  diff.value = null
  payloadPreviewOpen.value = false
  if (selectedResource.value) void loadRevisions(selectedResource.value)
  else {
    revisionsRequestSequence += 1
    revisionsLoading.value = false
    revisions.value = []
  }
}

function selectResource(resource: ConfigurationEntryItem) {
  selectedResourceKey.value = resourceKey(resource)
  selectedRevisionId.value = null
  diff.value = null
  payloadPreviewOpen.value = false
  narrowStep.value = 'detail'
  return loadRevisions(resource)
}

function exportRedactedRevision() {
  const revision = selectedRevision.value
  if (!revision) return
  const payload = {
    revision_id: revision.id,
    domain: revision.domain,
    resource_id: revision.resource_id,
    resource_name: revision.resource_name,
    created_at: revision.created_at,
    reason: revision.reason || null,
    redacted_payload: revision.redacted_payload ?? {},
  }
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `config-${revision.domain}-v${revision.id}-redacted.json`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
  message.success(isEn.value ? 'Redacted preview exported' : '已导出脱敏配置预览')
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
  } catch (error) {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      return
    }
    message.error(errorMessage(error, t('configuration_center.projects_load_failed')))
  }
}

async function loadOverview() {
  const requestSeq = ++overviewRequestSeq
  const targetProjectId = selectedProjectId.value
  loading.value = true
  loadError.value = ''
  try {
    const nextOverview = await configurationCenterApi.overview(targetProjectId)
    if (requestSeq !== overviewRequestSeq || selectedProjectId.value !== targetProjectId) return
    overview.value = nextOverview
    const selectedStillExists = sections.value.some((section) => section.key === selectedDomainKey.value && section.available)
    if (!selectedStillExists) selectedDomainKey.value = availableSections.value[0]?.key || ''
    selectFirstResource()
  } catch (error) {
    if (requestSeq !== overviewRequestSeq || selectedProjectId.value !== targetProjectId) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      overview.value = {
        checked_at: new Date().toISOString(),
        project_id: selectedProjectId.value,
        sections: [
          { key: 'environment', title: '环境配置', description: '项目运行环境', route: '/system/environments', project_scoped: true, readonly: false, available: true, count: 2, entries: [] },
          { key: 'ai_llm', title: 'AI 模型配置', description: '大模型与推理参数', route: '/system/ai-llm-configs', project_scoped: false, readonly: false, available: true, count: 1, entries: [] },
          { key: 'notifications', title: '通知渠道', description: '钉钉 / 飞书 / 邮件', route: '/system/notifications', project_scoped: true, readonly: false, available: true, count: 3, entries: [] },
          { key: 'bug_trackers', title: '缺陷协同', description: 'Jira / TAPD / 禅道', route: '/system/bug-trackers', project_scoped: true, readonly: false, available: true, count: 1, entries: [] },
        ],
      }
      loadError.value = ''
      selectedDomainKey.value = 'environment'
      return
    }
    loadError.value = errorMessage(error, t('configuration_center.load_failed'))
  } finally {
    if (requestSeq === overviewRequestSeq) {
      loading.value = false
    }
  }
}

async function loadRevisions(resource: ConfigurationEntryItem) {
  const requestSequence = ++revisionsRequestSequence
  const requestedResourceKey = resourceKey(resource)
  revisions.value = []
  if (!resource.resource_id || !isRevisionDomain(resource.domain)) {
    revisionsLoading.value = false
    return
  }
  revisionsLoading.value = true
  try {
    const nextRevisions = await configurationCenterApi.revisions({
      domain: resource.domain,
      resource_id: resource.resource_id,
      project_id: resource.project_id,
      limit: 50,
    })
    if (requestSequence !== revisionsRequestSequence || requestedResourceKey !== selectedResourceKey.value) return
    revisions.value = nextRevisions
  } catch (error) {
    if (requestSequence !== revisionsRequestSequence || requestedResourceKey !== selectedResourceKey.value) return
    message.error(errorMessage(error, t('configuration_center.history_failed')))
  } finally {
    if (requestSequence === revisionsRequestSequence) revisionsLoading.value = false
  }
}

async function selectRevision(revision: ConfigurationRevisionItem) {
  const requestSequence = ++diffRequestSequence
  selectedRevisionId.value = revision.id
  payloadPreviewOpen.value = false
  diffLoading.value = true
  diff.value = null
  try {
    const nextDiff = await configurationCenterApi.diff(revision.id)
    if (requestSequence !== diffRequestSequence || revision.id !== selectedRevisionId.value) return
    diff.value = nextDiff
  } catch (error) {
    if (requestSequence !== diffRequestSequence || revision.id !== selectedRevisionId.value) return
    message.error(errorMessage(error, t('configuration_center.diff_failed')))
  } finally {
    if (requestSequence === diffRequestSequence) diffLoading.value = false
  }
}

async function createSnapshot() {
  const resource = selectedResource.value
  if (!resource?.resource_id || !isRevisionDomain(resource.domain)) return
  const targetKey = resourceKey(resource)
  snapshotLoading.value = true
  try {
    const revision = await configurationCenterApi.createRevision({
      domain: resource.domain,
      resource_id: resource.resource_id,
      reason: revisionReason.value.trim() || undefined,
    })
    message.success(t('configuration_center.snapshot_success'))
    revisionReason.value = ''
    if (selectedResourceKey.value !== targetKey) return
    await loadRevisions(resource)
    if (selectedResourceKey.value !== targetKey) return
    await selectRevision(revision)
  } catch (error) {
    message.error(errorMessage(error, t('configuration_center.snapshot_failed')))
  } finally {
    snapshotLoading.value = false
  }
}

function openSource(route: string, resource?: ConfigurationEntryItem) {
  const projectId = resource?.project_id
  void router.push(projectId ? { path: route, query: { project_id: String(projectId) } } : route)
}

function openGovernance(path: string) {
  void router.push(path)
}

function openRollback() {
  if (!selectedRevision.value) return
  rollbackToken.value = ''
  rollbackOpen.value = true
}

async function confirmRollback() {
  if (rollbackToken.value !== 'ROLLBACK' || !selectedRevision.value) return
  rollbackLoading.value = true
  try {
    const result = await configurationCenterApi.rollback(selectedRevision.value.id)
    message.success(result.message || t('configuration_center.rollback_success'))
    rollbackOpen.value = false
    rollbackToken.value = ''
    await loadOverview()
    const resource = sections.value.flatMap((section) => section.entries).find((item) => item.domain === result.domain && item.resource_id === result.resource_id)
    if (resource) {
      await selectResource(resource)
      const restored = revisions.value.find((revision) => revision.id === result.revision.id)
      if (restored) await selectRevision(restored)
    }
  } catch (error) {
    message.error(errorMessage(error, t('configuration_center.rollback_failed')))
  } finally {
    rollbackLoading.value = false
  }
}

function changeProject(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  selectedProjectId.value = value ? Number(value) : null
  void loadOverview()
}

onMounted(async () => {
  await loadProjects()
  await loadOverview()
})
</script>

<style scoped>
.configuration-page {
  --ink: var(--c-text);
  --muted: var(--c-text-secondary);
  --line: var(--c-border);
  --paper: var(--c-bg-elevated);
  --teal: var(--c-primary);
  --teal-dark: var(--c-primary-hover);
  --amber: var(--c-warning);
  --red: var(--c-error);
  color: var(--ink);
  min-height: calc(100dvh - 80px);
  padding: var(--space-4) var(--space-5) var(--space-6);
  background: var(--c-bg-body);
}
.configuration-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-3);
  min-height: 48px;
  max-width: 1600px;
  margin: 0 auto var(--space-3);
  padding: var(--space-2) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
  flex: 1 1 260px;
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
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.project-select-native {
  min-height: 32px;
  height: 32px;
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
  color: var(--ink);
  padding: 0 var(--space-2);
  font-size: 12px;
  outline: none;
}
.toolbar-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-shrink: 0;
}
.toolbar-refresh-btn {
  min-height: 32px;
  height: 32px;
  padding: 0 var(--space-3);
  font-size: 12px;
  border-radius: var(--radius-md);
  border: none;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}
.governance-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  max-width: 1600px;
  margin: var(--space-3) auto 0;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  padding: var(--space-2) var(--space-3);
}
.governance-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.governance-copy {
  color: var(--muted);
  font-size: 12px;
}
.governance-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-2);
}
.governance-link {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  padding: var(--space-1) var(--space-2);
  color: var(--c-primary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  transition: border-color var(--duration-fast) ease, background-color var(--duration-fast) ease;
}
.governance-link:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}
.project-filter { display: grid; gap: var(--space-1); color: var(--muted); font-size: 11px; font-weight: 600; }
select, input { min-height: 36px; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--c-bg-elevated); color: var(--ink); padding: 0 var(--space-3); font: inherit; outline: none; }
select:focus, input:focus, button:focus-visible { border-color: var(--c-primary); box-shadow: 0 0 0 2px var(--c-primary-soft); outline: none; }
.button { min-height: 34px; border: 1px solid transparent; border-radius: var(--radius-md); padding: 0 var(--space-3); cursor: pointer; font: inherit; font-size: 13px; font-weight: 600; transition: background-color var(--duration-fast) ease, border-color var(--duration-fast) ease; }
.button-compact { min-height: 30px; font-size: 12px; padding: 0 var(--space-2); }
.button:disabled { cursor: not-allowed; opacity: .52; }
.button-light { border-color: var(--c-border); background: var(--c-primary-solid); color: var(--ds-color-on-primary); }
.button-secondary { border-color: var(--line); background: var(--c-bg-elevated); color: var(--ink); }
.button-teal { background: var(--c-primary-solid); color: var(--ds-color-on-primary); }
.button-danger { background: var(--c-error-solid); color: var(--ds-color-on-primary); }
.text-button, .icon-button { border: 0; background: transparent; color: var(--c-primary); cursor: pointer; font: inherit; font-weight: 600; }
.state-banner { display: flex; align-items: center; gap: var(--space-2); max-width: 1600px; margin: 0 auto var(--space-3); border: 1px solid var(--c-error); border-radius: var(--radius-md); background: var(--c-error-soft); padding: var(--space-2) var(--space-3); color: var(--c-error); font-size: 13px; }
.state-mark, .modal-warning { display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; background: var(--c-error-solid); color: var(--ds-color-on-primary); font-weight: 600; }
.state-banner .text-button { margin-left: auto; color: var(--c-error); }
.metric-strip { display: grid; grid-template-columns: repeat(4, 1fr); max-width: 1600px; margin: 0 auto var(--space-3); overflow: hidden; border: 1px solid var(--c-border); border-radius: var(--radius-lg); background: var(--c-bg-elevated); }
.metric-cell { min-height: 78px; border-right: 1px solid var(--c-border); padding: var(--space-3) var(--space-4); }
.metric-cell:last-child { border-right: 0; }
.metric-label { display: block; font-size: 11px; color: var(--muted); margin-bottom: var(--space-1); font-weight: 500; }
.metric-cell strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 22px; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }
.metric-cell small { color: var(--muted); font-size: 11px; }
.metric-accent strong { color: var(--teal); font-size: 16px; }
.loading-state { display: grid; place-items: center; gap: var(--space-3); min-height: 360px; color: var(--muted); }
.loading-orbit { width: 27px; height: 27px; border: 3px solid var(--c-border); border-top-color: var(--teal); border-radius: 50%; animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.narrow-step-bar {
  display: none;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
  max-width: 1600px;
  margin: 0 auto var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
}

.narrow-step-pill {
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  color: var(--c-text-secondary);
  padding: var(--space-1) var(--space-2);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.narrow-step-pill.active {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
  color: var(--c-primary);
  font-weight: 600;
}

.narrow-step-pill:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.narrow-step-sep {
  color: var(--c-text-tertiary);
  font-size: 12px;
}

.narrow-back-btn {
  display: none;
  align-items: center;
  gap: var(--space-1);
  margin-bottom: var(--space-3);
  padding: var(--space-1) var(--space-2);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-subtle);
  color: var(--c-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.configuration-layout { display: grid; grid-template-columns: minmax(210px, .7fr) minmax(360px, 1.25fr) minmax(360px, 1fr); max-width: 1600px; min-height: 560px; margin: 0 auto; overflow: hidden; border: 1px solid var(--c-border); border-radius: var(--radius-lg); background: var(--c-bg-elevated); box-shadow: var(--shadow-xs); }
.domain-rail, .resource-pane, .detail-pane { min-width: 0; padding: var(--space-4); }
.domain-rail { border-right: 1px solid var(--c-border); background: var(--c-bg-subtle); }
.rail-heading, .timeline-heading, .resource-title-row, .detail-heading, .diff-header, .modal-actions { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.rail-count, .scope-badge { border-radius: var(--radius-sm); background: var(--c-primary-soft); padding: 3px var(--space-2); color: var(--c-primary); font-size: 11px; font-weight: 600; font-variant-numeric: tabular-nums; }
.domain-item { display: grid; grid-template-columns: 24px 1fr auto; align-items: start; gap: var(--space-2); width: 100%; margin-top: var(--space-2); border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; padding: var(--space-2); color: inherit; cursor: pointer; text-align: left; }
.domain-item:hover:not(:disabled) { background: var(--c-primary-soft); }
.domain-item.active { border-color: var(--c-primary); background: var(--c-bg-elevated); box-shadow: var(--shadow-xs); }
.domain-item:disabled { cursor: not-allowed; opacity: .45; }
.domain-index { color: var(--c-primary); font-family: var(--font-mono); font-size: 11px; }
.domain-copy { display: grid; gap: var(--space-1); }
.domain-copy strong { font-size: 13px; }
.domain-copy small { color: var(--muted); font-size: 11px; line-height: 1.35; }
.domain-count { color: var(--muted); font-family: var(--font-mono); font-size: 12px; }
.rail-note { display: flex; gap: var(--space-2); margin-top: var(--space-5); border-top: 1px solid var(--line); padding-top: var(--space-3); color: var(--muted); font-size: 11px; line-height: 1.5; }
.note-dot { flex: 0 0 auto; width: 7px; height: 7px; margin-top: 4px; border-radius: 50%; background: var(--amber); }
.resource-pane { border-right: 1px solid var(--line); background: var(--c-bg-elevated); }
.pane-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); margin-bottom: var(--space-4); }
.pane-heading h2, .detail-heading h2, .detail-empty h2 { margin: var(--space-1) 0; font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }
.pane-heading p:not(.section-kicker) { margin-bottom: 0; color: var(--muted); font-size: 12px; line-height: 1.45; }
.resource-list { display: grid; gap: var(--space-2); }
.resource-card { display: grid; grid-template-columns: 6px 1fr auto; gap: var(--space-3); align-items: center; width: 100%; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--c-bg-subtle); padding: var(--space-3); color: inherit; cursor: pointer; text-align: left; transition: border-color var(--duration-fast) ease, background-color var(--duration-fast) ease; }
.resource-card:hover { border-color: var(--c-border-strong); background: var(--c-bg-elevated); }
.resource-card.selected { border-color: var(--c-primary); background: var(--c-primary-soft); box-shadow: var(--shadow-xs); }
.resource-state { align-self: stretch; width: 4px; border-radius: var(--radius-full); background: var(--c-border-strong); }
.resource-state.status-good { background: var(--c-success); }
.resource-state.status-warning { background: var(--c-warning); }
.resource-state.status-bad { background: var(--c-error); }
.resource-main { min-width: 0; }
.resource-title-row strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; font-weight: 600; }
.status-chip, .diff-state { flex: 0 0 auto; border-radius: var(--radius-xs); padding: 2px 6px; font-size: 10px; font-weight: 600; }
.status-good, .diff-state.same { color: var(--c-success); }
.status-chip.status-good, .diff-state.same { background: var(--c-success-soft); }
.status-warning { color: var(--c-warning); }
.status-chip.status-warning { background: var(--c-warning-soft); }
.status-bad, .diff-state.changed { color: var(--c-error); }
.status-chip.status-bad, .diff-state.changed { background: var(--c-error-soft); }
.status-neutral { color: var(--muted); }
.status-chip.status-neutral { background: var(--c-bg-muted); }
.resource-meta, .summary-row { display: flex; flex-wrap: wrap; gap: var(--space-2); color: var(--muted); font-size: 10px; }
.resource-meta { margin-top: 6px; }
.resource-meta span + span::before { content: '·'; margin-right: var(--space-2); }
.summary-row { margin-top: var(--space-2); }
.summary-pill { border: 1px solid var(--c-border); border-radius: var(--radius-xs); background: var(--c-bg-elevated); padding: 2px 6px; }
.summary-pill small { margin-right: var(--space-1); color: var(--muted); }
.resource-arrow { color: var(--c-text-tertiary); font-size: 18px; }
.empty-panel, .detail-empty, .history-empty { display: grid; place-items: center; min-height: 240px; padding: var(--space-5); text-align: center; }
.empty-icon { color: var(--c-text-tertiary); font-size: 48px; font-weight: 200; }
.empty-panel strong, .detail-empty h2, .history-empty strong { margin-top: var(--space-2); }
.empty-panel p, .detail-empty p, .history-empty p { max-width: 280px; margin: 6px 0 var(--space-4); color: var(--muted); font-size: 12px; line-height: 1.55; }
.detail-pane { display: flex; flex-direction: column; gap: var(--space-3); background: var(--c-bg-elevated); }
.detail-heading { align-items: flex-start; }
.icon-button { width: 33px; height: 33px; border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--c-bg-elevated); color: var(--teal); font-size: 17px; }
.detail-summary { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-2); border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); padding: var(--space-3) 0; }
.detail-summary div { display: grid; gap: var(--space-1); min-width: 0; }
.detail-summary span { color: var(--muted); font-size: 10px; }
.detail-summary strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }

.preview-zone {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-subtle);
  padding: var(--space-3);
}

.preview-zone-badges {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.readonly-pill {
  padding: 2px 6px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border);
  background: var(--c-bg-elevated);
  color: var(--c-text-secondary);
  font-size: 11px;
  font-weight: 600;
}

.export-preview-bar {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px dashed var(--c-border);
}

.export-preview-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.payload-preview-code {
  margin: 0;
  max-height: 220px;
  overflow: auto;
  padding: var(--space-2);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-bg-elevated);
  color: var(--c-text);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
}

.apply-zone {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-elevated);
  padding: var(--space-3);
}

.apply-zone-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.rollback-trigger-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--c-border-subtle);
}

.rollback-trigger-hint {
  color: var(--c-text-secondary);
  font-size: 11px;
}

.snapshot-box { border: 1px solid var(--c-border); border-radius: var(--radius-md); background: var(--c-bg-subtle); padding: var(--space-3); }
.snapshot-box label, .confirmation-field span { display: block; margin-bottom: 6px; color: var(--c-text-secondary); font-size: 11px; font-weight: 600; }
.snapshot-action { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.snapshot-action input { flex: 1 1 160px; min-width: 0; }
.snapshot-action .button { padding: 0 var(--space-3); }
.timeline-heading { margin: 0; }
.mini-loading, .diff-loading { color: var(--muted); font-size: 11px; }
.revision-timeline { position: relative; margin: 0; padding: 0; list-style: none; }
.revision-timeline::before { position: absolute; top: 10px; bottom: 10px; left: 5px; width: 1px; background: var(--c-border); content: ''; }
.revision-item { position: relative; }
.revision-button { display: grid; grid-template-columns: 11px 1fr auto; align-items: center; gap: var(--space-2); width: 100%; border: 0; border-radius: var(--radius-sm); background: transparent; padding: var(--space-2) 6px var(--space-2) 0; color: inherit; cursor: pointer; text-align: left; }
.revision-button:hover, .revision-item.selected .revision-button { background: var(--c-bg-elevated); }
.timeline-dot { z-index: 1; width: 9px; height: 9px; border-radius: 50%; background: var(--c-primary); }
.revision-copy { display: grid; gap: var(--space-1); min-width: 0; }
.revision-copy strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.revision-copy small { color: var(--muted); font-size: 10px; }
.revision-arrow { color: var(--c-text-tertiary); font-size: 18px; }
.diff-card { border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--c-bg-elevated); padding: var(--space-3); }
.diff-header h3 { margin: var(--space-1) 0 0; font-size: 15px; }
.diff-state { color: var(--teal-dark); }
.diff-message, .no-change-copy { margin: var(--space-2) 0 0; color: var(--muted); font-size: 11px; line-height: 1.5; }
.diff-stats { display: flex; flex-wrap: wrap; gap: 6px; margin: var(--space-3) 0; }
.diff-stats span { border-radius: var(--radius-xs); background: var(--c-bg-subtle); padding: var(--space-1) 6px; color: var(--muted); font-size: 10px; }
.impact-list, .change-list { display: grid; gap: 6px; margin-bottom: var(--space-3); }
.impact-item { border-left: 3px solid var(--c-warning); background: var(--c-warning-soft); padding: var(--space-2); }
.impact-item.impact-high { border-left-color: var(--c-error); background: var(--c-error-soft); }
.impact-item.impact-low { border-left-color: var(--c-success); background: var(--c-success-soft); }
.impact-item strong { font-size: 11px; font-weight: 600; }
.impact-item p { margin: 3px 0 0; color: var(--muted); font-size: 10px; line-height: 1.45; }
.change-item { display: grid; gap: var(--space-1); border-bottom: 1px solid var(--c-border-subtle); padding: 6px 0; color: var(--muted); font-size: 10px; }
.change-item code { color: var(--c-primary); font-size: 10px; }
.redacted-value { color: var(--c-warning); font-weight: 600; }
.modal-backdrop { position: fixed; z-index: 30; inset: 0; display: grid; place-items: center; background: var(--c-mask-bg); padding: var(--space-5); }
.rollback-modal { width: min(450px, 100%); border: 1px solid var(--c-border); border-radius: var(--radius-lg); background: var(--c-bg-elevated); padding: var(--space-5); box-shadow: var(--shadow-lg); }
.rollback-modal h2 { margin: 6px 0; font-size: 20px; font-weight: 600; letter-spacing: -0.02em; }
.rollback-modal > p:not(.section-kicker) { color: var(--muted); font-size: 13px; line-height: 1.6; }
.rollback-source { display: flex; justify-content: space-between; gap: var(--space-2); margin: var(--space-4) 0; border-radius: var(--radius-md); background: var(--c-bg-subtle); padding: var(--space-2); color: var(--muted); font-size: 11px; }
.rollback-source strong { color: var(--ink); }
.confirmation-field input { width: 100%; box-sizing: border-box; }
.modal-actions { justify-content: flex-end; margin-top: var(--space-5); }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; } }

@media (max-width: 1220px) and (min-width: 1025px) {
  .configuration-layout { grid-template-columns: 200px minmax(320px, 1fr); }
  .detail-pane { grid-column: 1 / -1; border-top: 1px solid var(--line); border-right: 0; }
}

@media (max-width: 1024px) {
  .narrow-step-bar { display: flex; }
  .narrow-back-btn { display: inline-flex; }
  .configuration-layout { display: block; min-height: 440px; }
  .domain-rail, .resource-pane, .detail-pane { border-right: 0; }
  .configuration-layout[data-narrow-step='domains'] .resource-pane,
  .configuration-layout[data-narrow-step='domains'] .detail-pane { display: none; }
  .configuration-layout[data-narrow-step='resources'] .domain-rail,
  .configuration-layout[data-narrow-step='resources'] .detail-pane { display: none; }
  .configuration-layout[data-narrow-step='detail'] .domain-rail,
  .configuration-layout[data-narrow-step='detail'] .resource-pane { display: none; }
}

@media (max-width: 760px) {
  .configuration-page { padding: var(--space-4) var(--space-3) var(--space-5); }
  .governance-strip { display: grid; align-items: stretch; }
  .governance-links { justify-content: flex-start; }
  .metric-strip { grid-template-columns: repeat(2, 1fr); }
  .metric-cell:nth-child(2) { border-right: 0; }
  .metric-cell:nth-child(-n+2) { border-bottom: 1px solid var(--line); }
  .snapshot-action { display: grid; }
}

@media (max-width: 460px) {
  .metric-cell { padding: var(--space-3); }
  .metric-cell strong { font-size: 20px; }
  .detail-summary { grid-template-columns: 1fr 1fr; }
  .detail-summary div:last-child { grid-column: 1 / -1; }
}
</style>
