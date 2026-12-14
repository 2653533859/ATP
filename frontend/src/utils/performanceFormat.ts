import type { EChartsOption } from 'echarts'
import type { PerformanceNodeItem, PerformanceRunItem, PerformanceTrendItem } from '@/api'

export const PERFORMANCE_TREND_WINDOWS = [7, 30, 90] as const

const ACTIVE_PERFORMANCE_STATUSES = new Set([
  'pending',
  'queued',
  'running',
  'stopping',
  'cancelling',
])

const PERFORMANCE_STATUS_COLORS: Record<string, string> = {
  pending: 'default',
  queued: 'default',
  running: 'processing',
  cancelling: 'warning',
  stopping: 'warning',
  success: 'success',
  failed: 'error',
  error: 'error',
  cancelled: 'warning',
  stopped: 'warning',
}

interface ErrorResponseLike {
  response?: {
    data?: {
      detail?: unknown
      message?: unknown
    }
  }
  message?: unknown
}

/**
 * Type guard checking whether a value is a finite number.
 */
export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/**
 * Return whether a performance run status represents an in-flight execution.
 */
export function isActivePerformanceStatus(status: string): boolean {
  return ACTIVE_PERFORMANCE_STATUSES.has(status)
}

/**
 * Map a performance run status to an Ant Design tag color token.
 */
export function performanceStatusColor(status: string): string {
  return PERFORMANCE_STATUS_COLORS[status] || 'default'
}

/**
 * Clamp a performance run's progress percentage into an integer in [0, 100].
 */
export function performanceProgressPercent(
  runOrPercent: Pick<PerformanceRunItem, 'progress_percent'> | number | null | undefined,
): number {
  const raw = typeof runOrPercent === 'number' ? runOrPercent : runOrPercent?.progress_percent
  if (!isFiniteNumber(raw)) return 0
  return Math.max(0, Math.min(100, Math.round(raw)))
}

/**
 * Format an ISO timestamp into compact local `M/D HH:mm` notation.
 */
export function formatPerformanceDate(value?: string | null, fallback = '-'): string {
  if (!value) return fallback
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const month = date.getMonth() + 1
  const day = date.getDate()
  const hours = String(date.getHours()).padStart(2, '0')
  const minutes = String(date.getMinutes()).padStart(2, '0')
  return `${month}/${day} ${hours}:${minutes}`
}

/**
 * Format a duration in milliseconds, preserving `0` as `0ms`.
 */
export function formatPerformanceDuration(value?: number | null, fallback = '-'): string {
  if (!isFiniteNumber(value) || value < 0) return fallback
  if (value < 1000) return `${value}ms`
  return `${(value / 1000).toFixed(1)}s`
}

/**
 * Format a byte count into B / KB / MB, preserving `0` as `0 B`.
 */
export function formatPerformanceBytes(bytes?: number | null, fallback = '-'): string {
  if (!isFiniteNumber(bytes) || bytes < 0) return fallback
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

/**
 * Extract a finite numeric metric value for charts, returning `null` when missing.
 */
export function numericPerformanceMetric(value: unknown): number | null {
  return isFiniteNumber(value) ? value : null
}

/**
 * Format a numeric performance metric for display, preserving `0` and handling negatives.
 */
export function displayPerformanceMetric(value: unknown, suffix = '', fallback = '-'): string {
  if (!isFiniteNumber(value)) return fallback
  return `${value.toFixed(Math.abs(value) >= 100 ? 0 : 2)}${suffix}`
}

/**
 * Convert a ratio (`0..1`) to percentage (`0..100`) for charts, or `null` when missing.
 */
export function percentPerformanceValue(value: unknown): number | null {
  return isFiniteNumber(value) ? value * 100 : null
}

/**
 * Format a ratio (`0..1`) as a percentage string with two decimals, preserving `0` as `0.00%`.
 */
export function displayPerformancePercent(value: unknown, fallback = '-'): string {
  if (!isFiniteNumber(value)) return fallback
  return `${(value * 100).toFixed(2)}%`
}

/**
 * Return a finite metric value for `AStatistic`, or `fallback` when missing so `0` is not confused with missing.
 */
export function statisticPerformanceMetric(value: unknown, fallback = '-'): number | string {
  return isFiniteNumber(value) ? value : fallback
}

/**
 * Return a finite percentage (`value * 100`) for `AStatistic`, or `fallback` when missing.
 */
export function statisticPerformancePercent(value: unknown, fallback = '-'): number | string {
  return isFiniteNumber(value) ? value * 100 : fallback
}

/**
 * Format a baseline delta percentage with an explicit `+` sign for positive values.
 */
export function formatBaselineDelta(value: unknown, fallback = '-'): string {
  if (!isFiniteNumber(value)) return fallback
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
}

/**
 * Resolve supported executor names from a performance node's capabilities.
 */
export function nodeExecutorNames(node: Pick<PerformanceNodeItem, 'capabilities'> | null | undefined): string[] {
  const declared = node?.capabilities?.executors
  if (Array.isArray(declared)) {
    const values = declared.map((value) => String(value).trim()).filter(Boolean)
    if (values.length) return values
  }
  if (typeof declared === 'string') {
    const values = declared.split(',').map((value) => value.trim()).filter(Boolean)
    if (values.length) return values
  }
  const legacy = node?.capabilities?.executor
  return typeof legacy === 'string' && legacy.trim() ? [legacy.trim()] : ['k6']
}

/**
 * Format a performance node's supported executors as a comma-separated list.
 */
export function formatNodeExecutors(node: Pick<PerformanceNodeItem, 'capabilities'> | null | undefined): string {
  return nodeExecutorNames(node).join(', ')
}

/**
 * Generate an idempotency key for triggering a performance run.
 */
export function createPerformanceIdempotencyKey(prefix = 'performance'): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
}

/**
 * Extract a user-facing error message from an unknown error or Axios-like payload.
 */
export function extractPerformanceErrorMessage(error: unknown, fallback: string): string {
  if (typeof error === 'string' && error.trim()) return error
  if (typeof error === 'object' && error !== null) {
    const typed = error as ErrorResponseLike
    const detail = typed.response?.data?.detail
    if (typeof detail === 'string' && detail.trim()) return detail
    const responseMessage = typed.response?.data?.message
    if (typeof responseMessage === 'string' && responseMessage.trim()) return responseMessage
    if (typeof typed.message === 'string' && typed.message.trim()) return typed.message
  }
  if (error instanceof Error && error.message.trim()) return error.message
  return fallback
}

/**
 * Build the shared dual-axis ECharts option for the 7/30/90-day performance trend chart.
 */
export function buildPerformanceTrendOption(
  trend: PerformanceTrendItem | null | undefined,
  t: (key: string) => string,
): EChartsOption {
  const points = trend?.points || []
  return {
    tooltip: { trigger: 'axis' },
    legend: {
      top: 0,
      data: [t('performance.rps'), t('performance.p95'), t('performance.p99'), t('performance.error_rate')],
    },
    grid: { top: 42, right: 18, bottom: 32, left: 48 },
    xAxis: { type: 'category', data: points.map((point) => point.date) },
    yAxis: [
      { type: 'value', name: t('performance.latency_axis') },
      { type: 'value', name: t('performance.error_axis'), min: 0, max: 100 },
    ],
    series: [
      {
        name: t('performance.rps'),
        type: 'line',
        smooth: true,
        data: points.map((point) => numericPerformanceMetric(point.avg_rps)),
      },
      {
        name: t('performance.p95'),
        type: 'line',
        smooth: true,
        data: points.map((point) => numericPerformanceMetric(point.avg_p95_ms)),
      },
      {
        name: t('performance.p99'),
        type: 'line',
        smooth: true,
        data: points.map((point) => numericPerformanceMetric(point.avg_p99_ms)),
      },
      {
        name: t('performance.error_rate'),
        type: 'line',
        smooth: true,
        yAxisIndex: 1,
        data: points.map((point) => percentPerformanceValue(point.avg_error_rate)),
      },
    ],
  }
}
