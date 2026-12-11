import { defineStore } from 'pinia'
import { nextTick, ref } from 'vue'

export type ThemeMode = 'light' | 'dark'

const STORAGE_KEY = 'atp-theme'

function resolveInitial(): ThemeMode {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'light' || saved === 'dark') return saved
  // 无历史选择时使用参考页的浅色主题，用户仍可手动切换深色模式。
  return 'light'
}

function applyToDom(mode: ThemeMode) {
  document.documentElement.setAttribute('data-theme', mode)
}

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false
}

export const useThemeStore = defineStore('theme', () => {
  const mode = ref<ThemeMode>(resolveInitial())
  applyToDom(mode.value)

  function setMode(next: ThemeMode) {
    mode.value = next
    localStorage.setItem(STORAGE_KEY, next)
    applyToDom(next)
  }

  function toggle(event?: MouseEvent) {
    const next: ThemeMode = mode.value === 'dark' ? 'light' : 'dark'
    const doc = document as Document & {
      startViewTransition?: (callback: () => void | Promise<void>) => { ready: Promise<void> }
    }
    if (!event || prefersReducedMotion() || typeof doc.startViewTransition !== 'function') {
      setMode(next)
      return
    }

    const x = event.clientX || window.innerWidth - 48
    const y = event.clientY || 26
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y),
    )

    const transition = doc.startViewTransition(async () => {
      setMode(next)
      await nextTick()
    })

    void transition.ready
      .then(() => {
        if (typeof document.documentElement.animate === 'function') {
          document.documentElement.animate(
            {
              clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${endRadius}px at ${x}px ${y}px)`],
            },
            {
              duration: 320,
              easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
              pseudoElement: '::view-transition-new(root)',
            },
          )
        }
      })
      .catch(() => {})
  }

  return { mode, setMode, toggle }
})
