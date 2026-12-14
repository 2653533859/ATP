<template>
  <a-table
    class="records-table"
    :columns="testColumns"
    :data-source="tests"
    :loading="loading"
    :pagination="false"
    :scroll="{ x: 'max-content' }"
    row-key="id"
    :locale="{ emptyText: t('performance.empty_tests') }"
  >
    <template #bodyCell="{ column, record }">
      <template v-if="column.key === 'id'">
        <span class="mono tabular-nums">{{ record.id }}</span>
      </template>
      <template v-else-if="column.key === 'name'">
        <div class="primary-text">{{ record.name }}</div>
        <div class="muted mono">{{ record.script_object_name }}</div>
        <div class="definition-meta">
          <a-tag v-if="record.baseline_run_id" color="purple">{{ t('performance.baseline_set') }}</a-tag>
          <a-tag v-if="record.schedule_enabled" color="cyan">{{ t('performance.schedule_enabled') }}</a-tag>
          <a-tag v-if="record.schedule_node_id" color="geekblue" class="tabular-nums">
            {{ t('performance.node') }} #{{ record.schedule_node_id }}
          </a-tag>
          <a-tag v-if="record.dataset_id" color="green" class="tabular-nums">
            {{ t('performance.dataset') }} #{{ record.dataset_id }}
          </a-tag>
        </div>
      </template>
      <template v-else-if="column.key === 'executor'">
        <a-tag color="blue">{{ record.executor }}</a-tag>
      </template>
      <template v-else-if="column.key === 'updated_at'">
        <span class="mono tabular-nums">{{ record.updated_at }}</span>
      </template>
      <template v-else-if="column.key === 'actions'">
        <a-space>
          <a-tooltip :title="t('performance.run')">
            <a-button
              size="small"
              type="primary"
              :disabled="!canModify"
              :aria-label="t('performance.run')"
              @click="emit('run', asPerfTest(record))"
            >
              <template #icon><PlayCircleOutlined /></template>
            </a-button>
          </a-tooltip>
          <a-tooltip :title="t('common.edit')">
            <a-button
              size="small"
              :disabled="!canModify"
              :aria-label="t('common.edit')"
              @click="emit('edit', asPerfTest(record))"
            >
              <template #icon><EditOutlined /></template>
            </a-button>
          </a-tooltip>
          <a-tooltip :title="t('performance.schedule')">
            <a-button
              size="small"
              :disabled="!canModify"
              :aria-label="t('performance.schedule')"
              @click="emit('schedule', asPerfTest(record))"
            >
              <template #icon><ClockCircleOutlined /></template>
            </a-button>
          </a-tooltip>
          <a-popconfirm
            v-if="record.baseline_run_id"
            :disabled="!canModify"
            :title="t('performance.msg.clear_baseline_confirm')"
            @confirm="emit('clear-baseline', asPerfTest(record))"
          >
            <a-tooltip :title="t('performance.clear_baseline')">
              <a-button size="small" :disabled="!canModify" :aria-label="t('performance.clear_baseline')">
                <template #icon><CloseCircleOutlined /></template>
              </a-button>
            </a-tooltip>
          </a-popconfirm>
          <a-popconfirm
            v-if="canModify"
            :title="t('common.confirm_delete')"
            @confirm="emit('delete', asPerfTest(record))"
          >
            <a-tooltip :title="t('performance.delete_test')">
              <a-button
                size="small"
                danger
                :aria-label="t('performance.delete_test')"
                :loading="deletingTestId === record.id"
              >
                <template #icon><DeleteOutlined /></template>
              </a-button>
            </a-tooltip>
          </a-popconfirm>
        </a-space>
      </template>
    </template>
  </a-table>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  ClockCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  EditOutlined,
  PlayCircleOutlined,
} from '@ant-design/icons-vue'
import type { PerformanceTestItem } from '@/api'

defineProps<{
  tests: PerformanceTestItem[]
  loading: boolean
  canModify: boolean
  deletingTestId: number | null
}>()

const emit = defineEmits<{
  run: [record: PerformanceTestItem]
  edit: [record: PerformanceTestItem]
  schedule: [record: PerformanceTestItem]
  'clear-baseline': [record: PerformanceTestItem]
  delete: [record: PerformanceTestItem]
}>()

const { t } = useI18n()

const asPerfTest = (record: unknown) => record as PerformanceTestItem

const testColumns = computed(() => [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
  { title: t('performance.name'), key: 'name' },
  { title: t('performance.executor'), key: 'executor', width: 100 },
  { title: t('common.updated_at'), dataIndex: 'updated_at', key: 'updated_at', width: 180 },
  { title: t('common.actions'), key: 'actions', width: 205 },
])
</script>

<style scoped>
.muted {
  color: var(--c-text-tertiary);
}

.primary-text {
  font-weight: 600;
  color: var(--c-text);
}

.definition-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-1);
}

.definition-meta :deep(.ant-tag) {
  margin-inline-end: 0;
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
}
</style>
