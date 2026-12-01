import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

test('Web 工作台按目录查运行记录并使用选择的环境执行', async ({ mockedPage: page }) => {
  const webCase = { ...data.cases[0], name: 'Web 登录检查', case_type: 'web' }
  const completed = { ...data.completedRun, case_type: 'web', case_name: webCase.name }
  let historyParams: URLSearchParams | undefined
  await page.route('**/api/v1/client/info', (route) =>
    route.fulfill({ json: { is_client: false, mode: 'server' } }),
  )
  await page.route('**/api/v1/users/me/settings', (route) => route.fulfill({ json: [] }))
  await page.route('**/api/v1/remote-toolbox/overview', (route) =>
    route.fulfill({ json: { status: 'ok', checked_at: '', checks: [] } }),
  )
  await page.route('**/api/v1/defects?**', (route) =>
    route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 20 } }),
  )
  await page.route('**/api/v1/cases?**', (route) => route.fulfill({ json: [webCase] }))
  await page.route('**/api/v1/cases/100', (route) => route.fulfill({ json: {
    ...webCase,
    config: { steps: [{ action: 'goto', name: '打开登录页', params: { url: '{{BASE_URL}}' } }] },
  } }))
  await page.route('**/api/v1/runs?**', (route) => {
    historyParams = new URL(route.request().url()).searchParams
    return route.fulfill({ json: { items: [completed], total: 1, page: 1, page_size: 100 } })
  })
  await page.route(/\/api\/v1\/(?:projects\/1\/web-(?:elements|page-objects|visual-baselines)|recording-records)(?:\?|$)/, (route) =>
    route.fulfill({ json: [] }),
  )
  await page.route('**/api/v1/web-recordings/workers', (route) =>
    route.fulfill({ json: { mode: 'worker', ready: true, workers: [], registered_count: 1, available_count: 1 } }),
  )
  await page.route('**/api/v1/cases/100/run', (route) =>
    route.fulfill({ status: 202, json: { ...data.triggeredRun, case_type: 'web' } }),
  )
  await page.route('**/api/v1/runs/9001', (route) =>
    route.fulfill({ json: { ...completed, id: 9001, project_id: 1 } }),
  )
  await page.route('**/api/v1/runs/9001/**', (route) => route.fulfill({ json: [] }))

  await loginAsAdmin(page)
  await page.goto('/ui-workbench?project_id=1&module_id=10')
  await expect(page.getByRole('heading', { name: webCase.name })).toBeVisible()
  await expect.poll(() => historyParams?.get('case_type')).toBe('web')
  expect(historyParams?.get('module_id')).toBe('10')

  await page.getByRole('button', { name: /立即执行|Run now/i }).click()
  const dialog = page.getByRole('dialog', { name: /选择执行环境|Select execution environment/i })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('combobox').click()
  await page.locator('.ant-select-dropdown:visible').getByText('E2E 环境', { exact: true }).click()
  const runRequest = page.waitForRequest('**/api/v1/cases/100/run')
  await dialog.getByRole('button', { name: /立即执行|Run now/i }).click()

  expect((await runRequest).postDataJSON()).toEqual({ env_id: 501 })
  await expect(page).toHaveURL(/\/runs\/9001\?project_id=1$/)
})
