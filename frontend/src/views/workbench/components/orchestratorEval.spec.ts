import { describe, expect, it } from 'vitest'
import { createOrchestratorStep } from './orchestratorStep'
import type { ApiScenarioStep } from '@/types/apiScenario'

const makeStep = (raw: Partial<ApiScenarioStep>, uid = 'step-1') =>
  createOrchestratorStep({ method: 'GET', url: '/test', name: 'Test', ...raw } as ApiScenarioStep, uid, 'Test')
import {
  assertionItemFingerprint,
  collectDownstreamReferencedPaths,
  evaluateStepAssertions,
  extractStepVariables,
  flattenDebugJsonFields,
  interpolateString,
  isAuthCandidatePath,
  isDynamicAssertionItem,
  normalizeScenarioNodeBody,
  normalizeScenarioNodeUrl,
  resolveJsonPathValue,
} from './orchestratorEval'

describe('orchestratorEval', () => {
  it('interpolates known variables and leaves unknown placeholders intact', () => {
    expect(interpolateString('{{base_url}}/users/{{user_id}}/{{missing}}', { base_url: 'https://a.test', user_id: '42' })).toBe(
      'https://a.test/users/42/{{missing}}',
    )
  })

  it('resolves nested objects, array indices, root arrays, and missing paths', () => {
    const payload = { data: { items: [{ id: 1 }, { id: 2 }] } }
    expect(resolveJsonPathValue(payload, '$.data.items[1].id')).toBe(2)
    expect(resolveJsonPathValue([{ name: 'first' }], '$[0].name')).toBe('first')
    expect(resolveJsonPathValue(payload, '$.data.items[9].id')).toBeUndefined()
    expect(resolveJsonPathValue(null, '$.a')).toBeUndefined()
  })

  it('evaluates status, duration, jsonpath, header, and body assertions', () => {
    const step = makeStep({
      assertions: [
        { target: 'status_code', operator: 'eq', expected: '200' },
        { target: 'duration', operator: 'lt', expected: '500' },
        { target: 'jsonpath', expression: '$.data.count', operator: 'gt', expected: '1' },
        { target: 'jsonpath', expression: '$.data.missing', operator: 'not_exists', expected: '' },
        { target: 'jsonpath', expression: '$.data.token', operator: 'not_empty', expected: '' },
        { target: 'response_header', expression: 'X-Trace-Id', operator: 'ne', expected: '' },
        { target: 'body_contains', operator: 'contains', expected: 'ok' },
      ],
    })
    const ok = evaluateStepAssertions(step, {
      status_code: 200,
      duration_ms: 120,
      body: '{"status":"ok"}',
      body_json: { data: { count: 3, token: 'abc' } },
      headers: { 'x-trace-id': 'tr-1' },
    })
    expect(ok.allPassed).toBe(true)
    expect(ok.details).toHaveLength(7)

    const failed = evaluateStepAssertions(step, {
      status_code: 500,
      duration_ms: 600,
      body: 'error',
      body_json: { data: { count: 0, token: '' } },
      headers: {},
    })
    expect(failed.allPassed).toBe(false)
  })

  it('extracts variables from jsonpath, headers, and regex while ignoring invalid regex', () => {
    const runtime: Record<string, string> = {}
    const step = makeStep({
      extractions: [
        { variable: 'uid', type: 'jsonpath', expression: '$.data.id' },
        { variable: 'trace', type: 'header', expression: 'X-Request-Id' },
        { variable: 'code', type: 'regex', expression: 'code=(\\d+)' },
        { variable: 'broken', type: 'regex', expression: '[unclosed' },
      ],
    })
    extractStepVariables(runtime, step, {
      body: 'result code=9001',
      body_json: { data: { id: 7 } },
      headers: { 'x-request-id': 'req-77' },
    })
    expect(runtime).toEqual({ uid: '7', trace: 'req-77', code: '9001' })
  })

  it('flattens json fields and classifies auth, dynamic assertions, and node payloads', () => {
    const fields = flattenDebugJsonFields({ token: 'abc', items: [{ id: 1 }], nested: { ok: true } }, 'Object')
    expect(fields.map((f) => f.path)).toEqual(['$.token', '$.items', '$.items[0]', '$.items[0].id', '$.nested', '$.nested.ok'])
    expect(isAuthCandidatePath('$.data.access_token')).toBe(true)
    expect(isAuthCandidatePath('$.data.title')).toBe(false)
    expect(isDynamicAssertionItem({ target: 'jsonpath', expression: '$.data.requestId', operator: 'eq', expected: 'x' })).toBe(true)
    expect(isDynamicAssertionItem({ target: 'jsonpath', expression: '$.data.status', operator: 'eq', expected: 'ok' })).toBe(false)
    expect(assertionItemFingerprint({ target: 'status_code', operator: 'eq', expected: 200 })).toBe('["status_code","","eq","200"]')
    expect(normalizeScenarioNodeUrl('/api/v1/items', 'https://svc.test/')).toBe('https://svc.test/api/v1/items')
    expect(normalizeScenarioNodeUrl('{{base_url}}/items', 'https://svc.test')).toBe('{{base_url}}/items')
    expect(normalizeScenarioNodeBody(makeStep({ body_type: 'json', body: '{"a":1}' }))).toEqual({ a: 1 })
    expect(normalizeScenarioNodeBody(makeStep({ body_type: 'json', body: '{bad' }))).toBe('{bad')

    const s1 = makeStep({ extractions: [{ variable: 'tok', type: 'jsonpath', expression: '$.token' }] }, 's1')
    const s2 = makeStep({ headers: { Authorization: 'Bearer {{tok}}' } }, 's2')
    expect(collectDownstreamReferencedPaths([s1, s2], s1, 0)).toEqual(['$.token'])
  })

  it('records array paths once across object, root, primitive, nested, empty, and capped payloads', () => {
    const items = [{ id: 1 }]
    const objFields = flattenDebugJsonFields({ items }, 'Object')
    expect(objFields.map((f) => f.path)).toEqual(['$.items', '$.items[0]', '$.items[0].id'])
    expect(objFields[0].rawValue).toBe(items)
    expect(objFields[0].displayValue).toBe('Array(1)')

    const rootFields = flattenDebugJsonFields([{ id: 1, name: 'a' }], 'Object')
    expect(rootFields.map((f) => f.path)).toEqual(['$[0]', '$[0].id', '$[0].name'])

    const primFields = flattenDebugJsonFields({ tags: ['alpha', 'beta'] }, 'Object')
    expect(primFields.map((f) => f.path)).toEqual(['$.tags', '$.tags[0]'])
    expect(primFields[1].displayValue).toBe('"alpha"')

    const nestedFields = flattenDebugJsonFields({ matrix: [[10, 20]] }, 'Object')
    expect(nestedFields.map((f) => f.path)).toEqual(['$.matrix', '$.matrix[0]', '$.matrix[0][0]'])

    const emptyFields = flattenDebugJsonFields({ empty: [] }, 'Object')
    expect(emptyFields.map((f) => f.path)).toEqual(['$.empty'])

    const largeObj = Object.fromEntries(Array.from({ length: 80 }, (_, idx) => [`k${idx}`, idx]))
    const capped = flattenDebugJsonFields(largeObj, 'Object')
    expect(capped).toHaveLength(60)
    expect(new Set(capped.map((f) => f.path)).size).toBe(60)
  })
})
