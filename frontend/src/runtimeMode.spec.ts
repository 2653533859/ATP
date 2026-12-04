import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getRuntimeMode, supportsFeature, verifyRuntimeMode } from './runtimeMode'

describe('runtimeMode verification and feature gating', () => {
  const originalFetch = globalThis.fetch

  beforeEach(() => {
    vi.unstubAllEnvs()
  })

  afterEach(() => {
    globalThis.fetch = originalFetch
    vi.restoreAllMocks()
  })

  it('verifies server mode successfully and allows all features by default', async () => {
    globalThis.fetch = vi.fn().mockImplementation((url: string) => {
      if (url === '/api/v1/runtime') {
        return Promise.resolve(new Response(JSON.stringify({
          mode: 'server',
          database: 'postgresql',
          storage: 'minio',
          execution: 'celery',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      }
      if (url === '/api/v1/client/info') {
        return Promise.resolve(new Response(null, { status: 404 }))
      }
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`))
    })

    await verifyRuntimeMode()

    const mode = getRuntimeMode()
    expect(mode).not.toBeNull()
    expect(mode?.mode).toBe('server')
    expect(mode?.database).toBe('postgresql')
    expect(supportsFeature('schedules')).toBe(true)
    expect(supportsFeature('nodes')).toBe(true)
  })

  it('rejects when backend returns non-server runtime metadata', async () => {
    globalThis.fetch = vi.fn().mockImplementation((url: string) => {
      if (url === '/api/v1/runtime') {
        return Promise.resolve(new Response(JSON.stringify({
          mode: 'invalid',
          database: 'sqlite',
          storage: 'filesystem',
          execution: 'local',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      }
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`))
    })

    await expect(verifyRuntimeMode()).rejects.toThrow('后端运行模式异常，请检查服务器入口。')
  })

  it('supports legacy server fallbacks when runtime endpoint is 404', async () => {
    globalThis.fetch = vi.fn().mockImplementation((url: string) => {
      if (url === '/api/v1/runtime') {
        return Promise.resolve(new Response(null, { status: 404 }))
      }
      if (url === '/api/v1/auth/me') {
        return Promise.resolve(new Response(null, { status: 401 }))
      }
      if (url === '/api/v1/client/info') {
        return Promise.resolve(new Response(null, { status: 404 }))
      }
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`))
    })

    await verifyRuntimeMode()

    const mode = getRuntimeMode()
    expect(mode?.mode).toBe('server')
    expect(mode?.database).toBe('postgresql')
  })
})
