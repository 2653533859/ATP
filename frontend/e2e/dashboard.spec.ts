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


for (const role of ['admin', 'engineer', 'tester'] as const) {
  test('看板按角色加载服务状态并展示待审聚合数量 ' + role, async ({ mockedPage: page }) => {
    let signedIn = false
    let serviceRequests = 0
    let caseListRequests = 0
    await page.route('**/api/v1/auth/login', route => {
      signedIn = true
      return route.fulfill({ json: data.adminTokens })
    })
    await page.route('**/api/v1/auth/me', route => signedIn
      ? route.fulfill({ json: { ...data.adminUser, role } })
      : route.fulfill({ status: 401, json: { detail: 'Not authenticated' } }))
    await page.route('**/api/v1/remote-toolbox/overview', route => {
      serviceRequests++
      return route.fulfill({ status: 503, json: { detail: 'Unavailable' } })
    })
    page.on('request', request => {
      const url = new URL(request.url())
      if (url.pathname === '/api/v1/cases' && url.searchParams.get('review_status') === 'pending') caseListRequests++
    })
    await loginAsAdmin(page)
    await expect(page.locator('.workbench-card-value').nth(2)).toHaveText('7')
    if (role === 'tester') {
      await expect(page.locator('.service-status')).toHaveCount(0)
      await expect(page.locator('.workbench-verdict-ok')).toBeVisible()
      expect(serviceRequests).toBe(0)
    } else {
      await expect(page.locator('.service-status')).toBeVisible()
      await expect(page.locator('.workbench-verdict-warning')).toBeVisible()
      expect(serviceRequests).toBeGreaterThan(0)
    }
    expect(caseListRequests).toBe(0)
  })
}

test('从看板进入待审列表时保留 Web 类型筛选', async ({ mockedPage: page }) => {
  await loginAsAdmin(page)
  await page.getByTestId('dashboard-case-type').click()
  await page.locator('.ant-select-item-option-content').filter({ hasText: /^Web$/ }).click()
  const request = page.waitForRequest(req => {
    const url = new URL(req.url())
    return url.pathname === '/api/v1/cases' && url.searchParams.get('review_status') === 'pending'
  })
  await page.locator('.workbench-card-value').nth(2).click()
  expect(new URL((await request).url()).searchParams.get('case_type')).toBe('web')
})
