<template>
  <section class="node-strip">
    <div class="node-strip-header">
      <div>
        <div class="section-label">{{ t('performance.nodes') }}</div>
        <div class="field-hint">{{ t('performance.node_hint') }}</div>
      </div>
      <a-space>
        <a-button size="small" :loading="loading" @click="emit('refresh')">
          <template #icon><ReloadOutlined /></template>
          {{ t('performance.node_refresh') }}
        </a-button>
        <a-button size="small" type="primary" :disabled="!canModify" @click="emit('create')">
          <template #icon><PlusOutlined /></template>
          {{ t('performance.node_register') }}
        </a-button>
      </a-space>
    </div>
    <a-empty v-if="nodes.length === 0" :image="false" :description="t('performance.no_nodes')" />
    <div v-else class="node-grid">
      <div v-for="node in nodes" :key="node.id" class="node-card" :class="`node-card-${node.status}`">
        <div class="node-card-title">
          <a-badge :status="badgeStatus(node.status)" />
          <strong>{{ node.name }}</strong>
          <a-tag>{{ statusLabel(node.status) }}</a-tag>
        </div>
        <div class="muted mono">{{ node.node_id }} · {{ node.queue_name }}</div>
        <div class="muted node-executors">{{ t('performance.node_executors') }}：{{ formatNodeExecutors(node) }}</div>
        <div class="node-card-meta">
          <span>{{ t('performance.node_capacity') }}</span>
          <strong>{{ capacityLabel(node) }}</strong>
        </div>
        <div class="muted node-heartbeat">
          {{ node.last_heartbeat_at ? t('performance.node_last_heartbeat', { value: formatPerformanceDate(node.last_heartbeat_at) }) : t('performance.node_waiting_heartbeat') }}
        </div>
        <div v-if="node.last_error" class="node-error">
          <span>{{ t('performance.node_error') }}：</span>{{ node.last_error }}
        </div>
        <div class="node-card-actions">
          <a-button size="small" :disabled="!canModify" @click="emit('edit', node)">
            <template #icon><EditOutlined /></template>
            {{ t('common.edit') }}
          </a-button>
          <a-popconfirm :disabled="!canModify" :title="t('performance.node_delete_confirm')" @confirm="emit('delete', node)">
            <a-button size="small" danger :disabled="!canModify">
              <template #icon><DeleteOutlined /></template>
              {{ t('common.delete') }}
            </a-button>
          </a-popconfirm>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { DeleteOutlined, EditOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons-vue'
import type { PerformanceNodeItem } from '@/api'
import { formatNodeExecutors, formatPerformanceDate } from '@/utils/performanceFormat'

withDefaults(defineProps<{ nodes: PerformanceNodeItem[]; loading: boolean; canModify?: boolean }>(), {
  canModify: true,
})
const emit = defineEmits<{
  refresh: []
  create: []
  edit: [node: PerformanceNodeItem]
  delete: [node: PerformanceNodeItem]
}>()
const { t } = useI18n()

function statusLabel(status: string) {
  return t(`performance.node_status.${status}`, status)
}

function badgeStatus(status: string): 'success' | 'default' | 'error' | 'warning' {
  if (status === 'online') return 'success'
  if (status === 'draining') return 'warning'
  if (status === 'disabled') return 'default'
  return 'error'
}

function capacityLabel(node: PerformanceNodeItem) {
  const vus = t('performance.node_vus_limit', { value: node.max_vus ?? '∞' })
  const concurrency = t('performance.node_concurrency_limit', { value: node.max_concurrency ?? '∞' })
  return `${vus} · ${concurrency}`
}
</script>

<style scoped>
.node-strip {
  margin-bottom: 20px;
  padding: var(--space-4);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-lg);
  background: var(--c-bg-elevated);
}
.node-strip-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}
.section-label {
  margin-bottom: 4px;
  color: var(--c-text);
  font-weight: 600;
}
.field-hint {
  margin-top: 4px;
  color: var(--c-text-tertiary);
  font-size: 12px;
}
.node-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(248px, 1fr));
  gap: 10px;
}
.node-card {
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  background: var(--c-bg-body);
  color: var(--c-text);
}
.node-card-online {
  border-left: 3px solid var(--c-success);
}
.node-card-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.node-card-title strong {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.node-card-title :deep(.ant-tag) {
  margin-inline-start: auto;
  margin-inline-end: 0;
  font-size: 12px;
}
.muted {
  color: var(--c-text-tertiary);
}
.mono {
  font-family: var(--font-mono);
  font-size: 12px;
}
.node-card-meta {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 10px;
  color: var(--c-text-secondary);
  font-size: 12px;
}
.node-heartbeat {
  margin-top: 6px;
  font-size: 12px;
}
.node-error {
  margin-top: 8px;
  padding: 6px 8px;
  color: var(--c-warning);
  font-size: 12px;
  line-height: 1.5;
  word-break: break-word;
  border: 1px solid var(--c-border);
  border-left: 3px solid var(--c-warning);
  border-radius: var(--radius-xs);
  background: var(--c-warning-soft);
}
.node-executors {
  margin-top: 5px;
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.node-card-actions {
  display: flex;
  gap: 6px;
  margin-top: 10px;
}
</style>
