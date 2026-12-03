import { describe, expect, it, vi } from 'vitest'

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
})
