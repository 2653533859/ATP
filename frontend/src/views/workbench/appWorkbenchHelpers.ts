import type { DeviceItem, ModuleTreeItem, TaskType } from '@/api'
import { extractApiError } from '@/utils/apiError'
import { formatLocalDateTime } from '@/utils/dateTime'

export function collectModuleIds(nodes: ModuleTreeItem[], targetId: number): Set<number> | null {
  for (const node of nodes) {
    if (node.id === targetId) {
      const ids = new Set<number>([node.id])
      const walk = (children: ModuleTreeItem[]) => {
        for (const ch of children) {
          ids.add(ch.id)
          walk(ch.children || [])
        }
      }
      walk(node.children || [])
      return ids
    }
    const found = collectModuleIds(node.children || [], targetId)
    if (found) return found
  }
  return null
}

export function positiveInt(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

export function errorMessage(error: unknown, fallback: string) {
  return extractApiError(error, fallback)
}

export function formatTime(value?: string | null) {
  return formatLocalDateTime(value, '—')
}

export function formatSize(bytes: number) {
  if (!bytes) return '0 B'
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function taskTypeColor(type: TaskType) {
  return ({ performance: 'blue', stability: 'orange', fluency: 'purple' } as Record<string, string>)[type] || 'default'
}

export function formatDeviceStatusLabel(status: DeviceItem['status'], t: (key: string) => string) {
  return t(`app_workbench.device_status.${status}`)
}

export function formatTaskTypeLabel(type: TaskType, t: (key: string) => string) {
  return t(`mobile_special.task_types.${type}`)
}

export function formatSourceTypeLabel(source: string, t: (key: string) => string) {
  return t(`mobile_special.source_types.${source}`)
}

export function formatDeviceScopeLabel(scope: string, t: (key: string) => string) {
  return t(`mobile_special.device_scopes.${scope}`)
}

export function formatRunStatusLabel(status: string | null | undefined, t: (key: string) => string) {
  if (!status) return t('app_workbench.status.unknown')
  const key = ['pending', 'running', 'completed', 'passed', 'failed', 'error', 'stopped', 'cancelled'].includes(status)
    ? status
    : 'unknown'
  return t(`app_workbench.status.${key}`)
}
