import { beforeEach, describe, expect, it, vi } from 'vitest'

describe('i18n lazy loading', () => {
  beforeEach(() => {
    vi.resetModules()
    localStorage.clear()
    window.history.replaceState({}, '', '/?lang=zh')
  })

  it('loads only active locale on init and dynamically loads alternate locale on switch', async () => {
    const { getLocale, i18n, initI18n, setLocale } = await import('./index')

    expect(getLocale()).toBe('zh-CN')
    expect(i18n.global.getLocaleMessage('zh-CN')).toEqual({})
    expect(i18n.global.getLocaleMessage('en-US')).toEqual({})

    await initI18n()
    expect(Object.keys(i18n.global.getLocaleMessage('zh-CN') as Record<string, unknown>).length).toBeGreaterThan(0)
    expect(i18n.global.getLocaleMessage('en-US')).toEqual({})

    await setLocale('en-US')
    expect(getLocale()).toBe('en-US')
    expect(localStorage.getItem('atp.lang')).toBe('en-US')
    expect(Object.keys(i18n.global.getLocaleMessage('en-US') as Record<string, unknown>).length).toBeGreaterThan(0)
  })

  it('preloads zh-CN fallback when initialized in en-US and keeps latest locale on rapid switches', async () => {
    window.history.replaceState({}, '', '/?lang=en')
    const { getLocale, i18n, initI18n, setLocale } = await import('./index')

    await initI18n()
    expect(getLocale()).toBe('en-US')
    expect(Object.keys(i18n.global.getLocaleMessage('zh-CN') as Record<string, unknown>).length).toBeGreaterThan(0)
    expect(Object.keys(i18n.global.getLocaleMessage('en-US') as Record<string, unknown>).length).toBeGreaterThan(0)

    await Promise.all([setLocale('zh-CN'), setLocale('en-US'), setLocale('zh-CN')])
    expect(getLocale()).toBe('zh-CN')
    expect(localStorage.getItem('atp.lang')).toBe('zh-CN')
  })
})
