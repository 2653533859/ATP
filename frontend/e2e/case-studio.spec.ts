import type { Page } from '@playwright/test'
import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

function createCaseButton(page: Page, android: boolean) {
  return android
    ? page.getByRole('button', { name: /立即新建第一个用例|Create first case/i })
    : page.locator('.view-heading .ant-btn-primary')
}

test.beforeEach(async ({ mockedPage: page }) => {
  for (const resource of ['devices**', 'apks**', 'mobile-special/**', 'projects/1/web-**', 'projects/1/android-agent/**', 'projects/1/datasets', 'device-groups**']) {
    await page.route('**/api/v1/' + resource, route => route.fulfill({ json: [] }))
  }
  await page.route('**/api/v1/web-recordings/workers', route =>
    route.fulfill({ json: { mode: 'worker', ready: true, workers: [], registered_count: 1, available_count: 1 } }))
  await loginAsAdmin(page)
})

for (const kind of ['web', 'android'] as const) {
  test(kind + ' 分栏编排可复制、重排、切换视图并定位空断言', async ({ mockedPage: page }) => {
    await page.goto(kind === 'web' ? '/ui-workbench' : '/mobile-special/workbench')
    await createCaseButton(page, kind === 'android').click()
    await expect(page).toHaveURL(/project_id=1/)
    const editor = page.locator('.studio-form')
    await editor.locator('.case-identity input').first().fill('提交订单后返回订单列表')
    await editor.locator('.start-actions button').last().click()
    await editor.locator('.add-assert-text-btn').click()
    const rows = editor.locator('.outline-row')
    await expect(rows).toHaveCount(2)
    await editor.locator('.move-actions button').first().click()
    await expect(rows.first()).toHaveClass(/current/)
    await editor.locator('.move-actions button').last().click()
    await expect(rows).toHaveCount(3)
    await expect(rows.nth(1)).toHaveClass(/current/)
    await editor.locator('.layout-switch').click()
    await expect(editor.locator('.step-workspace .step-card')).toHaveCount(3)
    await editor.locator('.layout-switch').click()
    await rows.last().locator('button').click()
    await page.locator('.studio-footer .ant-btn-primary').click()
    await expect(rows.first()).toHaveClass(/current/)
    await expect(editor.locator('.properties .ant-card-body input').first()).toBeFocused()
    await page.getByTestId('studio-expand').click()
    await expect(page.locator('.ant-drawer-content-wrapper:visible').first()).toHaveCSS('width', page.viewportSize()!.width + 'px')
    await page.setViewportSize({ width: 375, height: 812 })
    await expect.poll(() => editor.evaluate(el => el.scrollWidth)).toBeLessThanOrEqual(375)
    await expect(rows).toHaveCount(3)
  })
}

test('Web 保存并运行仅为新用例打开环境确认框', async ({ mockedPage: page }) => {
  let saved: Record<string, unknown> | null = null
  const created = { ...data.cases[0], id: 722, name: '回归首页', case_type: 'web' }
  await page.route('**/api/v1/cases?**', route => route.fulfill({ json: saved ? [created] : [] }))
  await page.route('**/api/v1/cases', route => {
    saved = route.request().postDataJSON()
    return route.fulfill({ json: created })
  })
  await page.goto('/ui-workbench')
  await page.locator('.view-heading .ant-btn-primary').click()
  await page.locator('.case-identity input').first().fill(created.name)
  await page.locator('.start-actions button').last().click()
  await page.locator('.properties .ant-card-body input').first().fill('/home')
  await page.getByTestId('studio-save-run').click()
  await expect(page.getByRole('dialog', { name: /选择执行环境|Select execution environment/i })).toBeVisible()
  expect(saved).toMatchObject({ name: created.name, config: { steps: [{ action: 'goto', params: { url: '/home' } }] } })
  await expect(page.locator('.case-row[aria-pressed=true]')).toContainText(created.name)
})

test('Android 工作台释放编辑租约后预检，失败时不启动运行', async ({ mockedPage: page }) => {
  const device = { id: 5, name: 'Pixel 8', serial: 'test-5554', model: 'Pixel 8', os_type: 'android', status: 'online' }
  const created = { ...data.cases[0], id: 722, case_type: 'android', step_count: 1, config: { steps: [{ action: 'click' }] } }
  const events: string[] = []
  await page.route('**/api/v1/devices', route => route.fulfill({ json: [device] }))
  await page.route('**/api/v1/devices/5/lease', route => {
    events.push(route.request().method())
    return route.fulfill({ json: { device_id: 5, lease_token: 'test-lease' } })
  })
  await page.route('**/api/v1/cases?**', route => route.fulfill({ json: events.includes('saved') ? [created] : [] }))
  await page.route('**/api/v1/cases', route => {
    events.push('saved')
    return route.fulfill({ json: created })
  })
  await page.route('**/api/v1/cases/722', route => route.fulfill({ json: created }))
  await page.route('**/api/v1/cases/722/precheck', route => {
    events.push('precheck')
    return route.fulfill({ json: { ok: false, items: [{ status: 'FAIL', code: 'E2E', message: '测试设备未就绪' }] } })
  })
  await page.route('**/api/v1/cases/722/run', route => {
    events.push('run')
    return route.abort()
  })
  await page.goto('/mobile-special/workbench')
  await createCaseButton(page, true).click()
  await page.locator('.case-identity input').first().fill('登录校验')
  await page.locator('.start-actions button').last().click()
  await page.locator('.properties .ant-card-body input').first().fill('登录')
  await page.locator('.studio-note button').click()
  await page.getByTestId('studio-save-run').click()
  await expect(page.getByText(/E2E: 测试设备未就绪/)).toBeVisible()
  expect(events).toEqual(['POST', 'saved', 'DELETE', 'precheck'])
})

test('无设备时暂存 Android 步骤，从工作台恢复名称和断言', async ({ mockedPage: page }) => {
  let draft: Record<string, unknown> | null = null
  await page.route('**/api/v1/recording-records', route => {
    draft = { ...route.request().postDataJSON(), id: 92, steps_count: 2 }
    return route.fulfill({ json: draft })
  })
  await page.route('**/api/v1/recording-records?**', route => route.fulfill({ json: draft ? [draft] : [] }))
  await page.goto('/mobile-special/workbench')
  await createCaseButton(page, true).click()
  const name = page.locator('.case-identity input').first()
  await name.fill('订单状态确认')
  await page.locator('.start-actions button').last().click()
  await page.locator('.add-assert-text-btn').click()
  await page.locator('.properties .ant-card-body input').first().fill('支付成功')
  await expect(page.getByTestId('studio-save-run')).toHaveCount(0)
  await page.getByRole('button', { name: /暂存步骤并退出|Save steps & exit/ }).click()
  await page.locator('.draft-row button').click()
  await expect(name).toHaveValue('订单状态确认')
  await page.locator('.outline-row button').last().click()
  await expect(page.locator('.properties .ant-card-body input').first()).toHaveValue('支付成功')
})

for (const kind of ['web', 'android'] as const) {
  test(kind + ' 批量复制和删除可撤销重做，刷新后可恢复', async ({ mockedPage: page }) => {
    page.on('dialog', dialog => dialog.accept())
    await page.goto(kind === 'web' ? '/ui-workbench' : '/mobile-special/workbench')
    const create = createCaseButton(page, kind === 'android')
    await create.click()
    const name = page.locator('.case-identity input').first()
    await name.fill('刷新恢复')
    await page.locator('.start-actions button').last().click()
    await page.locator('.add-assert-text-btn').click()
    const rows = page.locator('.outline-row')
    await page.getByTestId('step-multi').click()
    await page.locator('.history-bar input[type=checkbox]').check()
    await page.getByTestId('batch-copy').click()
    await expect(rows).toHaveCount(4)
    await page.getByTestId('batch-delete').click()
    await expect(rows).toHaveCount(2)
    await page.getByTestId('step-undo').click()
    await expect(rows).toHaveCount(4)
    await page.getByTestId('step-redo').click()
    await expect(rows).toHaveCount(2)
    await expect(page.getByTestId('draft-status')).toContainText(/当前标签页|this tab/i)
    await page.reload()
    await create.click()
    await page.getByTestId('recover-editor').click()
    await expect(name).toHaveValue('刷新恢复')
    await expect(rows).toHaveCount(2)
  })
}

test('Web 试跑复用浏览器，失败选中对应步骤并释放会话', async ({ mockedPage: page }) => {
  const events: string[] = []
  const start_url = 'https://example.com/order'
  await page.route('**/api/v1/web-recordings', route => {
    events.push(route.request().postDataJSON().start_url)
    return route.fulfill({ json: { id: 'trial-test', status: 'recording', start_url, steps: [] } })
  })
  await page.route('**/api/v1/web-recordings/trial-test/interact', route => {
    const request = route.request().postDataJSON()
    events.push(request.action, request.params.action)
    return route.fulfill({ status: 400, json: { detail: '未找到订单' } })
  })
  await page.route('**/api/v1/web-recordings/trial-test', route => {
    events.push(route.request().method())
    return route.fulfill({ status: 204 })
  })
  await page.goto('/ui-workbench')
  await page.locator('.view-heading .ant-btn-primary').click()
  await page.locator('.start-actions button').last().click()
  const field = page.locator('.properties .ant-card-body input').first()
  await field.fill(start_url)
  await page.locator('.add-assert-text-btn').click()
  await field.fill('订单已提交')
  const rows = page.locator('.outline-row')
  await rows.first().locator('button').click()
  await page.getByTestId('web-trial-from').click()
  await expect(rows.first().locator('.trial-indicator.passed')).toBeVisible()
  await expect(rows.last()).toHaveClass(/current/)
  await expect(rows.last().locator('.trial-indicator.failed')).toBeVisible()
  await expect(field).toHaveValue('订单已提交')
  await expect.poll(() => events).toEqual([start_url, 'trial_step', 'assert_text', 'DELETE'])
  await expect(rows).toHaveCount(2)
})

test('只读项目的 App 与 Web 工作台都禁止新建用例', async ({ mockedPage: page }) => {
  await page.route('**/api/v1/auth/me', route => route.fulfill({ json: { ...data.adminUser, role: 'engineer' } }))
  await page.route('**/api/v1/projects', route => route.fulfill({ json: [{ ...data.projects[0], current_user_role: 'viewer' }] }))
  for (const path of ['/ui-workbench', '/mobile-special/workbench']) {
    await page.goto(path)
    await expect(page).toHaveURL(/project_id=1/)
    if (path === '/ui-workbench') {
      // 模块尚未加载时新建按钮也会禁用，等权限和项目数据就绪后再判断。
      await expect(page.locator('.readonly-alert')).toBeVisible()
      await expect(page.locator('.module-rail').getByText(data.modules[0].name, { exact: true })).toBeVisible()
      await expect(page.locator('.view-heading .ant-btn-loading')).toHaveCount(0)
    }
    await expect(createCaseButton(page, path === '/mobile-special/workbench')).toBeDisabled()
    await expect(page.locator('.studio-form')).toHaveCount(0)
  }
})

test('窄屏录制时添加断言，列表跟随新步骤并导入抽屉', async ({ mockedPage: page }) => {
  const start_url = 'https://example.com/order'
  const steps = Array.from({ length: 12 }, (_, index) => ({ action: 'click', name: '操作 ' + index, params: { selector: '#item' } }))
  const live = { id: 'live', status: 'recording', start_url, steps, recorder_mode: 'desktop_local' }
  await page.route('**/api/v1/web-recordings', route => route.fulfill({ json: live }))
  await page.route('**/api/v1/web-recordings/live', route => route.fulfill({ json: live }))
  await page.route('**/api/v1/web-recordings/live/interact', route => {
    const request = route.request().postDataJSON()
    expect(request).toMatchObject({ action: 'insert_assertion', params: { kind: 'assert_text', value: '已提交' } })
    const step = { action: 'assert_text', name: '断言文本 已提交', params: { text: '已提交' } }
    return route.fulfill({ json: { ok: true, snapshot: { ...live, steps: [...steps, step] } } })
  })
  await page.route('**/api/v1/web-recordings/live/stop', route => route.fulfill({
    json: { ...live, status: 'stopped', steps: [...steps, { action: 'assert_text', name: '断言文本 已提交', params: { text: '已提交' } }] },
  }))
  await page.goto('/ui-workbench')
  await page.locator('.view-heading .ant-btn-primary').click()
  await page.locator('.drawer-core-panel input[placeholder="https://example.com/login"]').fill(start_url)
  await page.locator('.studio-form .start-actions .ant-btn-primary').click()
  await page.locator('.web-recorder-modal .recorder-actions .ant-btn-primary').click()
  await page.setViewportSize({ width: 375, height: 812 })
  await page.locator('.insert-check input.ant-input').fill('已提交')
  await page.getByTestId('insert-recording-check').click()
  await expect(page.locator('.recorded-step-row').last()).toContainText('已提交')
  await expect.poll(() => page.locator('.cloud-steps-list').evaluate(el => el.scrollHeight - el.clientHeight - el.scrollTop)).toBeLessThan(2)
  await expect.poll(() => page.locator('.cloud-recorder-layout').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
  await page.locator('.web-recorder-modal .recorder-actions .ant-btn-dangerous').click()
  await page.locator('.web-recorder-modal .recorder-actions').getByRole('button', { name: /导入步骤|Import steps/i }).click()
  await expect(page.locator('.outline-row')).toHaveCount(13)
  await expect(page.locator('.outline-row').last()).toContainText('已提交')
})

test('App 工作台等待默认项目加载再允许切换页签', async ({ mockedPage: page }) => {
  let loaded!: () => void
  const ready = new Promise<void>(resolve => { loaded = resolve })
  await page.route('**/api/v1/projects', async route => {
    await ready
    await route.fulfill({ json: data.projects })
  })
  await page.goto('/mobile-special/workbench?project_id=1')
  const agent = page.getByRole('button', { name: /AI 探索|AI exploration/i })
  try {
    await expect(agent).toBeDisabled()
  } finally {
    loaded()
  }
  await agent.click()
  await expect(page).toHaveURL(/project_id=1/)
  await expect(page.getByTestId('android-agent-panel')).toBeVisible()
})

test('Web 试跑释放失败后保留结束按钮，重试成功才允许重新录制', async ({ mockedPage: page }) => {
  let attempts = 0
  const start_url = 'https://example.com/order'
  await page.route('**/api/v1/web-recordings', route => {
    expect(route.request().postDataJSON()).toMatchObject({ trial_only: true, auto_assert: false })
    return route.fulfill({ json: { id: 'trial-release', status: 'recording', start_url, steps: [] } })
  })
  await page.route('**/api/v1/web-recordings/trial-release', route => {
    attempts++
    return attempts === 1 ? route.fulfill({ status: 503, json: { detail: 'offline' } }) : route.fulfill({ status: 204 })
  })
  await page.goto('/ui-workbench')
  await page.locator('.view-heading .ant-btn-primary').click()
  await page.locator('.start-actions button').last().click()
  await page.locator('.properties .ant-card-body input').first().fill(start_url)
  await page.getByTestId('web-trial').click()
  const end = page.getByTestId('end-debug')
  await end.click()
  await expect(page.locator('.trial-feedback .trial-error')).toBeVisible()
  await expect(end).toBeVisible()
  await end.click()
  await expect(end).toHaveCount(0)
  expect(attempts).toBe(2)
  await expect(page.locator('.resume-record-btn')).toBeEnabled()
})

test('Web 试跑时退出页面会主动释放浏览器', async ({ mockedPage: page }) => {
  const start_url = 'https://example.com/order'
  const releases: string[] = []
  await page.route('**/api/v1/web-recordings', route => route.fulfill({
    json: { id: 'trial-exit', status: 'recording', start_url, steps: [] },
  }))
  await page.route('**/api/v1/web-recordings/trial-exit', route => {
    releases.push(route.request().method())
    return route.fulfill({ status: 204 })
  })
  await page.goto('/ui-workbench')
  await page.locator('.view-heading .ant-btn-primary').click()
  await page.locator('.start-actions button').last().click()
  await page.locator('.properties .ant-card-body input').first().fill(start_url)
  await page.getByTestId('web-trial').click()
  await expect(page.getByTestId('end-debug')).toBeVisible()
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')))
  await expect.poll(() => releases).toEqual(['DELETE'])
  await expect(page.getByTestId('end-debug')).toHaveCount(0)
})
