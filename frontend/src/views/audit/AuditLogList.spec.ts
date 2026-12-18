import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import dayjs from 'dayjs'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AuditLogList from './AuditLogList.vue'

const { auditList, auditExport, messageError, messageSuccess } = vi.hoisted(() => ({
  auditList: vi.fn(),
  auditExport: vi.fn(),
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({ message: { error: messageError, success: messageSuccess } }))
vi.mock('@/api', () => ({ auditLogApi: { list: auditList, export: auditExport } }))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

function mountPage() {
  return mount(AuditLogList, {
    global: {
      stubs: {
        AButton: passthrough('AButton'),
        ACard: passthrough('ACard'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInputNumber: passthrough('AInputNumber'),
        ASelect: passthrough('ASelect'),
        ARangePicker: passthrough('ARangePicker'),
        ATable: passthrough('ATable'),
        APagination: passthrough('APagination'),
        ATag: passthrough('ATag'),
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  auditList.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 50 })
  auditExport.mockResolvedValue(new Blob(['id,action\n']))
})

describe('AuditLogList', () => {
  it('loads and forwards an ISO time window with the audit query', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.actionOptions).toEqual(
      expect.arrayContaining([
        { label: 'audit_log_cleanup', value: 'audit_log_cleanup' },
        { label: 'audit_log_export', value: 'audit_log_export' },
      ]),
    )

    vm.dateRange = [dayjs('2026-08-01T00:00:00Z'), dayjs('2026-08-02T00:00:00Z')]
    await vm.loadLogs(1, 100)

    expect(auditList).toHaveBeenLastCalledWith({
      project_id: undefined,
      user_id: undefined,
      action: undefined,
      created_from: '2026-08-01T00:00:00.000Z',
      created_to: '2026-08-02T00:00:00.000Z',
      page: 1,
      page_size: 100,
    })
  })

  it('clears the time window when filters are reset', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.dateRange = [dayjs(), dayjs()]
    vm.filter.action = 'login'
    vm.onReset()
    await flushPromises()

    expect(vm.dateRange).toBeNull()
    expect(vm.filter.action).toBeUndefined()
    expect(auditList).toHaveBeenLastCalledWith({
      project_id: undefined,
      user_id: undefined,
      action: undefined,
      created_from: undefined,
      created_to: undefined,
      page: 1,
      page_size: 50,
    })
  })

  it('exports the current filters with a bounded request', async () => {
    vi.useFakeTimers()
    try {
      const wrapper = mountPage()
      await flushPromises()
      const vm = wrapper.vm as any
      const createObjectURL = vi.fn(() => 'blob:audit')
      const revokeObjectURL = vi.fn()
      vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
      vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

      vm.filter.project_id = 7
      vm.filter.action = 'login'
      vm.dateRange = [dayjs('2026-08-01T00:00:00Z'), dayjs('2026-08-02T00:00:00Z')]
      await vm.exportLogs()

      expect(auditExport).toHaveBeenCalledWith({
        project_id: 7,
        user_id: undefined,
        action: 'login',
        created_from: '2026-08-01T00:00:00.000Z',
        created_to: '2026-08-02T00:00:00.000Z',
        limit: 5000,
      })
      expect(createObjectURL).toHaveBeenCalledOnce()
      expect(revokeObjectURL).not.toHaveBeenCalled()
      vi.advanceTimersByTime(1000)
      expect(revokeObjectURL).toHaveBeenCalledWith('blob:audit')
      expect(messageSuccess).toHaveBeenCalledWith('audit_logs.export_success')
    } finally {
      vi.useRealTimers()
    }
  })

  it('widens the username column and expands dense payload details on demand', async () => {
    const longUser = 'enterprise-platform-security-operator-alice@example.com'
    const densePayload = JSON.stringify({
      case_id: 42,
      changed_fields: ['name', 'priority', 'steps', 'assertions'],
      note: 'long audit detail payload for on-demand expansion verification',
    })
    auditList.mockResolvedValueOnce({
      items: [
        {
          id: 11,
          action: 'update',
          resource_type: 'case',
          resource_id: 42,
          user_id: 9,
          username: longUser,
          detail: densePayload,
          ip_address: '10.0.0.2',
          project_id: 1,
          created_at: '2026-08-01T10:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
    })

    const TableWithBodyCell = defineComponent({
      name: 'ATable',
      props: ['columns', 'dataSource'],
      setup(props, { slots }) {
        return () =>
          h(
            'div',
            (props.dataSource || []).map((record: Record<string, unknown>) =>
              h(
                'div',
                { class: 'test-row' },
                (props.columns || []).map((column: Record<string, unknown>) =>
                  slots.bodyCell?.({ column, record }),
                ),
              ),
            ),
          )
      },
    })

    const AButton = defineComponent({
      name: 'AButton',
      emits: ['click'],
      setup: (_props, { slots, attrs, emit }) => () =>
        h('button', { ...attrs, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
    })

    const wrapper = mount(AuditLogList, {
      global: {
        stubs: {
          AButton,
          ACard: passthrough('ACard'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          AInputNumber: passthrough('AInputNumber'),
          ASelect: passthrough('ASelect'),
          ARangePicker: passthrough('ARangePicker'),
          ATable: TableWithBodyCell,
          APagination: passthrough('APagination'),
          ATag: passthrough('ATag'),
        },
      },
    })
    await flushPromises()
    const vm = wrapper.vm as any

    const usernameCol = vm.columns.find((col: { key: string }) => col.key === 'username')
    expect(usernameCol.width).toBeGreaterThanOrEqual(180)
    expect(wrapper.text()).toContain(longUser)
    expect(wrapper.find('[data-test="audit-detail-expanded"]').exists()).toBe(false)

    await wrapper.find('[data-test="audit-detail-toggle"]').trigger('click')
    const expanded = wrapper.find('[data-test="audit-detail-expanded"]')
    expect(expanded.exists()).toBe(true)
    expect(expanded.text()).toContain('"case_id": 42')

    await wrapper.find('[data-test="audit-detail-toggle"]').trigger('click')
    expect(wrapper.find('[data-test="audit-detail-expanded"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('discards stale loadLogs responses and updates page only on success', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    // Failed page change leaves page unchanged
    auditList.mockRejectedValueOnce(new Error('timeout'))
    await vm.loadLogs(3, 50)
    expect(vm.page).toBe(1)
    expect(messageError).toHaveBeenCalledWith('timeout')

    // Stale slow response does not overwrite newer page response
    let resolveSlow!: (v: unknown) => void
    auditList.mockReturnValueOnce(new Promise((resolve) => { resolveSlow = resolve }))
    const slow = vm.loadLogs(2, 50)
    auditList.mockResolvedValueOnce({ items: [{ id: 99, action: 'login', resource_type: 'user', created_at: '2026-08-01T00:00:00Z' }], total: 1, page: 4, page_size: 50 })
    await vm.loadLogs(4, 50)
    expect(vm.page).toBe(4)
    expect(vm.logs[0].id).toBe(99)

    resolveSlow({ items: [{ id: 1, action: 'delete', resource_type: 'case', created_at: '2026-08-01T00:00:00Z' }], total: 10, page: 2, page_size: 50 })
    await slow
    expect(vm.page).toBe(4)
    expect(vm.logs[0].id).toBe(99)
    wrapper.unmount()
  })
})
