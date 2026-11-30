<template>
  <div class="compat-page-sets">
    <div class="compat-header">
      <div>
        <h2>{{ t('compat_page_sets.title') }}</h2>
        <p class="compat-subtitle">{{ t('compat_page_sets.subtitle') }}</p>
      </div>
      <a-space>
        <a-select
          v-model:value="projectId"
          :options="projectOptions"
          :placeholder="t('app_workbench.project_placeholder')"
          style="width: 220px"
          @change="handleProjectChange"
        />
        <a-button @click="router.back()">{{ t('common.back') }}</a-button>
        <a-button type="primary" :disabled="!projectId || !canModify" @click="openCreateModal">
          {{ t('compat_page_sets.create_btn') }}
        </a-button>
      </a-space>
    </div>

    <div class="compat-layout">
      <a-card class="compat-list-card" :title="t('compat_page_sets.sets_title')" size="small">
        <a-spin :spinning="loadingSets">
          <div v-if="pageSets.length" class="set-list">
            <div
              v-for="item in pageSets"
              :key="item.id"
              class="set-item"
              :class="{ active: selectedSet?.id === item.id }"
              @click="selectPageSet(item)"
            >
              <div class="set-title-row">
                <strong>{{ item.name }}</strong>
                <a-space size="small" @click.stop>
                  <a-button size="small" type="primary" ghost :disabled="!canModify" :loading="runningSetId === item.id" @click="runPageSet(item)">
                    {{ t('compat_page_sets.run_btn') }}
                  </a-button>
                  <a-popconfirm v-if="canModify" :title="t('compat_page_sets.delete_confirm')" @confirm="deletePageSet(item.id)">
                    <a-button size="small" danger type="link">{{ t('common.delete') }}</a-button>
                  </a-popconfirm>
                </a-space>
              </div>
              <div class="set-meta">
                <span>{{ item.pages.length }} {{ t('compat_page_sets.pages_unit') }}</span>
                <span>{{ item.device_ids.length }} {{ t('compat_page_sets.devices_unit') }}</span>
                <span v-if="item.app_package">{{ item.app_package }}</span>
              </div>
            </div>
          </div>
          <a-empty v-else :description="t('compat_page_sets.empty_sets')" />
        </a-spin>
      </a-card>

      <a-card class="compat-detail-card" :title="t('compat_page_sets.matrix_title')" size="small">
        <template #extra>
          <a-space v-if="runs.length">
            <a-select
              v-model:value="selectedRunId"
              :options="runOptions"
              style="width: 260px"
              size="small"
              @change="() => loadRunDetail()"
            />
            <a-button size="small" @click="() => loadRunDetail()">{{ t('common.refresh') }}</a-button>
          </a-space>
        </template>

        <a-spin :spinning="loadingDetail">
          <template v-if="activeRun && activeRun.results?.length">
            <div class="matrix-grid">
              <div v-for="cell in activeRun.results" :key="cell.id" class="matrix-cell">
                <div class="cell-head">
                  <div>
                    <strong>{{ cell.page_title }}</strong>
                    <div class="cell-device">{{ cell.device_label }} ({{ cell.device_serial }})</div>
                  </div>
                  <a-space size="small">
                    <a-tag :color="statusColor(cell.reviewer_status || cell.status)">
                      {{ cell.reviewer_status || cell.status }}
                    </a-tag>
                    <a-tag v-if="cell.diff_ratio != null" color="blue">
                      {{ cell.diff_ratio }}%
                    </a-tag>
                  </a-space>
                </div>

                <div v-if="cell.error_message" class="cell-error">{{ cell.error_message }}</div>
                <div v-if="cell.screenshot_url || cell.diff_url" class="cell-images">
                  <div v-if="cell.screenshot_url" class="img-box">
                    <span>{{ t('compat_page_sets.screen_label') }}</span>
                    <img :src="cell.screenshot_url" alt="screenshot" />
                  </div>
                  <div v-if="cell.diff_url" class="img-box">
                    <span>{{ t('compat_page_sets.diff_label') }}</span>
                    <img :src="cell.diff_url" alt="diff" />
                  </div>
                </div>

                <div v-if="canModify" class="cell-review-actions">
                  <a-button size="small" @click="markReview(cell.id, 'PASS')">{{ t('compat_page_sets.verdict_pass') }}</a-button>
                  <a-button size="small" @click="markReview(cell.id, 'WARNING')">{{ t('compat_page_sets.verdict_warning') }}</a-button>
                  <a-button size="small" danger @click="markReview(cell.id, 'FAIL')">{{ t('compat_page_sets.verdict_fail') }}</a-button>
                </div>
              </div>
            </div>
          </template>
          <a-empty v-else :description="t('compat_page_sets.empty_results')" />
        </a-spin>
      </a-card>
    </div>

    <a-modal
      v-model:open="createModalOpen"
      :title="t('compat_page_sets.create_title')"
      :confirm-loading="creating"
      width="560px"
      @ok="submitCreate"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('compat_page_sets.name_label')">
          <a-input v-model:value="createForm.name" />
        </a-form-item>
        <a-form-item :label="t('case.mobile.package_name')">
          <a-input v-model:value="createForm.app_package" placeholder="com.example.app" />
        </a-form-item>
        <a-form-item :label="t('compat_page_sets.page_keys_label')">
          <a-input v-model:value="createForm.pagesText" placeholder="home:首页, login:登录页" />
        </a-form-item>
        <a-form-item :label="t('compat_page_sets.devices_label')">
          <a-select v-model:value="createForm.device_ids" mode="multiple" :options="deviceOptions" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import {
  compatPageSetApi,
  deviceApi,
  projectApi,
  type CompatPageSetItem,
  type CompatVisualRunItem,
  type DeviceItem,
  type ProjectItem,
} from '@/api'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { canEditProjectByRole } from '@/utils/permissions'

const ANDROID_PACKAGE_RE = /^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$/

function parsePositiveId(value: unknown): number | undefined {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const auth = useAuthStore()

const projects = ref<ProjectItem[]>([])
const devices = ref<DeviceItem[]>([])
const projectId = ref<number | undefined>(parsePositiveId(route.query.project_id))
const pageSets = ref<CompatPageSetItem[]>([])
const selectedSet = ref<CompatPageSetItem | null>(null)
const runs = ref<CompatVisualRunItem[]>([])
const selectedRunId = ref<number | undefined>()
const activeRun = ref<CompatVisualRunItem | null>(null)
const loadingSets = ref(false)
const loadingDetail = ref(false)
const runningSetId = ref<number | null>(null)
const createModalOpen = ref(false)
const creating = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null
let detailReqSeq = 0
let setsReqSeq = 0
let runsReqSeq = 0

const createForm = reactive({
  name: '',
  app_package: '',
  pagesText: 'home:首页',
  device_ids: [] as number[],
})

const canModify = computed(() => {
  const proj = projects.value.find((p) => p.id === projectId.value)
  return canEditProjectByRole(auth.user?.role, proj?.current_user_role)
})

const projectOptions = computed(() => projects.value.map((p) => ({ label: p.name, value: p.id })))
const deviceOptions = computed(() =>
  devices.value.map((d) => ({ label: `${d.brand || ''} ${d.model || d.serial} (${d.serial})`, value: d.id })),
)
const runOptions = computed(() =>
  runs.value.map((r) => ({ label: `#${r.id} · ${r.status}`, value: r.id })),
)

function statusColor(status: string) {
  return ({ PASS: 'green', WARNING: 'orange', FAIL: 'red', ERROR: 'magenta' } as Record<string, string>)[status] || 'default'
}

function stopRunPolling() {
  if (pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function syncRunPolling(run: CompatVisualRunItem | null) {
  stopRunPolling()
  if (run && (run.status === 'pending' || run.status === 'running')) {
    const targetRunId = run.id
    pollTimer = setInterval(() => {
      if (selectedRunId.value === targetRunId) {
        void loadRunDetail(true)
      } else {
        stopRunPolling()
      }
    }, 2500)
  }
}

function resetCreateForm() {
  createForm.name = ''
  createForm.app_package = ''
  createForm.pagesText = 'home:首页'
  createForm.device_ids = []
}

function openCreateModal() {
  resetCreateForm()
  createModalOpen.value = true
}

function handleProjectChange() {
  stopRunPolling()
  setsReqSeq += 1
  runsReqSeq += 1
  detailReqSeq += 1
  selectedSet.value = null
  runs.value = []
  selectedRunId.value = undefined
  activeRun.value = null
  if (typeof router.replace === 'function') {
    const nextQuery = { ...route.query } as Record<string, string | undefined>
    if (projectId.value) {
      nextQuery.project_id = String(projectId.value)
    } else {
      delete nextQuery.project_id
    }
    void router.replace({ query: nextQuery })
  }
  void loadPageSets()
}

async function loadPageSets() {
  const targetProjId = projectId.value
  if (!targetProjId) return
  const seq = ++setsReqSeq
  loadingSets.value = true
  try {
    const list = await compatPageSetApi.list(targetProjId)
    if (seq !== setsReqSeq || projectId.value !== targetProjId) return
    pageSets.value = list
    if (list.length) {
      const keep = selectedSet.value && list.find((item) => item.id === selectedSet.value?.id)
      await selectPageSet(keep || list[0])
    } else {
      selectedSet.value = null
      runs.value = []
      selectedRunId.value = undefined
      activeRun.value = null
      stopRunPolling()
    }
  } catch (err: unknown) {
    if (seq === setsReqSeq) {
      message.error(extractApiError(err, t('compat_page_sets.load_failed')))
    }
  } finally {
    if (seq === setsReqSeq) {
      loadingSets.value = false
    }
  }
}

async function selectPageSet(item: CompatPageSetItem, preferredRunId?: number) {
  stopRunPolling()
  const seq = ++runsReqSeq
  selectedSet.value = item
  runs.value = []
  selectedRunId.value = undefined
  activeRun.value = null
  try {
    const runList = await compatPageSetApi.listRuns(item.id)
    if (seq !== runsReqSeq || selectedSet.value?.id !== item.id) return
    runs.value = runList
    const targetRunId =
      preferredRunId && runList.some((r) => r.id === preferredRunId) ? preferredRunId : runList[0]?.id
    if (targetRunId) {
      selectedRunId.value = targetRunId
      await loadRunDetail()
    }
  } catch (err: unknown) {
    if (seq === runsReqSeq) {
      message.error(extractApiError(err, t('compat_page_sets.load_failed')))
    }
  }
}

async function loadRunDetail(silent = false) {
  const targetId = selectedRunId.value
  if (!targetId) return
  const seq = ++detailReqSeq
  if (!silent) loadingDetail.value = true
  try {
    const detail = await compatPageSetApi.getRunDetail(targetId)
    if (seq === detailReqSeq && selectedRunId.value === targetId) {
      activeRun.value = detail
      syncRunPolling(detail)
    }
  } catch (err: unknown) {
    if (!silent && seq === detailReqSeq) {
      message.error(extractApiError(err, t('compat_page_sets.load_failed')))
    }
  } finally {
    if (!silent && seq === detailReqSeq) loadingDetail.value = false
  }
}

async function runPageSet(item: CompatPageSetItem) {
  if (!canModify.value) return
  runningSetId.value = item.id
  try {
    const run = await compatPageSetApi.triggerRun(item.id)
    message.success(t('compat_page_sets.run_started'))
    await selectPageSet(item, run.id)
  } catch (err: unknown) {
    message.error(extractApiError(err, t('compat_page_sets.run_failed')))
  } finally {
    runningSetId.value = null
  }
}

async function deletePageSet(setId: number) {
  if (!canModify.value) return
  try {
    await compatPageSetApi.remove(setId)
    if (selectedSet.value?.id === setId) {
      selectedSet.value = null
      runs.value = []
      selectedRunId.value = undefined
      activeRun.value = null
      stopRunPolling()
    }
    await loadPageSets()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('compat_page_sets.delete_failed')))
  }
}

async function submitCreate() {
  if (!projectId.value || !createForm.name.trim() || !createForm.device_ids.length) {
    message.warning(t('compat_page_sets.form_invalid'))
    return
  }
  const pkgTrimmed = createForm.app_package.trim()
  if (pkgTrimmed && !ANDROID_PACKAGE_RE.test(pkgTrimmed)) {
    message.warning(t('compat_page_sets.invalid_app_package'))
    return
  }
  const rawParts = createForm.pagesText
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)
  if (!rawParts.length) {
    message.warning(t('compat_page_sets.form_invalid'))
    return
  }
  const seenKeys = new Set<string>()
  const pages: Array<{ key: string; title: string; setup_steps: [] }> = []
  for (let idx = 0; idx < rawParts.length; idx += 1) {
    const [rawKey, title] = rawParts[idx].split(':')
    const trimmedKey = (rawKey || '').trim()
    const sanitized = trimmedKey.replace(/[^A-Za-z0-9_-]/g, '_').replace(/^_+|_+$/g, '')
    const hasExplicitAsciiKey = Boolean(sanitized && /[A-Za-z0-9]/.test(sanitized))
    let cleanKey = hasExplicitAsciiKey ? sanitized : `page_${idx + 1}`
    if (hasExplicitAsciiKey && seenKeys.has(cleanKey)) {
      message.warning(t('compat_page_sets.duplicate_page_key', { key: cleanKey }))
      return
    }
    while (seenKeys.has(cleanKey)) {
      cleanKey = `${cleanKey}_${idx + 1}`
    }
    seenKeys.add(cleanKey)
    pages.push({ key: cleanKey, title: (title || rawKey || `Page ${idx + 1}`).trim(), setup_steps: [] })
  }
  creating.value = true
  try {
    await compatPageSetApi.create(projectId.value, {
      name: createForm.name.trim(),
      app_package: pkgTrimmed || undefined,
      pages,
      device_ids: createForm.device_ids,
    })
    createModalOpen.value = false
    resetCreateForm()
    await loadPageSets()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('compat_page_sets.create_failed')))
  } finally {
    creating.value = false
  }
}

async function markReview(resultId: number, reviewerStatus: 'PASS' | 'WARNING' | 'FAIL') {
  if (!canModify.value) return
  try {
    const updated = await compatPageSetApi.reviewResult(resultId, { reviewer_status: reviewerStatus })
    if (activeRun.value?.results) {
      activeRun.value.results = activeRun.value.results.map((r) => (r.id === resultId ? updated : r))
    }
  } catch (err: unknown) {
    message.error(extractApiError(err, t('compat_page_sets.review_failed')))
  }
}

watch(
  () => route.query.project_id,
  (rawQueryId) => {
    const nextId = parsePositiveId(rawQueryId)
    if (nextId && nextId !== projectId.value && projects.value.some((p) => p.id === nextId)) {
      projectId.value = nextId
      handleProjectChange()
    }
  },
)

onMounted(async () => {
  try {
    const [projList, devList] = await Promise.all([projectApi.list(), deviceApi.list()])
    projects.value = projList
    devices.value = devList
    if (!projectId.value || (projList.length && !projList.some((p) => p.id === projectId.value))) {
      projectId.value = projList[0]?.id
    }
    await loadPageSets()
  } catch (err: unknown) {
    message.error(extractApiError(err, t('compat_page_sets.load_failed')))
  }
})

onBeforeUnmount(() => {
  stopRunPolling()
})
</script>

<style scoped>
.compat-page-sets { padding: 16px; }
.compat-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; flex-wrap: wrap; gap: 12px; }
.compat-header h2 { margin: 0; font-size: 18px; }
.compat-subtitle { margin: 4px 0 0; font-size: 12px; color: var(--c-text-secondary); }
.compat-layout { display: grid; grid-template-columns: 320px minmax(0, 1fr); gap: 16px; }
.set-list { display: flex; flex-direction: column; gap: 8px; }
.set-item { padding: 10px 12px; border: 1px solid var(--c-border); border-radius: 8px; cursor: pointer; }
.set-item.active { border-color: #1677ff; background: rgba(22, 119, 255, 0.06); }
.set-title-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.set-meta { display: flex; gap: 10px; margin-top: 4px; font-size: 12px; color: var(--c-text-secondary); }
.matrix-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
.matrix-cell { border: 1px solid var(--c-border); border-radius: 8px; padding: 10px; display: flex; flex-direction: column; gap: 8px; }
.cell-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.cell-device { font-size: 11px; color: var(--c-text-secondary); }
.cell-images { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; }
.img-box { display: flex; flex-direction: column; gap: 4px; font-size: 11px; }
.img-box img { width: 100%; max-height: 220px; object-fit: contain; border-radius: 4px; background: #111; }
.cell-review-actions { display: flex; gap: 6px; margin-top: auto; }
.cell-error { color: #ff4d4f; font-size: 12px; }
@media (max-width: 900px) { .compat-layout { grid-template-columns: 1fr; } }
</style>
