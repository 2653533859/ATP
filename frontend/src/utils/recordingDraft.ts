import { getActivePinia } from 'pinia'
import type { RecordingKind, WebRecordingStep } from '@/api'
import { useAuthStore } from '@/stores/auth'

export interface LocalRecordingDraft {
  recordId?: number | null
  kind: RecordingKind
  projectId: number
  moduleId?: number | null
  title?: string
  targetUrl?: string
  browser?: string
  deviceId?: number | null
  deviceSerial?: string | null
  assetIds?: number[]
  steps: WebRecordingStep[]
  updatedAt: string
}

const STORAGE_PREFIX = 'atp:recording-draft:'
const LAST_MODULE_PREFIX = 'atp:last-module:'
const DRAFT_TTL_MS = 7 * 24 * 60 * 60 * 1000

function resolveUserScope(userId?: number | null): string {
  if (typeof userId === 'number' && userId > 0) {
    return String(userId)
  }
  try {
    if (getActivePinia()) {
      const storeUserId = useAuthStore().user?.id
      if (typeof storeUserId === 'number' && storeUserId > 0) {
        return String(storeUserId)
      }
    }
  } catch {
    // 单元测试未挂载 Pinia 或 auth store 未就绪时回退匿名作用域
  }
  return 'anon'
}

function storageKey(projectId: number, kind: RecordingKind, userId?: number | null): string {
  return `${STORAGE_PREFIX}${resolveUserScope(userId)}:${kind}:${projectId}`
}

/**
 * 校验录制产物的外链 URL，仅允许 http(s) 或站内单斜杠相对路径，阻断 javascript:/data:/双斜杠外跳。
 */
export function safeArtifactUrl(rawUrl?: string | null): string | null {
  if (typeof rawUrl !== 'string') return null
  const trimmed = rawUrl.trim()
  if (!trimmed) return null
  if (trimmed.startsWith('/')) {
    return trimmed.startsWith('//') ? null : trimmed
  }
  try {
    const parsed = new URL(trimmed)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.toString() : null
  } catch {
    return null
  }
}

function redactUrl(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined
  const trimmed = raw.trim()
  if (!trimmed) return undefined
  try {
    const parsed = new URL(trimmed)
    return `${parsed.origin}${parsed.pathname}`
  } catch {
    return trimmed.split('?')[0]?.slice(0, 512) || undefined
  }
}

const sensitiveUrlParameter = /token|secret|password|passwd|api[_-]?key|authorization|cookie|signature|sig|credential/i

function maskRecordedUrlQuery(query: string): string {
  return query.split('&').map((field) => {
    const index = field.indexOf('=')
    if (index < 0) return field
    const key = field.slice(0, index)
    const decodedKey = new URLSearchParams(`${key}=`).keys().next().value ?? key
    return sensitiveUrlParameter.test(decodedKey) ? `${key}=%2A%2A%2A` : field
  }).join('&')
}

function sanitizeRecordedUrl(raw: string): string {
  const [address, ...hashParts] = raw.trim().split('#')
  const url = (address ?? '').replace(/^((?:https?:)?\/\/)[^/?#]*@/i, '$1')
  const queryIndex = url.indexOf('?')
  const sanitizedUrl = queryIndex < 0 ? url : `${url.slice(0, queryIndex)}?${maskRecordedUrlQuery(url.slice(queryIndex + 1))}`
  if (!hashParts.length) return sanitizedUrl

  const hash = hashParts.join('#')
  if (hash.startsWith('/') || hash.startsWith('!/')) {
    const hashQueryIndex = hash.indexOf('?')
    if (hashQueryIndex < 0) return `${sanitizedUrl}#${hash}`
    return `${sanitizedUrl}#${hash.slice(0, hashQueryIndex)}?${maskRecordedUrlQuery(hash.slice(hashQueryIndex + 1))}`
  }
  return /^[a-zA-Z][a-zA-Z0-9_-]{0,63}=[^&]+(?:&[a-zA-Z][a-zA-Z0-9_-]{0,63}=[^&]+)*$/.test(hash) ? `${sanitizedUrl}#${maskRecordedUrlQuery(hash)}` : sanitizedUrl
}

export function sanitizeStepsForLocalDraft(rawSteps: unknown): WebRecordingStep[] {
  if (!Array.isArray(rawSteps)) return []
  const sanitized: WebRecordingStep[] = []
  for (const item of rawSteps.slice(0, 300)) {
    if (!item || typeof item !== 'object') continue
    const raw = item as Record<string, unknown>
    const action = typeof raw.action === 'string' ? raw.action.trim() : ''
    if (!action) continue
    let name = typeof raw.name === 'string' && raw.name.trim() ? raw.name.trim() : action
    const params =
      raw.params && typeof raw.params === 'object'
        ? { ...(raw.params as Record<string, unknown>) }
        : {}
    if (params.sensitive || params.is_password || name.includes('敏感值')) {
      if ('value' in params) params.value = ''
      if ('text' in params) params.text = ''
      delete params.is_password
    }
    if (typeof params.url === 'string') {
      const rawUrl = params.url
      const cleanUrl = sanitizeRecordedUrl(rawUrl)
      params.url = cleanUrl
      if (rawUrl) name = name.replace(rawUrl, () => cleanUrl)
    }
    sanitized.push({ action, name, params })
  }
  return sanitized
}

export function saveLocalRecordingDraft(
  draft: Omit<LocalRecordingDraft, 'steps' | 'updatedAt'> & {
    steps: unknown[]
    updatedAt?: string
  },
  userId?: number | null,
): LocalRecordingDraft | null {
  if (!draft.projectId || draft.projectId <= 0) return null
  const steps = sanitizeStepsForLocalDraft(draft.steps)
  if (steps.length === 0) {
    clearLocalRecordingDraft(draft.projectId, draft.kind, userId)
    return null
  }
  const normalized: LocalRecordingDraft = {
    recordId: draft.recordId ?? null,
    kind: draft.kind,
    projectId: draft.projectId,
    moduleId: typeof draft.moduleId === 'number' && draft.moduleId > 0 ? draft.moduleId : null,
    title: draft.title?.slice(0, 255),
    targetUrl: redactUrl(draft.targetUrl),
    browser: draft.browser,
    deviceId: draft.deviceId ?? null,
    deviceSerial: draft.deviceSerial ?? null,
    assetIds: Array.isArray(draft.assetIds) ? draft.assetIds.slice(0, 500) : [],
    steps,
    updatedAt: draft.updatedAt || new Date().toISOString(),
  }
  if (typeof window === 'undefined' || !window.localStorage) {
    return normalized
  }
  try {
    window.localStorage.setItem(storageKey(draft.projectId, draft.kind, userId), JSON.stringify(normalized))
  } catch {
    // 存储配额不足或无痕模式禁用 localStorage 时静默降级，仍依赖后端记录
  }
  return normalized
}

export function loadLocalRecordingDraft(
  projectId: number | null | undefined,
  kind: RecordingKind,
  userId?: number | null,
): LocalRecordingDraft | null {
  if (!projectId || projectId <= 0 || typeof window === 'undefined' || !window.localStorage) {
    return null
  }
  try {
    const raw = window.localStorage.getItem(storageKey(projectId, kind, userId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<LocalRecordingDraft>
    const updatedAt = typeof parsed.updatedAt === 'string' ? parsed.updatedAt : ''
    const parsedTime = updatedAt ? Date.parse(updatedAt) : Number.NaN
    if (Number.isFinite(parsedTime) && Date.now() - parsedTime > DRAFT_TTL_MS) {
      clearLocalRecordingDraft(projectId, kind, userId)
      return null
    }
    const steps = sanitizeStepsForLocalDraft(parsed.steps)
    if (steps.length === 0) {
      clearLocalRecordingDraft(projectId, kind, userId)
      return null
    }
    return {
      recordId: typeof parsed.recordId === 'number' ? parsed.recordId : null,
      kind,
      projectId,
      moduleId: typeof parsed.moduleId === 'number' && parsed.moduleId > 0 ? parsed.moduleId : null,
      title: typeof parsed.title === 'string' ? parsed.title : undefined,
      targetUrl: redactUrl(parsed.targetUrl),
      browser: typeof parsed.browser === 'string' ? parsed.browser : undefined,
      deviceId: typeof parsed.deviceId === 'number' ? parsed.deviceId : null,
      deviceSerial: typeof parsed.deviceSerial === 'string' ? parsed.deviceSerial : null,
      assetIds: Array.isArray(parsed.assetIds) ? parsed.assetIds.filter((v): v is number => typeof v === 'number') : [],
      steps,
      updatedAt,
    }
  } catch {
    return null
  }
}

export function clearLocalRecordingDraft(
  projectId: number | null | undefined,
  kind: RecordingKind,
  userId?: number | null,
): void {
  if (!projectId || projectId <= 0 || typeof window === 'undefined' || !window.localStorage) {
    return
  }
  try {
    window.localStorage.removeItem(storageKey(projectId, kind, userId))
  } catch {
    // ignore storage errors
  }
}

export function saveLastWebCaseModuleId(
  projectId: number | null | undefined,
  moduleId: number | null | undefined,
  userId?: number | null,
): void {
  if (!projectId || projectId <= 0 || !moduleId || moduleId <= 0 || typeof window === 'undefined' || !window.localStorage) {
    return
  }
  try {
    window.localStorage.setItem(`${LAST_MODULE_PREFIX}${resolveUserScope(userId)}:web:${projectId}`, String(moduleId))
  } catch {
    // ignore storage errors
  }
}

export function loadLastWebCaseModuleId(
  projectId: number | null | undefined,
  userId?: number | null,
): number | null {
  if (!projectId || projectId <= 0 || typeof window === 'undefined' || !window.localStorage) {
    return null
  }
  try {
    const raw = window.localStorage.getItem(`${LAST_MODULE_PREFIX}${resolveUserScope(userId)}:web:${projectId}`)
    if (!raw) return null
    const id = Number(raw)
    return Number.isInteger(id) && id > 0 ? id : null
  } catch {
    return null
  }
}
