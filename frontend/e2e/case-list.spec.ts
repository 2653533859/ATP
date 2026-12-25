import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

test.describe('case list', () => {
  test('切换分类后批量删除只提交仍可见且已勾选的用例', async ({ mockedPage: page }) => {
    const web = { ...data.cases[0], id: 101, case_type: 'web', name: 'Web 订单' }
    const deleted: number[][] = []
    await page.route('**/api/v1/cases?**', route => route.fulfill({
      json: deleted.length ? data.cases : [...data.cases, web],
    }))
    await page.route('**/api/v1/cases/batch/delete', route => {
      deleted.push(route.request().postDataJSON().case_ids)
      return route.fulfill({ json: { requested: 1, processed: 1, skipped_ids: [] } })
    })
    await loginAsAdmin(page)
    await page.goto('/cases?project_id=1')
    const table = page.locator('.records-table')
    await expect(table.locator('.case-link-title')).toHaveCount(2)
    await table.locator('thead input[type=checkbox]').check()
    await expect(page.locator('.batch-bar-count')).toContainText('2')
    await page.locator('.pill-web').click()
    await expect(page.locator('.batch-bar-count')).toContainText('1')
    await page.locator('.batch-bar').getByRole('button', { name: '批量删除' }).click()
    expect(deleted).toEqual([])
    await page.getByRole('dialog').getByRole('button', { name: /删\s*除/ }).click()
    await expect.poll(() => deleted).toEqual([[101]])
    await expect(page.locator('.batch-bar')).toBeHidden()
  })

  test('从移动端模块新建 API 用例时使用通用模块，保留侧栏筛选', async ({ mockedPage }) => {
    for (const resource of ['datasets', 'api-schema-assets', 'api-contract-assets']) {
      await mockedPage.route('**/api/v1/projects/1/' + resource, route => route.fulfill({ json: [] }))
    }
    await mockedPage.route('**/api/v1/projects/1/modules', route => route.fulfill({ json: [
      { ...data.modules[0], id: 10, name: '移动端模块', module_type: 'app' },
      { ...data.modules[0], id: 11, name: '共享业务', module_type: 'general' },
    ] }))
    await loginAsAdmin(mockedPage)
    await mockedPage.goto('/cases?project_id=1&module_id=10')
    await expect(mockedPage.locator('.node-name', { hasText: '移动端模块' })).toBeVisible()
    await mockedPage.getByRole('button', { name: /新建用例/ }).first().hover()
    await mockedPage.getByRole('menuitem', { name: 'API', exact: true }).click()
    await expect(mockedPage.getByTestId('api-case-module-select')).toContainText('共享业务')
    await expect(mockedPage).toHaveURL(/module_id=10/)
  })

  test('进入 /cases 触发项目列表请求', async ({ mockedPage }) => {
    await loginAsAdmin(mockedPage)
    // 登录后的看板也会请求项目列表，只接受用例页发起的请求。
    const [projects] = await Promise.all([
      mockedPage.waitForResponse(
        response => new URL(mockedPage.url()).pathname === '/cases'
          && new URL(response.url()).pathname === '/api/v1/projects'
          && response.request().method() === 'GET',
        { timeout: 10_000 },
      ),
      mockedPage.goto('/cases'),
    ])
    expect(projects.ok()).toBeTruthy()
    await expect(mockedPage.getByRole('heading').filter({ hasText: /用例|Cases/ }).first()).toBeVisible({ timeout: 10_000 })
    await expect(mockedPage.locator('.records-table .case-link-title')).toHaveText(data.cases[0].name)
  })
})
