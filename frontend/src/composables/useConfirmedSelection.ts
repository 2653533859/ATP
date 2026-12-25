import { onBeforeUnmount, watch, type Ref } from 'vue'

// 静态确认框可能比列表页面存活更久，确认时只允许提交原项目的原勾选集合。
export function useConfirmedSelection(
  project: Readonly<Ref<number | null | undefined>>,
  selected: Ref<number[]>,
  canEdit: Readonly<Ref<boolean>>,
) {
  // 即使在同一轮渲染内切回原项目，之前弹出的确认框也应失效。
  let generation = 0
  watch(project, () => { generation++ }, { flush: 'sync' })
  onBeforeUnmount(() => { generation++ })

  return (submit: (ids: number[], isSameProject: () => boolean) => Promise<void>) => {
    const capturedGeneration = generation
    const ids = [...selected.value]
    const isSameProject = () => generation === capturedGeneration
    let submitted = false
    return async () => {
      if (submitted || !ids.length || !isSameProject() || !canEdit.value) return
      const current = new Set(selected.value)
      if (current.size !== ids.length || !ids.every(id => current.has(id))) return
      submitted = true
      await submit(ids, isSameProject)
    }
  }
}
