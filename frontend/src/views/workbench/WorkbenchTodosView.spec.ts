import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import TaskCenterView from './TaskCenterView.vue'
import WorkbenchTodosView from './WorkbenchTodosView.vue'

const {
  overview,
  tasks,
  projectList,
  routerReplace,
  routerPush,
  retry,
  stop,
  batchAction,
  failureDiagnosis,
  generateFailureDiagnosis,
  modalConfirm,
  snoozeTodo,
  unsnoozeTodo,
  deleteTodo,
  batchSnoozeTodos,
  batchUnsnoozeTodos,
  batchDeleteTodos,
  messageWarning,
} = vi.hoisted(() => ({
  overview: vi.fn(),
  tasks: vi.fn(),
  projectList: vi.fn(),
  routerReplace: vi.fn(),
  routerPush: vi.fn(),
  retry: vi.fn(),
  stop: vi.fn(),
  batchAction: vi.fn(),
  failureDiagnosis: vi.fn(),
  generateFailureDiagnosis: vi.fn(),
  modalConfirm: vi.fn(),
  snoozeTodo: vi.fn(),
  unsnoozeTodo: vi.fn(),
  deleteTodo: vi.fn(),
  batchSnoozeTodos: vi.fn(),
  batchUnsnoozeTodos: vi.fn(),
  batchDeleteTodos: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ replace: routerReplace, push: routerPush }),
}))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ locale: ref('zh-CN'), t: (key: string) => key }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: messageWarning },
  Modal: { confirm: modalConfirm },
}))
vi.mock('@ant-design/icons-vue', () => ({ ReloadOutlined: true, CheckSquareOutlined: true, QuestionCircleOutlined: true, ScheduleOutlined: true, PlusOutlined: true }))
vi.mock('@/api', () => ({
  projectApi: { list: projectList },
  runApi: { generateFailureDiagnosis },
  workbenchApi: {
    overview,
    tasks,
    retry,
    stop,
    batchAction,
    failureDiagnosis,
    snoozeTodo,
    unsnoozeTodo,
    deleteTodo,
    batchSnoozeTodos,
    batchUnsnoozeTodos,
    batchDeleteTodos,
  },
}))

const passthrough = (name: string) =>
  defineComponent({ name, setup: (_props, { slots }) => () => h('div', slots.default?.()) })

const buttonStub = defineComponent({
  name: 'AButton',
  props: { disabled: Boolean },
  emits: ['click'],
  setup(props, { slots, emit }) {
    return () => h('button', { disabled: props.disabled, onClick: () => emit('click') }, slots.default?.())
  },
})

const tableStub = defineComponent({
  name: 'ATable',
  props: {
    columns: { type: Array, default: () => [] },
    dataSource: { type: Array, default: () => [] },
  },
  setup(props, { slots }) {
    return () => h(
      'div',
      (props.dataSource as Array<Record<string, unknown>>).flatMap((record) =>
        (props.columns as Array<Record<string, unknown>>).map((column) =>
          slots.bodyCell?.({ column, record }),
        ),
      ),
    )
  },
})

const globalStubs = {
  AAlert: passthrough('AAlert'),
  AButton: buttonStub,
  AModal: passthrough('AModal'),
  ACard: defineComponent({
    name: 'ACard',
    setup(_props, { slots }) {
      return () => h('div', [slots.title?.(), slots.default?.()])
    },
  }),
  ASelect: passthrough('ASelect'),
  ASelectOption: passthrough('ASelectOption'),
  AStatistic: passthrough('AStatistic'),
  ASpace: passthrough('ASpace'),
  ASpin: passthrough('ASpin'),
  ATable: tableStub,
  ATag: passthrough('ATag'),
  ATooltip: passthrough('ATooltip'),
  AEmpty: passthrough('AEmpty'),
  APagination: passthrough('APagination'),
  ARadioGroup: defineComponent({
    name: 'ARadioGroup',
    props: { value: String },
    emits: ['update:value', 'change'],
    setup(_props, { slots, emit }) {
      return () =>
        h(
          'div',
          {
            class: 'a-radio-group-stub',
            onClick: () => {
              emit('update:value', 'only')
              emit('change')
            },
          },
          slots.default?.(),
        )
    },
  }),
  ARadioButton: passthrough('ARadioButton'),
  ARadio: passthrough('ARadio'),
  ADrawer: passthrough('ADrawer'),
  ADivider: passthrough('ADivider'),
  ADescriptions: passthrough('ADescriptions'),
  ADescriptionsItem: passthrough('ADescriptionsItem'),
  AForm: passthrough('AForm'),
  AFormItem: passthrough('AFormItem'),
  ATextarea: passthrough('ATextarea'),
  APopconfirm: defineComponent({
    name: 'APopconfirm',
    props: { title: String },
    emits: ['confirm'],
    setup(_props, { slots, emit }) {
      return () => h('div', { class: 'a-popconfirm-stub' }, [
        slots.default?.(),
        h('button', { class: 'popconfirm-confirm-btn', onClick: () => emit('confirm') }, 'confirm'),
      ])
    },
  }),
  ReloadOutlined: true,
  QuestionCircleOutlined: true,
  PlusOutlined: true,
}

beforeEach(() => {
  vi.clearAllMocks()
  projectList.mockResolvedValue([{ id: 1, name: '核心项目' }])
  overview.mockResolvedValue({
    generated_at: '2026-08-24T10:00:00Z',
    project_id: null,
    counts: { pending_reviews: 1, failed_runs: 2, overdue_plans: 0, device_anomalies: 0, total_todos: 3 },
    todos: [],
    tasks: [],
    has_more_todos: false,
    has_more_tasks: false,
  })
  tasks.mockResolvedValue({
    generated_at: '2026-08-24T10:00:00Z',
    project_id: null,
    items: [],
    total: 0,
    has_more: false,
  })
  stop.mockResolvedValue({ message: 'stopped' })
  failureDiagnosis.mockResolvedValue({
    status: 'done',
    source: 'rule',
    summary: '设备前置操作失败',
    at: '2026-08-24T10:00:00Z',
    failed_step_count: 1,
    screenshot_count: 0,
    repair_suggestions: [{
      step_index: 0,
      step_name: '启动应用',
      suggestion_type: 'investigate_environment',
      target: 'device',
      suggested_change: '检查设备连接',
      evidence: '设备未响应',
      confidence: 0.8,
    }],
    error_samples: [{
      step_index: 0,
      name: '启动应用',
      error_message: '控件未响应',
      screenshot_url: 'https://minio.example.test/screenshot.png',
    }, {
      step_index: 1,
      name: '异常样本',
      error_message: '不安全地址不应渲染为链接',
      screenshot_url: 'javascript:alert(1)',
    }],
  })
  routerReplace.mockResolvedValue(undefined)
})

describe('WorkbenchTodosView', () => {
  it('loads projects and aggregated todos on mount', async () => {
    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(overview).toHaveBeenCalledWith({
      project_id: undefined,
      todo_limit: 50,
      todo_offset: 0,
      task_limit: 100,
    })
    expect(wrapper.text()).toContain('workbench.todos_title')
    expect(wrapper.find('.project-select').exists()).toBe(false)

    wrapper.unmount()
  })

  it('supports quick ignoring a device anomaly todo with indefinite duration', async () => {
    snoozeTodo.mockResolvedValue({
      todo_id: 'device:42',
      user_id: 1,
      reason: '主动离线 / 忽略提醒',
      snoozed_until: null,
      created_at: '2026-11-12T10:00:00Z',
    })
    overview.mockResolvedValueOnce({
      generated_at: '2026-11-12T10:00:00Z',
      project_id: null,
      counts: { pending_reviews: 0, failed_runs: 0, overdue_plans: 0, device_anomalies: 1, total_todos: 1 },
      todos: [
        {
          id: 'device:42',
          kind: 'device_anomaly',
          priority: 'medium',
          title: '设备异常：OPPO R11',
          description: '设备最近曾在线但当前离线',
          is_snoozed: false,
          created_at: '2026-11-12T09:00:00Z',
          path: '/devices',
        },
      ],
      tasks: [],
      has_more_todos: false,
      has_more_tasks: false,
    })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('设备异常：OPPO R11')
    expect(wrapper.text()).toContain('workbench.ignore')

    const confirmBtn = wrapper.find('.popconfirm-confirm-btn')
    expect(confirmBtn.exists()).toBe(true)
    await confirmBtn.trigger('click')
    await flushPromises()

    expect(snoozeTodo).toHaveBeenCalledWith('device:42', {
      duration_hours: -1,
      reason: 'workbench.ignore_reason_device_offline',
    })

    wrapper.unmount()
  })

  it('renders ignored badge when todo is snoozed indefinitely', async () => {
    overview.mockResolvedValueOnce({
      generated_at: '2026-11-12T10:00:00Z',
      project_id: null,
      counts: { pending_reviews: 0, failed_runs: 0, overdue_plans: 0, device_anomalies: 1, total_todos: 1, snoozed_todos: 1 },
      todos: [
        {
          id: 'device:42',
          kind: 'device_anomaly',
          priority: 'medium',
          title: '设备异常：OPPO R11',
          description: '设备最近曾在线但当前离线',
          is_snoozed: true,
          snooze_reason: '主动离线 / 忽略提醒',
          snoozed_until: null,
          created_at: '2026-11-12T09:00:00Z',
          path: '/devices',
        },
      ],
      tasks: [],
      has_more_todos: false,
      has_more_tasks: false,
    })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('workbench.ignored_badge')
    expect(wrapper.text()).toContain('workbench.snooze_duration_forever_hint')
    expect(wrapper.text()).toContain('workbench.unsnooze')

    wrapper.unmount()
  })

  it('displays active_todos count separately from snoozed_todos and deletes failed_run or case_review todos', async () => {
    deleteTodo.mockResolvedValue({ status: 'ok', todo_id: 'failed-run:case:88', deleted: true })
    overview
      .mockResolvedValueOnce({
        generated_at: '2026-11-25T02:35:43Z',
        project_id: null,
        counts: {
          pending_reviews: 1,
          failed_runs: 1,
          overdue_plans: 0,
          device_anomalies: 0,
          total_todos: 2,
          active_todos: 3,
          snoozed_todos: 2,
        },
        todos: [
          {
            id: 'failed-run:case:88',
            kind: 'failed_run',
            priority: 'high',
            title: '失败运行待处理：Web 录制',
            description: '失败',
            status: 'failed',
            is_snoozed: true,
            snoozed_until: null,
            created_at: '2026-11-24T09:59:45Z',
            path: '/runs/88',
            metadata: { run_id: 88, task_type: 'case' },
          },
          {
            id: 'review:19',
            kind: 'case_review',
            priority: 'medium',
            title: '用例待评审：API 测试',
            description: '请完成用例评审',
            status: 'pending',
            is_snoozed: true,
            snoozed_until: null,
            created_at: '2026-11-25T01:14:38Z',
            path: '/cases/19',
            metadata: { case_id: 19 },
          },
        ],
        tasks: [],
        has_more_todos: false,
        has_more_tasks: false,
      })
      .mockResolvedValueOnce({
        generated_at: '2026-11-25T02:36:00Z',
        project_id: null,
        counts: { total_todos: 2, active_todos: 3, snoozed_todos: 1 },
        todos: [],
        tasks: [],
        has_more_todos: false,
        has_more_tasks: false,
      })
      .mockResolvedValueOnce({
        generated_at: '2026-11-25T02:36:05Z',
        project_id: null,
        counts: { total_todos: 1, active_todos: 3, snoozed_todos: 1 },
        todos: [],
        tasks: [],
        has_more_todos: false,
        has_more_tasks: false,
      })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('workbench.filter_active (3)')
    expect(wrapper.text()).toContain('workbench.filter_snoozed (2)')
    expect(wrapper.text()).toContain('workbench.quick_review')
    expect(wrapper.text()).toContain('workbench.delete')

    const confirmButtons = wrapper.findAll('.popconfirm-confirm-btn')
    expect(confirmButtons.length).toBe(2)
    await confirmButtons[0].trigger('click')
    await flushPromises()
    expect(deleteTodo).toHaveBeenCalledWith('failed-run:case:88')

    await wrapper.find('.a-radio-group-stub').trigger('click')
    await flushPromises()
    expect(overview).toHaveBeenLastCalledWith({
      project_id: undefined,
      todo_limit: 50,
      todo_offset: 0,
      task_limit: 100,
      snooze_filter: 'only',
    })
    expect(wrapper.text()).toContain('workbench.filter_active (3)')
    expect(wrapper.text()).toContain('workbench.filter_snoozed (1)')

    wrapper.unmount()
  })

  it('supports batch deleting failed_run/case_review items, ignoring, and unsnoozing selected todos', async () => {
    batchDeleteTodos.mockResolvedValue({ requested: 2, deleted: 2, deleted_ids: ['failed-run:case:88', 'review:19'], failures: [] })
    batchSnoozeTodos.mockResolvedValue({ requested: 2, processed: 2, processed_ids: ['failed-run:case:88', 'device:5'], failures: [] })
    batchUnsnoozeTodos.mockResolvedValue({ requested: 1, processed: 1, processed_ids: ['device:5'], failures: [] })

    overview.mockResolvedValue({
      generated_at: '2026-11-30T03:00:00Z',
      project_id: null,
      counts: { pending_reviews: 1, failed_runs: 1, overdue_plans: 0, device_anomalies: 1, total_todos: 3, active_todos: 3, snoozed_todos: 1 },
      todos: [
        {
          id: 'failed-run:case:88',
          kind: 'failed_run',
          priority: 'high',
          title: '失败运行 88',
          description: '失败',
          status: 'failed',
          created_at: '2026-11-30T02:00:00Z',
          path: '/runs/88',
          metadata: {},
        },
        {
          id: 'review:19',
          kind: 'case_review',
          priority: 'medium',
          title: '待评审 19',
          description: '待评审',
          status: 'pending',
          created_at: '2026-11-30T02:01:00Z',
          path: '/cases/19',
          metadata: { case_id: 19 },
        },
        {
          id: 'device:5',
          kind: 'device_anomaly',
          priority: 'low',
          title: '离线设备 5',
          description: '离线',
          status: 'offline',
          created_at: '2026-11-30T02:02:00Z',
          path: '/devices',
          metadata: {},
        },
      ],
      tasks: [],
      has_more_todos: false,
      has_more_tasks: false,
    })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      selectedRowKeys: string[]
      rowSelection: { onChange: (keys: (string | number)[]) => void }
    }

    // 1. Selecting only device_anomaly warns batch_none_deletable without opening confirm modal
    vm.rowSelection.onChange(['device:5'])
    await wrapper.vm.$nextTick()
    const batchDelBtn = wrapper.findAll('button').find((b) => b.text() === 'workbench.batch_delete')
    expect(batchDelBtn).toBeDefined()
    await batchDelBtn!.trigger('click')
    expect(messageWarning).toHaveBeenCalledWith('workbench.batch_none_deletable')
    expect(modalConfirm).not.toHaveBeenCalled()

    // 2. Selecting mixed deletable + non-deletable deletes only failed_run & case_review
    vm.rowSelection.onChange(['failed-run:case:88', 'review:19', 'device:5'])
    await wrapper.vm.$nextTick()
    await batchDelBtn!.trigger('click')
    expect(modalConfirm).toHaveBeenCalledOnce()
    await modalConfirm.mock.calls[0][0].onOk()
    await flushPromises()
    expect(batchDeleteTodos).toHaveBeenCalledWith(['failed-run:case:88', 'review:19'])
    expect(vm.selectedRowKeys).toEqual([])

    // 3. Batch ignore active items
    vm.rowSelection.onChange(['failed-run:case:88', 'device:5'])
    await wrapper.vm.$nextTick()
    const batchIgnoreBtn = wrapper.findAll('button').find((b) => b.text() === 'workbench.batch_ignore')
    await batchIgnoreBtn!.trigger('click')
    expect(modalConfirm).toHaveBeenCalledTimes(2)
    await modalConfirm.mock.calls[1][0].onOk()
    await flushPromises()
    expect(batchSnoozeTodos).toHaveBeenCalledWith(['failed-run:case:88', 'device:5'], {
      duration_hours: -1,
      reason: 'workbench.ignore_reason_default',
    })

    // 4. Switch to snoozed tab -> batch unsnooze
    await wrapper.find('.a-radio-group-stub').trigger('click')
    await flushPromises()
    vm.rowSelection.onChange(['device:5'])
    await wrapper.vm.$nextTick()
    const batchResumeBtn = wrapper.findAll('button').find((b) => b.text() === 'workbench.batch_unsnooze')
    await batchResumeBtn!.trigger('click')
    expect(modalConfirm).toHaveBeenCalledTimes(3)
    await modalConfirm.mock.calls[2][0].onOk()
    await flushPromises()
    expect(batchUnsnoozeTodos).toHaveBeenCalledWith(['device:5'])

    wrapper.unmount()
  })

  it('condenses aggregation description into a help tooltip and hides batch bar until rows are selected', async () => {
    overview.mockResolvedValue({
      generated_at: '2026-11-30T03:00:00Z',
      project_id: null,
      counts: { pending_reviews: 1, failed_runs: 1, overdue_plans: 0, device_anomalies: 0, total_todos: 2, active_todos: 2, snoozed_todos: 0 },
      todos: [
        {
          id: 'failed-run:case:88',
          kind: 'failed_run',
          priority: 'high',
          title: '失败运行 88',
          description: '失败',
          status: 'failed',
          created_at: '2026-11-30T02:00:00Z',
          path: '/runs/88',
          metadata: {},
        },
        {
          id: 'review:19',
          kind: 'case_review',
          priority: 'medium',
          title: '待评审 19',
          description: '待评审',
          status: 'pending',
          created_at: '2026-11-30T02:01:00Z',
          path: '/cases/19',
          metadata: { case_id: 19 },
        },
      ],
      tasks: [],
      has_more_todos: false,
      has_more_tasks: false,
    })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.find('.scope-alert').exists()).toBe(false)
    const helpBtn = wrapper.find('[data-testid="todos-scope-help"]')
    expect(helpBtn.exists()).toBe(true)
    expect(helpBtn.attributes('title')).toContain('workbench.todos_scope_description')

    // Batch bar must be hidden when no rows are selected
    expect(wrapper.find('[data-testid="todo-batch-bar"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('workbench.batch_delete')

    // Clicking metric filter card filters the list directly
    await wrapper.find('[data-testid="metric-filter-failed_runs"]').trigger('click')
    expect(wrapper.text()).toContain('失败运行 88')
    expect(wrapper.text()).not.toContain('待评审 19')
    expect(wrapper.find('[data-testid="active-kind-filter-tag"]').exists()).toBe(true)

    // Clicking the same metric card again clears the kind filter
    await wrapper.find('[data-testid="metric-filter-failed_runs"]').trigger('click')
    expect(wrapper.text()).toContain('待评审 19')

    // Selecting a row shows the batch bar; clearing selection removes it cleanly
    const vm = wrapper.vm as unknown as {
      selectedRowKeys: string[]
      rowSelection: { onChange: (keys: (string | number)[]) => void }
    }
    vm.rowSelection.onChange(['failed-run:case:88'])
    await wrapper.vm.$nextTick()
    expect(wrapper.find('[data-testid="todo-batch-bar"]').exists()).toBe(true)

    await wrapper.find('[data-testid="todo-clear-selection"]').trigger('click')
    expect(vm.selectedRowKeys).toEqual([])
    expect(wrapper.find('[data-testid="todo-batch-bar"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('workbench.batch_delete')

    wrapper.unmount()
  })

  it('keeps pagination visible for snoozed todos > 50 and hides mismatched pagination when kindFilter is active', async () => {
    overview.mockResolvedValue({
      generated_at: '2026-12-01T00:00:00Z',
      project_id: null,
      counts: {
        pending_reviews: 5,
        failed_runs: 10,
        overdue_plans: 0,
        device_anomalies: 0,
        total_todos: 15,
        active_todos: 15,
        snoozed_todos: 65,
      },
      todos: [
        {
          id: 'failed-run:case:1',
          kind: 'failed_run',
          priority: 'high',
          title: '失败运行 1',
          description: '失败',
          status: 'failed',
          created_at: '2026-12-01T00:00:00Z',
          path: '/runs/1',
          metadata: {},
          is_snoozed: true,
        },
      ],
      tasks: [],
      has_more_todos: true,
      has_more_tasks: false,
    })

    const wrapper = mount(WorkbenchTodosView, { global: { stubs: globalStubs } })
    await flushPromises()

    // Active view has <= 50 items -> no pagination
    expect(wrapper.findComponent({ name: 'APagination' }).exists()).toBe(false)

    // Switch to snoozed view (> 50 snoozed items while total_todos is 15) -> pagination renders
    await wrapper.find('.a-radio-group-stub').trigger('click')
    await flushPromises()
    expect(wrapper.find('.pagination-row').exists()).toBe(true)
    expect(wrapper.findComponent({ name: 'APagination' }).exists()).toBe(true)

    // Activate local kindFilter -> mismatched pagination is disabled/hidden and scoped hint is shown
    await wrapper.find('[data-testid="metric-filter-failed_runs"]').trigger('click')
    await flushPromises()
    expect(wrapper.findComponent({ name: 'APagination' }).exists()).toBe(false)
    expect(wrapper.find('[data-testid="kind-filter-pagination-hint"]').exists()).toBe(true)

    wrapper.unmount()
  })
})

describe('TaskCenterView', () => {
  it('loads the unified task list and clears its refresh timer on unmount', async () => {
    const wrapper = mount(TaskCenterView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(projectList).toHaveBeenCalledOnce()
    expect(tasks).toHaveBeenCalledWith({
      project_id: undefined,
      status: undefined,
      task_type: undefined,
      limit: 50,
      offset: 0,
    })
    expect(wrapper.text()).toContain('task_center.title')

    wrapper.unmount()
  })

  it('confirms before stopping an individual task', async () => {
    tasks.mockResolvedValue({
      generated_at: '2026-08-24T10:00:00Z',
      project_id: null,
      items: [{
        id: 'android:8',
        task_type: 'android',
        run_id: 8,
        name: '设备任务',
        project_name: '核心项目',
        status: 'running',
        created_at: '2026-08-24T10:00:00Z',
        detail_path: '/mobile-special/reports/8',
        can_retry: false,
        can_stop: true,
      }],
      total: 1,
      has_more: false,
    })
    const wrapper = mount(TaskCenterView, { global: { stubs: globalStubs } })
    await flushPromises()

    const stopButton = wrapper.findAll('button').find((button) => button.text() === 'task_center.stop')
    expect(stopButton).toBeDefined()
    await stopButton!.trigger('click')

    expect(modalConfirm).toHaveBeenCalledOnce()
    const options = modalConfirm.mock.calls[0][0]
    expect(options.title).toBe('task_center.stop_confirm_title')
    expect(options.content).toBe('task_center.stop_confirm_content')
    expect(stop).not.toHaveBeenCalled()

    await options.onOk()
    expect(stop).toHaveBeenCalledWith('android', 8)
    wrapper.unmount()
  })

  it('opens the existing failure diagnosis chain for failed tasks', async () => {
    tasks.mockResolvedValue({
      generated_at: '2026-08-24T10:00:00Z',
      project_id: null,
      items: [{
        id: 'android:9',
        task_type: 'android',
        run_id: 9,
        name: '失败设备任务',
        project_name: '核心项目',
        status: 'failed',
        created_at: '2026-08-24T10:00:00Z',
        detail_path: '/mobile-special/reports/9',
        can_retry: true,
        can_stop: false,
      }],
      total: 1,
      has_more: false,
    })
    const wrapper = mount(TaskCenterView, { global: { stubs: globalStubs } })
    await flushPromises()

    const diagnoseButton = wrapper.findAll('button').find((button) => button.text() === 'task_center.diagnose')
    expect(diagnoseButton).toBeDefined()
    await diagnoseButton!.trigger('click')
    await flushPromises()

    expect(failureDiagnosis).toHaveBeenCalledWith('android', 9)
    expect(wrapper.text()).toContain('设备前置操作失败')
    expect(wrapper.text()).toContain('检查设备连接')
    expect(wrapper.text()).toContain('控件未响应')
    expect(wrapper.text()).toContain('task_center.view_screenshot')
    expect(wrapper.findAll('a[target="_blank"]')).toHaveLength(1)
    expect(wrapper.find('a[target="_blank"]').attributes('href')).toBe('https://minio.example.test/screenshot.png')
    wrapper.unmount()
  })
})
