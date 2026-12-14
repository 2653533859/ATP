<template>
  <a-drawer
    :open="open"
    :title="t('performance.manage_scripts')"
    :width="640"
    @update:open="emit('update:open', $event)"
  >
    <a-table
      :columns="scriptColumns"
      :data-source="scripts"
      :loading="loading"
      :pagination="false"
      row-key="object_name"
      size="small"
      :scroll="{ x: 'max-content' }"
      :locale="{ emptyText: t('performance.empty_scripts') }"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'filename'">
          <span class="mono">{{ record.filename }}</span>
        </template>
        <template v-else-if="column.key === 'size'">
          <span class="mono tabular-nums">{{ formatPerformanceBytes(record.size) }}</span>
        </template>
        <template v-else-if="column.key === 'last_modified'">
          <span class="mono tabular-nums">{{ formatPerformanceDate(record.last_modified) }}</span>
        </template>
        <template v-else-if="column.key === 'actions'">
          <a-popconfirm
            v-if="canModify"
            :title="t('common.confirm_delete')"
            @confirm="emit('delete', record.object_name)"
          >
            <a-button type="link" size="small" danger :loading="deletingScriptName === record.object_name">
              {{ t('common.delete') }}
            </a-button>
          </a-popconfirm>
        </template>
      </template>
    </a-table>
  </a-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatPerformanceBytes, formatPerformanceDate } from '@/utils/performanceFormat'
import type { PerformanceScriptItem } from './performanceCenterTypes'

defineProps<{
  open: boolean
  loading: boolean
  scripts: PerformanceScriptItem[]
  canModify: boolean
  deletingScriptName: string | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  delete: [objectName: string]
}>()

const { t } = useI18n()

const scriptColumns = computed(() => [
  { title: t('performance.script_object_name'), dataIndex: 'filename', key: 'filename', ellipsis: true },
  { title: t('performance.script_size'), key: 'size', width: 100 },
  { title: t('common.updated_at'), key: 'last_modified', width: 170 },
  { title: t('common.actions'), key: 'actions', width: 90 },
])
</script>

<style scoped>
.mono {
  font-family: var(--font-mono);
}
</style>
