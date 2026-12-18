import { test, expect, loginAsAdmin } from './fixtures/mock-api'
import * as data from './fixtures/mock-data'

const LONG_CASE_PREFIX =
  '企业级多租户权限管理平台角色权限边界越权访问与接口状态码拦截自动化回归测试场景校验流程_'

const LONG_ERROR_TEXT =
  'AssertionError: expected HTTP status 200 but received 502 Bad Gateway from upstream payment-settlement-service after 3 retries at step #4 assert_response_status'

const mockedRuns = [
  {
    ...data.completedRun,
    id: 9001,
    case_id: 101,
    case_name: '手机验证码登录流程鉴权校验',
    case_code: 'API-101',
    project_id: 1,
    project_name: '新数字人管理后台',
    status: 'passed',
    environment: '生产镜像预发环境-集群节点A',
    duration_ms: 1840,
    error_message: null,
    created_at: '2026-12-02T06:05:30Z',
  },
  {
    ...data.completedRun,
    id: 9002,
    case_id: 102,
    case_name: '订单结算优惠券校验',
    case_code: 'API-102',
    project_id: 1,
    project_name: '新数字人管理后台',
    status: 'failed',
    environment: '日常灰度测试环境',
    duration_ms: 5400,
    error_message: LONG_ERROR_TEXT,
    created_at: '2026-12-02T07:15:45Z',
  },
  {
    ...data.completedRun,
    id: 9003,
    case_id: 103,
    case_name: null,
    case_code: null,
    project_id: 2,
    project_name: '数字武装',
    status: 'running',
    environment: null,
    duration_ms: null,
    error_message: null,
    created_at: '2026-12-02T08:25:10Z',
  },
  {
    ...data.completedRun,
    id: 9004,
    case_id: 104,
    case_name: `${LONG_CASE_PREFIX}401`,
    case_code: 'AUTH-401',
    project_id: 2,
    project_name: '数字武装',
    status: 'passed',
    environment: '日常灰度测试环境',
    duration_ms: 620,
    error_message: null,
    created_at: '2026-12-02T09:35:00Z',
  },
  {
    ...data.completedRun,
    id: 9005,
    case_id: 105,
    case_name: `${LONG_CASE_PREFIX}403`,
    case_code: 'AUTH-403',
    project_id: 2,
    project_name: '数字武装',
    status: 'failed',
    environment: '日常灰度测试环境',
    duration_ms: 710,
    error_message: 'permission denied',
    created_at: '2026-12-02T10:45:12Z',
  },
]

async function assertTimeAndActionBounds(page: import('@playwright/test').Page) {
  const result = await page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll('.records-table .ant-table-tbody > tr.ant-table-row'))
    return rows.map((row) => {
      const cells = Array.from(row.querySelectorAll('td'))
      const timeEl = row.querySelector('[data-test="run-created-at"]') as HTMLElement | null
      const dateEl = row.querySelector('.time-date') as HTMLElement | null
      const clockEl = row.querySelector('.time-clock') as HTMLElement | null
      const timeCell = timeEl?.closest('td') ?? cells[cells.length - 2] ?? null
      const actionCell = cells[cells.length - 1] ?? null
      if (!timeEl || !dateEl || !clockEl || !timeCell || !actionCell) {
        return { ok: false, reason: 'missing time or action cell' }
      }
      const timeRect = timeEl.getBoundingClientRect()
      const timeCellRect = timeCell.getBoundingClientRect()
      const actionCellRect = actionCell.getBoundingClientRect()
      return {
        ok:
          timeRect.right <= actionCellRect.left + 0.5 &&
          timeCellRect.right <= actionCellRect.left + 0.5 &&
          dateEl.scrollWidth <= dateEl.clientWidth + 1 &&
          clockEl.scrollWidth <= clockEl.clientWidth + 1 &&
          timeEl.scrollWidth <= timeEl.clientWidth + 1,
        timeRight: timeRect.right,
        timeCellRight: timeCellRect.right,
        actionLeft: actionCellRect.left,
        dateOverflow: dateEl.scrollWidth - dateEl.clientWidth,
        clockOverflow: clockEl.scrollWidth - clockEl.clientWidth,
      }
    })
  })
  expect(result.length).toBeGreaterThan(0)
  for (const rowCheck of result) {
    expect(rowCheck.ok, JSON.stringify(rowCheck)).toBe(true)
  }
}

test.describe('run list P1-02 layout', () => {
  test('1426x893 与 1366x768 基准下时间不裁切、名称保留后缀、侧栏切换与单项目副行正常', async ({ mockedPage: page }) => {
    await page.setViewportSize({ width: 1426, height: 893 })
    await page.route('**/api/v1/runs?**', (route) =>
      route.fulfill({ json: { items: mockedRuns, total: mockedRuns.length, page: 1, page_size: 20 } }),
    )

    await loginAsAdmin(page)
    await page.goto('/runs')

    const rows = page.locator('.records-table .ant-table-tbody > tr.ant-table-row')
    await expect(rows).toHaveCount(mockedRuns.length)

    // 基准窗口无横向滚动，时间完整显示且右边界不超过操作列左边界
    const baselineScroll = await page.evaluate(() => {
      const content = document.querySelector('.records-table .ant-table-content') as HTMLElement | null
      return content ? { scrollWidth: content.scrollWidth, clientWidth: content.clientWidth } : null
    })
    expect(baselineScroll).not.toBeNull()
    expect(baselineScroll!.scrollWidth).toBeLessThanOrEqual(baselineScroll!.clientWidth + 1)
    await assertTimeAndActionBounds(page)

    // 验证 4 种数据形态
    await expect(rows.nth(0).locator('[data-test="run-case-name"]')).toHaveText('手机验证码登录流程鉴权校验')
    await expect(rows.nth(0).locator('[data-test="run-case-sub"]')).toContainText('新数字人管理后台')
    await expect(rows.nth(0).locator('[data-test="run-case-sub"]')).toContainText('API-101')

    await rows.nth(1).locator('[data-test="run-error-trigger"]').click()
    await expect(page.locator('.run-error-popover [data-test="run-error-full"]')).toContainText('502 Bad Gateway')

    await expect(rows.nth(2).locator('[data-test="run-case-name"]')).toHaveText('#103')
    await expect(rows.nth(3).locator('[data-test="run-case-name"]')).toContainText('401')
    await expect(rows.nth(4).locator('[data-test="run-case-name"]')).toContainText('403')

    // 收起与展开侧栏后布局仍完整可读
    const collapseBtn = page.locator('.collapse-btn')
    await expect(collapseBtn).toHaveAttribute('aria-expanded', 'true')
    await collapseBtn.click()
    await expect(collapseBtn).toHaveAttribute('aria-expanded', 'false')
    await assertTimeAndActionBounds(page)
    await collapseBtn.click()
    await expect(collapseBtn).toHaveAttribute('aria-expanded', 'true')
    await assertTimeAndActionBounds(page)

    // 1366x768 窗口下时间与表格仍无裁切
    await page.setViewportSize({ width: 1366, height: 768 })
    await assertTimeAndActionBounds(page)

    // 单项目模式下省略重复项目名
    await page.goto('/runs?project_id=1')
    await expect(rows).toHaveCount(mockedRuns.length)
    await expect(rows.nth(0).locator('[data-test="run-case-sub"]')).toHaveText('API-101 · #101')
    await expect(rows.nth(0).locator('[data-test="run-case-sub"]')).not.toContainText('新数字人管理后台')
  })

  test('窄屏下可向右滚动读全时间列并通过更多菜单打开删除确认', async ({ mockedPage: page }) => {
    await page.setViewportSize({ width: 960, height: 768 })
    await page.route('**/api/v1/runs?**', (route) =>
      route.fulfill({ json: { items: mockedRuns, total: mockedRuns.length, page: 1, page_size: 20 } }),
    )

    await loginAsAdmin(page)
    await page.goto('/runs')

    const rows = page.locator('.records-table .ant-table-tbody > tr.ant-table-row')
    await expect(rows).toHaveCount(mockedRuns.length)

    // 滚动到最右侧后，时间列完整可见且不与右侧操作列重叠
    const scrollResult = await page.evaluate(() => {
      const content = document.querySelector('.records-table .ant-table-content') as HTMLElement | null
      if (!content) return null
      content.scrollLeft = content.scrollWidth - content.clientWidth
      return {
        scrollLeft: content.scrollLeft,
        scrollWidth: content.scrollWidth,
        clientWidth: content.clientWidth,
      }
    })
    expect(scrollResult).not.toBeNull()
    expect(scrollResult!.scrollWidth).toBeGreaterThan(scrollResult!.clientWidth)
    await assertTimeAndActionBounds(page)

    const firstRow = rows.first()
    await expect(firstRow.locator('[data-test="run-created-at"]')).toBeVisible()
    await expect(firstRow.locator('[data-test="run-view-detail"]')).toBeVisible()

    await firstRow.locator('[data-test="run-more-btn"]').click()
    await expect(page.locator('[data-test="run-delete-menu-item"]')).toBeVisible()
  })
})
