import { createI18n } from 'vue-i18n'

export type SupportedLocale = 'zh-CN' | 'en-US'

const STORAGE_KEY = 'atp.lang'
const DEFAULT_LOCALE: SupportedLocale = 'zh-CN'

const localeLoaders: Record<SupportedLocale, () => Promise<{ default: Record<string, unknown> }>> = {
  'zh-CN': () => import('./zh-CN'),
  'en-US': () => import('./en-US'),
}

const loadedLocales = new Set<SupportedLocale>()
const loadingPromises = new Map<SupportedLocale, Promise<void>>()
let switchSeq = 0

function detectInitialLocale(): SupportedLocale {
  if (typeof window === 'undefined') return DEFAULT_LOCALE
  // 1. URL ?lang=en|zh 优先
  const params = new URLSearchParams(window.location.search)
  const fromQuery = params.get('lang')
  if (fromQuery === 'en') return 'en-US'
  if (fromQuery === 'zh') return 'zh-CN'
  // 2. localStorage 记忆
  const stored = window.localStorage.getItem(STORAGE_KEY)
  if (stored === 'en-US' || stored === 'zh-CN') return stored
  // 3. 浏览器 navigator.language
  const nav = window.navigator?.language ?? ''
  if (nav.toLowerCase().startsWith('en')) return 'en-US'
  return DEFAULT_LOCALE
}

export const i18n = createI18n({
  legacy: false,
  globalInjection: true,
  locale: detectInitialLocale(),
  fallbackLocale: DEFAULT_LOCALE,
  messages: {},
})

export async function ensureLocaleLoaded(locale: SupportedLocale): Promise<void> {
  if (loadedLocales.has(locale)) return
  const pending = loadingPromises.get(locale)
  if (pending) return pending
  const task = (async () => {
    const mod = await localeLoaders[locale]()
    i18n.global.setLocaleMessage(locale, mod.default as never)
    loadedLocales.add(locale)
  })().finally(() => {
    loadingPromises.delete(locale)
  })
  loadingPromises.set(locale, task)
  return task
}

export async function initI18n(): Promise<void> {
  const active = getLocale()
  await Promise.all(
    active === DEFAULT_LOCALE
      ? [ensureLocaleLoaded(DEFAULT_LOCALE)]
      : [ensureLocaleLoaded(DEFAULT_LOCALE), ensureLocaleLoaded(active)],
  )
}

export async function setLocale(locale: SupportedLocale): Promise<void> {
  const seq = ++switchSeq
  await ensureLocaleLoaded(locale)
  if (seq !== switchSeq) return
  i18n.global.locale.value = locale
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, locale)
  }
}

export function getLocale(): SupportedLocale {
  return i18n.global.locale.value as SupportedLocale
}
