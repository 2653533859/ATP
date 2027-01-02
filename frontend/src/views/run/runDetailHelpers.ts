import { message } from 'ant-design-vue'
import type { DistributedSpanItem, RunDetailItem, RunStepItem } from '@/api'
import { formatLocalDateTime } from '@/utils/dateTime'
import { formatRedactedJson, redactSensitiveText } from '@/utils/runDetail'

export interface FlattenedSpanRow {
  span: DistributedSpanItem
  depth: number
}

export function formatJson(data: unknown) {
  return formatRedactedJson(data, true)
}

export function formatInlineJson(data: unknown) {
  return formatRedactedJson(data, false)
}

export function fallbackCopyToClipboard(text: string): boolean {
  if (typeof document === 'undefined' || !document.body) return false
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.top = '-9999px'
  textarea.style.left = '-9999px'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  try {
    textarea.focus()
    textarea.select()
    return typeof document.execCommand === 'function' && document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(textarea)
  }
}

export async function copyRedactedTextToClipboard(text: string, successMessage: string, failureMessage: string) {
  const safeText = redactSensitiveText(text)
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(safeText)
      message.success(successMessage)
      return
    } catch {
      // Fall back to execCommand on non-HTTPS or restricted clipboard contexts
    }
  }
  if (fallbackCopyToClipboard(safeText)) {
    message.success(successMessage)
    return
  }
  message.error(failureMessage)
}

export function errorMessage(error: unknown, fallback = '') {
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message
  return fallback
}

export function formatTime(value?: string | null) {
  return formatLocalDateTime(value)
}

export function triageColor(cat?: string) {
  switch (cat) {
    case 'biz_bug': return 'red'
    case 'env_issue': return 'orange'
    case 'script_bug': return 'purple'
    case 'data_issue': return 'gold'
    case 'false_positive': return 'default'
    case 'unconfirmed': return 'blue'
    default: return 'blue'
  }
}

export function trackerTypeLabel(type: string) {
  return { jira: 'Jira', github: 'GitHub Issues', gitlab: 'GitLab Issues', zentao: 'Zentao' }[type] ?? type
}

export function compareRunSteps(a: RunStepItem, b: RunStepItem) {
  return a.step_index - b.step_index || (a.id ?? 0) - (b.id ?? 0)
}

export function orderedRunDetail(data: RunDetailItem) {
  return { ...data, steps: [...(data.steps ?? [])].sort(compareRunSteps) }
}

export function flattenDistributedSpans(spans: DistributedSpanItem[] | undefined, depth = 0): FlattenedSpanRow[] {
  if (!Array.isArray(spans) || !spans.length) return []
  const rows: FlattenedSpanRow[] = []
  for (const span of spans) {
    rows.push({ span, depth })
    if (Array.isArray(span.children) && span.children.length) {
      rows.push(...flattenDistributedSpans(span.children, depth + 1))
    }
  }
  return rows
}

export function stepOutcomeMeta(step: RunStepItem): {
  strategy?: string
  ignored_failure?: boolean
  synthetic_skip?: boolean
  skip_reason?: string
  error_code?: string
  suggestion?: string
} | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const outcome = rd?.outcome
  if (outcome && typeof outcome === 'object') {
    return outcome as {
      strategy?: string
      ignored_failure?: boolean
      synthetic_skip?: boolean
      skip_reason?: string
      error_code?: string
      suggestion?: string
    }
  }
  return null
}

export function stepRetryMeta(step: RunStepItem): { attempts: number; retried: boolean; history?: Array<Record<string, unknown>> } | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const retry = rd?.retry
  if (retry && typeof retry === 'object') {
    return retry as { attempts: number; retried: boolean; history?: Array<Record<string, unknown>> }
  }
  return null
}

export function stepImageMatchMeta(step: RunStepItem): { status?: string; assertion_passed?: boolean; error_code?: string } | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  const im = rd?.image_match
  if (im && typeof im === 'object') {
    return im as { status?: string; assertion_passed?: boolean; error_code?: string }
  }
  return null
}

export function stepVerificationStatus(step: RunStepItem): string | null {
  const rd = step.response_data as Record<string, unknown> | null | undefined
  return typeof rd?.verification_status === 'string' ? rd.verification_status : null
}

export function spanBarStyle(span: DistributedSpanItem, totalDurationMs: number) {
  const total = totalDurationMs > 0 ? totalDurationMs : 1
  const left = Math.max(0, Math.min(98, (span.start_time_offset_ms / total) * 100))
  const width = Math.max(2, Math.min(100 - left, (span.duration_ms / total) * 100))
  return { left: `${left}%`, width: `${width}%` }
}
