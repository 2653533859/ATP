<template>
  <div class="defect-page">
    <header class="defect-toolbar defect-hero">
      <div class="toolbar-left">
        <BugOutlined class="toolbar-icon" />
        <h1 class="toolbar-title">{{ t('defect.title') }}</h1>
      </div>
      <div class="hero-actions toolbar-right">
        <a-select
          v-model:value="projectId"
          allow-clear
          show-search
          size="small"
          :filter-option="filterProject"
          :placeholder="t('defect.project')"
          :options="projectOptions"
          style="min-width: 170px"
          @change="onProjectChange"
        />
        <a-button size="small" @click="loadDefects">{{ t('defect.refresh') }}</a-button>
        <a-button v-if="canEditDefect" type="primary" size="small" data-test="defect-create-btn" @click="openCreate()">{{ t('defect.new') }}</a-button>
      </div>
    </header>

    <section class="defect-summary" aria-label="defect summary">
      <div class="summary-card summary-card-accent">
        <div class="summary-label-row">
          <span class="summary-label">{{ t('defect.status.open') }}</span>
          <span class="summary-scope-tag" data-test="defect-kpi-scope">{{ currentPageScopeLabel }}</span>
        </div>
        <strong>{{ openCount }}</strong>
        <span class="summary-hint">{{ t('defect.status.in_progress') }} · {{ inProgressCount }}</span>
      </div>
      <div class="summary-card">
        <div class="summary-label-row">
          <span class="summary-label">{{ t('defect.table.evidence') }}</span>
          <span class="summary-scope-tag" data-test="defect-kpi-scope">{{ currentPageScopeLabel }}</span>
        </div>
        <strong>{{ evidenceCount }}</strong>
        <span class="summary-hint">{{ t('defect.evidence.linked_runs', { count: evidenceCount }) }}</span>
      </div>
      <div class="summary-card">
        <div class="summary-label-row">
          <span class="summary-label">{{ t('defect.table.occurrence') }}</span>
          <span class="summary-scope-tag" data-test="defect-kpi-scope">{{ currentPageScopeLabel }}</span>
        </div>
        <strong>{{ occurrenceCount }}</strong>
        <span class="summary-hint">{{ t('defect.status.resolved') }} · {{ resolvedCount }}</span>
      </div>
    </section>

    <a-card class="defect-panel" :bordered="false">
      <div class="filter-row">
        <span class="filter-caption">{{ t('defect.filters') }}</span>
        <a-input-search
          v-model:value="keywordFilter"
          allow-clear
          :placeholder="t('defect.keyword_placeholder')"
          style="width: 220px"
          @search="reloadFirstPage"
          @change="onKeywordChange"
        />
        <a-select v-model:value="statusFilter" allow-clear :placeholder="t('defect.status_filter')" :options="statusOptions" @change="reloadFirstPage" />
        <a-select v-model:value="priorityFilter" allow-clear :placeholder="t('defect.priority_filter')" :options="priorityOptions" @change="reloadFirstPage" />
        <a-select v-model:value="severityFilter" allow-clear :placeholder="t('defect.severity_filter')" :options="severityOptions" @change="reloadFirstPage" />
        <a-button v-if="hasActiveFilters" size="small" data-test="defect-clear-filters" @click="clearFilters">
          {{ t('defect.clear_filters') }}
        </a-button>
      </div>

      <a-table
        v-if="loading || defects.length"
        :columns="columns"
        :data-source="defects"
        :loading="loading"
        :pagination="false"
        row-key="id"
        size="middle"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'id'">
            <span class="defect-id">#{{ record.id }}</span>
          </template>
          <template v-else-if="column.key === 'title'">
            <button class="title-button" type="button" @click="openDetail(asDefect(record))">
              <span>{{ record.title }}</span>
              <small v-if="record.case_id">Case #{{ record.case_id }}</small>
            </button>
            <div v-if="record.labels?.length" class="title-labels">
              <a-tag v-for="label in record.labels.slice(0, 3)" :key="label">{{ label }}</a-tag>
            </div>
          </template>
          <template v-else-if="column.key === 'status'">
            <a-tag :color="statusColor(record.status)" data-test="defect-status-tag">{{ t(`defect.status.${record.status}`) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'priority'">
            <span :class="['priority-mark', `priority-${record.priority.toLowerCase()}`]">{{ record.priority }}</span>
          </template>
          <template v-else-if="column.key === 'severity'">
            <a-tag :color="severityColor(record.severity)" data-test="defect-severity-tag">{{ t(`defect.severity.${record.severity}`) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'evidence'">
            <div v-if="record.run_links?.length" class="evidence-cell">
              <a-button
                type="link"
                size="small"
                class="evidence-run-link"
                data-test="defect-evidence-link"
                @click="openRun(record.run_links[0], record.project_id)"
              >
                {{ t(`defect.evidence.run_type.${record.run_links[0].run_type}`) }} #{{ record.run_links[0].run_id }}
              </a-button>
              <a-button
                v-if="record.run_links.length > 1"
                type="link"
                size="small"
                @click="openDetail(asDefect(record))"
              >
                {{ t('defect.evidence.more', { count: record.run_links.length - 1 }) }}
              </a-button>
            </div>
            <span v-else class="muted-text" data-test="defect-evidence-empty">{{ t('defect.evidence.none') }}</span>
          </template>
          <template v-else-if="column.key === 'updated_at'">
            <span class="muted-text">{{ formatTime(record.updated_at) }}</span>
          </template>
          <template v-else-if="column.key === 'actions'">
            <div class="row-actions">
              <a-button type="link" size="small" @click="openDetail(asDefect(record))">{{ t('common.view_detail') }}</a-button>
              <template v-if="canEditDefect">
                <a-button
                  v-for="action in quickTransitions(asDefect(record).status)"
                  :key="action.status"
                  type="link"
                  size="small"
                  :loading="transitioningId === record.id"
                  @click="quickTransitionStatus(asDefect(record), action.status)"
                >
                  {{ action.label }}
                </a-button>
                <a-button
                  type="link"
                  size="small"
                  danger
                  :loading="deletingId === record.id"
                  @click="confirmDeleteDefect(asDefect(record))"
                >
                  {{ t('defect.actions.delete') }}
                </a-button>
              </template>
            </div>
          </template>
        </template>
      </a-table>

      <a-empty v-else :description="emptyStateDescription" class="empty-state" data-test="defect-empty-state">
        <a-button v-if="hasActiveFilters" data-test="defect-empty-clear-btn" @click="clearFilters">
          {{ t('defect.clear_filters') }}
        </a-button>
        <a-button v-else-if="canEditDefect" type="primary" @click="openCreate()">
          {{ t('defect.new') }}
        </a-button>
      </a-empty>
      <div class="table-footer">
        <span>{{ t('defect.total_count', { count: total }) }}</span>
        <a-pagination v-model:current="page" :page-size="pageSize" :total="total" size="small" show-less-items @change="loadDefects" />
      </div>
    </a-card>

    <a-drawer
      v-model:open="createOpen"
      :title="t('defect.form.new_title')"
      width="640"
      :destroy-on-close="true"
      @close="closeCreate"
    >
      <a-alert v-if="contextRunId" class="context-alert" type="success" show-icon :message="contextRunLabel" :description="t('defect.form.run_context_hint')" />
      <a-form layout="vertical">
        <a-form-item :label="t('defect.form.title')" required>
          <a-input v-model:value="createForm.title" :placeholder="t('defect.form.title_placeholder')" />
        </a-form-item>
        <a-row :gutter="12">
          <a-col :span="12">
            <a-form-item :label="t('defect.form.priority')">
              <a-select v-model:value="createForm.priority" :options="priorityOptions" />
            </a-form-item>
          </a-col>
          <a-col :span="12">
            <a-form-item :label="t('defect.form.severity')">
              <a-select v-model:value="createForm.severity" :options="severityOptions" />
            </a-form-item>
          </a-col>
        </a-row>
        <a-form-item :label="t('defect.form.assignee')">
          <a-select v-model:value="createForm.assignee_id" allow-clear :placeholder="t('defect.form.unassigned')" :options="assigneeOptions" :loading="membersLoading" />
        </a-form-item>
        <a-form-item :label="t('defect.form.labels')">
          <a-input v-model:value="createForm.labels" :placeholder="t('defect.form.labels_placeholder')" />
        </a-form-item>
        <a-form-item :label="t('defect.form.description')">
          <a-textarea v-model:value="createForm.description" :rows="5" :placeholder="t('defect.form.description_placeholder')" />
        </a-form-item>
      </a-form>
      <template #footer>
        <div class="drawer-footer-actions">
          <a-button @click="closeCreate">{{ t('defect.form.cancel') }}</a-button>
          <a-button
            type="primary"
            :loading="saving"
            :disabled="!canSubmitCreate"
            @click="submitCreate"
          >
            {{ t('defect.form.save') }}
          </a-button>
        </div>
      </template>
    </a-drawer>

    <a-drawer v-model:open="detailOpen" :title="t('defect.detail.title')" width="640px" @close="closeDetail">
      <template v-if="selectedDefect">
        <div class="detail-heading">
          <span class="defect-id">#{{ selectedDefect.id }}</span>
          <h2>{{ selectedDefect.title }}</h2>
        </div>
        <a-descriptions :column="1" size="small" bordered>
          <a-descriptions-item :label="t('defect.form.title')">
            <a-input v-if="canEditDefect" v-model:value="editForm.title" size="small" :placeholder="t('defect.form.title_placeholder')" />
            <span v-else>{{ selectedDefect.title }}</span>
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.table.status')">
            <a-select v-model:value="editForm.status" size="small" :options="detailStatusOptions" :disabled="!canEditDefect" style="width: 160px" />
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.form.priority')">
            <a-select v-model:value="editForm.priority" size="small" :options="priorityOptions" :disabled="!canEditDefect" style="width: 160px" />
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.form.severity')">
            <a-select v-model:value="editForm.severity" size="small" :options="severityOptions" :disabled="!canEditDefect" style="width: 160px" />
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.form.assignee')">
            <a-select v-model:value="editForm.assignee_id" allow-clear size="small" :placeholder="t('defect.form.unassigned')" :options="assigneeOptions" :loading="membersLoading" :disabled="!canEditDefect" style="width: 240px" />
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.form.labels')">
            <a-input v-if="canEditDefect" v-model:value="editForm.labels" size="small" :placeholder="t('defect.form.labels_placeholder')" />
            <span v-else>{{ (selectedDefect.labels || []).join(', ') || '—' }}</span>
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.form.resolution')">
            <a-input v-if="canEditDefect" v-model:value="editForm.resolution" size="small" :placeholder="t('defect.form.resolution_placeholder')" />
            <span v-else>{{ selectedDefect.resolution || '—' }}</span>
          </a-descriptions-item>
          <a-descriptions-item :label="t('defect.detail.created_at')">{{ formatTime(selectedDefect.created_at) }}</a-descriptions-item>
          <a-descriptions-item :label="t('defect.detail.updated_at')">{{ formatTime(selectedDefect.updated_at) }}</a-descriptions-item>
        </a-descriptions>
        <div class="detail-section">
          <div class="detail-section-title">{{ t('defect.detail.description') }}</div>
          <a-textarea v-if="canEditDefect" v-model:value="editForm.description" :rows="4" :placeholder="t('defect.form.description_placeholder')" />
          <p v-else class="detail-description">{{ selectedDefect.description || t('defect.detail.no_description') }}</p>
        </div>
        <div class="detail-section">
          <div class="detail-section-title external-title-row">
            <span>{{ t('defect.detail.run_links') }}</span>
            <a-button v-if="canEditDefect" size="small" @click="openLinkRunModal">{{ t('defect.detail.link_run') }}</a-button>
          </div>
          <a-empty v-if="!selectedDefect.run_links.length" :description="t('defect.detail.no_evidence')" />
          <div v-for="link in selectedDefect.run_links" v-else :key="link.id" class="evidence-card">
            <div class="evidence-card-head">
              <a-tag color="geekblue">{{ t(`defect.evidence.run_type.${link.run_type}`) }}</a-tag>
              <span>#{{ link.run_id }}</span>
              <span class="evidence-card-actions">
                <a-button type="link" size="small" @click="openRun(link)">{{ t('defect.detail.open_run') }}</a-button>
                <a-button v-if="canEditDefect" type="link" size="small" danger @click="confirmUnlinkRun(link)">{{ t('defect.detail.unlink_run') }}</a-button>
              </span>
            </div>
            <pre>{{ formatEvidence(link.evidence) }}</pre>
          </div>
        </div>
        <div class="detail-section external-section">
          <div class="detail-section-title external-title-row">
            <span>{{ t('defect.detail.external_links') }}</span>
            <span v-if="canManageExternal" class="external-actions">
              <a-button size="small" type="primary" :disabled="!hasEnabledExternalTracker" @click="openExternalModal('create')">
                {{ t('defect.external.create') }}
              </a-button>
              <a-button size="small" :disabled="!externalTrackers.length" @click="openExternalModal('link')">
                {{ t('defect.external.link') }}
              </a-button>
            </span>
          </div>
          <a-empty v-if="!selectedDefect.external_links?.length" :description="t('defect.external.empty')" />
          <div v-for="link in selectedDefect.external_links || []" v-else :key="link.id" class="external-card">
            <div class="external-card-head">
              <div>
                <a-tag :color="externalTrackerColor(link.tracker_type)">{{ externalTrackerLabel(link.tracker_type) }}</a-tag>
                <strong>{{ link.external_key }}</strong>
              </div>
              <a-tag :color="externalSyncColor(link.sync_state)">{{ externalSyncLabel(link.sync_state) }}</a-tag>
            </div>
            <a
              v-if="link.external_url"
              class="external-link"
              :href="link.external_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ link.external_title || link.external_url }}
            </a>
            <span v-else class="muted-text">{{ link.external_title || t('defect.external.no_url') }}</span>
            <div class="external-card-meta">
              <span>{{ t('defect.external.status') }}：{{ link.external_status || '—' }}</span>
              <span v-if="link.last_synced_at">{{ formatTime(link.last_synced_at) }}</span>
            </div>
            <div v-if="link.last_error" class="external-error">{{ link.last_error }}</div>
            <div v-if="canManageExternal" class="external-card-actions">
              <a-button size="small" :loading="syncingExternalId === link.id" @click="syncExternalLink(link)">
                {{ t('defect.external.sync') }}
              </a-button>
              <a-button size="small" :loading="pushingExternalId === link.id" @click="pushExternalLink(link)">
                {{ t('defect.external.push') }}
              </a-button>
              <a-button size="small" type="link" danger @click="unlinkExternalLink(link)">
                {{ t('defect.external.unlink') }}
              </a-button>
            </div>
          </div>
        </div>
      </template>
      <template #footer>
        <div class="detail-footer-actions">
          <div>
            <a-button
              v-if="canEditDefect && selectedDefect"
              danger
              :loading="deletingId === selectedDefect.id"
              @click="confirmDeleteDefect(selectedDefect)"
            >
              {{ t('defect.actions.delete') }}
            </a-button>
          </div>
          <div class="drawer-footer-actions">
            <a-button @click="closeDetail">{{ t('defect.form.cancel') }}</a-button>
            <a-button
              v-if="canEditDefect"
              type="primary"
              :loading="saving"
              :disabled="!editForm.title.trim()"
              @click="submitUpdate"
            >
              {{ t('defect.form.update') }}
            </a-button>
          </div>
        </div>
      </template>
    </a-drawer>
    <a-modal
      v-model:open="linkRunModalOpen"
      :title="t('defect.detail.link_run_title')"
      :confirm-loading="linkRunSaving"
      :ok-button-props="{ disabled: !canSubmitLinkRun }"
      @ok="submitLinkRun"
      @cancel="linkRunModalOpen = false"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('defect.detail.run_type')" required>
          <a-select v-model:value="linkRunForm.run_type" :options="runTypeOptions" />
        </a-form-item>
        <a-form-item :label="t('defect.detail.run_id')" required>
          <a-input-number v-model:value="linkRunForm.run_id" :min="1" :precision="0" :placeholder="t('defect.detail.run_id_placeholder')" style="width: 100%" />
        </a-form-item>
      </a-form>
    </a-modal>
    <a-modal
      v-model:open="externalModalOpen"
      :title="externalModalTitle"
      :confirm-loading="externalSaving"
      :ok-button-props="{ disabled: !canSubmitExternal }"
      @ok="submitExternal"
      @cancel="closeExternalModal"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('defect.external.tracker')" required>
          <a-select v-model:value="externalForm.tracker_id" :options="externalTrackerOptions" />
        </a-form-item>
        <template v-if="externalMode === 'link'">
          <a-form-item :label="t('defect.external.key')" required>
            <a-input v-model:value="externalForm.external_key" :placeholder="t('defect.external.key_placeholder')" />
          </a-form-item>
          <a-form-item :label="t('defect.external.url')">
            <a-input v-model:value="externalForm.external_url" :placeholder="t('defect.external.url_placeholder')" />
          </a-form-item>
          <a-form-item :label="t('defect.external.title')">
            <a-input v-model:value="externalForm.external_title" />
          </a-form-item>
          <a-form-item :label="t('defect.external.status')">
            <a-input v-model:value="externalForm.external_status" />
          </a-form-item>
        </template>
        <p class="external-form-hint">
          {{ externalMode === 'create' ? t('defect.external.create_hint') : t('defect.external.link_hint') }}
        </p>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { message, Modal } from 'ant-design-vue'
import { BugOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { formatLocalDateTime } from '@/utils/dateTime'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import {
  bugTrackerApi,
  defectApi,
  projectApi,
  projectMemberApi,
  type DefectItem,
  type DefectExternalLinkItem,
  type DefectPriority,
  type DefectRunLinkItem,
  type DefectRunType,
  type DefectSeverity,
  type DefectStatus,
  type BugTrackerItem,
  type BugTrackerType,
  type ProjectItem,
  type ProjectMemberItem,
} from '@/api'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const currentPageScopeLabel = computed(() => (isEn.value ? 'Current page' : '当前页'))
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const projects = ref<ProjectItem[]>([])
const members = ref<ProjectMemberItem[]>([])
const defects = ref<DefectItem[]>([])
const selectedDefect = ref<DefectItem | null>(null)
const projectId = ref<number | undefined>(positiveInt(route.query.project_id))
const requestedDefectId = ref<number | undefined>(positiveInt(route.query.defect_id))
const statusFilter = ref<DefectStatus | undefined>(undefined)
const priorityFilter = ref<DefectPriority | undefined>(undefined)
const severityFilter = ref<DefectSeverity | undefined>(undefined)
const keywordFilter = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const loading = ref(false)
const membersLoading = ref(false)
const createOpen = ref(false)
const detailOpen = ref(false)
const saving = ref(false)
const transitioningId = ref<number | null>(null)
const deletingId = ref<number | null>(null)
const externalTrackers = ref<BugTrackerItem[]>([])
const externalModalOpen = ref(false)
const externalSaving = ref(false)
const syncingExternalId = ref<number | null>(null)
const pushingExternalId = ref<number | null>(null)
const externalMode = ref<'create' | 'link'>('create')
const linkRunModalOpen = ref(false)
const linkRunSaving = ref(false)
const linkRunForm = reactive({
  run_type: 'case' as DefectRunType,
  run_id: undefined as number | undefined,
})
const externalForm = reactive({
  tracker_id: undefined as number | undefined,
  external_key: '',
  external_url: '',
  external_title: '',
  external_status: '',
})
const contextRunType = ref<DefectRunType | undefined>(validRunType(route.query.run_type))
const contextRunId = ref<number | undefined>(positiveInt(route.query.run_id))
const linkedRunView = computed(() => route.query.view === 'linked')

const STATUS_TRANSITIONS: Record<DefectStatus, DefectStatus[]> = {
  open: ['in_progress', 'resolved', 'closed'],
  in_progress: ['open', 'resolved'],
  resolved: ['reopened', 'closed'],
  reopened: ['in_progress', 'resolved'],
  closed: ['reopened'],
}

const QUICK_STATUS_MAP: Record<DefectStatus, DefectStatus[]> = {
  open: ['in_progress', 'resolved'],
  in_progress: ['resolved'],
  resolved: ['closed', 'reopened'],
  reopened: ['in_progress', 'resolved'],
  closed: ['reopened'],
}

const createForm = reactive({
  title: '',
  description: '',
  priority: 'P2' as DefectPriority,
  severity: 'major' as DefectSeverity,
  assignee_id: undefined as number | undefined,
  labels: '',
})
const editForm = reactive({
  title: '',
  description: '',
  status: 'open' as DefectStatus,
  priority: 'P2' as DefectPriority,
  severity: 'major' as DefectSeverity,
  resolution: '',
  labels: '',
  assignee_id: undefined as number | undefined,
})

const projectOptions = computed(() => projects.value.map((item) => ({ label: item.name, value: item.id })))
const assigneeOptions = computed(() => members.value.map((item) => ({ label: `${item.username} · ${item.role}`, value: item.user_id })))
const statusOptions = computed(() => (['open', 'in_progress', 'resolved', 'reopened', 'closed'] as DefectStatus[]).map((value) => ({ label: t(`defect.status.${value}`), value })))
const detailStatusOptions = computed(() => {
  const current = selectedDefect.value?.status || editForm.status
  const allowed = [current, ...(STATUS_TRANSITIONS[current] || [])]
  return allowed.map((value) => ({ label: t(`defect.status.${value}`), value }))
})
const priorityOptions = computed(() => (['P0', 'P1', 'P2', 'P3'] as DefectPriority[]).map((value) => ({ label: value, value })))
const severityOptions = computed(() => (['blocker', 'critical', 'major', 'minor', 'trivial'] as DefectSeverity[]).map((value) => ({ label: t(`defect.severity.${value}`), value })))
const runTypeOptions = computed(() => (['case', 'suite', 'plan', 'android', 'performance'] as DefectRunType[]).map((value) => ({ label: t(`defect.evidence.run_type.${value}`), value })))
const columns = computed(() => [
  { title: t('defect.table.id'), key: 'id', width: 72 },
  { title: t('defect.table.title'), key: 'title', ellipsis: true },
  { title: t('defect.table.status'), key: 'status', width: 110 },
  { title: t('defect.table.priority'), key: 'priority', width: 85 },
  { title: t('defect.table.severity'), key: 'severity', width: 100 },
  { title: t('defect.table.occurrence'), dataIndex: 'occurrence_count', key: 'occurrence', width: 95 },
  { title: t('defect.table.evidence'), key: 'evidence', width: 165 },
  { title: t('defect.table.updated_at'), key: 'updated_at', width: 150 },
  { title: t('defect.table.actions'), key: 'actions', width: 255 },
])

const openCount = computed(() => defects.value.filter((item) => item.status === 'open').length)
const inProgressCount = computed(() => defects.value.filter((item) => item.status === 'in_progress').length)
const resolvedCount = computed(() => defects.value.filter((item) => item.status === 'resolved' || item.status === 'closed').length)
const evidenceCount = computed(() => defects.value.reduce((sum, item) => sum + item.run_links.length, 0))
const occurrenceCount = computed(() => defects.value.reduce((sum, item) => sum + item.occurrence_count, 0))
const hasActiveFilters = computed(() => Boolean(
  keywordFilter.value.trim()
  || statusFilter.value
  || priorityFilter.value
  || severityFilter.value
  || linkedRunView.value,
))
const emptyStateDescription = computed(() =>
  hasActiveFilters.value ? t('defect.empty_filtered') : t('defect.empty_initial'),
)
const canSubmitCreate = computed(() => Boolean(createForm.title.trim() && (contextRunId.value || projectId.value)))
const canEditDefect = computed(() => auth.user?.role !== 'viewer')
const canManageExternal = computed(() => ['admin', 'engineer'].includes(auth.user?.role || ''))
const canSubmitLinkRun = computed(() => Boolean(linkRunForm.run_id && Number.isInteger(linkRunForm.run_id) && linkRunForm.run_id > 0))
const contextRunLabel = computed(() => contextRunType.value && contextRunId.value
  ? `${t(`defect.evidence.run_type.${contextRunType.value}`)} #${contextRunId.value}`
  : '')
const externalTrackerOptions = computed(() => externalTrackers.value.map((item) => ({
  label: `${item.name} · ${externalTrackerLabel(item.tracker_type)}${item.is_enabled ? '' : ` · ${t('defect.external.disabled')}`}`,
  value: item.id,
  disabled: externalMode.value === 'create' && !item.is_enabled,
})))
const hasEnabledExternalTracker = computed(() => externalTrackers.value.some((item) => item.is_enabled))
const externalModalTitle = computed(() => externalMode.value === 'create'
  ? t('defect.external.create_title')
  : t('defect.external.link_title'))
const canSubmitExternal = computed(() => Boolean(
  externalForm.tracker_id && (externalMode.value === 'create' || externalForm.external_key.trim()),
))

function positiveInt(value: unknown) {
  const parsed = Number(Array.isArray(value) ? value[0] : value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

function validRunType(value: unknown): DefectRunType | undefined {
  const raw = Array.isArray(value) ? value[0] : value
  return ['case', 'suite', 'plan', 'android', 'performance'].includes(raw as string) ? raw as DefectRunType : undefined
}

function filterProject(input: string, option: any) {
  return String(option.label || '').toLowerCase().includes(input.toLowerCase())
}

function asDefect(value: unknown) {
  return value as DefectItem
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value)
}

function formatEvidence(value: Record<string, unknown>) {
  return JSON.stringify(value, null, 2)
}

function statusColor(status: DefectStatus) {
  return ({ open: 'orange', in_progress: 'blue', resolved: 'green', reopened: 'purple', closed: 'default' } as Record<DefectStatus, string>)[status]
}

function severityColor(severity: DefectSeverity) {
  return ({
    blocker: 'red',
    critical: 'volcano',
    major: 'orange',
    minor: 'blue',
    trivial: 'default',
  } as Record<DefectSeverity, string>)[severity]
}

function externalTrackerLabel(type: BugTrackerType) {
  return ({ jira: 'Jira', zentao: '禅道', github: 'GitHub Issues', gitlab: 'GitLab Issues' } as Record<BugTrackerType, string>)[type]
}

function externalTrackerColor(type: BugTrackerType) {
  return ({ jira: 'blue', zentao: 'purple', github: 'default', gitlab: 'orange' } as Record<BugTrackerType, string>)[type]
}

function externalSyncLabel(state: DefectExternalLinkItem['sync_state']) {
  return t(`defect.external.sync_state.${state}`)
}

function externalSyncColor(state: DefectExternalLinkItem['sync_state']) {
  return ({ linked: 'processing', synced: 'success', error: 'error' } as Record<DefectExternalLinkItem['sync_state'], string>)[state]
}

async function loadProjects() {
  try {
    projects.value = await projectApi.list()
  } catch {
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      projects.value = [
        { id: 1, name: 'LexGuard Mobile Clean' } as unknown as ProjectItem,
        { id: 2, name: 'ATP 移动端核心业务' } as unknown as ProjectItem,
      ]
      projectId.value = 1
      void loadDefects()
      return
    }
    projects.value = []
  }
}

let membersLoadSeq = 0
let externalTrackersLoadSeq = 0
let defectsLoadSeq = 0

async function loadMembers(targetProjectId = projectId.value) {
  const seq = ++membersLoadSeq
  if (!targetProjectId) {
    members.value = []
    membersLoading.value = false
    return
  }
  membersLoading.value = true
  try {
    const list = await projectMemberApi.list(targetProjectId)
    if (seq !== membersLoadSeq) return
    members.value = list
  } catch {
    if (seq !== membersLoadSeq) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      members.value = [
        { user_id: 1, username: 'admin', email: 'admin@example.com', role: 'owner', created_at: new Date().toISOString() },
      ] as unknown as ProjectMemberItem[]
      return
    }
    members.value = []
    message.error(t('defect.msg.assignee_load_failed'))
  } finally {
    if (seq === membersLoadSeq) {
      membersLoading.value = false
    }
  }
}

async function loadExternalTrackers(targetProjectId: number) {
  const seq = ++externalTrackersLoadSeq
  try {
    const list = await bugTrackerApi.list({ project_id: targetProjectId })
    if (seq !== externalTrackersLoadSeq) return
    externalTrackers.value = list
  } catch {
    if (seq !== externalTrackersLoadSeq) return
    externalTrackers.value = []
    message.error(t('defect.external.tracker_load_failed'))
  }
}

async function loadDefects() {
  const seq = ++defectsLoadSeq
  const targetProjectId = projectId.value
  loading.value = true
  try {
    const trimmedKeyword = keywordFilter.value.trim()
    const result = await defectApi.list({
      project_id: targetProjectId,
      run_type: linkedRunView.value ? contextRunType.value : undefined,
      run_id: linkedRunView.value ? contextRunId.value : undefined,
      status: statusFilter.value,
      priority: priorityFilter.value,
      severity: severityFilter.value,
      ...(trimmedKeyword ? { keyword: trimmedKeyword } : {}),
      page: page.value,
      page_size: pageSize,
    })
    if (seq !== defectsLoadSeq || projectId.value !== targetProjectId) return
    defects.value = result.items.map((item) => ({ ...item, external_links: item.external_links || [] }))
    total.value = result.total
    const requested = requestedDefectId.value
    if (requested) {
      const listed = defects.value.find((item) => item.id === requested)
      if (listed) {
        openDetail(listed)
        requestedDefectId.value = undefined
      } else {
        try {
          const detail = await defectApi.get(requested)
          if (seq !== defectsLoadSeq || projectId.value !== targetProjectId) return
          if (!projectId.value || detail.project_id === projectId.value) {
            openDetail(detail)
            requestedDefectId.value = undefined
          }
        } catch {
          // ignore
        }
      }
    }
  } catch {
    if (seq !== defectsLoadSeq || projectId.value !== targetProjectId) return
    if (import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
      defects.value = [
        {
          id: 1,
          title: 'Android 客户端在弱网环境下 Token 刷新超时导致闪退',
          status: 'open',
          priority: 'P0',
          severity: 'blocker',
          project_id: projectId.value || 1,
          assignee_id: null,
          run_links: [],
          external_links: [],
          created_at: new Date().toISOString(),
        },
        {
          id: 2,
          title: '支付确认页连续快速点击触发重复请求',
          status: 'in_progress',
          priority: 'P1',
          severity: 'critical',
          project_id: projectId.value || 1,
          assignee_id: null,
          run_links: [],
          external_links: [],
          created_at: new Date(Date.now() - 86400000).toISOString(),
        },
      ] as unknown as DefectItem[]
      total.value = 2
      return
    }
    defects.value = []
    total.value = 0
    message.error(t('defect.msg.load_failed'))
  } finally {
    if (seq === defectsLoadSeq) {
      loading.value = false
    }
  }
}

function reloadFirstPage() {
  page.value = 1
  void loadDefects()
}

function onKeywordChange() {
  if (!keywordFilter.value.trim()) reloadFirstPage()
}

function clearFilters() {
  keywordFilter.value = ''
  statusFilter.value = undefined
  priorityFilter.value = undefined
  severityFilter.value = undefined
  requestedDefectId.value = undefined
  const shouldReplaceQuery = linkedRunView.value || route.query.defect_id !== undefined
  if (linkedRunView.value) {
    contextRunType.value = undefined
    contextRunId.value = undefined
  }
  if (shouldReplaceQuery && typeof router?.replace === 'function') {
    const query = { ...route.query }
    delete query.view
    delete query.run_type
    delete query.run_id
    delete query.defect_id
    void router.replace({ query })
  }
  page.value = 1
  void loadDefects()
}

function quickActionLabel(status: DefectStatus) {
  const map: Record<DefectStatus, string> = {
    open: t('defect.status.open'),
    in_progress: t('defect.actions.start'),
    resolved: t('defect.actions.resolve'),
    reopened: t('defect.actions.reopen'),
    closed: t('defect.actions.close'),
  }
  return map[status]
}

function quickTransitions(status: DefectStatus) {
  return (QUICK_STATUS_MAP[status] || []).map((nextStatus) => ({
    status: nextStatus,
    label: quickActionLabel(nextStatus),
  }))
}

function onProjectChange(value: unknown) {
  const nextProjectId = typeof value === 'number' ? value : positiveInt(value)
  projectId.value = nextProjectId
  page.value = 1
  const query = nextProjectId ? { project_id: String(nextProjectId) } : {}
  void router.replace({ query })
  void loadMembers(nextProjectId)
  void loadDefects()
}

function resetCreateForm() {
  createForm.title = ''
  createForm.description = ''
  createForm.priority = 'P2'
  createForm.severity = 'major'
  createForm.assignee_id = undefined
  createForm.labels = ''
}

function openCreate(fromContext = false) {
  if (!canEditDefect.value) return
  if (!fromContext) {
    contextRunType.value = undefined
    contextRunId.value = undefined
    clearRunContextQuery()
  }
  resetCreateForm()
  createOpen.value = true
  void loadMembers(projectId.value)
}

function clearRunContextQuery() {
  if (route.query.run_type === undefined && route.query.run_id === undefined) return
  const query = { ...route.query }
  delete query.run_type
  delete query.run_id
  void router.replace({ query })
}

function closeCreate() {
  createOpen.value = false
  if (contextRunId.value) {
    contextRunType.value = undefined
    contextRunId.value = undefined
    clearRunContextQuery()
  }
}

function resetExternalForm() {
  externalForm.tracker_id = (externalMode.value === 'create'
    ? externalTrackers.value.find((item) => item.is_enabled)
    : externalTrackers.value[0])?.id
  externalForm.external_key = ''
  externalForm.external_url = ''
  externalForm.external_title = ''
  externalForm.external_status = ''
}

function openExternalModal(mode: 'create' | 'link') {
  if (!selectedDefect.value || !externalTrackers.value.length) return
  externalMode.value = mode
  resetExternalForm()
  externalModalOpen.value = true
}

function closeExternalModal() {
  externalModalOpen.value = false
}

function updateSelectedExternalLink(link: DefectExternalLinkItem) {
  if (!selectedDefect.value) return
  const links = selectedDefect.value.external_links || []
  selectedDefect.value = {
    ...selectedDefect.value,
    external_links: [...links.filter((item) => item.id !== link.id), link],
  }
  const index = defects.value.findIndex((item) => item.id === selectedDefect.value?.id)
  if (index >= 0 && selectedDefect.value) defects.value[index] = selectedDefect.value
}

async function submitExternal() {
  if (!selectedDefect.value || !canSubmitExternal.value || !externalForm.tracker_id) return
  externalSaving.value = true
  try {
    const link = externalMode.value === 'create'
      ? await defectApi.createExternal(selectedDefect.value.id, { tracker_id: externalForm.tracker_id })
      : await defectApi.linkExternal(selectedDefect.value.id, {
        tracker_id: externalForm.tracker_id,
        external_key: externalForm.external_key.trim(),
        external_url: externalForm.external_url.trim() || undefined,
        external_title: externalForm.external_title.trim() || undefined,
        external_status: externalForm.external_status.trim() || undefined,
      })
    updateSelectedExternalLink(link)
    externalModalOpen.value = false
    message.success(t('defect.external.save_success'))
  } catch {
    message.error(t('defect.external.save_failed'))
  } finally {
    externalSaving.value = false
  }
}

async function syncExternalLink(link: DefectExternalLinkItem) {
  if (!selectedDefect.value) return
  syncingExternalId.value = link.id
  try {
    const result = await defectApi.syncExternal(selectedDefect.value.id, link.id, { apply_status: true })
    updateSelectedExternalLink(result.link)
    if (selectedDefect.value) {
      selectedDefect.value = { ...selectedDefect.value, status: result.defect_status }
      editForm.status = result.defect_status
      const index = defects.value.findIndex((item) => item.id === selectedDefect.value?.id)
      if (index >= 0) defects.value[index] = selectedDefect.value
    }
    message.success(t('defect.external.sync_success'))
  } catch {
    message.error(t('defect.external.sync_failed'))
  } finally {
    syncingExternalId.value = null
  }
}

function unlinkExternalLink(link: DefectExternalLinkItem) {
  if (!selectedDefect.value) return
  const targetDefect = selectedDefect.value
  Modal.confirm({
    title: t('defect.external.unlink_confirm'),
    onOk: async () => {
      try {
        await defectApi.unlinkExternal(targetDefect.id, link.id)
        const nextLinks = (targetDefect.external_links || []).filter((item) => item.id !== link.id)
        if (selectedDefect.value?.id === targetDefect.id) {
          selectedDefect.value = {
            ...selectedDefect.value,
            external_links: nextLinks,
          }
        }
        const index = defects.value.findIndex((item) => item.id === targetDefect.id)
        if (index >= 0) {
          defects.value[index] = {
            ...defects.value[index],
            external_links: nextLinks,
          }
        }
        message.success(t('defect.external.unlink_success'))
      } catch {
        message.error(t('defect.external.unlink_failed'))
      }
    },
  })
}

async function submitCreate() {
  if (!canEditDefect.value) return
  if (!canSubmitCreate.value) {
    message.warning(contextRunId.value ? t('defect.form.title') : t('defect.msg.select_project'))
    return
  }
  saving.value = true
  try {
    const result = contextRunType.value && contextRunId.value
      ? await defectApi.createFromRun(contextRunType.value, contextRunId.value, {
        title: createForm.title.trim() || undefined,
        description: createForm.description.trim() || undefined,
        priority: createForm.priority,
        severity: createForm.severity,
        assignee_id: createForm.assignee_id,
      })
      : await defectApi.create({
        project_id: projectId.value as number,
        title: createForm.title.trim(),
        description: createForm.description.trim() || undefined,
        priority: createForm.priority,
        severity: createForm.severity,
        assignee_id: createForm.assignee_id,
        labels: createForm.labels.split(',').map((item) => item.trim()).filter(Boolean),
      })
    closeCreate()
    if (!result.created && result.duplicate_of) {
      message.warning(t('defect.msg.duplicate', { id: result.duplicate_of }))
    } else {
      message.success(t('defect.msg.save_success'))
    }
    await loadDefects()
  } catch {
    message.error(t('defect.msg.save_failed'))
  } finally {
    saving.value = false
  }
}

function clearDefectIdQuery() {
  if (route.query.defect_id === undefined || typeof router?.replace !== 'function') return
  const query = { ...route.query }
  delete query.defect_id
  void router.replace({ query })
}

function closeDetail() {
  detailOpen.value = false
  requestedDefectId.value = undefined
  clearDefectIdQuery()
}

function openDetail(item: DefectItem) {
  selectedDefect.value = { ...item, external_links: item.external_links || [] }
  editForm.title = item.title
  editForm.description = item.description || ''
  editForm.status = item.status
  editForm.priority = item.priority
  editForm.severity = item.severity
  editForm.resolution = item.resolution || ''
  editForm.labels = (item.labels || []).join(', ')
  editForm.assignee_id = item.assignee_id ?? undefined
  detailOpen.value = true
  void loadMembers(item.project_id)
  if (canManageExternal.value) void loadExternalTrackers(item.project_id)
}

function replaceDefectInState(updated: DefectItem) {
  if (selectedDefect.value?.id === updated.id) {
    selectedDefect.value = { ...updated, external_links: updated.external_links || [] }
    editForm.title = updated.title
    editForm.description = updated.description || ''
    editForm.status = updated.status
    editForm.priority = updated.priority
    editForm.severity = updated.severity
    editForm.resolution = updated.resolution || ''
    editForm.labels = (updated.labels || []).join(', ')
    editForm.assignee_id = updated.assignee_id ?? undefined
  }
  const index = defects.value.findIndex((item) => item.id === updated.id)
  if (index >= 0) defects.value[index] = { ...updated, external_links: updated.external_links || [] }
}

async function submitUpdate() {
  if (!selectedDefect.value) return
  const nextTitle = editForm.title.trim()
  if (!nextTitle) {
    message.warning(t('defect.title_required'))
    return
  }
  saving.value = true
  try {
    const updated = await defectApi.update(selectedDefect.value.id, {
      title: nextTitle,
      description: editForm.description.trim() || null,
      status: editForm.status,
      priority: editForm.priority,
      severity: editForm.severity,
      resolution: editForm.resolution.trim() || null,
      labels: editForm.labels.split(',').map((item) => item.trim()).filter(Boolean),
      assignee_id: editForm.assignee_id ?? null,
    })
    replaceDefectInState(updated)
    message.success(t('defect.msg.update_success'))
  } catch {
    message.error(t('defect.msg.save_failed'))
  } finally {
    saving.value = false
  }
}

async function quickTransitionStatus(item: DefectItem, nextStatus: DefectStatus) {
  transitioningId.value = item.id
  try {
    const updated = await defectApi.update(item.id, { status: nextStatus })
    replaceDefectInState(updated)
    message.success(t('defect.msg.status_updated', { status: t(`defect.status.${nextStatus}`) }))
  } catch {
    message.error(t('defect.msg.save_failed'))
  } finally {
    transitioningId.value = null
  }
}

function confirmDeleteDefect(item: DefectItem) {
  Modal.confirm({
    title: t('defect.actions.delete_confirm', { id: item.id, title: item.title }),
    okButtonProps: { danger: true },
    onOk: async () => {
      deletingId.value = item.id
      try {
        await defectApi.delete(item.id)
        if (selectedDefect.value?.id === item.id) {
          detailOpen.value = false
          selectedDefect.value = null
        }
        message.success(t('defect.msg.delete_success'))
        await loadDefects()
      } catch {
        message.error(t('defect.msg.delete_failed'))
      } finally {
        deletingId.value = null
      }
    },
  })
}

function openLinkRunModal() {
  linkRunForm.run_type = 'case'
  linkRunForm.run_id = undefined
  linkRunModalOpen.value = true
}

async function submitLinkRun() {
  if (!selectedDefect.value || !canSubmitLinkRun.value || !linkRunForm.run_id) return
  linkRunSaving.value = true
  try {
    const link = await defectApi.linkRun(selectedDefect.value.id, {
      run_type: linkRunForm.run_type,
      run_id: linkRunForm.run_id,
    })
    const existing = selectedDefect.value.run_links.filter((item) => item.id !== link.id)
    replaceDefectInState({
      ...selectedDefect.value,
      run_links: [...existing, link],
    })
    linkRunModalOpen.value = false
    message.success(t('defect.msg.link_run_success'))
  } catch {
    message.error(t('defect.msg.link_run_failed'))
  } finally {
    linkRunSaving.value = false
  }
}

function confirmUnlinkRun(link: DefectRunLinkItem) {
  if (!selectedDefect.value) return
  Modal.confirm({
    title: t('defect.detail.unlink_run_confirm'),
    okButtonProps: { danger: true },
    onOk: async () => {
      try {
        await defectApi.unlinkRun(selectedDefect.value!.id, link.id)
        replaceDefectInState({
          ...selectedDefect.value!,
          run_links: selectedDefect.value!.run_links.filter((item) => item.id !== link.id),
        })
        message.success(t('defect.msg.unlink_run_success'))
      } catch {
        message.error(t('defect.msg.unlink_run_failed'))
      }
    },
  })
}

async function pushExternalLink(link: DefectExternalLinkItem) {
  if (!selectedDefect.value) return
  pushingExternalId.value = link.id
  try {
    await defectApi.pushExternal(selectedDefect.value.id, link.id)
    message.success(t('defect.external.push_success'))
  } catch {
    message.error(t('defect.external.push_failed'))
  } finally {
    pushingExternalId.value = null
  }
}

function openRun(link: DefectRunLinkItem, fallbackProjectId?: number) {
  const targetProjectId = fallbackProjectId ?? selectedDefect.value?.project_id ?? projectId.value
  const projectQuery = targetProjectId ? { project_id: String(targetProjectId) } : undefined
  if (link.run_type === 'case') {
    void router.push({
      name: 'run-detail',
      params: { runId: link.run_id },
      ...(projectQuery ? { query: projectQuery } : {}),
    })
    return
  }
  if (link.run_type === 'android') {
    void router.push({
      name: 'mobile-special-report-detail',
      params: { runId: link.run_id },
      ...(projectQuery ? { query: projectQuery } : {}),
    })
    return
  }
  if (link.run_type === 'performance') {
    void router.push({
      name: 'performance-workbench',
      query: {
        ...(targetProjectId ? { project_id: String(targetProjectId) } : {}),
        run_id: String(link.run_id),
      },
    })
    return
  }
  void router.push({
    path: link.run_type === 'suite' ? '/suites' : '/plans',
    query: {
      ...(targetProjectId ? { project_id: String(targetProjectId) } : {}),
      run_id: String(link.run_id),
    },
  })
}

watch(() => route.query, (query) => {
  const nextProjectId = positiveInt(query.project_id)
  if (nextProjectId !== undefined && nextProjectId !== projectId.value) {
    projectId.value = nextProjectId
    page.value = 1
    void loadMembers(nextProjectId)
    void loadDefects()
  }
  const nextDefectId = positiveInt(query.defect_id)
  if (nextDefectId) {
    requestedDefectId.value = nextDefectId
    void loadDefects()
    return
  }
  const nextRunType = validRunType(query.run_type)
  const nextRunId = positiveInt(query.run_id)
  if (nextRunType && nextRunId && (nextRunType !== contextRunType.value || nextRunId !== contextRunId.value)) {
    contextRunType.value = nextRunType
    contextRunId.value = nextRunId
    if (query.view === 'linked') void loadDefects()
    else openCreate(true)
  }
}, { deep: true })

onMounted(async () => {
  await loadProjects()
  await loadMembers()
  await loadDefects()
  if (!requestedDefectId.value && contextRunType.value && contextRunId.value && !linkedRunView.value) openCreate(true)
})
</script>

<style scoped>
.defect-page {
  --defect-ink: var(--c-text);
  --defect-muted: var(--c-text-secondary);
  --defect-line: var(--c-border);
  min-height: calc(100vh - 132px);
  color: var(--defect-ink);
}

.defect-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  min-height: 48px;
  padding: var(--space-2) var(--space-4);
  margin-bottom: var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.toolbar-icon {
  color: var(--c-primary);
  font-size: 16px;
}
.toolbar-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
  color: var(--c-text);
  white-space: nowrap;
}
.toolbar-divider {
  color: var(--c-text-tertiary);
  font-size: 13px;
}
.toolbar-subtitle {
  color: var(--c-text-secondary);
  font-size: 12px;
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.hero-kicker {
  margin-bottom: 8px;
  color: var(--c-primary);
  font-size: 11px;
  font-weight: 600;
}

.hero-copy h1 {
  margin: 0;
  font-size: clamp(24px, 2.5vw, 32px);
  font-weight: 600;
  letter-spacing: -0.02em;
}

.hero-copy p {
  max-width: 650px;
  margin: 9px 0 0;
  color: var(--defect-muted);
  line-height: 1.7;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}

.defect-note {
  margin: 14px 0;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  background: var(--c-primary-soft);
  color: var(--c-text);
}

.defect-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.summary-card {
  padding: var(--space-4);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
  box-shadow: var(--shadow-xs);
  transition: border-color var(--duration-fast) var(--ease-standard);
}

.summary-card:hover {
  border-color: var(--c-border-strong);
}

.summary-card-accent {
  border-color: var(--c-primary);
  background: var(--c-bg-elevated);
}

.summary-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.summary-scope-tag {
  padding: 1px 6px;
  border-radius: var(--radius-full);
  border: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
  color: var(--c-text-tertiary);
  font-size: 11px;
  line-height: 1.4;
  white-space: nowrap;
}

.summary-label,
.summary-hint {
  display: block;
  color: var(--defect-muted);
  font-size: 12px;
}

.summary-card strong {
  display: block;
  margin: 7px 0 4px;
  color: var(--defect-ink);
  font-size: 26px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.defect-panel {
  border: 1px solid var(--defect-line);
  box-shadow: var(--shadow-xs);
}

.filter-row {
  display: flex;
  align-items: center;
  gap: 9px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.filter-caption {
  margin-right: 5px;
  color: var(--defect-muted);
  font-size: 12px;
  font-weight: 600;
}

.filter-row :deep(.ant-select) {
  min-width: 130px;
}

.defect-id {
  color: var(--c-primary);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  font-weight: 600;
}

.title-button {
  display: inline-flex;
  flex-direction: column;
  align-items: flex-start;
  padding: 0;
  color: var(--defect-ink);
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.title-button:hover {
  color: var(--c-primary);
}

.title-button small {
  margin-top: 3px;
  color: var(--defect-muted);
  font-size: 11px;
}

.priority-mark {
  display: inline-flex;
  min-width: 30px;
  justify-content: center;
  padding: 2px 7px;
  border-radius: 5px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  font-weight: 600;
}

.priority-p0 { color: var(--c-error); background: var(--c-error-soft); }
.priority-p1 { color: var(--c-warning); background: var(--c-warning-soft); }
.priority-p2 { color: var(--c-info); background: var(--c-info-soft); }
.priority-p3 { color: var(--c-text-tertiary); background: var(--c-bg-muted); }

.evidence-cell {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.evidence-run-link {
  padding-inline: 0;
}

.muted-text { color: var(--defect-muted); font-size: 12px; }
.empty-state { padding: 36px 0; }

.table-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding-top: 18px;
  color: var(--defect-muted);
  font-size: 12px;
}

.context-alert { margin-bottom: 18px; }

.detail-heading {
  display: flex;
  gap: 10px;
  align-items: baseline;
  margin-bottom: 18px;
}

.detail-heading h2 { margin: 0; font-size: 21px; }

.detail-section { margin-top: 24px; }
.detail-section-title { margin-bottom: 9px; font-weight: 600; }
.detail-description { white-space: pre-wrap; color: var(--defect-muted); line-height: 1.7; }
.external-title-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.external-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.external-card { margin-bottom: 10px; padding: 12px 13px; border: 1px solid var(--c-border); border-radius: 10px; background: var(--c-bg-subtle); }
.external-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.external-card-head > div { display: flex; align-items: center; gap: 7px; min-width: 0; }
.external-card-head strong { overflow: hidden; color: var(--defect-ink); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; text-overflow: ellipsis; white-space: nowrap; }
.external-link { display: block; margin-top: 8px; overflow: hidden; color: var(--c-primary); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.external-card-meta { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; margin-top: 8px; color: var(--defect-muted); font-size: 11px; }
.external-error { margin-top: 8px; color: var(--c-error); font-size: 11px; line-height: 1.5; }
.external-card-actions { display: flex; justify-content: flex-end; gap: 6px; margin-top: 9px; }
.external-form-hint { margin: 14px 0 0; color: var(--defect-muted); font-size: 12px; line-height: 1.6; }

.evidence-card {
  margin-bottom: 10px;
  padding: 11px 13px;
  border: 1px solid var(--defect-line);
  border-radius: 10px;
  background: var(--c-bg-elevated);
}

.evidence-card-head { display: flex; align-items: center; gap: 7px; }
.evidence-card-actions { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; }
.evidence-card pre { max-height: 240px; margin: 10px 0 0; overflow: auto; color: var(--c-text-secondary); font-size: 11px; white-space: pre-wrap; }
.title-labels { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.row-actions { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 2px; }
.detail-footer-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; }

@media (max-width: 820px) {
  .defect-hero { align-items: flex-start; flex-direction: column; }
  .hero-actions { justify-content: flex-start; }
  .defect-summary { grid-template-columns: 1fr; }
  .table-footer { align-items: flex-start; flex-direction: column; }
}

@media (prefers-reduced-motion: reduce) {
  .title-button { transition: none; }
}
.drawer-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
</style>
