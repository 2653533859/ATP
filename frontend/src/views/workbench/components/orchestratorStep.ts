import type { ApiScenarioStep } from '@/types/apiScenario'

export interface OrchestratorStep extends ApiScenarioStep {
  uid: string
}

export function normalizeAssertionForOrchestrator(raw: Record<string, unknown>) {
  const rawTarget = String(raw.target || 'status_code')
  const rawOperator = String(raw.operator || 'eq')
  const expression = String(raw.expression || '')
  const expected = raw.expected == null ? '' : String(raw.expected)

  let target = rawTarget
  if (rawTarget === 'body') {
    if (expression) {
      target = 'jsonpath'
    } else {
      target = 'body_contains'
    }
  } else if (rawTarget === 'header') {
    target = 'response_header'
  } else if (!['status_code', 'jsonpath', 'body_contains', 'response_header'].includes(rawTarget)) {
    target = 'body_contains'
  }

  let operator = rawOperator
  if (rawOperator === 'exists') operator = 'not_empty'

  return {
    target,
    operator,
    expression,
    expected,
    description: typeof raw.description === 'string' ? raw.description : undefined,
    ...(typeof raw.schema_asset_id === 'number' ? { schema_asset_id: raw.schema_asset_id } : {}),
  }
}

export function createOrchestratorStep(
  raw: ApiScenarioStep,
  uid: string,
  defaultName: string,
  sourceCaseId?: number,
): OrchestratorStep {
  return {
    uid,
    sourceCaseId: sourceCaseId ?? (typeof raw.sourceCaseId === 'number' ? raw.sourceCaseId : undefined),
    sourceCaseFingerprint: typeof raw.sourceCaseFingerprint === 'string' ? raw.sourceCaseFingerprint : undefined,
    name: raw.name || defaultName,
    method: (raw.method || 'GET').toUpperCase(),
    url: raw.url || '',
    headers: { ...(raw.headers || {}) },
    params: { ...(raw.params || {}) },
    cookies: { ...(raw.cookies || {}) },
    body_type: raw.body_type || 'none',
    body: raw.body ?? '',
    assertions: Array.isArray(raw.assertions) && raw.assertions.length
      ? raw.assertions.map(normalizeAssertionForOrchestrator)
      : [{ target: 'status_code', operator: 'eq', expected: '200' }],
    extractions: Array.isArray(raw.extractions) ? raw.extractions.map((e) => ({ ...e })) : [],
    timeout: Math.min(Math.max(Number(raw.timeout || 30), 1), 60),
    retry_count: typeof raw.retry_count === 'number' ? raw.retry_count : 0,
    ...(raw.sourceSnapshot && typeof raw.sourceSnapshot === 'object'
      ? { sourceSnapshot: { ...raw.sourceSnapshot } }
      : {}),
    ...(Array.isArray(raw.overriddenFields)
      ? { overriddenFields: [...raw.overriddenFields] }
      : {}),
  }
}

export function jsonFieldsFromStep(step: OrchestratorStep | null): Array<{ key: string; value: string }> {
  if (step?.body_type !== 'json') return []
  let source = step.body
  if (typeof source === 'string') {
    try {
      source = JSON.parse(source)
    } catch {
      return []
    }
  }
  if (!source || typeof source !== 'object' || Array.isArray(source)) return []
  return Object.entries(source).map(([key, value]) => ({
    key,
    value: typeof value === 'string' ? value : JSON.stringify(value),
  }))
}
