import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import RunRetentionView from './RunRetentionView.vue'

const {
  preview,
  perProjectPreview,
  run,
  projectList,
  mockRoute,
  messageError,
  messageSuccess,
  modalConfirm,
} = vi.hoisted(() => ({
  preview: vi.fn(),
  perProjectPreview: vi.fn(),
  run: vi.fn(),
  projectList: vi.fn(),
  mockRoute: { query: {} as Record<string, string | undefined> },
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  modalConfirm: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({ useRoute: () => mockRoute }))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@/api', () => ({
  adminRunRetentionApi: { preview, perProjectPreview, run },
  projectApi: { list: projectList },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

beforeEach(() => {
  vi.clearAllMocks()
  mockRoute.query = {}
  projectList.mockResolvedValue([
    { id: 7, name: 'Override project' },
    { id: 8, name: 'Default project' },
  ])
  preview.mockResolvedValue({
    cutoff: '2026-08-01T00:00:00Z',
    retention_days: 30,
    plan_runs: 1,
    suite_runs: 1,
    test_runs: 1,
    mobile_runs: 0,
    estimated_objects: 0,
    estimated_objects_sampled: false,
  })
  perProjectPreview.mockResolvedValue({
    global: {
      retention_days: 30,
      plan_runs: 1,
      suite_runs: 1,
      test_runs: 1,
      mobile_runs: 0,
      estimated_objects: 0,
      estimated_objects_sampled: false,
    },
    projects: [],
  })
  run.mockResolvedValue({
    cutoff: '2026-08-01T00:00:00Z',
    retention_days: 30,
    plan_runs: 1,
    suite_runs: 1,
    test_runs: 1,
    mobile_runs: 0,
    deleted_objects: 2,
    projects: [],
  })
})

function mountPage() {
  return mount(RunRetentionView, {
    global: {
      stubs: {
        AAlert: passthrough('AAlert'),
        AButton: passthrough('AButton'),
        ACard: passthrough('ACard'),
        ACol: passthrough('ACol'),
        ADescriptions: passthrough('ADescriptions'),
        ADescriptionsItem: passthrough('ADescriptionsItem'),
        AEmpty: passthrough('AEmpty'),
        AForm: passthrough('AForm'),
        AFormItem: passthrough('AFormItem'),
        AInputNumber: passthrough('AInputNumber'),
        APopconfirm: passthrough('APopconfirm'),
        ARow: passthrough('ARow'),
        ASelect: passthrough('ASelect'),
        ATable: passthrough('ATable'),
        ATag: passthrough('ATag'),
      },
    },
  })
}

describe('RunRetentionView', () => {
  it('refreshes global and project previews after cleanup', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.filter.days = 30
    await vm.loadPreview()

    await vm.handleExecute()

    expect(run).toHaveBeenCalledWith(30)
    expect(preview).toHaveBeenCalledWith(30)
    expect(perProjectPreview).toHaveBeenCalledOnce()
    expect(messageSuccess).toHaveBeenCalledWith('system_pages.run_retention.execute_success')
    expect(vm.lastResult.deleted_objects).toBe(2)
    expect(messageError).not.toHaveBeenCalled()
  })

  it('includes project override runs in the cleanup confirmation scope', async () => {
    preview.mockResolvedValue({
      cutoff: '2026-08-01T00:00:00Z',
      retention_days: 30,
      plan_runs: 0,
      suite_runs: 0,
      test_runs: 0,
      mobile_runs: 0,
      estimated_objects: 0,
      estimated_objects_sampled: false,
    })
    perProjectPreview.mockResolvedValue({
      global: {
        retention_days: 30,
        plan_runs: 0,
        suite_runs: 0,
        test_runs: 0,
        mobile_runs: 0,
        estimated_objects: 0,
        estimated_objects_sampled: false,
      },
      projects: [{
        project_id: 7,
        project_name: 'Override project',
        retention_days: 7,
        plan_runs: 1,
        suite_runs: 0,
        test_runs: 2,
        mobile_runs: 1,
        estimated_objects: 4,
        estimated_objects_sampled: true,
      }],
    })

    const wrapper = mountPage()
    const vm = wrapper.vm as any
    vm.filter.days = 30
    await vm.loadAllPreviews()

    expect(vm.totalToDelete).toBe(4)
    expect(vm.estimatedObjectsToDelete).toBe(4)
    expect(vm.estimatedObjectsSampled).toBe(true)
    expect(vm.previewsReady).toBe(true)

    vm.confirmExecute()
    expect(run).not.toHaveBeenCalled()
    expect(modalConfirm).toHaveBeenCalledOnce()
    await modalConfirm.mock.calls[0][0].onOk()
    expect(run).toHaveBeenCalledWith(30)
  })

  it('syncs active project from route query, distinguishes global vs project scope, and never executes cleanup during preview', async () => {
    const reactiveQuery = reactive<{ project_id?: string }>({ project_id: '7' })
    mockRoute.query = reactiveQuery as unknown as Record<string, string | undefined>
    perProjectPreview.mockResolvedValue({
      global: {
        retention_days: 30,
        plan_runs: 2,
        suite_runs: 0,
        test_runs: 0,
        mobile_runs: 0,
        performance_runs: 0,
        estimated_objects: 1,
        estimated_objects_sampled: false,
      },
      projects: [
        {
          project_id: 7,
          project_name: 'Override project',
          retention_days: 7,
          plan_runs: 1,
          suite_runs: 0,
          test_runs: 2,
          mobile_runs: 1,
          performance_runs: 0,
          estimated_objects: 4,
          estimated_objects_sampled: false,
        },
        {
          project_id: 9,
          project_name: 'Another override',
          retention_days: 14,
          plan_runs: 0,
          suite_runs: 1,
          test_runs: 0,
          mobile_runs: 0,
          performance_runs: 0,
          estimated_objects: 2,
          estimated_objects_sampled: false,
        },
      ],
    })

    const AButton = defineComponent({
      name: 'AButton',
      props: { disabled: Boolean },
      emits: ['click'],
      setup: (props, { slots, attrs, emit }) => () =>
        h('button', { ...attrs, disabled: props.disabled, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
    })

    const wrapper = mount(RunRetentionView, {
      global: {
        stubs: {
          AAlert: passthrough('AAlert'),
          AButton,
          ACard: passthrough('ACard'),
          ACol: passthrough('ACol'),
          ADescriptions: passthrough('ADescriptions'),
          ADescriptionsItem: passthrough('ADescriptionsItem'),
          AEmpty: passthrough('AEmpty'),
          AForm: passthrough('AForm'),
          AFormItem: passthrough('AFormItem'),
          AInputNumber: passthrough('AInputNumber'),
          APopconfirm: passthrough('APopconfirm'),
          ARow: passthrough('ARow'),
          ASelect: passthrough('ASelect'),
          ATable: passthrough('ATable'),
          ATag: passthrough('ATag'),
        },
      },
    })
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.selectedProjectId).toBe(7)

    await wrapper.find('[data-test="retention-generate-preview-btn"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="retention-per-project-preview-btn"]').trigger('click')
    await flushPromises()

    expect(run).not.toHaveBeenCalled()
    expect(modalConfirm).not.toHaveBeenCalled()
    expect(vm.displayedOverrideProjects).toHaveLength(1)
    expect(vm.displayedOverrideProjects[0].project_id).toBe(7)

    reactiveQuery.project_id = '8'
    await flushPromises()
    expect(vm.selectedProjectId).toBe(8)
    expect(vm.displayedOverrideProjects).toHaveLength(0)

    await wrapper.find('[data-test="retention-scope-global"]').trigger('click')
    expect(wrapper.find('[data-test="global-preview-card"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="project-preview-card"]').exists()).toBe(false)

    await wrapper.find('[data-test="retention-scope-project"]').trigger('click')
    expect(wrapper.find('[data-test="global-preview-card"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="project-preview-card"]').exists()).toBe(true)
    expect(run).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('snapshots previewedDays and invalidates preview when days or scope change', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.filter.days = 45
    await vm.loadAllPreviews()
    expect(vm.preview).not.toBeNull()
    expect(vm.previewedDays).toBe(45)
    expect(vm.previewsReady).toBe(true)

    vm.filter.days = 7
    await flushPromises()
    expect(vm.preview).toBeNull()
    expect(vm.previewedDays).toBeUndefined()
    expect(vm.previewsReady).toBe(false)

    vm.filter.days = 14
    await vm.loadAllPreviews()
    expect(vm.previewedDays).toBe(14)

    vm.previewScope = 'global'
    await flushPromises()
    expect(vm.preview).toBeNull()
    expect(vm.previewedDays).toBeUndefined()

    await vm.loadAllPreviews()
    expect(vm.previewedDays).toBe(14)
    vm.selectedProjectId = 7
    await flushPromises()
    expect(vm.preview).toBeNull()
    expect(vm.previewedDays).toBeUndefined()

    await vm.loadAllPreviews()
    await vm.handleExecute()
    expect(run).toHaveBeenCalledWith(14)
    wrapper.unmount()
  })
})
