import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useThemeStore } from './theme'

function mockSystemDark(matches: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue({
      matches,
      media: '(prefers-color-scheme: dark)',
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  })
}

describe('theme store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    mockSystemDark(false)
  })

  afterEach(() => {
    Reflect.deleteProperty(document, 'startViewTransition')
    Reflect.deleteProperty(document.documentElement, 'animate')
  })

  it('initializes from localStorage and applies the DOM theme attribute', () => {
    localStorage.setItem('atp-theme', 'dark')

    const store = useThemeStore()

    expect(store.mode).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })

  it('falls back to the reference light theme when no saved theme exists', () => {
    mockSystemDark(true)

    const store = useThemeStore()

    expect(store.mode).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it('persists explicit theme changes and toggles between modes', () => {
    const store = useThemeStore()

    store.setMode('dark')
    expect(store.mode).toBe('dark')
    expect(localStorage.getItem('atp-theme')).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    store.toggle()
    expect(store.mode).toBe('light')
    expect(localStorage.getItem('atp-theme')).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it('uses startViewTransition with click coordinates and swallows aborted ready promises', async () => {
    const animateMock = vi.fn()
    Object.defineProperty(document.documentElement, 'animate', {
      configurable: true,
      writable: true,
      value: animateMock,
    })
    const startViewTransitionMock = vi.fn((cb: () => void | Promise<void>) => ({
      ready: Promise.resolve().then(() => cb()),
    }))
    Object.defineProperty(document, 'startViewTransition', {
      configurable: true,
      writable: true,
      value: startViewTransitionMock,
    })

    const store = useThemeStore()
    store.toggle({ clientX: 120, clientY: 24 } as MouseEvent)

    await vi.waitFor(() => {
      expect(startViewTransitionMock).toHaveBeenCalledTimes(1)
      expect(store.mode).toBe('dark')
      expect(animateMock).toHaveBeenCalledWith(
        expect.objectContaining({ clipPath: expect.any(Array) }),
        expect.objectContaining({ duration: 320, pseudoElement: '::view-transition-new(root)' }),
      )
    })

    // 快速连点导致前次过渡被浏览器中止时不应产生未捕获拒绝
    startViewTransitionMock.mockImplementationOnce((cb: () => void | Promise<void>) => {
      void cb()
      return { ready: Promise.reject(new DOMException('Aborted', 'AbortError')) }
    })
    store.toggle({ clientX: 120, clientY: 24 } as MouseEvent)
    await Promise.resolve()
    await Promise.resolve()
    expect(store.mode).toBe('light')
  })
})
