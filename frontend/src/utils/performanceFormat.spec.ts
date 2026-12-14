import { describe, expect, it, vi } from 'vitest'

import {
  createPerformanceIdempotencyKey,
  displayPerformanceMetric,
  displayPerformancePercent,
  extractPerformanceErrorMessage,
  formatBaselineDelta,
  formatNodeExecutors,
  formatPerformanceBytes,
  formatPerformanceDate,
  formatPerformanceDuration,
  isActivePerformanceStatus,
  isFiniteNumber,
  nodeExecutorNames,
  numericPerformanceMetric,
  percentPerformanceValue,
  performanceProgressPercent,
  performanceStatusColor,
  statisticPerformanceMetric,
  statisticPerformancePercent,
} from './performanceFormat'

describe('performanceFormat', () => {
  it('identifies finite numbers accurately', () => {
    expect(isFiniteNumber(0)).toBe(true)
    expect(isFiniteNumber(-42.5)).toBe(true)
    expect(isFiniteNumber(NaN)).toBe(false)
    expect(isFiniteNumber(Infinity)).toBe(false)
    expect(isFiniteNumber(-Infinity)).toBe(false)
    expect(isFiniteNumber(null)).toBe(false)
    expect(isFiniteNumber(undefined)).toBe(false)
    expect(isFiniteNumber('12')).toBe(false)
  })

  it('classifies active statuses and maps status tag colors', () => {
    for (const status of ['pending', 'queued', 'running', 'stopping', 'cancelling']) {
      expect(isActivePerformanceStatus(status)).toBe(true)
    }
    for (const status of ['success', 'failed', 'cancelled', 'stopped', 'error', 'unknown']) {
      expect(isActivePerformanceStatus(status)).toBe(false)
    }

    expect(performanceStatusColor('pending')).toBe('default')
    expect(performanceStatusColor('queued')).toBe('default')
    expect(performanceStatusColor('running')).toBe('processing')
    expect(performanceStatusColor('cancelling')).toBe('warning')
    expect(performanceStatusColor('stopping')).toBe('warning')
    expect(performanceStatusColor('success')).toBe('success')
    expect(performanceStatusColor('failed')).toBe('error')
    expect(performanceStatusColor('error')).toBe('error')
    expect(performanceStatusColor('cancelled')).toBe('warning')
    expect(performanceStatusColor('stopped')).toBe('warning')
    expect(performanceStatusColor('unrecognized')).toBe('default')
  })

  it('clamps and rounds performance progress percentages', () => {
    expect(performanceProgressPercent({ progress_percent: 45.6 })).toBe(46)
    expect(performanceProgressPercent({ progress_percent: -10 })).toBe(0)
    expect(performanceProgressPercent({ progress_percent: 140 })).toBe(100)
    expect(performanceProgressPercent(0)).toBe(0)
    expect(performanceProgressPercent(null)).toBe(0)
    expect(performanceProgressPercent({ progress_percent: Number.NaN })).toBe(0)
  })

  it('formats dates in M/D HH:mm with fallback handling', () => {
    expect(formatPerformanceDate('2026-09-08T09:05:00')).toBe('9/8 09:05')
    expect(formatPerformanceDate(null)).toBe('-')
    expect(formatPerformanceDate(undefined)).toBe('-')
    expect(formatPerformanceDate('', '—')).toBe('—')
    expect(formatPerformanceDate('not-a-date')).toBe('not-a-date')
  })

  it('formats durations and byte sizes without confusing 0 with null', () => {
    expect(formatPerformanceDuration(0)).toBe('0ms')
    expect(formatPerformanceDuration(450)).toBe('450ms')
    expect(formatPerformanceDuration(1500)).toBe('1.5s')
    expect(formatPerformanceDuration(null)).toBe('-')
    expect(formatPerformanceDuration(undefined)).toBe('-')
    expect(formatPerformanceDuration(-5)).toBe('-')
    expect(formatPerformanceDuration(Number.NaN)).toBe('-')

    expect(formatPerformanceBytes(0)).toBe('0 B')
    expect(formatPerformanceBytes(512)).toBe('512 B')
    expect(formatPerformanceBytes(1536)).toBe('1.5 KB')
    expect(formatPerformanceBytes(2 * 1024 * 1024)).toBe('2.00 MB')
    expect(formatPerformanceBytes(null)).toBe('-')
    expect(formatPerformanceBytes(-1)).toBe('-')
    expect(formatPerformanceBytes(Number.NaN)).toBe('-')
  })

  it('distinguishes zero from null/NaN across metric, percent, statistic, and delta helpers', () => {
    expect(numericPerformanceMetric(0)).toBe(0)
    expect(numericPerformanceMetric(42.5)).toBe(42.5)
    expect(numericPerformanceMetric(null)).toBeNull()
    expect(numericPerformanceMetric(Number.NaN)).toBeNull()

    expect(displayPerformanceMetric(0)).toBe('0.00')
    expect(displayPerformanceMetric(0, 'ms')).toBe('0.00ms')
    expect(displayPerformanceMetric(42.5)).toBe('42.50')
    expect(displayPerformanceMetric(180, 'ms')).toBe('180ms')
    expect(displayPerformanceMetric(-120.4, 'ms')).toBe('-120ms')
    expect(displayPerformanceMetric(null)).toBe('-')
    expect(displayPerformanceMetric(undefined, 'ms')).toBe('-')
    expect(displayPerformanceMetric(Number.NaN)).toBe('-')

    expect(percentPerformanceValue(0)).toBe(0)
    expect(percentPerformanceValue(0.0125)).toBeCloseTo(1.25)
    expect(percentPerformanceValue(null)).toBeNull()
    expect(percentPerformanceValue(Number.NaN)).toBeNull()

    expect(displayPerformancePercent(0)).toBe('0.00%')
    expect(displayPerformancePercent(0.01)).toBe('1.00%')
    expect(displayPerformancePercent(null)).toBe('-')
    expect(displayPerformancePercent(Number.NaN)).toBe('-')

    expect(statisticPerformanceMetric(0)).toBe(0)
    expect(statisticPerformanceMetric(null)).toBe('-')
    expect(statisticPerformanceMetric(undefined)).toBe('-')
    expect(statisticPerformanceMetric(Number.NaN)).toBe('-')

    expect(statisticPerformancePercent(0)).toBe(0)
    expect(statisticPerformancePercent(0.25)).toBe(25)
    expect(statisticPerformancePercent(null)).toBe('-')
    expect(statisticPerformancePercent(Number.NaN)).toBe('-')

    expect(formatBaselineDelta(0)).toBe('0.00%')
    expect(formatBaselineDelta(5.88)).toBe('+5.88%')
    expect(formatBaselineDelta(-3.2)).toBe('-3.20%')
    expect(formatBaselineDelta(null)).toBe('-')
    expect(formatBaselineDelta(Number.NaN)).toBe('-')
  })

  it('resolves node executor lists from array, CSV, legacy field, or fallback', () => {
    expect(nodeExecutorNames({ capabilities: { executors: ['k6', 'jmeter'] } })).toEqual(['k6', 'jmeter'])
    expect(nodeExecutorNames({ capabilities: { executors: 'k6, locust ' } })).toEqual(['k6', 'locust'])
    expect(nodeExecutorNames({ capabilities: { executor: 'jmeter' } })).toEqual(['jmeter'])
    expect(nodeExecutorNames({ capabilities: {} })).toEqual(['k6'])
    expect(nodeExecutorNames(null)).toEqual(['k6'])

    expect(formatNodeExecutors({ capabilities: { executors: ['k6', 'locust'] } })).toBe('k6, locust')
  })

  it('creates idempotency keys using crypto.randomUUID or fallback prefix', () => {
    const key = createPerformanceIdempotencyKey()
    expect(typeof key).toBe('string')
    expect(key.length).toBeGreaterThan(0)

    const randomUuidSpy = vi.spyOn(globalThis.crypto, 'randomUUID').mockReturnValue('11111111-2222-3333-4444-555555555555')
    expect(createPerformanceIdempotencyKey()).toBe('11111111-2222-3333-4444-555555555555')
    randomUuidSpy.mockRestore()

    vi.stubGlobal('crypto', undefined)
    try {
      const fallbackKey = createPerformanceIdempotencyKey('perf-wb')
      expect(fallbackKey.startsWith('perf-wb-')).toBe(true)
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('extracts error messages from strings, Axios payloads, Error objects, or fallback', () => {
    expect(extractPerformanceErrorMessage('性能节点容量不足', 'fallback')).toBe('性能节点容量不足')
    expect(extractPerformanceErrorMessage('   ', 'fallback')).toBe('fallback')
    expect(extractPerformanceErrorMessage({ response: { data: { detail: 'Validation failed' } } }, 'fallback')).toBe('Validation failed')
    expect(extractPerformanceErrorMessage({ response: { data: { message: 'Backend busy' } } }, 'fallback')).toBe('Backend busy')
    expect(extractPerformanceErrorMessage({ message: 'Request timeout' }, 'fallback')).toBe('Request timeout')
    expect(extractPerformanceErrorMessage(new Error('Network error'), 'fallback')).toBe('Network error')
    expect(extractPerformanceErrorMessage(null, 'fallback')).toBe('fallback')
  })
})
