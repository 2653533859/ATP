import { describe, expect, it } from 'vitest'

import type { RunStepItem } from '@/api'
import {
  computeExpandedKeys,
  countScreenshotSteps,
  failedOrErrorSteps,
  healingTagColor,
  isParameterizedParent,
  normalizeFailureDiagnosis,
  normalizeRunHealing,
  primaryErrorText,
  readIterationStats,
  redactSensitiveData,
  redactSensitiveText,
  runStatusColor,
  safeExternalHttpUrl,
  summarizeStepStatuses,
  truncateText,
} from './runDetail'

function step(overrides: Partial<RunStepItem> = {}): RunStepItem {
  return {
    step_index: 0,
    name: 'step',
    status: 'passed',
    duration_ms: 10,
    request_data: null,
    response_data: null,
    error_message: null,
    screenshot_url: null,
    ...overrides,
  } as RunStepItem
}

describe('run detail helpers', () => {
  const steps = [
    step({ step_index: 0, status: 'passed', screenshot_url: 's0.png' }),
    step({ step_index: 1, status: 'failed', error_message: '断言失败' }),
    step({ step_index: 2, status: 'error', error_message: '连接超时' }),
    step({ step_index: 3, status: 'skipped' }),
  ]

  it('summarizes step statuses and derived collections', () => {
    expect(summarizeStepStatuses(steps)).toEqual({ passed: 1, failed: 1, error: 1, skipped: 1 })
    expect(failedOrErrorSteps(steps).map((s) => s.step_index)).toEqual([1, 2])
    expect(countScreenshotSteps(steps)).toBe(1)
  })

  it('expands failed steps, else the first step', () => {
    expect(computeExpandedKeys(steps)).toEqual([1, 2])
    expect(computeExpandedKeys([step({ step_index: 5, status: 'passed' })])).toEqual([5])
    expect(computeExpandedKeys([])).toEqual([])
  })

  it('reads parameterized iteration stats', () => {
    expect(isParameterizedParent({ iteration_total: 3 })).toBe(true)
    expect(isParameterizedParent({ iteration_total: 0 })).toBe(false)
    expect(isParameterizedParent(null)).toBe(false)
    expect(readIterationStats({ iteration_total: 5, iteration_passed: 3, iteration_failed: 1, iteration_error: 1 })).toEqual({
      total: 5,
      passed: 3,
      failed: 1,
      error: 1,
      cancelled: 0,
      skipped: 0,
      notStarted: 0,
    })
    expect(readIterationStats(undefined)).toEqual({
      total: 0, passed: 0, failed: 0, error: 0, cancelled: 0, skipped: 0, notStarted: 0,
    })
  })

  it('keeps an old parent cancellation flag separate from cancelled row counts', () => {
    const legacy = { iteration_total: 4, iteration_cancelled: true }
    expect(readIterationStats(legacy).cancelled).toBe(0)
    expect(readIterationStats({
      ...legacy, iteration_cancelled_count: 1, iteration_skipped: 2, iteration_not_started: 1,
    })).toEqual({ total: 4, passed: 0, failed: 0, error: 0, cancelled: 1, skipped: 2, notStarted: 1 })
  })

  it('maps status and healing colors', () => {
    expect(runStatusColor('failed')).toBe('red')
    expect(runStatusColor('mystery')).toBe('default')
    expect(healingTagColor('done')).toBe('green')
    expect(healingTagColor(null)).toBe('default')
  })

  it('normalizes run healing payloads', () => {
    expect(normalizeRunHealing(null)).toBeNull()
    expect(normalizeRunHealing({ suggestion: 'x' })).toBeNull()
    expect(normalizeRunHealing({ status: 'done', suggestion: '建议', at: '2026-07-10', cache_hit: 1 })).toEqual({
      status: 'done',
      suggestion: '建议',
      at: '2026-07-10',
      cache_hit: true,
    })
    expect(normalizeRunHealing({ status: 'pending', suggestion: 42 })).toEqual({
      status: 'pending',
      suggestion: null,
      at: null,
      cache_hit: false,
    })
  })

  it('normalizes failure diagnosis, rejecting incomplete payloads', () => {
    expect(normalizeFailureDiagnosis({ summary: 's' })).toBeNull()
    expect(
      normalizeFailureDiagnosis({
        status: 'done',
        source: 'llm',
        summary: '根因',
        failed_step_count: '2',
        repair_suggestions: [{ a: 1 }],
        error_samples: 'not-array',
      }),
    ).toEqual({
      status: 'done',
      source: 'llm',
      summary: '根因',
      at: '',
      failed_step_count: 2,
      screenshot_count: 0,
      repair_suggestions: [{ a: 1 }],
      error_samples: [],
    })
  })

  it('picks and truncates the primary error text', () => {
    expect(primaryErrorText(steps, null)).toBe('断言失败')
    expect(primaryErrorText([step({ status: 'passed' })], 'run 级错误')).toBe('run 级错误')
    expect(primaryErrorText([], null)).toBeNull()
    expect(primaryErrorText([step({ status: 'failed', error_message: 'x'.repeat(700) })], null)!.endsWith('...')).toBe(true)
    expect(truncateText('short')).toBe('short')
    expect(truncateText('y'.repeat(600), 500)).toHaveLength(503)
    expect(truncateText(null)).toBe('')
  })

  it('handles extended URL schemes, suffix keys, allowlist, mixed quotes, Basic phrases, and safeExternalHttpUrl', () => {
    expect(redactSensitiveText('postgresql+asyncpg://u:pg_pass@db:5432/atp')).not.toContain('pg_pass')
    expect(redactSensitiveText('redis://:red_pass@cache:6379/0')).not.toContain('red_pass')
    expect(redactSensitiveText('amqp://u:mq_pass@mq:5672/')).not.toContain('mq_pass')
    expect(redactSensitiveText('wss://u:ws_pass@ws.example.com/live')).not.toContain('ws_pass')

    const structured = redactSensitiveData({
      client_secret: 'sec1',
      webhook_secret: 'wh1',
      bot_token: 'bot1',
      db_password: 'pw1',
      signing_key: 'sk1',
      key: 'Content-Type',
      token_type: 'Bearer',
      max_tokens: 1000,
      prompt_tokens: 50,
      completion_tokens: 20,
      total_tokens: 70,
      secret_version: 'v1',
      is_key_step: true,
      sort_key: 'created_at',
      cache_key: 'run:1',
      primary_key: 'id',
      foreign_key: 'case_id',
      key_step: 2,
      row_key: 'r1',
      active_key: 'steps',
    })
    expect(structured.client_secret).toBe('******')
    expect(structured.webhook_secret).toBe('******')
    expect(structured.bot_token).toBe('******')
    expect(structured.db_password).toBe('******')
    expect(structured.signing_key).toBe('******')
    expect(structured.key).toBe('Content-Type')
    expect(structured.token_type).toBe('Bearer')
    expect(structured.max_tokens).toBe(1000)
    expect(structured.sort_key).toBe('created_at')
    expect(structured.cache_key).toBe('run:1')

    const inline = redactSensitiveText('X-Gitlab-Token: glpat-abc123 client_secret=sec_val token_type=Bearer cache_key=keep_me')
    expect(inline).not.toContain('glpat-abc123')
    expect(inline).not.toContain('sec_val')
    expect(inline).toContain('token_type=Bearer')
    expect(inline).toContain('cache_key=keep_me')

    const mixed = redactSensitiveText(`{'cookie': 'a=1; b="2"', "token": "val\\"q\\""}`)
    expect(mixed).not.toContain('a=1')
    expect(mixed).toContain("'cookie': '******'")
    expect(mixed).toContain('"token": "******"')

    const basic = redactSensitiveText('Basic HTTP check and Basic JSON vs Basic dXNlcjpwYXNz and Basic ajpq')
    expect(basic).toContain('Basic HTTP check')
    expect(basic).toContain('Basic JSON')
    expect(basic).not.toContain('dXNlcjpwYXNz')
    expect(basic).not.toContain('ajpq')

    expect(safeExternalHttpUrl('https://jira.example.com/browse/ATP-1')).toBe('https://jira.example.com/browse/ATP-1')
    expect(safeExternalHttpUrl('http://localhost:8080/bug')).toBe('http://localhost:8080/bug')
    expect(safeExternalHttpUrl('javascript:alert(1)')).toBe('')
    expect(safeExternalHttpUrl('data:text/html,<script>alert(1)</script>')).toBe('')
    expect(safeExternalHttpUrl('/relative/path')).toBe('')

    expect(redactSensitiveText('[token=abc123]next')).toBe('[token=[REDACTED]]next')
    expect(redactSensitiveText('Authorization: Bearer secret-token')).toBe('Authorization=[REDACTED]')
    expect(redactSensitiveText('https://example.com/cb?token=secret')).toBe('https://example.com/cb?token=[REDACTED]')
    expect(redactSensitiveText('https://example.com/cb?token=[REDACTED]')).toBe('https://example.com/cb?token=[REDACTED]')
    const farBearer = redactSensitiveText(`token_type=${'x'.repeat(40)} Bearer secret_bearer_999`)
    expect(farBearer).not.toContain('secret_bearer_999')
    expect(farBearer).toContain('Bearer [REDACTED]')
  })
})
