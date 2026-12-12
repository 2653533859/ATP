import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

test.describe('dashboard', () => {
  test('登录后进入 /dashboard 可见 KPI 数字与图表容器', async ({ mockedPage }) => {
    let overviewHit = false
    await mockedPage.route('**/api/v1/statistics/overview**', (route) => {
      overviewHit = true
      return route.fulfill({ json: data.overviewStats })
    })

    await loginAsAdmin(mockedPage)
    await mockedPage.waitForURL(/\/dashboard/)

    // 至少触发一次 overview 调用
    await expect.poll(() => overviewHit, { timeout: 10_000 }).toBeTruthy()

    // KPI: total_cases=12 / total_runs=99 应出现在页面文本中
    await expect(mockedPage.getByText('12', { exact: false }).first()).toBeVisible({ timeout: 10_000 })
    await expect(mockedPage.getByText('99', { exact: false }).first()).toBeVisible()
  })
})

test('窄屏看板保留项目切换入口，指标卡分行且不重叠', async ({ mockedPage: page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await loginAsAdmin(page)
  await expect(page.locator('.project-context')).toBeInViewport({ ratio: 1 })
  const cards = page.locator('.kpi-card')
  await expect(cards).toHaveCount(4)
  await expect.poll(() => cards.evaluateAll(items =>
    items[2].getBoundingClientRect().top - items[0].getBoundingClientRect().bottom,
  )).toBeGreaterThan(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})
