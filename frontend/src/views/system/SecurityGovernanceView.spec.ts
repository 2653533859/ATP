import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import SecurityGovernanceView from './SecurityGovernanceView.vue'

const {
  projectList,
  createApiKey,
  getApiKeyAuditReport,
  revokeApiKey,
  createDrSnapshot,
  performDrDrill,
  maskPii,
  messageError,
  messageInfo,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  projectList: vi.fn(),
  createApiKey: vi.fn(),
  getApiKeyAuditReport: vi.fn(),
  revokeApiKey: vi.fn(),
  createDrSnapshot: vi.fn(),
  performDrDrill: vi.fn(),
  maskPii: vi.fn(),
  messageError: vi.fn(),
  messageInfo: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning, info: messageInfo },
}))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  securityApi: {
    createApiKey,
    getApiKeyAuditReport,
    revokeApiKey,
    createDrSnapshot,
    performDrDrill,
    maskPii,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const stubs = {
  AAlert: passthrough('AAlert'),
  AButton: defineComponent({
    name: 'AButton',
    props: { disabled: Boolean },
    emits: ['click'],
    setup: (props, { slots, attrs, emit }) => () =>
      h('button', { ...attrs, disabled: props.disabled, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
  }),
  ACard: passthrough('ACard'),
  ACol: passthrough('ACol'),
  ADescriptions: passthrough('ADescriptions'),
  ADescriptionsItem: passthrough('ADescriptionsItem'),
  AEmpty: passthrough('AEmpty'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  AInput: passthrough('AInput'),
  AInputNumber: passthrough('AInputNumber'),
  AModal: passthrough('AModal'),
  APopconfirm: passthrough('APopconfirm'),
  ARow: passthrough('ARow'),
  ASelect: passthrough('ASelect'),
  ASpace: passthrough('ASpace'),
  ATable: passthrough('ATable'),
  ATabPane: passthrough('ATabPane'),
  ATabs: passthrough('ATabs'),
  ATag: passthrough('ATag'),
  ATextarea: passthrough('ATextarea'),
  ATooltip: passthrough('ATooltip'),
}

beforeEach(() => {
  vi.clearAllMocks()
  projectList.mockResolvedValue([{ id: 1, name: 'Core' }])
  getApiKeyAuditReport.mockResolvedValue([
    {
      key_id: 1,
      name: 'CI Key',
      key_prefix: 'atp_sec_12...',
      user_id: 1,
      project_id: 1,
      role: 'engineer',
      ip_allowlist: [],
      has_ip_restriction: false,
      is_active: true,
      is_expired: false,
      total_calls: 5,
    },
  ])
})

describe('SecurityGovernanceView', () => {
  it('creates and revokes API keys, runs disaster recovery checks, and masks PII', async () => {
    createApiKey.mockResolvedValue({ id: 2, name: 'Deploy Key', raw_key: 'atp_sec_raw_token', key_prefix: 'atp_sec_ra...' })
    revokeApiKey.mockResolvedValue(undefined)
    createDrSnapshot.mockResolvedValue({ snapshot_id: 'dr_manual_1', platform_version: 'v2.7.0', mode: 'server', database_type: 'postgresql', table_counts: { projects: 1 }, files: {} })
    performDrDrill.mockResolvedValue({ status: 'passed', drill_at: '2026-11-27T00:00:00Z', duration_ms: 4.5, integrity_passed: true, verified_files: ['database.sql'], checksum_failures: [], table_counts: { projects: 1 }, table_reconciliation: {} })
    maskPii.mockResolvedValue({ redacted: { phone: '138****0000' }, success: true })

    const wrapper = mount(SecurityGovernanceView, { global: { stubs } })
    await flushPromises()
    expect(getApiKeyAuditReport).toHaveBeenCalledWith(undefined)

    const vm = wrapper.vm as any
    vm.openCreateKey()
    vm.keyForm.name = 'Deploy Key'
    vm.keyForm.ip_allowlist = '10.0.0.1, 10.0.0.2'
    await vm.handleCreateKey()
    expect(createApiKey).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Deploy Key',
      ip_allowlist: ['10.0.0.1', '10.0.0.2'],
    }))
    expect(vm.rawKeyModalOpen).toBe(true)
    expect(vm.createdRawKey).toBe('atp_sec_raw_token')

    await vm.handleRevokeKey(1)
    expect(revokeApiKey).toHaveBeenCalledWith(1)

    await vm.handleCreateSnapshot()
    expect(createDrSnapshot).toHaveBeenCalledWith('manual')
    expect(vm.snapshotResult.snapshot_id).toBe('dr_manual_1')

    await vm.handlePerformDrill()
    expect(performDrDrill).toHaveBeenCalledOnce()
    expect(vm.drillResult.status).toBe('passed')

    vm.piiPayload = '{"phone":"13812340000"}'
    vm.piiKeywords = 'secret'
    await vm.handleMaskPii()
    expect(maskPii).toHaveBeenCalledWith({ payload: { phone: '13812340000' }, custom_keywords: ['secret'] })
    expect(vm.piiRedactedText).toContain('138****0000')
    wrapper.unmount()
  })

  it('condenses secondary descriptions while keeping status pills, status filtering, and redacted report export reachable', async () => {
    vi.useFakeTimers()
    try {
      getApiKeyAuditReport.mockResolvedValueOnce([
        {
          key_id: 1,
          name: 'Active Key',
          key_prefix: 'atp_sec_11...',
          user_id: 1,
          project_id: 1,
          role: 'engineer',
          ip_allowlist: [],
          has_ip_restriction: false,
          is_active: true,
          is_expired: false,
          total_calls: 5,
        },
        {
          key_id: 2,
          name: 'Revoked Key',
          key_prefix: 'atp_sec_22...',
          user_id: 1,
          project_id: 1,
          role: 'viewer',
          ip_allowlist: [],
          has_ip_restriction: false,
          is_active: false,
          is_expired: false,
          total_calls: 0,
        },
      ])

      const createObjectURL = vi.fn<(blob: Blob) => string>(() => 'blob:security-report')
      const revokeObjectURL = vi.fn()
      vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
      const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

      const wrapper = mount(SecurityGovernanceView, { global: { stubs } })
      await flushPromises()
      const vm = wrapper.vm as any

      expect(wrapper.find('[data-test="security-compact-subtitle"]').exists()).toBe(true)
      expect(wrapper.find('.page-subtitle').exists()).toBe(false)
      expect(wrapper.find('[data-test="security-status-pills"]').text()).toContain('有效密钥 1')
      expect(wrapper.find('[data-test="security-status-pills"]').text()).toContain('已失效 1')

      vm.keyStatusFilter = 'revoked'
      expect(vm.filteredApiKeys).toHaveLength(1)
      expect(vm.filteredApiKeys[0].name).toBe('Revoked Key')

      vm.keyStatusFilter = undefined
      await wrapper.find('[data-test="security-export-report-btn"]').trigger('click')
      expect(createObjectURL).toHaveBeenCalledOnce()
      const exportedBlob = createObjectURL.mock.calls[0]?.[0] as Blob
      const exportedText = await exportedBlob.text()
      expect(exportedText).toContain('Active Key')
      expect(exportedText).not.toContain('raw_key')
      expect(click).toHaveBeenCalledOnce()

      vi.advanceTimersByTime(1000)
      expect(revokeObjectURL).toHaveBeenCalledWith('blob:security-report')
      click.mockRestore()
      vi.unstubAllGlobals()
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('never leaks createdRawKey to message.* on clipboard rejection, clears it on modal close, guards stale audit loads, and aligns exported summary with filter', async () => {
    const rawSecret = 'atp_sec_super_secret_token_value'
    createApiKey.mockResolvedValueOnce({ id: 9, name: 'Secret Key', raw_key: rawSecret, key_prefix: 'atp_sec_su...' })
    Object.defineProperty(globalThis.navigator, 'clipboard', {
      value: { writeText: vi.fn().mockRejectedValue(new Error('Clipboard denied')) },
      configurable: true,
    })

    const wrapper = mount(SecurityGovernanceView, { global: { stubs } })
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openCreateKey()
    vm.keyForm.name = 'Secret Key'
    await vm.handleCreateKey()
    expect(vm.rawKeyModalOpen).toBe(true)
    expect(vm.createdRawKey).toBe(rawSecret)

    await vm.copyRawKey()
    expect(messageWarning).toHaveBeenCalledOnce()
    for (const fn of [messageError, messageInfo, messageSuccess, messageWarning]) {
      for (const call of fn.mock.calls) {
        expect(JSON.stringify(call)).not.toContain(rawSecret)
      }
    }

    vm.rawKeyModalOpen = false
    await flushPromises()
    expect(vm.createdRawKey).toBe('')

    // auditSeq discards stale response
    let resolveSlow!: (rows: unknown[]) => void
    getApiKeyAuditReport.mockReturnValueOnce(new Promise((resolve) => { resolveSlow = resolve }))
    const slowLoad = vm.loadAuditReport()
    const latestRows = [
      { key_id: 1, name: 'Active', key_prefix: 'k1', role: 'admin', ip_allowlist: [], has_ip_restriction: false, is_active: true, is_expired: false, total_calls: 1 },
      { key_id: 2, name: 'Revoked', key_prefix: 'k2', role: 'viewer', ip_allowlist: [], has_ip_restriction: false, is_active: false, is_expired: false, total_calls: 0 },
    ]
    getApiKeyAuditReport.mockResolvedValueOnce(latestRows)
    await vm.loadAuditReport()
    resolveSlow([])
    await slowLoad
    expect(vm.apiKeys).toEqual(latestRows)

    // exportGovernanceReport aligns summary with filteredApiKeys
    const createObjectURL = vi.fn<(blob: Blob) => string>(() => 'blob:filtered')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    vm.keyStatusFilter = 'revoked'
    vm.exportGovernanceReport()
    const exported = JSON.parse(await (createObjectURL.mock.calls[0]?.[0] as Blob).text())
    expect(exported.status_filter).toBe('revoked')
    expect(exported.summary).toMatchObject({ total_keys: 1, active_keys: 0, inactive_keys: 1, all_keys_total: 2 })
    expect(exported.api_keys).toHaveLength(1)
    click.mockRestore()
    vi.unstubAllGlobals()
    wrapper.unmount()
  })

  it('allocates dedicated widths for name and key_prefix so both stay identifiable in tables', async () => {
    const wrapper = mount(SecurityGovernanceView, { global: { stubs } })
    await flushPromises()
    const vm = wrapper.vm as any

    const nameCol = vm.keyColumns.find((col: { key: string }) => col.key === 'name')
    const prefixCol = vm.keyColumns.find((col: { key: string }) => col.key === 'key_prefix')
    expect(nameCol.width).toBeGreaterThanOrEqual(160)
    expect(prefixCol.width).toBeGreaterThanOrEqual(150)
    const totalWidth = (vm.keyColumns as Array<{ width?: number }>).reduce((sum, col) => sum + (col.width ?? 0), 0)
    expect(totalWidth).toBeLessThanOrEqual(1093)
    wrapper.unmount()
  })
})
