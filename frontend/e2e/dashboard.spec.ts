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
  const cards = page.locator('.metrics .metric')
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
  // 请求发出后立即关闭页面会打断 WebKit 的模拟响应。
  const [cases] = await Promise.all([
    page.waitForResponse(response => {
      const url = new URL(response.url())
      return url.pathname === '/api/v1/cases' && url.searchParams.get('review_status') === 'pending'
    }),
    page.locator('.workbench-card-value').nth(2).click(),
  ])
  expect(new URL(cases.url()).searchParams.get('case_type')).toBe('web')
  expect(cases.ok()).toBeTruthy()
  await cases.finished()
})

test('长用例名在窄屏换行，主题切换和执行详情入口可用', async ({ mockedPage: page }) => {
  const name = '提交订单后重复通知校验 / ' + 'orderId'.repeat(12)
  const run = { ...data.completedRun, case_name: name, status: 'cancelled' }
  await page.route('**/api/v1/runs/' + run.id, route => route.fulfill({ json: run }))
  await page.route('**/api/v1/runs/' + run.id + '/bug-link', route => route.fulfill({ json: null, status: 404 }))
  await page.route('**/api/v1/bug-trackers**', route => route.fulfill({ json: [] }))
  await page.route('**/api/v1/defects?**', route => route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } }))
  await page.route('**/api/v1/runs?**', route => route.fulfill({
    json: { items: [run], total: 1, page: 1, page_size: 5 },
  }))
  await page.setViewportSize({ width: 375, height: 812 })
  await loginAsAdmin(page)
  const row = page.locator('.runs-table tbody tr')
  await expect(row.getByRole('button', { name })).toBeVisible()
  await expect(row.locator('.run-status')).toHaveText(/^(已取消|Cancelled)$/)
  await page.locator('.header-right .icon-btn').click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.setViewportSize({ width: 1440, height: 960 })
  await expect(page.locator('[data-dashboard-chart="pass_rate_trend"] canvas')).toBeVisible()
  const [defects] = await Promise.all([
    page.waitForResponse(response => {
      const url = new URL(response.url())
      return url.pathname === '/api/v1/defects' && url.searchParams.get('run_id') === String(run.id)
    }),
    row.getByRole('button', { name }).click(),
  ])
  expect(defects.ok()).toBeTruthy()
  await defects.finished()
  await expect(page).toHaveURL(new RegExp('/runs/' + run.id + '$'))
  await expect(page.getByText(run.steps[0].name).first()).toBeVisible()
})

test('切换深浅主题后通过率曲线仍有数据', async ({ mockedPage: page }) => {
  await page.setViewportSize({ width: 1440, height: 960 })
  await page.route('**/api/v1/statistics/pass-rate-trend**', route => {
    const points = Array.from({ length: 30 }, (_, i) => ({
      date: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10),
      total: 10, passed: 6, rate: 60,
    }))
    return route.fulfill({ json: points.reverse() })
  })
  await loginAsAdmin(page)
  const canvas = page.locator('[data-dashboard-chart="pass_rate_trend"] canvas')
  // 只采样绘图区中央，排除蓝色图例、刻度和灰色柱形。
  const curvePixels = () => canvas.evaluate((node: HTMLCanvasElement) => {
    const { width, height } = node
    const pixels = node.getContext('2d')!.getImageData(width / 4, height / 3, width / 2, height / 3).data
    let count = 0
    for (let i = 0; i < pixels.length; i += 4) {
      if (pixels[i + 3] > 100 && pixels[i + 2] - pixels[i] > 55) count++
    }
    return count
  })
  await expect.poll(curvePixels).toBeGreaterThan(80)
  for (const mode of ['dark', 'light']) {
    await page.locator('.header-right .icon-btn').click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', mode)
    await expect.poll(curvePixels).toBeGreaterThan(80)
  }
})
