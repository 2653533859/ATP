import type { ApiScenarioStep } from '@/types/apiScenario'

export interface OrchestratorStep extends ApiScenarioStep {
  uid: string
}

export function normalizeAssertionForOrchestrator(raw: Record<string, unknown>) {
  if (!raw || typeof raw !== 'object' || typeof raw.target !== 'string' || !raw.target.trim()) {
    return { target: '', operator: 'eq', expression: '', expected: '' }
  }
  const rawTarget = raw.target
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
    uid: typeof raw.uid === 'string' && raw.uid.trim() && !(raw.uid in Object.prototype) ? raw.uid : uid,
    depends_on: Array.isArray(raw.depends_on) ? [...raw.depends_on] : raw.depends_on ?? [],
    require_assertions: Boolean(raw.require_assertions),
    ...(raw.disabled ? { disabled: true } : {}),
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
    assertions: Array.isArray(raw.assertions)
      ? raw.assertions.map(normalizeAssertionForOrchestrator)
      : raw.assertions !== undefined || raw.require_assertions ? [] : [{ target: 'status_code', operator: 'eq', expected: '200' }],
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

/** 数组下标仅用于传输。拖动、删除和复制时要按步骤身份重新计算下标。 */
export function remapScenarioSteps(previous: OrchestratorStep[], next: OrchestratorStep[]) {
  const indexes = new Map(next.map((step, i) => [step.uid, i]))
  if (indexes.size !== next.length) return null
  const remapped: OrchestratorStep[] = []
  for (const [i, step] of next.entries()) {
    const parents: number[] = []
    if (!Array.isArray(step.depends_on ?? [])) return null
    for (const parent of step.depends_on ?? []) {
      const index = indexes.get(previous[parent]?.uid)
      if (index === undefined || index >= i) return null
      if (!parents.includes(index)) parents.push(index)
    }
    remapped.push({ ...step, depends_on: parents })
  }
  return remapped
}

export function hasValidDependencies(steps: OrchestratorStep[]) {
  return new Set(steps.map(step => step.uid)).size === steps.length && steps.every((step, index) =>
    !!step.uid && (step.depends_on == null || (Array.isArray(step.depends_on)
      && step.depends_on.every(dep => Number.isInteger(dep) && dep >= 0 && dep < index))))
}

export function validRequestStep(step: OrchestratorStep, strict: boolean) {
  if (step.disabled) return true
  if (!step.url?.trim() || !Array.isArray(step.assertions)) return false
  if ((strict || step.require_assertions) && !step.assertions.length) return false
  return step.assertions.every(item => {
    if (!item || !['status_code', 'jsonpath', 'body_contains', 'response_header', 'duration'].includes(item.target)) return false
    if (['jsonpath', 'response_header'].includes(item.target) && !item.expression?.trim()) return false
    if (['not_empty', 'not_exists', 'exists'].includes(item.operator)) return true
    if (!['eq', 'ne', 'neq', 'contains', 'gt', 'lt'].includes(item.operator) || item.expected == null) return false
    if (['status_code', 'duration'].includes(item.target) || ['contains', 'gt', 'lt'].includes(item.operator)) {
      return String(item.expected).trim().length > 0
    }
    return true
  })
}
