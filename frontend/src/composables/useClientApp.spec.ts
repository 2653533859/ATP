import { beforeEach, describe, expect, it, vi } from 'vitest'
import http from '@/api/http'
import { resetClientInfoState, useClientApp } from './useClientApp'
import { verifyRuntimeMode } from '@/runtimeMode'

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ clearAuth: vi.fn() }),
}))

vi.mock('@/router', () => ({
  default: { push: vi.fn(), currentRoute: { value: { path: '/' } } },
}))

describe('useClientApp & runtimeMode detection', () => {
  beforeEach(() => {
    resetClientInfoState()
    delete window.__ATP_DESKTOP__
    vi.restoreAllMocks()
  })

  it('detects desktop client mode from /api/v1/client/info without VITE_ATP_LOCAL_MODE', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/api/v1/runtime')) {
          return new Response(
            JSON.stringify({ mode: 'server', database: 'postgresql', storage: 'minio', execution: 'celery' }),
            { status: 200 },
          )
        }
        if (url.includes('/api/v1/client/info')) {
          return new Response(
            JSON.stringify({
              is_client: true,
              mode: 'client',
              client_id: 'desktop-mac-01',
              machine_name: 'MacBook-Pro',
              server_url: 'https://atp.example.com',
              connected: true,
              local_serials: ['SERIAL-USB-1'],
              pending_outbox_count: 2,
            }),
            { status: 200 },
          )
        }
        return new Response('{}', { status: 404 })
      }),
    )

    await verifyRuntimeMode()

    const { isClientMode, localDeviceCount, isLocalDevice, isLocalUsbConnected, clientInfo } = useClientApp()
    expect(isClientMode.value).toBe(true)
    expect(localDeviceCount.value).toBe(1)
    expect(clientInfo.value?.pending_outbox_count).toBe(2)
    expect(isLocalDevice({ serial: 'SERIAL-USB-1', client_id: 'desktop-mac-01' })).toBe(true)
    expect(isLocalDevice({ serial: 'UNPLUGGED-USB-2', client_id: 'desktop-mac-01' })).toBe(true)
    expect(isLocalDevice({ serial: 'REMOTE-999', client_id: 'other-client' })).toBe(false)
    expect(isLocalUsbConnected({ serial: 'SERIAL-USB-1' })).toBe(true)
    expect(isLocalUsbConnected({ serial: 'UNPLUGGED-USB-2' })).toBe(false)
  })

  it('attaches X-Local-Token header in axios when Electron desktop bridge provides it', () => {
    window.__ATP_DESKTOP__ = {
      isDesktop: true,
      platform: 'win32',
      localToken: 'token-xyz',
    }
    const handlers = (http.interceptors.request as unknown as { handlers: Array<{ fulfilled: (cfg: Record<string, unknown>) => Record<string, unknown> }> }).handlers
    const config = handlers[0].fulfilled({ headers: {}, method: 'get', url: '/devices' }) as {
      headers: Record<string, string>
    }
    expect(config.headers['X-Local-Token']).toBe('token-xyz')
    expect(config.headers['X-ATP-Client-Mode']).toBe('client')
  })
})
