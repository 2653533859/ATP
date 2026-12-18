import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, h, nextTick, reactive, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { formatLocalDateTime } from '@/utils/dateTime'
import RunList from './RunList.vue'

const {
  messageError,
  messageSuccess,
  mockRole,
  mockRoute,
  modalConfirm,
  routerPush,
  runDelete,
  runExportRunsZip,
  runList,
} = vi.hoisted(() => ({
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  mockRole: { value: 'admin' },
  mockRoute: {
    path: '/runs',
    query: {} as Record<string, string | undefined>,
  },
  modalConfirm: vi.fn(),
  routerPush: vi.fn(),
  runDelete: vi.fn(),
  runExportRunsZip: vi.fn(),
  runList: vi.fn(),
}))

const reactiveRoute = reactive(mockRoute)
const authUser = reactive({ role: mockRole.value })

vi.mock('vue-router', () => ({
  useRoute: () => reactiveRoute,
  useRouter: () => ({ push: routerPush }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key, locale: ref('zh-CN') }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: authUser }),
}))
vi.mock('@/api', () => ({
  runApi: {
    list: runList,
    delete: runDelete,
    exportRunsZip: runExportRunsZip,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_p, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: ['disabled', 'loading', 'type', 'size'],
  emits: ['click'],
  setup: (props, { slots, emit, attrs }) => () =>
    h(
      'button',
      {
        ...attrs,
        disabled: props.disabled,
        onClick: () => emit('click'),
      },
      slots.default?.(),
    ),
})

const tooltipStub = defineComponent({
  name: 'ATooltip',
  props: ['title', 'trigger'],
  setup: (props, { slots }) => () =>
    h(
      'div',
      {
        class: 'tooltip-stub',
        'data-tooltip-title': props.title ?? '',
        'data-tooltip-trigger': Array.isArray(props.trigger) ? props.trigger.join(',') : (props.trigger ?? ''),
      },
      slots.default?.(),
    ),
})

const popoverStub = defineComponent({
  name: 'APopover',
  props: ['trigger', 'placement', 'overlayClassName'],
  setup: (_props, { slots }) => () =>
    h('div', { class: 'popover-stub' }, [
      slots.default?.(),
      h('div', { class: 'popover-content-stub' }, slots.content?.()),
    ]),
})

const dropdownStub = defineComponent({
  name: 'ADropdown',
  setup: (_p, { slots }) => () =>
    h('div', { class: 'dropdown-stub' }, [
      slots.default?.(),
      h('div', { class: 'dropdown-overlay-stub' }, slots.overlay?.()),
    ]),
})

const menuItemStub = defineComponent({
  name: 'AMenuItem',
  props: ['danger'],
  emits: ['click'],
  setup: (_p, { slots, emit, attrs }) => () =>
    h('button', { ...attrs, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
})

const inputStub = defineComponent({
  name: 'AInput',
  props: ['value', 'placeholder', 'allowClear'],
  emits: ['update:value', 'pressEnter'],
  setup: (props, { emit, attrs }) => () =>
    h('input', {
      ...attrs,
      value: props.value ?? '',
      onInput: (e: Event) => emit('update:value', (e.target as HTMLInputElement).value),
      onKeydown: (e: KeyboardEvent) => {
        if (e.key === 'Enter') emit('pressEnter')
      },
    }),
})

const tableStub = defineComponent({
  name: 'ATable',
  props: ['dataSource', 'columns', 'scroll', 'pagination'],
  setup(props, { slots }) {
    return () => {
      const actionCol = (props.columns || []).find((col: { key?: string; fixed?: string }) => col.key === 'action')
      return h(
        'div',
        {
          'data-test': 'run-table',
          'data-scroll-x': props.scroll?.x ? String(props.scroll.x) : '',
          'data-action-fixed': actionCol?.fixed ?? '',
        },
        (props.dataSource || []).map((record: Record<string, unknown>) =>
          h('div', { class: 'run-row', 'data-run-id': String(record.id) }, [
            slots.bodyCell?.({ column: { key: 'id' }, record }),
            slots.bodyCell?.({ column: { key: 'case_id' }, record }),
            slots.bodyCell?.({ column: { key: 'status' }, record }),
            slots.bodyCell?.({ column: { key: 'environment' }, record }),
            slots.bodyCell?.({ column: { key: 'duration_ms' }, record }),
            slots.bodyCell?.({ column: { key: 'error_message' }, record }),
            slots.bodyCell?.({ column: { key: 'created_at' }, record }),
            slots.bodyCell?.({ column: { key: 'action' }, record }),
          ]),
        ),
      )
    }
  },
})

const mountedWrappers: Array<VueWrapper<any>> = []
let resizeCallback: ((entries: Array<{ contentRect: { width: number } }>) => void) | null = null

class MockResizeObserver {
  constructor(cb: (entries: Array<{ contentRect: { width: number } }>) => void) {
    resizeCallback = cb
  }
  observe() {}
  disconnect() {}
}

function mountRunList() {
  const wrapper = mount(RunList, {
    global: {
      stubs: {
        AButton: buttonStub,
        ADropdown: dropdownStub,
        AInput: inputStub,
        AInputNumber: passthrough('AInputNumber'),
        AMenu: passthrough('AMenu'),
        AMenuItem: menuItemStub,
        APopover: popoverStub,
        ASelect: passthrough('ASelect'),
        ATable: tableStub,
        ATooltip: tooltipStub,
        MoreOutlined: true,
        ReloadOutlined: true,
      },
    },
  })
  mountedWrappers.push(wrapper)
  return wrapper
}

const longPrefix =
  '企业级多租户权限管理平台角色权限边界越权访问与接口状态码拦截自动化回归测试场景校验流程_'

const fourShapeRuns = [
  {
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
    result_summary: {},
  },
  {
    id: 9002,
    case_id: 102,
    case_name: '订单结算优惠券校验',
    case_code: 'API-102',
    project_id: 1,
    project_name: '新数字人管理后台',
    status: 'failed',
    environment: '日常灰度测试环境',
    duration_ms: 5400,
    error_message:
      'AssertionError: expected HTTP status 200 but received 502 Bad Gateway from upstream payment-settlement-service after 3 retries at step #4 assert_response_status',
    created_at: '2026-12-02T07:15:45Z',
    result_summary: {},
  },
  {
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
    result_summary: {},
  },
  {
    id: 9004,
    case_id: 104,
    case_name: `${longPrefix}401`,
    case_code: 'AUTH-401',
    project_id: 2,
    project_name: '数字武装',
    status: 'passed',
    environment: '日常灰度测试环境',
    duration_ms: 620,
    error_message: null,
    created_at: '2026-12-02T09:35:00Z',
    result_summary: {},
  },
  {
    id: 9005,
    case_id: 105,
    case_name: `${longPrefix}403`,
    case_code: 'AUTH-403',
    project_id: 2,
    project_name: '数字武装',
    status: 'failed',
    environment: '日常灰度测试环境',
    duration_ms: 710,
    error_message: 'permission denied',
    created_at: '2026-12-02T10:45:12Z',
    result_summary: {},
  },
]

afterEach(() => {
  while (mountedWrappers.length) {
    mountedWrappers.pop()?.unmount()
  }
  vi.unstubAllGlobals()
})

beforeEach(() => {
  vi.clearAllMocks()
  resizeCallback = null
  vi.stubGlobal('ResizeObserver', MockResizeObserver)
  authUser.role = 'admin'
  reactiveRoute.path = '/runs'
  reactiveRoute.query = {}
  runList.mockResolvedValue({ items: fourShapeRuns, total: fourShapeRuns.length })
  runDelete.mockResolvedValue({})
})

describe('RunList P1-02 layout & behavior', () => {
  it('renders passed, long error, missing name fallback, and preserves 401/403 suffixes with keyboard tooltip', async () => {
    const wrapper = mountRunList()
    await flushPromises()

    expect(runList).toHaveBeenCalledWith(expect.objectContaining({ project_id: undefined }))

    // Shape 1: passed run
    const row1 = wrapper.find('[data-run-id="9001"]')
    expect(row1.find('[data-test="run-case-name"]').text()).toBe('手机验证码登录流程鉴权校验')
    expect(row1.find('[data-test="run-case-sub"]').text()).toBe('新数字人管理后台 · API-101 · 用例 #101')

    // Shape 2: long error summary is single-line trigger + expandable popover body
    const row2 = wrapper.find('[data-run-id="9002"]')
    const errorBtn = row2.find('[data-test="run-error-trigger"]')
    expect(errorBtn.exists()).toBe(true)
    expect(errorBtn.attributes('title')).toContain('502 Bad Gateway')
    expect(row2.find('[data-test="run-error-full"]').text()).toBe(fourShapeRuns[1]!.error_message)

    // Shape 3: missing case_name falls back to #case_id
    const row3 = wrapper.find('[data-run-id="9003"]')
    expect(row3.find('[data-test="run-case-name"]').text()).toBe('#103')
    expect(row3.find('[data-test="run-case-sub"]').text()).toBe('数字武装')

    // Shape 4: same long prefix + different 401 / 403 suffixes preserved & keyboard focus full text
    const row401 = wrapper.find('[data-run-id="9004"]')
    const row403 = wrapper.find('[data-run-id="9005"]')
    const name401 = row401.find('[data-test="run-case-name"]')
    const name403 = row403.find('[data-test="run-case-name"]')

    expect(name401.text()).toContain('…')
    expect(name401.text().endsWith('401')).toBe(true)
    expect(name403.text().endsWith('403')).toBe(true)
    expect(name401.attributes('tabindex')).toBe('0')
    expect(name401.attributes('aria-label')).toBe(`${longPrefix}401`)

    const tooltip401 = row401.find('.tooltip-stub')
    expect(tooltip401.attributes('data-tooltip-title')).toBe(`${longPrefix}401`)
    expect(tooltip401.attributes('data-tooltip-trigger')).toBe('hover,focus')
  })

  it('omits repeated project_name in sub-line when route has project_id', async () => {
    reactiveRoute.query = { project_id: '1' }
    const wrapper = mountRunList()
    await flushPromises()

    expect(runList).toHaveBeenCalledWith(expect.objectContaining({ project_id: 1 }))

    const row1 = wrapper.find('[data-run-id="9001"]')
    expect(row1.find('[data-test="run-case-sub"]').text()).toBe('API-101 · 用例 #101')
    expect(row1.find('[data-test="run-case-sub"]').text()).not.toContain('新数字人管理后台')

    // Missing name + missing code in single-project mode hides redundant sub-line
    const row3 = wrapper.find('[data-run-id="9003"]')
    expect(row3.find('[data-test="run-case-name"]').text()).toBe('#103')
    expect(row3.find('[data-test="run-case-sub"]').exists()).toBe(false)
  })

  it('renders 2-line stacked date and time with full datetime tooltip and keyboard focus', async () => {
    const wrapper = mountRunList()
    await flushPromises()

    const expected = formatLocalDateTime('2026-12-02T06:05:30Z')
    const [expectedDate, expectedTime] = expected.split(' ')

    const row1 = wrapper.find('[data-run-id="9001"]')
    const timeCell = row1.find('[data-test="run-created-at"]')
    expect(timeCell.attributes('tabindex')).toBe('0')
    expect(timeCell.attributes('aria-label')).toBe(expected)
    expect(timeCell.find('.time-date').text()).toBe(expectedDate)
    expect(timeCell.find('.time-clock').text()).toBe(expectedTime)

    const timeTooltip = row1.findAll('.tooltip-stub').find((el) => el.attributes('data-tooltip-title') === expected)
    expect(timeTooltip).toBeDefined()
    expect(timeTooltip?.attributes('data-tooltip-trigger')).toBe('hover,focus')
  })

  it('keeps view detail inline, moves delete into More dropdown with confirm modal, and gates by status/role', async () => {
    const wrapper = mountRunList()
    await flushPromises()

    // Inline detail button
    const row1 = wrapper.find('[data-run-id="9001"]')
    await row1.find('[data-test="run-view-detail"]').trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/runs/9001')

    // Running run hides More delete dropdown
    const rowRunning = wrapper.find('[data-run-id="9003"]')
    expect(rowRunning.find('[data-test="run-more-btn"]').exists()).toBe(false)

    // Clicking delete in More dropdown opens danger confirmation modal
    await row1.find('[data-test="run-delete-menu-item"]').trigger('click')
    expect(modalConfirm).toHaveBeenCalledOnce()
    const confirmArg = modalConfirm.mock.calls[0]?.[0] as { okType?: string; onOk?: () => Promise<void> }
    expect(confirmArg.okType).toBe('danger')
    await confirmArg.onOk?.()
    expect(runDelete).toHaveBeenCalledWith(9001)
    expect(runList).toHaveBeenCalledTimes(2)

    // Viewer role hides More delete menu item on all rows while keeping copy action when case_code exists
    authUser.role = 'viewer'
    await flushPromises()
    expect(wrapper.find('[data-test="run-delete-menu-item"]').exists()).toBe(false)
    expect(rowRunning.find('[data-test="run-more-btn"]').exists()).toBe(false)
    expect(row1.find('[data-test="run-copy-case-code-menu-item"]').exists()).toBe(true)
  })

  it('toggles fixed right action column dynamically only on narrow desktop containers', async () => {
    const wrapper = mountRunList()
    await flushPromises()

    const table = () => wrapper.find('[data-test="run-table"]')
    expect(table().attributes('data-scroll-x')).toBe('940')
    expect(table().attributes('data-action-fixed')).toBe('')

    // Narrow desktop width (680 < 820 < 940) enables fixed right action column
    resizeCallback?.([{ contentRect: { width: 820 } }])
    await flushPromises()
    expect(table().attributes('data-action-fixed')).toBe('right')

    // Wide desktop width (>= 940) disables fixed right action column
    resizeCallback?.([{ contentRect: { width: 1120 } }])
    await flushPromises()
    expect(table().attributes('data-action-fixed')).toBe('')

    // Mobile width (<= 680) disables fixed right action column
    resizeCallback?.([{ contentRect: { width: 500 } }])
    await flushPromises()
    expect(table().attributes('data-action-fixed')).toBe('')
  })
})

describe('RunList P3-01 case code distinction (C01-C04)', () => {
  const p3Runs = [
    {
      id: 9101,
      case_id: 141,
      case_name: '数字人对话接口鉴权校验',
      case_code: 'PROJECT-CF89B78E6401-MODULE-API-0004',
      project_id: 1,
      project_name: '新数字人管理后台',
      status: 'passed',
      environment: '测试环境',
      duration_ms: 420,
      error_message: null,
      created_at: '2026-12-02T06:05:30Z',
      result_summary: {},
    },
    {
      id: 9102,
      case_id: 142,
      case_name: '数字人会话创建接口校验',
      case_code: 'PROJECT-CF89B78E6401-MODULE-API-0005',
      project_id: 1,
      project_name: '新数字人管理后台',
      status: 'failed',
      environment: '测试环境',
      duration_ms: 510,
      error_message: 'timeout',
      created_at: '2026-12-02T07:15:45Z',
      result_summary: {},
    },
    {
      id: 9103,
      case_id: 143,
      case_name: '自定义短编号用例',
      case_code: 'CUSTOM_AUTH_V2',
      project_id: 2,
      project_name: '数字武装',
      status: 'passed',
      environment: '灰度环境',
      duration_ms: 210,
      error_message: null,
      created_at: '2026-12-02T08:00:00Z',
      result_summary: {},
    },
    {
      id: 9104,
      case_id: 144,
      case_name: '自定义超长编号用例',
      case_code: 'LEGACY_CUSTOM_AUTH_ENDPOINT_CHECK_V2',
      project_id: 2,
      project_name: '数字武装',
      status: 'passed',
      environment: '灰度环境',
      duration_ms: 310,
      error_message: null,
      created_at: '2026-12-02T08:10:00Z',
      result_summary: {},
    },
    {
      id: 9105,
      case_id: 145,
      case_name: '缺编号用例',
      case_code: null,
      project_id: 2,
      project_name: '数字武装',
      status: 'passed',
      environment: '灰度环境',
      duration_ms: 190,
      error_message: null,
      created_at: '2026-12-02T08:20:00Z',
      result_summary: {},
    },
    {
      id: 9106,
      case_id: 146,
      case_name: null,
      case_code: 'PROJECT-CF89B78E6401-MODULE-API-0006',
      project_id: 3,
      project_name: null,
      status: 'passed',
      environment: '灰度环境',
      duration_ms: 230,
      error_message: null,
      created_at: '2026-12-02T08:30:00Z',
      result_summary: {},
    },
    {
      id: 9107,
      case_id: 147,
      case_name: null,
      case_code: null,
      project_id: 3,
      project_name: null,
      status: 'passed',
      environment: '灰度环境',
      duration_ms: 180,
      error_message: null,
      created_at: '2026-12-02T08:40:00Z',
      result_summary: {},
    },
  ]

  it('C01: splits project, short code preserving leading zeros, and case ID in all-projects mode', async () => {
    runList.mockResolvedValueOnce({ items: p3Runs.slice(0, 2), total: 2 })
    const wrapper = mountRunList()
    await flushPromises()

    const row1 = wrapper.find('[data-run-id="9101"]')
    const row2 = wrapper.find('[data-run-id="9102"]')

    expect(row1.find('[data-test="run-case-project"]').text()).toBe('新数字人管理后台')
    expect(row1.find('[data-test="run-case-code"]').text()).toBe('API-0004')
    expect(row1.find('[data-test="run-case-id"]').text()).toBe('用例 #141')
    expect(row1.find('[data-test="run-case-sub"]').text()).toBe('新数字人管理后台 · API-0004 · 用例 #141')

    expect(row2.find('[data-test="run-case-code"]').text()).toBe('API-0005')
    expect(row2.find('[data-test="run-case-id"]').text()).toBe('用例 #142')
  })

  it('C02: omits repeated project_name in single-project mode while keeping short code, 2-line time, and actions', async () => {
    reactiveRoute.query = { project_id: '1' }
    runList.mockResolvedValueOnce({ items: p3Runs.slice(0, 2), total: 2 })
    const wrapper = mountRunList()
    await flushPromises()

    const row1 = wrapper.find('[data-run-id="9101"]')
    expect(row1.find('[data-test="run-case-project"]').exists()).toBe(false)
    expect(row1.find('[data-test="run-case-sub"]').text()).toBe('API-0004 · 用例 #141')
    expect(row1.find('[data-test="run-created-at"] .time-date').text()).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    expect(row1.find('[data-test="run-created-at"] .time-clock').text()).toMatch(/^\d{2}:\d{2}:\d{2}$/)
    expect(row1.find('[data-test="run-view-detail"]').exists()).toBe(true)
    expect(row1.find('[data-test="run-more-btn"]').exists()).toBe(true)
  })

  it('C03: handles custom codes, missing code, missing case name, and missing project name without empty separators', async () => {
    runList.mockResolvedValueOnce({ items: p3Runs.slice(2), total: 5 })
    const wrapper = mountRunList()
    await flushPromises()

    // Short custom code kept verbatim
    const rowShortCustom = wrapper.find('[data-run-id="9103"]')
    expect(rowShortCustom.find('[data-test="run-case-code"]').text()).toBe('CUSTOM_AUTH_V2')
    expect(rowShortCustom.find('[data-test="run-case-sub"]').text()).toBe('数字武装 · CUSTOM_AUTH_V2 · 用例 #143')

    // Long custom code middle-truncated cleanly
    const rowLongCustom = wrapper.find('[data-run-id="9104"]')
    expect(rowLongCustom.find('[data-test="run-case-code"]').text()).toBe('LEGA…ECK_V2')
    expect(rowLongCustom.find('[data-test="run-case-sub"]').text()).toBe('数字武装 · LEGA…ECK_V2 · 用例 #144')

    // Missing code: no empty separator
    const rowNoCode = wrapper.find('[data-run-id="9105"]')
    expect(rowNoCode.find('[data-test="run-case-code"]').exists()).toBe(false)
    expect(rowNoCode.find('[data-test="run-case-sub"]').text()).toBe('数字武装 · 用例 #145')
    expect(rowNoCode.find('[data-test="run-copy-case-code-menu-item"]').exists()).toBe(false)

    // Missing case_name & missing project_name, with code: falls back to code on line 1, clean #146 in sub-line
    const rowNoNameNoProj = wrapper.find('[data-run-id="9106"]')
    expect(rowNoNameNoProj.find('[data-test="run-case-name"]').text()).toContain('0006')
    expect(rowNoNameNoProj.find('[data-test="run-case-sub"]').text()).toBe('用例 #146')

    // Missing case_name, code, and project_name: falls back to #case_id on line 1 and hides sub-line
    const rowAllMissing = wrapper.find('[data-run-id="9107"]')
    expect(rowAllMissing.find('[data-test="run-case-name"]').text()).toBe('#147')
    expect(rowAllMissing.find('[data-test="run-case-sub"]').exists()).toBe(false)
  })

  it('C04: exposes keyboard-focus tooltip with full code, copies exact original code (with execCommand fallback), and searches by full code', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })

    runList.mockResolvedValueOnce({ items: p3Runs.slice(0, 2), total: 2 })
    const wrapper = mountRunList()
    await flushPromises()

    const row1 = wrapper.find('[data-run-id="9101"]')
    const sub1 = row1.find('[data-test="run-case-sub"]')
    const expectedFullSub = '新数字人管理后台 · PROJECT-CF89B78E6401-MODULE-API-0004 · 用例 #141'
    expect(sub1.attributes('tabindex')).toBe('0')
    expect(sub1.attributes('aria-label')).toBe(expectedFullSub)

    const subTooltip = row1.findAll('.tooltip-stub').find((el) => el.attributes('data-tooltip-title') === expectedFullSub)
    expect(subTooltip).toBeDefined()
    expect(subTooltip?.attributes('data-tooltip-trigger')).toBe('hover,focus')

    // Copy full case code via navigator.clipboard
    await row1.find('[data-test="run-copy-case-code-menu-item"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('PROJECT-CF89B78E6401-MODULE-API-0004')
    expect(messageSuccess).toHaveBeenCalledWith('已复制完整编号：PROJECT-CF89B78E6401-MODULE-API-0004')

    // HTTP-safe execCommand fallback when clipboard API rejects
    writeText.mockRejectedValueOnce(new Error('not-https'))
    const execCommand = vi.fn().mockReturnValue(true)
    Object.defineProperty(document, 'execCommand', {
      configurable: true,
      value: execCommand,
    })
    await row1.find('[data-test="run-copy-case-code-menu-item"]').trigger('click')
    await flushPromises()
    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(messageSuccess).toHaveBeenCalledTimes(2)

    // Both clipboard API and execCommand unavailable -> error toast
    writeText.mockRejectedValueOnce(new Error('not-https'))
    execCommand.mockReturnValueOnce(false)
    await row1.find('[data-test="run-copy-case-code-menu-item"]').trigger('click')
    await flushPromises()
    expect(messageError).toHaveBeenCalledWith('common.action_failed')

    // Keyword search matches full original case_code even though UI displays short code
    const searchInput = wrapper.find('.run-search')
    await searchInput.setValue('CF89B78E6401-MODULE-API-0005')
    await flushPromises()
    expect(wrapper.find('[data-run-id="9101"]').exists()).toBe(false)
    expect(wrapper.find('[data-run-id="9102"]').exists()).toBe(true)
  })

  it('reacts to route.query.project_id switches after mount, resets page/selection, and discards stale responses', async () => {
    const wrapper = mountRunList()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.pagination.current = 2
    vm.selectedRunIds = [9001]

    let resolveProj1!: (value: unknown) => void
    let resolveProj2!: (value: unknown) => void
    runList.mockReset()
    runList
      .mockImplementationOnce(() => new Promise((resolve) => { resolveProj1 = resolve }))
      .mockImplementationOnce(() => new Promise((resolve) => { resolveProj2 = resolve }))

    reactiveRoute.query = { project_id: '1' }
    await nextTick()
    expect(vm.pagination.current).toBe(1)
    expect(vm.selectedRunIds).toEqual([])
    expect(runList).toHaveBeenLastCalledWith(expect.objectContaining({ project_id: 1, page: 1 }))

    reactiveRoute.query = { project_id: '2' }
    await nextTick()
    expect(vm.pagination.current).toBe(1)
    expect(vm.selectedRunIds).toEqual([])
    expect(runList).toHaveBeenLastCalledWith(expect.objectContaining({ project_id: 2, page: 1 }))

    const latestRun = { ...fourShapeRuns[0]!, id: 9202, case_id: 202, case_name: '项目2最新记录' }
    resolveProj2({ items: [latestRun], total: 1 })
    await flushPromises()

    // Stale response from project 1 arrives late and must be discarded
    resolveProj1({ items: [{ ...fourShapeRuns[0]!, id: 9201, case_name: '项目1过期记录' }], total: 9 })
    await flushPromises()

    expect(wrapper.text()).toContain('项目2最新记录')
    expect(wrapper.text()).not.toContain('项目1过期记录')
    expect(vm.pagination.total).toBe(1)
    expect(vm.loading).toBe(false)
  })

  it('falls back to run id or em-dash in caseDisplayName when case_id is missing, never #null or #undefined', async () => {
    runList.mockResolvedValueOnce({
      items: [
        {
          id: 9301,
          case_id: null,
          case_name: null,
          case_code: null,
          project_name: '数字武装',
          status: 'passed',
          environment: '测试环境',
          duration_ms: 120,
          error_message: null,
          created_at: '2026-12-02T08:00:00Z',
        },
        {
          id: null,
          case_id: '',
          case_name: '',
          case_code: '',
          project_name: '数字武装',
          status: 'passed',
          environment: '测试环境',
          duration_ms: 120,
          error_message: null,
          created_at: '2026-12-02T08:05:00Z',
        },
      ],
      total: 2,
    })

    const wrapper = mountRunList()
    await flushPromises()

    const names = wrapper.findAll('[data-test="run-case-name"]')
    expect(names).toHaveLength(2)
    expect(names[0]!.text()).toBe('#9301')
    expect(names[1]!.text()).toBe('—')
    expect(wrapper.text()).not.toContain('#null')
    expect(wrapper.text()).not.toContain('#undefined')
  })
})
