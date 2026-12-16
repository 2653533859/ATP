import { describe, expect, it } from 'vitest'
import { explorationPath } from './explorationPath'

function touch(sequence: number, value: string) {
  return { sequence, event_type: 'monkey_action', parameters_json: { raw: `:Sending Touch ${value}` } }
}

describe('Monkey exploration path', () => {
  it('orders recorded gestures, handles both coordinate formats and skips incomplete actions', () => {
    const result = explorationPath([
      touch(2, '(ACTION_UP): 0:(10.5,20.5)'), touch(1, '(ACTION_DOWN): 0:(10.5,20.5)'),
      touch(3, '(ACTION_DOWN): 0,0'), touch(4, '(ACTION_MOVE): 5,5'), touch(5, '(ACTION_UP): 10,40'),
      touch(6, '(ACTION_DOWN): 22,35'),
    ])
    expect(result.steps).toMatchObject([
      { action: 'click', params: { x: 10, y: 20 } },
      { action: 'swipe', params: { x1: 0, y1: 0, x2: 10, y2: 40 } },
    ])
    expect(result.skipped).toBe(1)
  })

  it('rejects incomplete multi-touch events and unsupported coordinates', () => {
    const result = explorationPath([
      touch(1, '(ACTION_DOWN): 0:(10,20)'), touch(2, '(ACTION_POINTER_DOWN): 0:(10,20) 1:(15,16)'),
      touch(3, '(ACTION_UP): 11,25'), touch(4, '(ACTION_DOWN): 999999,0'), touch(5, '(ACTION_UP): 0,0'),
    ])
    expect(result.steps).toEqual([])
  })
})
