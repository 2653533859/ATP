import { describe, expect, it } from 'vitest'
import { createI18n } from 'vue-i18n'

import enUS from './en-US'
import zhCN from './zh-CN'

/**
 * 静态检查 t('literal') 的 key 是否真的存在于两份语言包。
 * 组件里的 t() 在测试中通常被整体 mock 成透传，typo 不会让任何断言失败；
 * 这里直接对照真实 bundle，缺 key 时 Vue 会把 key 原样渲染给用户。
 */
const sources = import.meta.glob<string>('../**/*.{vue,ts}', {
  query: '?raw',
  import: 'default',
  eager: true,
})

describe('translation key usage', () => {
  it('every literal t() key exists in zh-CN and en-US', () => {
    const i18n = createI18n({
      legacy: false,
      locale: 'zh-CN',
      fallbackLocale: 'zh-CN',
      missingWarn: false,
      fallbackWarn: false,
      messages: { 'zh-CN': zhCN, 'en-US': enUS },
    })
    const missing: string[] = []

    for (const [file, text] of Object.entries(sources)) {
      if (file.endsWith('.spec.ts')) continue
      for (const match of text.matchAll(/\bt\(\s*(['"])([A-Za-z0-9_.-]+)\1/g)) {
        const key = match[2]
        if (key.endsWith('.')) continue
        for (const locale of ['zh-CN', 'en-US'] as const) {
          if (!i18n.global.te(key, locale)) {
            missing.push(`${locale}:${key} (${file})`)
          }
        }
      }
    }

    expect(missing).toEqual([])
  })
})
