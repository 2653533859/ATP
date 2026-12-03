import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'

/**
 * 录制脚本已从 Python 源码拆成随包发布的 .js 资产。
 * 这里直接读取后端/引擎实际加载的文件并注入页面验证行为，
 * 不再用正则解析 Python 原始字符串，避免格式化改动导致假失败。
 */
interface RecorderAssets {
  label: string
  recording: string
  assertion: string
}

const ASSET_SETS: RecorderAssets[] = [
  {
    label: 'backend',
    recording: 'backend/app/api/v1/web_recording_injected.js',
    assertion: 'backend/app/api/v1/web_recording_assertion.js',
  },
  {
    label: 'device engine',
    recording: 'atp_device_engine/web_recorder_injected.js',
    assertion: 'atp_device_engine/web_recorder_assertion.js',
  },
]

function loadScript(file: string): string {
  return readFileSync(resolve('..', file), 'utf-8').trim().replace(/;$/, '')
}

for (const assets of ASSET_SETS) {
  test(`录制脚本识别 data-test-id 与中文文本断言 (${assets.label})`, async ({ page }) => {
    const result = await page.evaluate(({ recording, assertion }) => {
      const doc = document.implementation.createHTMLDocument()
      const button = doc.createElement('button')
      button.setAttribute('data-test-id', 'continue')
      doc.body.append(button)
      const heading = doc.createElement('h1')
      heading.textContent = '订单已保存'
      heading.setAttribute('data-test-id', 'confirmed')
      heading.getBoundingClientRect = () => new DOMRect(0, 0, 120, 20)
      doc.body.append(heading)

      const clicks: Array<{ type: string; selector: string }> = []
      const install = new Function('window', 'document', 'Element', recording)
      install({ atpRecordEvent: async (event: { type: string; selector: string }) => { clicks.push(event) } }, doc, Element)
      button.click()
      const probe = new Function('window', 'document', 'Element', `return ${assertion}`)
      const proposed = probe({
        location: { href: 'https://example.test/orders' },
        getComputedStyle: () => ({ display: 'block', visibility: 'visible', opacity: '1' }),
      }, doc, Element)
      return { clicks, matched: !!clicks[0] && doc.querySelector(clicks[0].selector) === button, proposed }
    }, {
      recording: loadScript(assets.recording),
      assertion: loadScript(assets.assertion),
    })

    expect(result.clicks).toEqual([{ type: 'click', selector: '[data-test-id="continue"]' }])
    expect(result.matched).toBe(true)
    expect(result.proposed).toMatchObject({ anchorSelector: '[data-test-id="confirmed"]', anchorText: '订单已保存' })
  })
}
