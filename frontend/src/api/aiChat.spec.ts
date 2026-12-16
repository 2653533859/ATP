import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios'
import { describe, expect, it, vi } from 'vitest'

import http from './http'
import { streamAiChat } from './aiChat'

function fakeReader(chunks: string[]) {
  const encoder = new TextEncoder()
  const queue = chunks.map((chunk) => encoder.encode(chunk))
  const cancel = vi.fn().mockResolvedValue(undefined)
  const read = vi.fn(async () => {
    const value = queue.shift()
    if (value === undefined) return new Promise<never>(() => {})
    return { done: false, value }
  })
  return { read, cancel }
}

function stubStream(reader: { read: unknown; cancel: unknown }) {
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true,
    body: { getReader: () => reader },
  })))
}

describe('streamAiChat', () => {
  it('cancels the reader on [DONE] and ignores trailing data', async () => {
    const reader = fakeReader(['data: {"token":"你"}\n\n', 'data: [DONE]\n\n'])
    stubStream(reader)
    const tokens: string[] = []

    const text = await streamAiChat({ query: 'hi' }, (token) => tokens.push(token))

    expect(text).toBe('你')
    expect(tokens).toEqual(['你'])
    expect(reader.cancel).toHaveBeenCalledOnce()
    expect(reader.read).toHaveBeenCalledTimes(2)
  })

  it('cancels the reader when the server reports an error', async () => {
    const reader = fakeReader(['data: {"error":"boom"}\n\n'])
    stubStream(reader)

    await expect(streamAiChat({ query: 'hi' }, () => {})).rejects.toThrow('boom')
    expect(reader.cancel).toHaveBeenCalledOnce()
  })

  it('refreshes session once on 401 and retries streaming', async () => {
    const reader = fakeReader(['data: {"token":"已"}\n\n', 'data: [DONE]\n\n'])
    let streamCalls = 0
    vi.stubGlobal('fetch', vi.fn(async () => {
      streamCalls += 1
      if (streamCalls === 1) {
        return {
          ok: false,
          status: 401,
          text: async () => JSON.stringify({ detail: 'expired' }),
        }
      }
      return {
        ok: true,
        status: 200,
        body: { getReader: () => reader },
      }
    }))

    const origAdapter = http.defaults.adapter
    let refreshes = 0
    http.defaults.adapter = (async (config: InternalAxiosRequestConfig) => {
      if (config.url === '/auth/refresh') refreshes += 1
      return { config, data: { ok: true }, headers: {}, status: 200, statusText: 'OK' }
    }) as AxiosAdapter

    try {
      const text = await streamAiChat({ query: 'retry' }, () => {})
      expect(refreshes).toBe(1)
      expect(streamCalls).toBe(2)
      expect(text).toBe('已')
    } finally {
      http.defaults.adapter = origAdapter
    }
  })

  it('ignores non-JSON SSE heartbeat frames without breaking the stream', async () => {
    const reader = fakeReader([
      'data: ping\n\n',
      'data: {"token":"你"}\n\n',
      'data: not-json-frame\n\n',
      'data: {"token":"好"}\n\n',
      'data: [DONE]\n\n',
    ])
    stubStream(reader)
    const tokens: string[] = []

    const text = await streamAiChat({ query: 'hi' }, (token) => tokens.push(token))
    expect(text).toBe('你好')
    expect(tokens).toEqual(['你', '好'])
  })

  it('flushes a trailing SSE frame missing a final newline when stream ends cleanly', async () => {
    const encoder = new TextEncoder()
    const chunks = [encoder.encode('data: {"token":"尾帧"}')]
    const read = vi.fn(async () => {
      const value = chunks.shift()
      if (value === undefined) return { done: true, value: undefined }
      return { done: false, value }
    })
    stubStream({ read, cancel: vi.fn().mockResolvedValue(undefined) })

    const tokens: string[] = []
    const text = await streamAiChat({ query: 'tail' }, (token) => tokens.push(token))
    expect(text).toBe('尾帧')
    expect(tokens).toEqual(['尾帧'])
  })
})
