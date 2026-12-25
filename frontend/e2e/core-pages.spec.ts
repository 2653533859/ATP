import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

test('用例列表可收起模块树、切换分类和展开筛选', async ({ mockedPage: page }) => {
  await loginAsAdmin(page)
  await page.goto('/cases')
  await expect(page.locator('.case-link-title').first()).toHaveText(data.cases[0].name)
  const toggle = page.locator('[data-test="toggle-module-tree"]')
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  await toggle.click()
  await expect(page.locator('.side-panel')).toBeHidden()
  await page.locator('.pill-api').click()
  await expect(page.locator('.api-sub-category-pills')).toBeVisible()
  await page.locator('.adv-filter-btn').click()
  await expect(page.locator('.filter-advanced-inline')).toBeVisible()
  await page.setViewportSize({ width: 375, height: 812 })
  const navigation = page.locator('.collapse-btn')
  await expect(navigation).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('.app-sider')).not.toBeInViewport()
  await expect(toggle).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.setViewportSize({ width: 1440, height: 940 })
  await expect(navigation).toHaveAttribute('aria-expanded', 'true')
})

test('执行记录可按名称筛选，勾选后提供批量导出', async ({ mockedPage: page }) => {
  const items = ['登录鉴权', '库存校验'].map((case_name, index) =>
    ({ ...data.completedRun, case_name, id: 9000 + index, status: index ? 'failed' : 'passed' }))
  await page.route('**/api/v1/runs?**', route => route.fulfill({ json: { items, total: 2 } }))
  await loginAsAdmin(page)
  await page.goto('/runs')
  await expect(page.locator('.records-table .record-state')).toHaveCount(2)
  await page.locator('.run-search input').fill('库存')
  const rows = page.locator('.records-table .ant-table-row')
  await expect(rows).toHaveCount(1)
  await expect(rows.locator('.record-state')).toHaveAttribute('data-status', 'failed')
  await rows.getByRole('checkbox').check()
  await expect(page.locator('.view-heading .ant-btn-primary')).toBeVisible()
})

test('测试报告在主题切换后保留趋势和同一用例的对比入口', async ({ mockedPage: page }) => {
  const recent_runs = [9001, 9000].map(id => ({ ...data.completedRun, id, case_type: 'api', case_name: data.cases[0].name }))
  await page.route('**/api/v1/reports/overview**', route => route.fulfill({ json: {
    quality_score: 93.2, recent_runs, total_runs: 2, passed_runs: 2,
    trend: data.passRateTrend.map(point => ({ ...point, pass_rate: point.rate * 100 })),
  } }))
  await loginAsAdmin(page)
  await page.goto('/reports')
  await expect(page.locator('.metric-strip')).toContainText('93.2')
  await expect(page.locator('.compare-controls button')).toBeEnabled()
  await page.locator('.header-right .icon-btn').click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  // data-theme 在视图过渡开始时更新。等过渡完成再调整窗口，避免中途打断 WebKit 的渲染。
  await page.waitForFunction(() =>
    !CSS.supports('selector(:active-view-transition)') || !document.documentElement.matches(':active-view-transition'),
  )
  await page.setViewportSize({ width: 375, height: 812 })
  await expect(page.locator('.trend-chart canvas')).toBeVisible()
  await expect(page.locator('.run-link')).toHaveCount(2)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('窄屏 API 工作台切换模式时保留请求草稿，可收起集合栏', async ({ mockedPage: page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await loginAsAdmin(page)
  for (const path of ['projects/1/api-schema-assets', 'projects/1/api-contract-assets', 'api-scenarios**']) {
    await page.route('**/api/v1/' + path, route => route.fulfill({ json: [] }))
  }
  await page.goto('/api-workbench')
  await expect(page.locator('.request-list-item').first()).toContainText(data.cases[0].name)
  await page.locator('[data-test="toggle-collections-pane"]').click()
  await expect(page.locator('.collections-pane')).toBeHidden()
  const url = page.locator('.request-console .url-input')
  await url.fill('/health')
  for (const mode of ['assets', 'automation', 'debug']) {
    const button = page.locator('[data-test="mode-' + mode + '"]')
    await button.click()
    await expect(button).toHaveAttribute('aria-pressed', 'true')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  }
  await expect(url).toHaveValue('/health')
  await expect(page.locator('.request-console .send-button')).toBeEnabled()
})
