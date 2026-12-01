import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'

function injectedScript(source: string, name: string): string {
  const script = source.split(`${name} = r"""`)[1]?.split('"""')[0]?.trim()
  if (!script) throw new Error(`Missing recorder script ${name}`)
  return script.replace(/;$/, '')
}

for (const file of ['backend/app/api/v1/web_recordings.py', 'atp_device_engine/web_recorder.py']) {
  test(`录制脚本识别 data-test-id 与中文文本断言 (${file})`, async ({ page }) => {
    const source = readFileSync(resolve('..', file), 'utf-8')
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
      recording: injectedScript(source, '_RECORDING_SCRIPT'),
      assertion: injectedScript(source, '_PAGE_ASSERTION_SCRIPT'),
    })

    expect(result.clicks).toEqual([{ type: 'click', selector: '[data-test-id="continue"]' }])
    expect(result.matched).toBe(true)
    expect(result.proposed).toMatchObject({ anchorSelector: '[data-test-id="confirmed"]', anchorText: '订单已保存' })
  })
}
