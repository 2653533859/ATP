<template>
  <a-modal
    :open="open"
    :title="t('device.mirror_modal.transport_metrics_title')"
    width="680px"
    :footer="null"
    @cancel="emit('update:open', false)"
  >
    <div class="metrics-toolbar">
      <span class="metrics-serial">{{ serial || metrics?.serial || '-' }}</span>
      <a-space size="small">
        <a-button size="small" :loading="loading" @click="loadMetrics">
          {{ t('device.mirror_modal.transport_metrics_refresh') }}
        </a-button>
        <a-button size="small" danger :loading="resetting" :disabled="!deviceId || canModify === false" @click="handleReset">
          {{ t('device.mirror_modal.transport_metrics_reset') }}
        </a-button>
      </a-space>
    </div>

    <a-spin :spinning="loading">
      <a-table
        v-if="rows.length"
        :columns="columns"
        :data-source="rows"
        row-key="operation"
        size="small"
        :pagination="false"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'bytes'">
            {{ formatBytes(record.bytes) }}
          </template>
          <template v-else-if="column.key === 'p50_ms'">
            {{ record.p50_ms != null ? `${record.p50_ms} ms` : '-' }}
          </template>
          <template v-else-if="column.key === 'p95_ms'">
            {{ record.p95_ms != null ? `${record.p95_ms} ms` : '-' }}
          </template>
        </template>
      </a-table>
      <a-empty v-else :description="t('device.mirror_modal.transport_metrics_empty')" />
    </a-spin>
  </a-modal>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { deviceApi, type DeviceTransportMetricsOut } from '@/api'
import { extractApiError } from '@/utils/apiError'

const props = defineProps<{
  open: boolean
  deviceId: number | null
  serial?: string | null
  canModify?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:open', val: boolean): void
}>()

const { t } = useI18n()
const loading = ref(false)
const resetting = ref(false)
const metrics = ref<DeviceTransportMetricsOut | null>(null)
let requestSeq = 0

const columns = computed(() => [
  { title: t('device.mirror_modal.transport_col_operation'), dataIndex: 'operation', key: 'operation' },
  { title: t('device.mirror_modal.transport_col_count'), dataIndex: 'count', key: 'count', width: 76 },
  { title: t('device.mirror_modal.transport_col_failures'), dataIndex: 'failures', key: 'failures', width: 80 },
  { title: 'P50', dataIndex: 'p50_ms', key: 'p50_ms', width: 90 },
  { title: 'P95', dataIndex: 'p95_ms', key: 'p95_ms', width: 90 },
  { title: t('device.mirror_modal.transport_col_bytes'), dataIndex: 'bytes', key: 'bytes', width: 95 },
])

const rows = computed(() => {
  const ops = metrics.value?.operations || {}
  return Object.entries(ops).map(([operation, stat]) => ({
    operation,
    ...stat,
  }))
})

function formatBytes(value: number) {
  if (!value) return '0 B'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / (1024 * 1024)).toFixed(2)} MB`
}

async function loadMetrics() {
  if (!props.deviceId || typeof deviceApi.transportMetrics !== 'function') return
  const seq = ++requestSeq
  loading.value = true
  try {
    const res = await deviceApi.transportMetrics(props.deviceId)
    if (seq === requestSeq) {
      metrics.value = res
    }
  } catch (err: unknown) {
    if (seq === requestSeq) {
      metrics.value = null
      message.warning(extractApiError(err, t('device.mirror_modal.transport_metrics_load_failed')))
    }
  } finally {
    if (seq === requestSeq) {
      loading.value = false
    }
  }
}

async function handleReset() {
  const targetDevId = props.deviceId
  if (
    !targetDevId ||
    resetting.value ||
    props.canModify === false ||
    typeof deviceApi.resetTransportMetrics !== 'function'
  ) {
    return
  }
  resetting.value = true
  try {
    await deviceApi.resetTransportMetrics(targetDevId)
    if (props.open && props.deviceId === targetDevId) {
      await loadMetrics()
    }
  } catch (err: unknown) {
    message.warning(extractApiError(err, t('device.mirror_modal.transport_metrics_reset_failed')))
  } finally {
    resetting.value = false
  }
}

watch(
  () => [props.open, props.deviceId] as const,
  ([opened, devId]) => {
    if (opened && devId) {
      void loadMetrics()
    } else {
      requestSeq += 1
      loading.value = false
      resetting.value = false
      metrics.value = null
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.metrics-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.metrics-serial {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--c-text-secondary);
}
</style>
