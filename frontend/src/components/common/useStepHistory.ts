import { computed, ref, watch } from 'vue'

/** 只在本次编辑中保存快照，不把试跑结果或撤销栈写入浏览器存储。 */
export function useStepHistory<T extends { _key: number; action: string }>(
  steps: () => T[],
  replace: (items: T[]) => void,
  enabled: () => boolean,
) {
  const previous = ref<string[]>([])
  const upcoming = ref<string[]>([])
  const current = computed(() => enabled() ? JSON.stringify(steps()) : '')
  let restoring: string | undefined
  let lastField: Element | null = null
  let lastTime = 0

  function push(stack: string[], snapshot: string) {
    stack.push(snapshot)
    // 图片及长文本较大时限制总内存，至少允许撤销一次。
    let length = 0
    for (let i = stack.length - 1; i >= 0; i--) {
      length += stack[i].length
      if (i < stack.length - 1 && (length > 4_000_000 || stack.length - i > 50)) {
        stack.splice(0, i + 1)
        return
      }
    }
  }

  watch(current, (next, before) => {
    if (!before || !next) {
      previous.value = []
      upcoming.value = []
    } else if (restoring !== next) {
      const old: T[] = JSON.parse(before)
      const items = steps()
      const field = typeof document !== 'undefined' ? document.activeElement : null
      const typing = field?.matches('input,textarea,[contenteditable=true]') && field.closest('.step-card')
      const sameOrder = typing && old.length === items.length &&
        old.every((item, i) => item._key === items[i]._key && item.action === items[i].action)
      const now = Date.now()
      const fieldKey = sameOrder ? field : null
      if (!fieldKey || fieldKey !== lastField || now - lastTime > 500 || upcoming.value.length) {
        push(previous.value, before)
      }
      lastField = fieldKey
      lastTime = now
      upcoming.value = []
    }
    restoring = undefined
  })

  function travel(back: boolean) {
    const snapshot = (back ? previous : upcoming).value.pop()
    if (!snapshot) return
    push((back ? upcoming : previous).value, current.value)
    restoring = snapshot
    lastField = null
    replace(JSON.parse(snapshot) as T[])
  }

  return {
    canUndo: computed(() => previous.value.length > 0),
    canRedo: computed(() => upcoming.value.length > 0),
    undo: () => travel(true),
    redo: () => travel(false),
  }
}
