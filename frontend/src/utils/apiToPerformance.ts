import {
  applyPerformanceLoadTemplate,
  createDefaultPerformanceScenario,
  createDefaultPerformanceStep,
  type PerformanceLoadTemplate,
  type PerformanceRequestBodyType,
  type PerformanceScenario,
  type PerformanceScenarioStep,
} from '@/utils/performanceScriptGenerator'

export interface ApiToPerformanceOptions {
  loadTemplate?: PerformanceLoadTemplate
  vus?: number
  duration?: string
  p95ThresholdMs?: number
  errorRateThresholdPercent?: number
  baseUrl?: string | null
}

type RawStepLike = Record<string, unknown>

function resolveTargetUrl(rawUrl: unknown, baseUrl?: string | null): string {
  const url = typeof rawUrl === 'string' ? rawUrl.trim() : ''
  const base = (baseUrl || '').trim().replace(/\/+$/, '')
  if (!url) return base || 'https://example.test'
  if (/^https?:\/\//i.test(url)) return url
  if (url.startsWith('/') && base) return `${base}${url}`
  if (url.includes('{{base_url}}') && base) return url.replace(/\{\{\s*base_url\s*\}\}/gi, base)
  if (url.includes('{{BASE_URL}}') && base) return url.replace(/\{\{\s*BASE_URL\s*\}\}/g, base)
  return url
}

function toStringRecord(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {}
  const result: Record<string, string> = {}
  for (const [key, val] of Object.entries(raw as Record<string, unknown>)) {
    const k = key.trim()
    if (!k || val === null || val === undefined) continue
    result[k] = typeof val === 'string' ? val : String(val)
  }
  return result
}

function convertBody(rawStep: RawStepLike): { bodyType: PerformanceRequestBodyType; body: string } {
  const rawType = String(rawStep.body_type || 'none').trim().toLowerCase()
  const rawBody = rawStep.body
  if (rawType === 'none' || rawBody === null || rawBody === undefined || rawBody === '') {
    return { bodyType: 'none', body: '' }
  }
  if (rawType === 'json') {
    if (typeof rawBody === 'string') {
      return { bodyType: 'json', body: rawBody }
    }
    try {
      return { bodyType: 'json', body: JSON.stringify(rawBody, null, 2) }
    } catch {
      return { bodyType: 'text', body: String(rawBody) }
    }
  }
  return {
    bodyType: 'text',
    body: typeof rawBody === 'string' ? rawBody : JSON.stringify(rawBody),
  }
}

function convertAuthType(rawStep: RawStepLike): 'none' | 'bearer' | 'basic' {
  const auth = rawStep.auth
  if (!auth || typeof auth !== 'object') return 'none'
  const type = String((auth as Record<string, unknown>).type || '').trim().toLowerCase()
  if (type === 'bearer') return 'bearer'
  if (type === 'basic') return 'basic'
  return 'none'
}

function convertStep(rawStep: RawStepLike, index: number, baseUrl?: string | null): PerformanceScenarioStep {
  const method = String(rawStep.method || 'GET').trim().toUpperCase() || 'GET'
  const url = resolveTargetUrl(rawStep.url, baseUrl)
  const headers = toStringRecord(rawStep.headers)
  const params = toStringRecord(rawStep.params)
  const { bodyType, body } = convertBody(rawStep)
  const authType = convertAuthType(rawStep)
  let expectedStatus = 200
  if (Array.isArray(rawStep.assertions)) {
    const statusAssert = rawStep.assertions.find(
      (item) => item && typeof item === 'object' && (item as Record<string, unknown>).target === 'status_code',
    ) as Record<string, unknown> | undefined
    const parsed = Number(statusAssert?.expected)
    if (Number.isInteger(parsed) && parsed >= 100 && parsed <= 599) {
      expectedStatus = parsed
    }
  }
  return {
    ...createDefaultPerformanceStep({
      method,
      url,
      headers,
      params,
      bodyType,
      body,
      authType,
      expectedStatus,
    }),
    name: String(rawStep.name || `Step ${index + 1}`).trim() || `Step ${index + 1}`,
  }
}

function finalizeScenario(steps: PerformanceScenarioStep[], options: ApiToPerformanceOptions): PerformanceScenario {
  const template: PerformanceLoadTemplate = options.loadTemplate || 'load'
  const baseScenario = applyPerformanceLoadTemplate(createDefaultPerformanceScenario(template), template)
  const first = steps[0] || createDefaultPerformanceStep({ url: resolveTargetUrl('', options.baseUrl) })

  const scenario: PerformanceScenario = {
    ...baseScenario,
    method: first.method,
    url: first.url,
    headers: { ...first.headers },
    params: { ...first.params },
    bodyType: first.bodyType,
    body: first.body,
    authType: first.authType,
    expectedStatus: first.expectedStatus,
    steps: steps.length > 1 ? steps : [],
  }

  if (typeof options.vus === 'number' && Number.isFinite(options.vus) && options.vus > 0 && scenario.stages.length === 0) {
    scenario.vus = Math.floor(options.vus)
  }
  if (typeof options.duration === 'string' && options.duration.trim() && scenario.stages.length === 0) {
    scenario.duration = options.duration.trim()
  }
  if (typeof options.p95ThresholdMs === 'number' && Number.isFinite(options.p95ThresholdMs) && options.p95ThresholdMs > 0) {
    scenario.p95ThresholdMs = Math.floor(options.p95ThresholdMs)
  }
  if (
    typeof options.errorRateThresholdPercent === 'number' &&
    Number.isFinite(options.errorRateThresholdPercent) &&
    options.errorRateThresholdPercent >= 0
  ) {
    scenario.errorRateThresholdPercent = options.errorRateThresholdPercent
  }
  return scenario
}

export function buildPerformanceScenarioFromApiConfig(
  config: Record<string, unknown> | null | undefined,
  options: ApiToPerformanceOptions = {},
): PerformanceScenario {
  const cfg = config && typeof config === 'object' ? config : {}
  const rawSteps = Array.isArray(cfg.steps) && cfg.steps.length > 0 ? cfg.steps : [cfg]
  const steps = rawSteps
    .filter((item): item is RawStepLike => Boolean(item && typeof item === 'object'))
    .map((step, idx) => convertStep(step, idx, options.baseUrl))
  return finalizeScenario(steps, options)
}

export function buildPerformanceScenarioFromApiSteps(
  rawSteps: unknown[],
  options: ApiToPerformanceOptions = {},
): PerformanceScenario {
  const steps = (Array.isArray(rawSteps) ? rawSteps : [])
    .filter((item): item is RawStepLike => Boolean(item && typeof item === 'object'))
    .map((step, idx) => convertStep(step, idx, options.baseUrl))
  return finalizeScenario(steps, options)
}
