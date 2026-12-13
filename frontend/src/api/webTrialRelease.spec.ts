import { afterEach, describe, expect, it, vi } from 'vitest'
import http from './http'
import { webRecordingApi } from './index'

vi.mock('./http', () => ({
  default: { post: vi.fn(), delete: vi.fn() },
  blocksPrototypeWrite: () => false,
}))

describe('Web trial API', () => {
  afterEach(() => {
    vi.resetAllMocks()
    vi.unstubAllGlobals()
    sessionStorage.clear()
  })

  it('allows the entire 30s wait plus network overhead', async () => {
    await webRecordingApi.interact('one', 'trial_step', { action: 'wait', params: { ms: 30_000 } })
    expect(vi.mocked(http.post).mock.calls[0][2]?.timeout).toBeGreaterThan(30_000)
  })

  it('uses keepalive and retries interrupted cleanup before starting a new recording', async () => {
    const send = vi.fn().mockRejectedValueOnce(new Error('offline'))
    vi.stubGlobal('fetch', send)
    await expect(webRecordingApi.releaseTrial('trial-test', true)).rejects.toThrow('offline')
    expect(send).toHaveBeenCalledWith('/api/v1/web-recordings/trial-test', expect.objectContaining({
      method: 'DELETE', credentials: 'include', keepalive: true,
    }))
    vi.mocked(http.delete).mockRejectedValueOnce({ status: 404 })
    const start = { project_id: 1, start_url: 'https://example.com' }
    await webRecordingApi.start(start)
    expect(http.delete).toHaveBeenCalledWith('/web-recordings/trial-test')
    expect(http.post).toHaveBeenCalledTimes(1)
    await webRecordingApi.start(start)
    expect(http.delete).toHaveBeenCalledTimes(1)
  })
})
