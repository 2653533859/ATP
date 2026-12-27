import type { FailureDiagnosisResult, RunStepItem } from '@/api'

// RunDetail 工作台的可测纯逻辑：步骤统计、展开策略、参数化迭代摘要、
// 诊断/自愈载荷归一化、错误摘要截断、敏感凭据纵深脱敏与安全剪贴板格式化。
// i18n 文案与 DOM 聚焦留在视图层。

const PHONE_REGEX = /(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)/g
const ID_CARD_REGEX = /(?<!\d)([1-9]\d{5})(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(\d{3}[\dXx])(?!\d)/g
const BANK_CARD_REGEX = /(?<!\d)([3-6]\d{3})(\d{8,11})(\d{4})(?!\d)/g
const EMAIL_REGEX = /([a-zA-Z0-9_.+-]{1,2})[a-zA-Z0-9_.+-]*(@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)/g

const SENSITIVE_KEY_EXACT = new Set([
  'authorization',
  'proxy_authorization',
  'cookie',
  'cookies',
  'set_cookie',
  'cookie2',
  'password',
  'passwd',
  'pwd',
  'passphrase',
  'secret',
  'token',
  'auth',
  'jwt',
  'apikey',
  'api_key',
  'api_token',
  'access_key',
  'access_token',
  'refresh_token',
  'id_token',
  'csrf_token',
  'xsrf_token',
  'session_token',
  'oauth_token',
  'bearer_token',
  'auth_token',
  'auth_key',
  'auth_header',
  'basic_auth',
  'private_key',
  'secret_key',
  'signing_key',
  'encryption_key',
  'credential',
  'credentials',
  'session_id',
  'sessionid',
  'jsessionid',
  'phpsessid',
  'x_api_key',
  'x_auth_token',
  'x_access_token',
  'x_refresh_token',
  'x_csrf_token',
  'x_xsrf_token',
  'x_secret_key',
  'x_session_token',
  'x_token',
])

const NON_SECRET_KEY_ALLOWLIST = new Set([
  'token_type',
  'max_tokens',
  'prompt_tokens',
  'completion_tokens',
  'total_tokens',
  'secret_version',
  'is_key_step',
  'sort_key',
  'cache_key',
  'primary_key',
  'foreign_key',
  'key_step',
  'row_key',
  'active_key',
])

const SENSITIVE_KEY_SUFFIX_RE =
  /(?:(?:^|_)(?:password|passwd|pwd|passphrase|secret|token|apikey|credential|credentials|session_id)|[a-z0-9]_key)$/
const SENSITIVE_X_HEADER_RE = /^x_.*(?:key|token|secret|auth|cookie)$/

const INLINE_KEY_SOURCE =
  'proxy[-_]?authorization|authorization|set[-_]?cookie|cookies?|' +
  'x[-_][A-Za-z0-9_-]*(?:key|token|secret|auth|cookie)|' +
  '[A-Za-z0-9_-]+[-_](?:token|secret|password|key)|' +
  'apikey|credentials?|session[-_]?id|sessionid|jsessionid|phpsessid|' +
  'password|passwd|pwd|passphrase|secret|token'

const PRIVATE_KEY_BLOCK_RE =
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----/g
const URL_USERINFO_RE = /([a-zA-Z][a-zA-Z0-9+.-]*:\/\/)[^/@\s]*:[^/@\s]+@/g
const URL_QUERY_SECRET_RE = new RegExp(
  `([?&])(${INLINE_KEY_SOURCE})=(\\[REDACTED\\]|[^&#\\s,;)}\\]<>"']+)`,
  'gi',
)
const JSON_KV_RE = new RegExp(
  `(["'])(${INLINE_KEY_SOURCE})\\1(\\s*:\\s*)(?:"((?:\\\\.|[^"\\\\])*)"|'((?:\\\\.|[^'\\\\])*)')`,
  'gi',
)
const HEADER_AUTH_RE = /\b((?:proxy[-_])?authorization)\s*[:=]\s*(?:(?:bearer|basic|token)\s+)?(\[REDACTED\]|[^\r\n,;'"}\]]+)/gi
const HEADER_COOKIE_RE = /\b((?:set[-_])?cookie)\s*[:=]\s*(\[REDACTED\]|[^\r\n'"}\]]+)/gi
const INLINE_QUOTED_KV_RE = new RegExp(
  `(?<![A-Za-z0-9_-])(${INLINE_KEY_SOURCE})\\s*([:=])\\s*(?:"((?:\\\\.|[^"\\\\])*)"|'((?:\\\\.|[^'\\\\])*)')`,
  'gi',
)
const INLINE_UNQUOTED_KV_RE = new RegExp(
  `(?<![A-Za-z0-9_-])(${INLINE_KEY_SOURCE})\\s*[:=]\\s*(?:(?:bearer|basic)\\s+)?(\\[REDACTED\\]|[^\\s,;&)}\\]<>"'\\r\\n]+)`,
  'gi',
)
const BEARER_TOKEN_RE = /\b(Bearer)\s+([A-Za-z0-9\-._~+/]+={0,2})(?![A-Za-z0-9\-._~+/=])/gi
const BASIC_TOKEN_RE = /\b(Basic)\s+([A-Za-z0-9._+/=-]{4,})/g
const JWT_RE = /\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{2,}\b/g

function normalizeKeyName(key: unknown): string {
  const raw = String(key ?? '').trim()
  if (!raw) return ''
  return raw
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/-/g, '_')
    .toLowerCase()
}

function isAllowlistedInlineKey(key: string): boolean {
  return NON_SECRET_KEY_ALLOWLIST.has(normalizeKeyName(key))
}

function isBasicCredentialToken(token: string): boolean {
  if (isRedactedMarker(token)) return false
  if (/[0-9_+/=]|[a-z][A-Z]/.test(token)) return true
  if (!/^[A-Za-z0-9+/_-]+={0,2}$/.test(token)) return false
  if (token.length % 4 === 1) return false
  const padLen = (4 - (token.length % 4)) % 4
  const padded = token.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat(padLen)
  if (typeof atob !== 'function') return false
  try {
    const decoded = atob(padded)
    if (!decoded.includes(':')) return false
    for (let i = 0; i < decoded.length; i++) {
      const code = decoded.charCodeAt(i)
      if (code < 0x20 || code === 0x7f) return false
    }
    return true
  } catch {
    return false
  }
}

export function isSensitiveKey(key: unknown): boolean {
  const normalized = normalizeKeyName(key)
  if (!normalized) return false
  if (NON_SECRET_KEY_ALLOWLIST.has(normalized)) return false
  if (SENSITIVE_KEY_EXACT.has(normalized)) return true
  if (SENSITIVE_KEY_SUFFIX_RE.test(normalized)) return true
  return SENSITIVE_X_HEADER_RE.test(normalized)
}

function isRedactedMarker(val: string): boolean {
  const trimmed = val.trim()
  return trimmed === '******' || trimmed === '[REDACTED]'
}

function maskInlineCredentials(text: string): string {
  let res = text.replace(PRIVATE_KEY_BLOCK_RE, '[REDACTED_PRIVATE_KEY]')
  res = res.replace(URL_USERINFO_RE, '$1[REDACTED]@')
  res = res.replace(URL_QUERY_SECRET_RE, (full, prefix: string, key: string, val: string) =>
    isAllowlistedInlineKey(key) || isRedactedMarker(val) ? full : `${prefix}${key}=[REDACTED]`,
  )
  res = res.replace(
    JSON_KV_RE,
    (full, kq: string, key: string, sep: string, dval: string | undefined, sval: string | undefined) => {
      if (isAllowlistedInlineKey(key)) return full
      const vq = dval !== undefined ? '"' : "'"
      const val = dval ?? sval ?? ''
      return isRedactedMarker(val) ? full : `${kq}${key}${kq}${sep}${vq}******${vq}`
    },
  )
  res = res.replace(HEADER_AUTH_RE, (full, key: string, val: string) =>
    isRedactedMarker(val) ? full : `${key}=[REDACTED]`,
  )
  res = res.replace(HEADER_COOKIE_RE, (full, key: string, val: string) =>
    isRedactedMarker(val) ? full : `${key}=[REDACTED]`,
  )
  res = res.replace(
    INLINE_QUOTED_KV_RE,
    (full, key: string, sep: string, dval: string | undefined, sval: string | undefined) => {
      if (isAllowlistedInlineKey(key)) return full
      const vq = dval !== undefined ? '"' : "'"
      const val = dval ?? sval ?? ''
      return isRedactedMarker(val) ? full : `${key}${sep}${vq}******${vq}`
    },
  )
  res = res.replace(INLINE_UNQUOTED_KV_RE, (full, key: string, val: string) =>
    isAllowlistedInlineKey(key) || isRedactedMarker(val) ? full : `${key}=[REDACTED]`,
  )
  res = res.replace(BEARER_TOKEN_RE, (full, scheme: string, token: string, offset: number, source: string) => {
    if (token.length < 4 || isRedactedMarker(token)) return full
    const lookbehind = source.slice(Math.max(0, offset - 32), offset)
    if (/token[-_]?type\s*[:=]\s*$/i.test(lookbehind)) return full
    return `${scheme} [REDACTED]`
  })
  res = res.replace(BASIC_TOKEN_RE, (full, scheme: string, token: string) =>
    isBasicCredentialToken(token) ? `${scheme} [REDACTED]` : full,
  )
  res = res.replace(JWT_RE, '[REDACTED]')
  return res
}

function redactJsonStringIfApplicable(text: string, depth: number): string | null {
  if (depth >= 3) return null
  const stripped = text.trim()
  if (!stripped) return null
  const isObjectOrArray =
    (stripped.startsWith('{') && stripped.endsWith('}')) ||
    (stripped.startsWith('[') && stripped.endsWith(']'))
  if (!isObjectOrArray) return null
  try {
    const parsed: unknown = JSON.parse(stripped)
    if (parsed && typeof parsed === 'object') {
      const indent = /\n\s{2}/.test(stripped) ? 2 : undefined
      return JSON.stringify(redactValue(parsed, depth + 1), null, indent)
    }
  } catch {
    return null
  }
  return null
}

function redactPlainText(text: string): string {
  if (!text) return text
  let res = text.replace(PHONE_REGEX, '$1****$3')
  res = res.replace(ID_CARD_REGEX, '$1********$2')
  res = res.replace(BANK_CARD_REGEX, '$1********$3')
  res = res.replace(EMAIL_REGEX, '$1***$2')
  res = maskInlineCredentials(res)
  return res
}

function redactValue(data: unknown, depth = 0): unknown {
  if (typeof data === 'string') {
    const redactedJson = redactJsonStringIfApplicable(data, depth)
    if (redactedJson !== null) return redactedJson
    return redactPlainText(data)
  }
  if (Array.isArray(data)) {
    if (data.length === 2 && typeof data[0] === 'string' && isSensitiveKey(data[0])) {
      return [data[0], '******']
    }
    return data.map((item) => redactValue(item, depth))
  }
  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>
    const entryName = 'name' in record ? record.name : record.key
    const hasNamedSecret =
      typeof entryName === 'string' &&
      isSensitiveKey(entryName) &&
      ('value' in record || 'val' in record)
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(record)) {
      if (isSensitiveKey(k) || (hasNamedSecret && (k === 'value' || k === 'val'))) {
        out[k] = '******'
      } else {
        out[k] = redactValue(v, depth)
      }
    }
    return out
  }
  return data
}

export function redactSensitiveText(text: string | null | undefined): string {
  if (!text) return ''
  const redactedJson = redactJsonStringIfApplicable(text, 0)
  if (redactedJson !== null) return redactedJson
  return redactPlainText(text)
}

export function redactSensitiveData<T>(data: T): T {
  if (data == null) return data
  return redactValue(data, 0) as T
}

export function formatRedactedJson(data: unknown, pretty = true): string {
  if (data == null) return '-'
  if (typeof data === 'string') return redactSensitiveText(data)
  return JSON.stringify(redactSensitiveData(data), null, pretty ? 2 : undefined)
}

export function buildRedactedStepClipboardText(
  step: RunStepItem,
  section: 'request' | 'response' | 'all' = 'all',
): string {
  if (section === 'request') return formatRedactedJson(step.request_data, true)
  if (section === 'response') return formatRedactedJson(step.response_data, true)
  return JSON.stringify(
    redactSensitiveData({
      step_index: step.step_index,
      name: step.name,
      status: step.status,
      duration_ms: step.duration_ms,
      error_message: step.error_message,
      request_data: step.request_data,
      response_data: step.response_data,
    }),
    null,
    2,
  )
}

export interface StepStatusCounts {
  passed: number
  failed: number
  error: number
  skipped: number
}

export function summarizeStepStatuses(steps: RunStepItem[]): StepStatusCounts {
  const counts: StepStatusCounts = { passed: 0, failed: 0, error: 0, skipped: 0 }
  for (const step of steps) {
    if (step.status in counts) counts[step.status as keyof StepStatusCounts]++
  }
  return counts
}

export function failedOrErrorSteps(steps: RunStepItem[]): RunStepItem[] {
  return steps.filter((step) => step.status === 'failed' || step.status === 'error')
}

export function countScreenshotSteps(steps: RunStepItem[]): number {
  return steps.filter((step) => Boolean(step.screenshot_url)).length
}

/** 自动展开失败/异常步骤；全部通过则只展开第一步。 */
export function computeExpandedKeys(steps: RunStepItem[]): number[] {
  const problems = failedOrErrorSteps(steps).map((step) => step.step_index)
  if (problems.length > 0) return problems
  return steps.length > 0 ? [steps[0].step_index] : []
}

export interface IterationStats {
  total: number
  passed: number
  failed: number
  error: number
  skipped: number
  cancelled: number
  notStarted: number
}

export function readIterationStats(summary: Record<string, unknown> | null | undefined): IterationStats {
  const data = summary ?? {}
  return {
    total: Number(data.iteration_total ?? 0),
    passed: Number(data.iteration_passed ?? 0),
    failed: Number(data.iteration_failed ?? 0),
    error: Number(data.iteration_error ?? 0),
    skipped: Number(data.iteration_skipped ?? 0),
    cancelled: Number(data.iteration_cancelled_count ?? 0),
    notStarted: Number(data.iteration_not_started ?? 0),
  }
}

export function isParameterizedParent(summary: Record<string, unknown> | null | undefined): boolean {
  return Boolean(summary && typeof summary.iteration_total === 'number' && (summary.iteration_total as number) > 0)
}

export const RUN_STATUS_COLORS: Record<string, string> = {
  passed: 'green',
  failed: 'red',
  running: 'blue',
  error: 'orange',
  pending: 'default',
}

export function runStatusColor(status: string): string {
  return RUN_STATUS_COLORS[status] ?? 'default'
}

export const HEALING_TAG_COLORS: Record<string, string> = {
  pending: 'blue',
  done: 'green',
  failed: 'red',
  skipped: 'default',
}

export function healingTagColor(status?: string | null): string {
  return HEALING_TAG_COLORS[status ?? ''] ?? 'default'
}

export interface RunHealingPayload {
  status: 'pending' | 'done' | 'failed' | 'skipped'
  suggestion: string | null
  at: string | null
  cache_hit: boolean
}

export function normalizeRunHealing(raw: unknown): RunHealingPayload | null {
  if (!raw || typeof raw !== 'object') return null
  const h = raw as Record<string, unknown>
  if (!h.status) return null
  return {
    status: h.status as RunHealingPayload['status'],
    suggestion: typeof h.suggestion === 'string' ? redactSensitiveText(h.suggestion) : null,
    at: typeof h.at === 'string' ? h.at : null,
    cache_hit: Boolean(h.cache_hit),
  }
}

export function normalizeFailureDiagnosis(raw: unknown): FailureDiagnosisResult | null {
  if (!raw || typeof raw !== 'object') return null
  const data = raw as Partial<FailureDiagnosisResult>
  if (!data.summary || !data.status || !data.source) return null
  return {
    status: data.status,
    source: data.source,
    summary: redactSensitiveText(data.summary),
    at: data.at ?? '',
    failed_step_count: Number(data.failed_step_count ?? 0),
    screenshot_count: Number(data.screenshot_count ?? 0),
    ...(Array.isArray(data.facts)
      ? {
          facts: data.facts.map((fact) => ({
            ...fact,
            ...(typeof fact.summary === 'string' ? { summary: redactSensitiveText(fact.summary) } : {}),
          })),
        }
      : {}),
    ...(Array.isArray(data.possible_causes)
      ? {
          possible_causes: data.possible_causes.map((item) => ({
            ...item,
            ...(typeof item.cause === 'string' ? { cause: redactSensitiveText(item.cause) } : {}),
          })),
        }
      : {}),
    ...(Array.isArray(data.next_steps)
      ? { next_steps: data.next_steps.map((step) => redactSensitiveText(step)) }
      : {}),
    repair_suggestions: Array.isArray(data.repair_suggestions)
      ? data.repair_suggestions.map((suggestion) => redactSensitiveData(suggestion))
      : [],
    error_samples: Array.isArray(data.error_samples)
      ? redactSensitiveData(data.error_samples)
      : [],
  }
}

/** 优先取首个带错误信息的失败步骤，其次 run 级错误；脱敏后超长截断。 */
export function primaryErrorText(steps: RunStepItem[], runError: string | null | undefined, limit = 600): string | null {
  const stepError = failedOrErrorSteps(steps).find((step) => step.error_message)?.error_message
  const raw = stepError || runError || ''
  if (!raw) return null
  const text = redactSensitiveText(raw)
  if (!text) return null
  return text.length > limit ? `${text.slice(0, limit)}...` : text
}

export function truncateText(text: string | null | undefined, limit = 500): string {
  if (!text) return ''
  const safe = redactSensitiveText(text)
  return safe.length > limit ? `${safe.slice(0, limit)}...` : safe
}

export function safeExternalHttpUrl(rawUrl: string | null | undefined): string {
  if (typeof rawUrl !== 'string') return ''
  const trimmed = rawUrl.trim()
  if (!trimmed) return ''
  try {
    const parsed = new URL(trimmed)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString()
    }
  } catch {
    return ''
  }
  return ''
}
