<template>
  <div class="page-shell healing-examples">
    <header class="page-header healing-toolbar">
      <div class="toolbar-left">
        <div class="toolbar-heading">
          <h2 class="toolbar-title">AI 自愈示例库</h2>
          <a-tag color="purple">全平台示例</a-tag>
        </div>
        <p class="toolbar-desc">示例来源于已采纳的历史失败步骤自愈记录或人工标注沉淀；仅做检索与质量维护，切换页签不触发 AI 生成。</p>
      </div>
      <div class="toolbar-right">
        <a-space wrap>
          <a-input
            v-model:value="filters.error_fingerprint"
            allow-clear
            placeholder="搜索错误特征"
            class="filter-input"
            size="small"
            @press-enter="loadExamples"
          />
          <a-select
            v-model:value="filters.case_type"
            allow-clear
            placeholder="用例类型"
            class="filter-select"
            size="small"
            :options="caseTypeOptions"
            @change="loadExamples"
          />
          <a-select
            v-model:value="qualityFilter"
            class="filter-select"
            size="small"
            :options="qualityOptions"
            @change="loadExamples"
          />
          <a-button type="primary" size="small" :loading="loading" @click="loadExamples">查询</a-button>
          <a-button size="small" @click="resetFilters">重置</a-button>
        </a-space>
      </div>
    </header>

    <div class="table-panel">
      <a-table
        :loading="loading"
        :data-source="examples"
        :columns="columns"
        :pagination="{ pageSize: 20 }"
        :scroll="{ x: 880 }"
        row-key="id"
        size="middle"
      >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'case_type'">
          <a-tag color="blue">{{ record.case_type }}</a-tag>
        </template>
        <template v-else-if="column.key === 'source'">
          <div class="source-cell">
            <a-tag :color="record.source_step_result_id ? 'geekblue' : 'default'">
              {{ sourceLabel(asExample(record)) }}
            </a-tag>
            <span v-if="sourceContextHint(asExample(record))" class="source-sub">
              {{ sourceContextHint(asExample(record)) }}
            </span>
          </div>
        </template>
        <template v-else-if="column.key === 'marked_high_quality'">
          <a-switch
            :checked="record.marked_high_quality"
            :loading="Boolean(togglingIds[record.id])"
            :disabled="Boolean(togglingIds[record.id])"
            size="small"
            @change="(checked: unknown) => toggleQuality(asExample(record), Boolean(checked))"
          />
        </template>
        <template v-else-if="column.key === 'suggestion_text'">
          <div class="suggestion">{{ record.suggestion_text }}</div>
        </template>
        <template v-else-if="column.key === 'step'">
          {{ stepName(asExample(record)) }}
        </template>
        <template v-else-if="column.key === 'action'">
          <a-button type="link" size="small" @click="openDetail(asExample(record))">详情</a-button>
          <a-popconfirm title="确认删除该示例？" @confirm="deleteExample(record.id)">
            <a-button type="link" size="small" danger>删除</a-button>
          </a-popconfirm>
        </template>
      </template>
      </a-table>
    </div>

    <a-modal v-model:open="detailOpen" title="示例详情" width="760px" :footer="null">
      <template v-if="selected">
        <a-descriptions bordered size="small" :column="1">
          <a-descriptions-item label="错误特征">{{ selected.error_fingerprint }}</a-descriptions-item>
          <a-descriptions-item label="用例类型">{{ selected.case_type }}</a-descriptions-item>
          <a-descriptions-item label="示例来源">{{ sourceLabel(selected) }}</a-descriptions-item>
          <a-descriptions-item v-if="sourceContextHint(selected)" label="来源上下文">{{ sourceContextHint(selected) }}</a-descriptions-item>
          <a-descriptions-item label="更新时间">{{ formatTime(selected.updated_at) }}</a-descriptions-item>
        </a-descriptions>
        <h3>上下文</h3>
        <pre class="json-block">{{ JSON.stringify(selected.step_context_json, null, 2) }}</pre>
        <h3>建议</h3>
        <a-textarea v-model:value="detailSuggestion" :rows="6" />
        <div class="modal-actions">
          <a-button type="primary" :loading="saving" :disabled="!detailSuggestion.trim()" @click="saveSuggestion">保存</a-button>
        </div>
      </template>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { message } from 'ant-design-vue'
import { aiHealingExampleApi, type HealingPromptExampleItem } from '@/api'
import { formatLocalDateTime } from '@/utils/dateTime'
// a-table #bodyCell 的 record 是 Record<string, any>；数据源类型在此断言收窄
const asExample = (record: unknown) => record as HealingPromptExampleItem

const loading = ref(false)
const saving = ref(false)
const togglingIds = ref<Record<number, boolean>>({})
const examples = ref<HealingPromptExampleItem[]>([])
let examplesLoadSeq = 0
const detailOpen = ref(false)
const selected = ref<HealingPromptExampleItem | null>(null)
const detailSuggestion = ref('')
const qualityFilter = ref<'all' | 'true' | 'false'>('all')

const filters = ref({
  error_fingerprint: '',
  case_type: undefined as string | undefined,
})

const caseTypeOptions = [
  { label: 'API', value: 'api' },
  { label: 'Web', value: 'web' },
  { label: 'Android', value: 'android' },
  { label: 'GraphQL', value: 'graphql' },
  { label: 'WebSocket', value: 'websocket' },
  { label: 'gRPC', value: 'grpc' },
]

const qualityOptions = [
  { label: '全部', value: 'all' },
  { label: '高质量', value: 'true' },
  { label: '未标注', value: 'false' },
]

const columns = computed(() => [
  { title: '错误特征', dataIndex: 'error_fingerprint', key: 'error_fingerprint', ellipsis: true },
  { title: '类型', key: 'case_type', width: 100 },
  { title: '来源', key: 'source', width: 180 },
  { title: '步骤', key: 'step', width: 150, ellipsis: true },
  { title: '建议', key: 'suggestion_text', ellipsis: true },
  { title: '高质量', key: 'marked_high_quality', width: 90 },
  { title: '操作', key: 'action', width: 120 },
])

function stepName(record: HealingPromptExampleItem) {
  const value = record.step_context_json?.step_name
  return typeof value === 'string' && value ? value : '—'
}

function sourceLabel(record: HealingPromptExampleItem) {
  if (record.source_step_result_id) {
    return `步骤结果 #${record.source_step_result_id}`
  }
  return '手工沉淀'
}

function sourceContextHint(record: HealingPromptExampleItem) {
  const ctx = record.step_context_json || {}
  const parts: string[] = []
  if (typeof ctx.case_name === 'string' && ctx.case_name.trim()) {
    parts.push(ctx.case_name.trim())
  }
  if (ctx.run_id != null) {
    parts.push(`运行 #${ctx.run_id}`)
  }
  return parts.join(' · ')
}

function formatTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

function resetFilters() {
  filters.value.error_fingerprint = ''
  filters.value.case_type = undefined
  qualityFilter.value = 'all'
  void loadExamples()
}

function buildParams() {
  return {
    error_fingerprint: filters.value.error_fingerprint.trim() || undefined,
    case_type: filters.value.case_type,
    high_quality:
      qualityFilter.value === 'all' ? undefined : qualityFilter.value === 'true',
    limit: 100,
  }
}

async function loadExamples() {
  const seq = ++examplesLoadSeq
  loading.value = true
  try {
    const list = await aiHealingExampleApi.list(buildParams())
    if (seq !== examplesLoadSeq) return
    examples.value = list
  } catch (error) {
    if (seq !== examplesLoadSeq) return
    message.error(error instanceof Error ? error.message : '加载失败')
  } finally {
    if (seq === examplesLoadSeq) {
      loading.value = false
    }
  }
}

async function toggleQuality(record: HealingPromptExampleItem, checked: boolean) {
  if (togglingIds.value[record.id]) return
  togglingIds.value = { ...togglingIds.value, [record.id]: true }
  try {
    await aiHealingExampleApi.update(record.id, { marked_high_quality: checked })
    record.marked_high_quality = checked
    message.success('已更新')
  } catch (error) {
    message.error(error instanceof Error ? error.message : '更新失败')
  } finally {
    const next = { ...togglingIds.value }
    delete next[record.id]
    togglingIds.value = next
  }
}

function openDetail(record: HealingPromptExampleItem) {
  selected.value = record
  detailSuggestion.value = record.suggestion_text
  detailOpen.value = true
}

async function saveSuggestion() {
  if (!selected.value || saving.value) return
  const trimmed = detailSuggestion.value.trim()
  if (!trimmed) {
    message.warning('建议内容不能为空')
    return
  }
  saving.value = true
  try {
    const updated = await aiHealingExampleApi.update(selected.value.id, {
      suggestion_text: trimmed,
    })
    Object.assign(selected.value, updated)
    detailSuggestion.value = updated.suggestion_text
    message.success('已保存')
  } catch (error) {
    message.error(error instanceof Error ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

async function deleteExample(id: number) {
  try {
    await aiHealingExampleApi.delete(id)
    message.success('已删除')
    await loadExamples()
  } catch (error) {
    message.error(error instanceof Error ? error.message : '删除失败')
  }
}

onMounted(loadExamples)
</script>

<style scoped>
.healing-examples {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.healing-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  background: var(--c-bg-elevated);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-xs);
}
.toolbar-left {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}
.toolbar-heading {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.toolbar-left .toolbar-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text);
  letter-spacing: -0.02em;
}
.toolbar-desc {
  margin: 0;
  font-size: 12px;
  color: var(--c-text-secondary);
}
.filter-input {
  width: 200px;
}
.filter-select {
  width: 130px;
}
.source-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
}
.source-sub {
  font-size: 11px;
  color: var(--c-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 165px;
}
.suggestion {
  max-width: 520px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.json-block {
  max-height: 280px;
  overflow: auto;
  padding: var(--space-3);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  color: var(--c-text);
  font-family: var(--font-mono);
}
.modal-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--space-3);
}
</style>
