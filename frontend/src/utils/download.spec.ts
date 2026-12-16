import { afterEach, describe, expect, it, vi } from 'vitest'

import { downloadBlob } from './download'

describe('downloadBlob', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('creates an object URL, triggers anchor download, and revokes URL after delay', () => {
    vi.useFakeTimers()
    try {
      const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test-url')
      const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
      const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

      const blob = new Blob(['hello'], { type: 'text/plain' })
      downloadBlob(blob, 'report.txt')

      expect(createUrl).toHaveBeenCalledWith(blob)
      expect(clickSpy).toHaveBeenCalledOnce()
      expect(document.body.querySelector('a')).toBeNull()
      expect(revokeUrl).not.toHaveBeenCalled()
      vi.advanceTimersByTime(1000)
      expect(revokeUrl).toHaveBeenCalledWith('blob:test-url')
    } finally {
      vi.useRealTimers()
    }
  })

  it('still revokes URL after delay and removes anchor when click throws', () => {
    vi.useFakeTimers()
    try {
      vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:err-url')
      const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
      vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {
        throw new Error('click blocked')
      })

      expect(() => downloadBlob(new Blob(['x']), 'fail.txt')).toThrow('click blocked')
      expect(document.body.querySelector('a')).toBeNull()
      expect(revokeUrl).not.toHaveBeenCalled()
      vi.advanceTimersByTime(1000)
      expect(revokeUrl).toHaveBeenCalledWith('blob:err-url')
    } finally {
      vi.useRealTimers()
    }
  })
})
