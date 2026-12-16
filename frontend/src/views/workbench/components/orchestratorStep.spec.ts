import { describe, expect, it } from 'vitest'

import { createOrchestratorStep, normalizeAssertionForOrchestrator } from './orchestratorStep'

describe('orchestratorStep', () => {
  it('preserves retry_count, sourceSnapshot, and overriddenFields across load', () => {
    const step = createOrchestratorStep(
      {
        name: '提交订单',
        method: 'POST',
        url: '/orders',
        retry_count: 2,
        sourceCaseId: 42,
        sourceCaseFingerprint: 'fp-1',
        sourceSnapshot: { method: 'POST', url: '/orders' },
        overriddenFields: ['url'],
        assertions: [
          { target: 'jsonpath', operator: 'gt', expression: '$.total', expected: '0' },
          { target: 'body', operator: 'exists', expression: '$.order_id', expected: '' },
          { target: 'body_contains', operator: 'regex', expected: '^OK-\\d+$' },
        ],
      },
      'uid-1',
      '默认名称',
    )

    expect(step.retry_count).toBe(2)
    expect(step.sourceSnapshot).toEqual({ method: 'POST', url: '/orders' })
    expect(step.overriddenFields).toEqual(['url'])
    expect(step.assertions).toEqual([
      { target: 'jsonpath', operator: 'gt', expression: '$.total', expected: '0', description: undefined },
      { target: 'jsonpath', operator: 'not_empty', expression: '$.order_id', expected: '', description: undefined },
      { target: 'body_contains', operator: 'regex', expression: '', expected: '^OK-\\d+$', description: undefined },
    ])
  })

  it('retains schema_asset_id and non-standard operators in normalizeAssertionForOrchestrator', () => {
    const normalized = normalizeAssertionForOrchestrator({
      target: 'jsonpath',
      operator: 'lt',
      expression: '$.latency',
      expected: '500',
      schema_asset_id: 9,
    })

    expect(normalized).toEqual({
      target: 'jsonpath',
      operator: 'lt',
      expression: '$.latency',
      expected: '500',
      description: undefined,
      schema_asset_id: 9,
    })
  })
})
