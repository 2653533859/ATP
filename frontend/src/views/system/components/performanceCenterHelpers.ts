import { message } from 'ant-design-vue'
import { isFiniteNumber } from '@/utils/performanceFormat'
import type { PerformanceScenario } from '@/utils/performanceScriptGenerator'
import type { PerformanceNodeForm, TargetMetricsForm } from './performanceCenterTypes'

export function createDefaultNodeForm(): PerformanceNodeForm {
  return {
    node_id: '',
    name: '',
    queue_name: 'performance',
    enabled: true,
    executors: ['k6'],
    max_vus: undefined,
    max_concurrency: undefined,
    egress_allowlist: '',
  }
}

export function createDefaultTargetMetrics(): TargetMetricsForm {
  return {
    enabled: false,
    source: 'url',
    prometheus_url: '',
    url_env: '',
    timeout_seconds: 2,
    queries: [{ name: '', query: '' }],
  }
}

export function parseNodeAllowlist(value: string): string[] {
  return [...new Set(value.split(/[\n,]/).map((item) => item.trim().toLowerCase()).filter(Boolean))]
}

export function isPerformanceScenario(value: unknown): value is PerformanceScenario {
  return !!(
    value
    && typeof value === 'object'
    && !Array.isArray(value)
    && typeof (value as PerformanceScenario).url === 'string'
    && typeof (value as PerformanceScenario).method === 'string'
    && typeof (value as PerformanceScenario).loadTemplate === 'string'
  )
}

export function clonePerformanceScenario(scenario: PerformanceScenario): PerformanceScenario {
  return {
    ...scenario,
    headers: { ...scenario.headers },
    params: { ...scenario.params },
    stages: (scenario.stages || []).map((stage) => ({ ...stage })),
    steps: (scenario.steps || []).map((step) => ({
      ...step,
      headers: { ...step.headers },
      params: { ...step.params },
    })),
  }
}

export function parseJsonObject(text: string, fallback: string): Record<string, unknown> | null {
  try {
    const value = JSON.parse(text || '{}')
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
      message.warning(fallback)
      return null
    }
    return value as Record<string, unknown>
  } catch {
    message.warning(fallback)
    return null
  }
}

export function targetMetricsFromOptions(options: Record<string, unknown>): TargetMetricsForm {
  const defaults = createDefaultTargetMetrics()
  const raw = options.target_metrics
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return defaults
  const config = raw as Record<string, unknown>
  const rawQueries = config.queries
  const queries = rawQueries && typeof rawQueries === 'object' && !Array.isArray(rawQueries)
    ? Object.entries(rawQueries as Record<string, unknown>)
      .map(([name, query]) => ({ name: name.trim(), query: String(query || '').trim() }))
      .filter((item) => item.name && item.query)
    : []
  const timeout = isFiniteNumber(config.timeout_seconds)
    ? Math.min(10, Math.max(0.2, config.timeout_seconds))
    : defaults.timeout_seconds
  const prometheusUrl = typeof config.prometheus_url === 'string' ? config.prometheus_url : ''
  const urlEnv = typeof config.url_env === 'string' ? config.url_env : ''
  return {
    enabled: true,
    source: prometheusUrl.trim() ? 'url' : 'env',
    prometheus_url: prometheusUrl,
    url_env: urlEnv,
    timeout_seconds: timeout,
    queries: queries.length ? queries : defaults.queries,
  }
}

export function buildOptionsWithTargetMetrics(
  options: Record<string, unknown>,
  form: TargetMetricsForm,
  t: (key: string) => string,
): Record<string, unknown> | null {
  const next = { ...options }
  delete next.target_metrics
  if (!form.enabled) return next

  const sourceValue = form.source === 'url' ? form.prometheus_url.trim() : form.url_env.trim()
  if (!sourceValue) {
    message.warning(t(form.source === 'url' ? 'performance.msg.prometheus_url_required' : 'performance.msg.prometheus_url_env_required'))
    return null
  }
  if (form.source === 'url') {
    try {
      const parsed = new URL(sourceValue)
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') throw new Error('unsupported protocol')
    } catch {
      message.warning(t('performance.msg.prometheus_url_invalid'))
      return null
    }
  }
  const queries = Object.fromEntries(
    form.queries
      .map((item) => ({ name: item.name.trim(), query: item.query.trim() }))
      .filter((item) => item.name && item.query)
      .map((item) => [item.name, item.query]),
  )
  if (Object.keys(queries).length === 0) {
    message.warning(t('performance.msg.target_metrics_query_required'))
    return null
  }
  const queryNames = form.queries.map((item) => item.name.trim()).filter(Boolean)
  if (new Set(queryNames).size !== queryNames.length) {
    message.warning(t('performance.msg.target_metrics_query_duplicate'))
    return null
  }
  const targetMetrics: Record<string, unknown> = {
    queries,
    timeout_seconds: Math.min(10, Math.max(0.2, Number(form.timeout_seconds) || 2)),
  }
  if (form.source === 'url') targetMetrics.prometheus_url = sourceValue
  else targetMetrics.url_env = sourceValue
  next.target_metrics = targetMetrics
  return next
}

export function slugifyPerformanceName(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'scenario'
}
