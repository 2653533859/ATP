import type { MobileRunEventItem } from '@/api'

type TimelineEvent = Pick<MobileRunEventItem, 'sequence' | 'event_type' | 'parameters_json' | 'message'>
type Point = { x: number; y: number }
type Gesture = { action: 'click' | 'swipe'; name: string; params: Record<string, number> }

// Monkey prints either 0:(x,y) or x,y. A missing up/down or a multi-touch event invalidates the gesture.
const touch = /^:Sending Touch \(ACTION_(DOWN|UP|MOVE)\):\s*(?:0:\s*)?\(?(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)\)?\s*$/

export function explorationPath(events: TimelineEvent[]) {
  const steps: Gesture[] = []
  let down: Point | undefined
  let skipped = 0
  for (const event of [...events].sort((a, b) => a.sequence - b.sequence)) {
    if (event.event_type !== 'monkey_action') continue
    const match = touch.exec(String(event.parameters_json?.raw || event.message || '').trim())
    if (!match || Number(match[2]) > 32767 || Number(match[3]) > 32767) {
      down = undefined
      skipped++
      continue
    }
    const x = Math.floor(Number(match[2]))
    const y = Math.floor(Number(match[3]))
    if (match[1] === 'DOWN') {
      if (down) skipped++
      down = { x, y }
    } else if (!down) {
      skipped++
    } else if (match[1] === 'UP') {
      if (Math.hypot(x - down.x, y - down.y) <= 8) {
        steps.push({ action: 'click', name: `(${down.x}, ${down.y})`, params: down })
      } else {
        steps.push({ action: 'swipe', name: `(${down.x}, ${down.y}) → (${x}, ${y})`, params: {
          x1: down.x, y1: down.y, x2: x, y2: y, duration: 300,
        } })
      }
      down = undefined
    }
  }
  return { steps, skipped: skipped + Number(Boolean(down)) }
}
