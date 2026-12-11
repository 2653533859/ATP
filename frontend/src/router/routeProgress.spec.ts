import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  finishRouteProgress,
  routeProgressPercent,
  routeProgressVisible,
  startRouteProgress,
} from './routeProgress'

describe('routeProgress', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    routeProgressVisible.value = false
    routeProgressPercent.value = 0
  })

  afterEach(() => {
    finishRouteProgress()
    vi.runAllTimers()
    vi.useRealTimers()
  })

  it('does not flicker when route navigation finishes within 80ms', () => {
    startRouteProgress()
    vi.advanceTimersByTime(50)
    finishRouteProgress()

    expect(routeProgressVisible.value).toBe(false)
    expect(routeProgressPercent.value).toBe(0)

    vi.advanceTimersByTime(200)
    expect(routeProgressVisible.value).toBe(false)
  })

  it('shows at 78% after 80ms and ramps to 100% before hiding on finish', () => {
    startRouteProgress()
    vi.advanceTimersByTime(80)

    expect(routeProgressVisible.value).toBe(true)
    expect(routeProgressPercent.value).toBe(78)

    finishRouteProgress()
    expect(routeProgressPercent.value).toBe(100)
    expect(routeProgressVisible.value).toBe(true)

    vi.advanceTimersByTime(140)
    expect(routeProgressVisible.value).toBe(false)

    vi.advanceTimersByTime(160)
    expect(routeProgressPercent.value).toBe(0)
  })

  it('resets immediately instead of stalling at 100% when restarted during hide delay', () => {
    startRouteProgress()
    vi.advanceTimersByTime(80)
    finishRouteProgress()
    expect(routeProgressVisible.value).toBe(true)
    expect(routeProgressPercent.value).toBe(100)

    // 在 140ms 淡出窗口内再次触发路由跳转
    vi.advanceTimersByTime(40)
    startRouteProgress()
    expect(routeProgressVisible.value).toBe(false)
    expect(routeProgressPercent.value).toBe(0)

    vi.advanceTimersByTime(80)
    expect(routeProgressVisible.value).toBe(true)
    expect(routeProgressPercent.value).toBe(78)
  })
})
