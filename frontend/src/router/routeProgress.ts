import { ref } from 'vue'

export const routeProgressVisible = ref(false)
export const routeProgressPercent = ref(0)

let showTimer: ReturnType<typeof setTimeout> | null = null
let hideTimer: ReturnType<typeof setTimeout> | null = null

function clearTimers() {
  if (showTimer !== null) {
    clearTimeout(showTimer)
    showTimer = null
  }
  if (hideTimer !== null) {
    clearTimeout(hideTimer)
    hideTimer = null
  }
}

/** 路由切换超过 80ms 仍未完成时再显示顶部进度条，避免快速本地跳转闪烁。 */
export function startRouteProgress() {
  clearTimers()
  routeProgressVisible.value = false
  routeProgressPercent.value = 0
  showTimer = setTimeout(() => {
    routeProgressPercent.value = 78
    routeProgressVisible.value = true
  }, 80)
}

/** 路由完成或出错后推进到 100% 并平滑淡出复位。 */
export function finishRouteProgress() {
  if (showTimer !== null) {
    clearTimeout(showTimer)
    showTimer = null
  }
  if (!routeProgressVisible.value) {
    routeProgressPercent.value = 0
    return
  }
  routeProgressPercent.value = 100
  if (hideTimer !== null) {
    clearTimeout(hideTimer)
  }
  hideTimer = setTimeout(() => {
    routeProgressVisible.value = false
    hideTimer = setTimeout(() => {
      routeProgressPercent.value = 0
    }, 160)
  }, 140)
}
