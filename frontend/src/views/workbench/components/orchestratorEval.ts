import type { UpstreamFieldItem } from '@/components/common/ApiReferencePickerModal.vue'
import type { ApiAssertionItem } from '@/types/apiScenario'
import type { OrchestratorStep } from './orchestratorStep'

export function interpolateString(input: string, vars: Record<string, string>): string {
  return input.replace(/\{\{([a-zA-Z0-9_\-\.]+)\}\}/g, (_match, key) => {
    if (key in vars) return vars[key]
    return _match
  })
}

export function resolveJsonPathValue(obj: unknown, expr: string): unknown {
  if (!obj || typeof obj !== 'object') return undefined
  const clean = expr.replace(/^\$\.?/, '')
  if (!clean) return obj
  const parts = clean.split('.')
  let cur: any = obj
  for (const p of parts) {
    if (cur == null) return undefined
    const arrMatch = p.match(/^([^\[]+)\[(\d+)\]$/)
    const rootArrMatch = p.match(/^\[(\d+)\]$/)
    if (arrMatch) {
      cur = cur[arrMatch[1]]?.[Number(arrMatch[2])]
    } else if (rootArrMatch) {
      cur = cur[Number(rootArrMatch[1])]
    } else {
      cur = cur[p]
    }
  }
  return cur
}

export function evaluateStepAssertions(
  step: OrchestratorStep,
  res: { status_code: number; body: string; body_json: unknown; headers: Record<string, string>; duration_ms?: number },
) {
  const details: Array<{ label: string; passed: boolean; actual: string }> = []
  let allPassed = true
  for (const a of step.assertions || []) {
    let actualVal = ''
    let passed = false
    const expected = String(a.expected ?? '')
    if (a.target === 'status_code') {
      actualVal = String(res.status_code)
    } else if (a.target === 'duration') {
      actualVal = String(res.duration_ms)
    } else if (a.target === 'jsonpath') {
      const v = resolveJsonPathValue(res.body_json, a.expression || '')
      actualVal = v === undefined ? 'undefined' : typeof v === 'object' ? JSON.stringify(v) : String(v)
    } else if (a.target === 'response_header') {
      const hk = (a.expression || '').toLowerCase()
      const found = Object.entries(res.headers || {}).find(([k]) => k.toLowerCase() === hk)
      actualVal = found ? String(found[1]) : ''
    } else {
      actualVal = res.body || ''
    }

    if (a.operator === 'eq') passed = actualVal === expected
    else if (a.operator === 'ne' || a.operator === 'neq') passed = actualVal !== expected
    else if (a.operator === 'gt') passed = Number(actualVal) > Number(expected)
    else if (a.operator === 'lt') passed = Number(actualVal) < Number(expected)
    else if (a.operator === 'not_exists') passed = actualVal === 'undefined' || actualVal === 'null' || actualVal === ''
    else if (a.operator === 'contains') passed = actualVal.includes(expected)
    else if (a.operator === 'not_empty') passed = actualVal !== '' && actualVal !== 'undefined' && actualVal !== 'null'
    else passed = actualVal === expected

    if (!passed) allPassed = false
    details.push({
      label: `${a.target}${a.expression ? ` (${a.expression})` : ''} ${a.operator} ${expected}`,
      passed,
      actual: a.target === 'body_contains' ? actualVal.slice(0, 120) : actualVal,
    })
  }
  return { allPassed, details }
}

export function extractStepVariables(
  runtime: Record<string, string>,
  step: OrchestratorStep,
  res: { body: string; body_json: unknown; headers: Record<string, string> },
) {
  for (const ext of step.extractions || []) {
    const varName = ext.variable?.trim()
    const expr = ext.expression?.trim()
    if (!varName || !expr) continue
    if (ext.type === 'header') {
      const hk = expr.toLowerCase()
      const found = Object.entries(res.headers || {}).find(([k]) => k.toLowerCase() === hk)
      if (found) runtime[varName] = String(found[1])
    } else if (ext.type === 'regex') {
      try {
        const reg = new RegExp(expr)
        const textSource = res.body || (res.body_json ? JSON.stringify(res.body_json) : '')
        const matched = reg.exec(textSource)
        if (matched) {
          runtime[varName] = matched[1] !== undefined ? String(matched[1]) : String(matched[0])
        }
      } catch {
        // 无效正则忽略
      }
    } else {
      const val = resolveJsonPathValue(res.body_json, expr)
      if (val !== undefined && val !== null) {
        runtime[varName] = typeof val === 'object' ? JSON.stringify(val) : String(val)
      }
    }
  }
}

export function detectFieldValueType(val: unknown): UpstreamFieldItem['valueType'] {
  if (val === null) return 'null'
  if (Array.isArray(val)) return 'array'
  if (typeof val === 'object') return 'object'
  if (typeof val === 'number') return 'number'
  if (typeof val === 'boolean') return 'boolean'
  return 'string'
}

export function flattenDebugJsonFields(
  json: unknown,
  objectValueLabel: string,
): Array<UpstreamFieldItem & { rawValue: unknown }> {
  if (!json || typeof json !== 'object') return []
  const result: Array<UpstreamFieldItem & { rawValue: unknown }> = []

  function walk(node: unknown, prefix: string, depth: number) {
    if (depth > 4 || result.length >= 60) return
    if (node === null || typeof node !== 'object') {
      result.push({
        path: prefix,
        rawValue: node,
        valueType: detectFieldValueType(node),
        displayValue: JSON.stringify(node),
      })
      return
    }
    if (Array.isArray(node)) {
      result.push({
        path: prefix,
        rawValue: node.length,
        valueType: 'array',
        displayValue: `Array(${node.length})`,
      })
      if (node.length > 0) {
        walk(node[0], `${prefix}[0]`, depth + 1)
      }
      return
    }
    for (const [k, v] of Object.entries(node as Record<string, unknown>)) {
      const nextPath = prefix ? `${prefix}.${k}` : `$.${k}`
      if (v !== null && typeof v === 'object') {
        result.push({
          path: nextPath,
          rawValue: v,
          valueType: Array.isArray(v) ? 'array' : 'object',
          displayValue: Array.isArray(v) ? `Array(${v.length})` : objectValueLabel,
        })
        walk(v, nextPath, depth + 1)
      } else {
        result.push({
          path: nextPath,
          rawValue: v,
          valueType: detectFieldValueType(v),
          displayValue: typeof v === 'string' ? `"${v}"` : String(v),
        })
      }
    }
  }

  walk(json, '$', 0)
  return result.filter((item) => item.path !== '$')
}

export function isAuthCandidatePath(path: string): boolean {
  return /(token|jwt|auth|ticket|session|access_token|secret)/i.test(path)
}

export function assertionItemFingerprint(a: {
  target: string
  expression?: string
  operator: string
  expected?: unknown
}): string {
  return JSON.stringify([a.target, a.expression || '', a.operator, String(a.expected ?? '')])
}

const DYNAMIC_FIELD_WARN_RE =
  /(?:^|[._-])(?:id|uuid|guid|token|jwt|nonce|timestamp|ts|created.?at|updated.?at|expire|trace.?id|request.?id|order.?no|trade.?no)$|(?:Id|ID|Token|Timestamp)$/

export function isDynamicAssertionItem(item: ApiAssertionItem): boolean {
  if (item.target !== 'jsonpath' || (item.operator !== 'eq' && item.operator !== 'contains')) return false
  const expr = String(item.expression || '').replace(/\[\d+\]$/, '')
  const leaf = expr.split('.').pop()?.replace(/^\$/, '') || ''
  return Boolean(leaf && DYNAMIC_FIELD_WARN_RE.test(leaf))
}

export function normalizeScenarioNodeUrl(rawUrl: string, envBaseUrl: string): string {
  const trimmed = rawUrl.trim()
  if (!trimmed) return ''
  if (/^https?:\/\//i.test(trimmed) || trimmed.includes('{{base_url}}')) {
    return trimmed
  }
  const base = envBaseUrl.trim().replace(/\/+$/, '')
  if (base && trimmed.startsWith('/')) {
    return `${base}${trimmed}`
  }
  return trimmed
}

export function normalizeScenarioNodeBody(step: OrchestratorStep): unknown {
  if (step.body === undefined || step.body === null) return null
  if (step.body_type === 'json' && typeof step.body === 'string') {
    const trimmed = step.body.trim()
    if (!trimmed) return null
    try {
      return JSON.parse(trimmed)
    } catch {
      return step.body
    }
  }
  return step.body
}

export function collectDownstreamReferencedPaths(
  steps: OrchestratorStep[],
  step: OrchestratorStep,
  stepIdx: number,
): string[] {
  if (stepIdx < 0) return []
  const laterBlob = JSON.stringify(steps.slice(stepIdx + 1))
  return (step.extractions || [])
    .filter((ex) => ex.variable && ex.expression && laterBlob.includes(`{{${ex.variable}}}`))
    .map((ex) => ex.expression)
}
