import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAuthStore } from '@/stores/auth'
import http, { blocksPrototypeWrite, getBackendOrigin, prototypeWriteBlockedCode } from './http'
import router from '@/router'

vi.mock('@/router', () => ({
  default: {
    push: vi.fn(),
  },
}))

describe('http client', () => {
  const originalBaseURL = http.defaults.baseURL
  const originalAdapter = http.defaults.adapter

  beforeEach(() => {
    vi.unstubAllEnvs()
    setActivePinia(createPinia())
    http.defaults.baseURL = originalBaseURL
    http.defaults.adapter = originalAdapter
  })

  it('blocks business writes while prototype data mode is enabled', async () => {
    vi.stubEnv('VITE_ENABLE_PROTOTYPE_DATA', 'true')
    const adapter = vi.fn()
    http.defaults.adapter = adapter as AxiosAdapter

    expect(blocksPrototypeWrite('delete', '/devices/1')).toBe(true)
    expect(blocksPrototypeWrite('post', '/auth/refresh')).toBe(false)
    await expect(http.delete('/devices/1')).rejects.toEqual({ code: prototypeWriteBlockedCode })
    expect(adapter).not.toHaveBeenCalled()
  })

  it('keeps session login available in prototype data mode', async () => {
    vi.stubEnv('VITE_ENABLE_PROTOTYPE_DATA', 'true')
    const adapter = vi.fn(async (config: InternalAxiosRequestConfig) => ({
      config,
      data: { authenticated: true },
      headers: {},
      status: 200,
      statusText: 'OK',
    }))
    http.defaults.adapter = adapter as AxiosAdapter

    await http.post('/auth/login', { username: 'demo', password: 'secret' })
    expect(adapter).toHaveBeenCalledOnce()
  })

  it('authenticates with the HttpOnly cookie and never sends a bearer header', async () => {
    const capturedConfigs: InternalAxiosRequestConfig[] = []

    http.defaults.adapter = (async (config) => {
      capturedConfigs.push(config)
      return {
        config,
        data: { ok: true },
        headers: {},
        status: 200,
        statusText: 'OK',
      }
    }) as AxiosAdapter

    await http.get('/ping')

    expect(capturedConfigs[0]?.headers.Authorization).toBeUndefined()
    expect(capturedConfigs[0]?.withCredentials).toBe(true)
    expect(capturedConfigs[0]?.headers['X-Requested-With']).toBe('XMLHttpRequest')
  })

  it('logs out and redirects to login on 401 responses', async () => {
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }

    http.defaults.adapter = (async () => Promise.reject({
      response: {
        status: 401,
        data: { detail: 'token expired' },
      },
    })) as AxiosAdapter

    await expect(http.get('/me')).rejects.toMatchObject({ message: 'token expired', status: 401 })

    expect(auth.user).toBeNull()
    expect(router.push).toHaveBeenCalledWith({ name: 'login' })
  })

  it('refreshes the session once and retries concurrent 401 responses', async () => {
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }
    let refreshes = 0
    const attempts = new Map<string, number>()

    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      if (config.url === '/auth/refresh') {
        refreshes += 1
        return { config, data: { ok: true }, headers: {}, status: 200, statusText: 'OK' }
      }
      const url = config.url || ''
      const count = (attempts.get(url) ?? 0) + 1
      attempts.set(url, count)
      if (count === 1) {
        throw { config, response: { status: 401, data: { detail: 'expired' }, headers: {}, config } }
      }
      return { config, data: { url }, headers: {}, status: 200, statusText: 'OK' }
    }) as AxiosAdapter

    const [first, second] = await Promise.all([http.get('/alpha'), http.get('/beta')])

    expect(refreshes).toBe(1)
    expect(first).toEqual({ url: '/alpha' })
    expect(second).toEqual({ url: '/beta' })
  })

  it('logs out without retrying when the refresh itself fails', async () => {
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }
    const calls: string[] = []

    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      calls.push(config.url || '')
      throw { config, response: { status: 401, data: { detail: 'expired' }, headers: {}, config } }
    }) as AxiosAdapter

    await expect(http.get('/gamma')).rejects.toMatchObject({ message: 'expired', status: 401 })

    expect(calls).toEqual(['/gamma', '/auth/refresh'])
    expect(auth.user).toBeNull()
    expect(router.push).toHaveBeenCalledWith({ name: 'login' })
  })

  it('keeps status, detail and first validation message on 422 errors', async () => {
    const detail = [{ msg: 'field required', loc: ['body', 'name'] }]
    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      throw { config, response: { status: 422, data: { detail }, headers: {}, config } }
    }) as AxiosAdapter

    await expect(http.post('/cases', {})).rejects.toMatchObject({
      message: 'field required',
      status: 422,
      detail,
    })
  })

  it('marks optimistic lock conflicts while keeping the detail message', async () => {
    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      throw { config, response: { status: 409, data: { detail: '版本不一致，请刷新后重试' }, headers: {}, config } }
    }) as AxiosAdapter

    await expect(http.patch('/cases/1', {})).rejects.toMatchObject({
      message: '版本不一致，请刷新后重试',
      status: 409,
      code: 'optimistic_lock_conflict',
    })
  })

  it('never refreshes failed login attempts', async () => {
    const calls: string[] = []

    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      calls.push(config.url || '')
      throw { config, response: { status: 401, data: { detail: '用户名或密码错误' }, headers: {}, config } }
    }) as AxiosAdapter

    await expect(http.post('/auth/login', { username: 'demo', password: 'bad' }))
      .rejects.toMatchObject({ message: '用户名或密码错误', status: 401 })

    expect(calls).toEqual(['/auth/login'])
  })

  it('derives backend origin from absolute or relative base URLs', () => {
    const originalOrigin = import.meta.env.VITE_BACKEND_ORIGIN
    delete (import.meta.env as Record<string, unknown>).VITE_BACKEND_ORIGIN
    try {
      http.defaults.baseURL = 'https://api.example.com/api/v1'
      expect(getBackendOrigin()).toBe('https://api.example.com')

      http.defaults.baseURL = '/api/v1'
      expect(getBackendOrigin()).toBe('http://localhost:8000')
    } finally {
      if (originalOrigin !== undefined) {
        ;(import.meta.env as Record<string, unknown>).VITE_BACKEND_ORIGIN = originalOrigin
      }
    }
  })

  it('decodes JSON detail messages inside Blob error responses', async () => {
    const errorBlob = new Blob([JSON.stringify({ detail: 'Auto.js 导出预检未通过' })], {
      type: 'application/json',
    })
    http.defaults.adapter = (async () =>
      Promise.reject({
        response: {
          status: 400,
          data: errorBlob,
        },
      })) as AxiosAdapter

    await expect(http.get('/cases/1/export-autojs', { responseType: 'blob' })).rejects.toMatchObject({ message: 'Auto.js 导出预检未通过', status: 400 })
  })

  it('does not redirect on failed /auth/login 401 and preserves redirect query for protected routes', async () => {
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }
    ;(router.push as ReturnType<typeof vi.fn>).mockClear()

    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      throw { config, response: { status: 401, data: { detail: 'invalid credentials' }, headers: {}, config } }
    }) as AxiosAdapter

    await expect(http.post('/auth/login', { username: 'demo', password: 'bad' }))
      .rejects.toMatchObject({ message: 'invalid credentials', status: 401 })
    expect(router.push).not.toHaveBeenCalled()

    const r = router as unknown as { currentRoute?: { value: { name?: string; fullPath: string } } }
    r.currentRoute = { value: { name: 'cases', fullPath: '/cases?project_id=2' } }
    try {
      await expect(http.get('/cases')).rejects.toMatchObject({ status: 401 })
      expect(router.push).toHaveBeenCalledWith({ name: 'login', query: { redirect: '/cases?project_id=2' } })
    } finally {
      delete r.currentRoute
    }
  })

  it('skips clearSession on login route and shares concurrent 401 redirect lock', async () => {
    const auth = useAuthStore()
    const clearSpy = vi.spyOn(auth, 'clearSession')
    const r = router as unknown as { currentRoute?: { value: { name?: string; fullPath: string } } }

    r.currentRoute = { value: { name: 'login', fullPath: '/login' } }
    try {
      http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
        throw { config, response: { status: 401, data: { detail: 'expired' }, headers: {}, config } }
      }) as AxiosAdapter

      await expect(http.get('/cases')).rejects.toMatchObject({ status: 401 })
      expect(clearSpy).not.toHaveBeenCalled()

      ;(router.push as ReturnType<typeof vi.fn>).mockReset()
      ;(router.push as ReturnType<typeof vi.fn>).mockRejectedValueOnce(new Error('nav aborted'))
      r.currentRoute = { value: { name: 'cases', fullPath: '/cases' } }

      const [res1, res2] = await Promise.allSettled([http.get('/cases'), http.get('/plans')])
      expect(res1.status).toBe('rejected')
      expect(res2.status).toBe('rejected')
      if (res1.status === 'rejected') expect(res1.reason).toMatchObject({ status: 401 })
      if (res2.status === 'rejected') expect(res2.reason).toMatchObject({ status: 401 })
      expect(clearSpy).toHaveBeenCalledTimes(1)
      expect(router.push).toHaveBeenCalledTimes(1)
    } finally {
      clearSpy.mockRestore()
      delete r.currentRoute
    }
  })
})
