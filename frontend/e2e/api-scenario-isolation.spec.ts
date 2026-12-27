import { test, expect, loginAsAdmin } from './fixtures/mock-api'

test('运行 A 首步等待时切换到 B，只执行并记录 A，编辑器保持选中 B', async ({ mockedPage: page }) => {
  const scenarios = [1, 2].map(id => ({
    id, project_id: 1, name: '场景 ' + id, scenario_code: 'SCN-000' + id,
    version: 7, step_count: 2, env_id: 500 + id,
    steps: [
      { uid: 'first', name: '读取', method: 'GET', url: '/check' + id,
        extractions: [{ variable: 'order', type: 'jsonpath', expression: '$.id' }] },
      { uid: 'second', name: '提交', method: 'POST', url: '/write' + id + '/{{order}}' },
    ],
  }))
  const requests: Array<{ env_id: number; url: string; method: string }> = []
  const records: Array<{ id: string; status: string; version: number }> = []
  let release!: () => void
  const wait = new Promise<void>(resolve => { release = resolve })
  for (const path of ['projects/1/api-schema-assets', 'projects/1/api-contract-assets']) {
    await page.route('**/api/v1/' + path, route => route.fulfill({ json: [] }))
  }
  await page.route('**/api/v1/environments**', route => {
    const url = new URL(route.request().url())
    const env = url.pathname.match(/environments\/(\d+)\/variables/)
    const json = env ? [{ key: 'base_url', value: 'https://env' + env[1] + '.example.com' }]
      : scenarios.map(s => ({ id: s.env_id, name: '环境 ' + s.id, project_id: 1 }))
    return route.fulfill({ json })
  })
  await page.route('**/api/v1/api-scenarios**', route => {
    const request = route.request()
    const run = request.url().match(/api-scenarios\/(\d+)\/record-run/)
    if (run) {
      const { status, version } = request.postDataJSON()
      records.push({ id: run[1], status, version })
      return route.fulfill({ json: scenarios[0] })
    }
    return route.fulfill({ json: scenarios })
  })
  await page.route('**/api/v1/projects/1/api-request-preview', async route => {
    const { method, url, env_id } = route.request().postDataJSON()
    requests.push({ method, url, env_id })
    if (requests.length === 1) await wait
    await route.fulfill({ json: { status_code: 200, body: '{"id":42}', headers: {}, duration_ms: 5 } })
  })
  await loginAsAdmin(page)
  await page.goto('/api-workbench?project_id=1')
  await expect(page.locator('.request-list-item').first()).toBeVisible()
  await page.locator('[data-test="mode-automation"]').click()
  await page.locator('[data-test="toggle-collections-pane"]').click()
  const saved = page.locator('.scenario-saved-item')
  await saved.filter({ hasText: '场景 1' }).click()
  const header = page.locator('.scenario-header')
  await expect(header.locator('.scenario-name-input')).toHaveValue('场景 1')
  await header.getByRole('button', { name: /运行场景|Run scenario/ }).click()
  try {
    await expect.poll(() => requests.length).toBe(1)
    await saved.filter({ hasText: '场景 2' }).click()
    await expect(header.locator('.scenario-name-input')).toHaveValue('场景 2')
  } finally {
    release()
  }
  await expect.poll(() => records).toEqual([{ id: '1', status: 'passed', version: 7 }])
  expect(requests).toEqual([
    { method: 'GET', url: 'https://env501.example.com/check1', env_id: 501 },
    { method: 'POST', url: 'https://env501.example.com/write1/42', env_id: 501 },
  ])
  await expect(saved.filter({ hasText: '场景 2' })).toHaveClass(/is-selected/)
  await expect(header.locator('.scenario-name-input')).toHaveValue('场景 2')
})
