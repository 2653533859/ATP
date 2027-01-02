import { describe, expect, it } from 'vitest'
import zhCN from './zh-CN'
import enUS from './en-US'

describe('locale bundles', () => {
  it('keeps identical top-level module keys across zh-CN and en-US', () => {
    const zhKeys = Object.keys(zhCN).sort()
    const enKeys = Object.keys(enUS).sort()
    expect(zhKeys.length).toBe(56)
    expect(enKeys).toEqual(zhKeys)
  })
})
