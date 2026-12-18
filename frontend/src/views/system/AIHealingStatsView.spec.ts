import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AIHealingStatsView from './AIHealingStatsView.vue'

const { getStats, getFunnelStats, projectList } = vi.hoisted(() => ({
  getStats: vi.fn(),
  getFunnelStats: vi.fn(),
  projectList: vi.fn(),
}))

vi.mock('vue-echarts', () => ({
  default: defineComponent({ name: 'VChart', setup: () => () => h('div', { class: 'vchart-stub' }) }),
}))
vi.mock('ant-design-vue', () => ({
  message: { error: vi.fn() },
}))
vi.mock('@/utils/chartTheme', () => ({
  useChartTheme: () => ({ chartTheme: 'light' }),
}))
vi.mock('@/api', () => ({
  aiHealingStatsApi: { getStats },
  aiCaseGenerationApi: { getFunnelStats },
  projectApi: { list: projectList },
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', [slots.title?.(), slots.extra?.(), slots.default?.()]),
})

const SelectStub = defineComponent({
  name: 'ASelect',
  props: ['value', 'options'],
  emits: ['update:value', 'change'],
  setup(props, { emit }) {
    return () =>
      h(
        'select',
        {
          value: props.value ?? '',
          onChange: (e: Event) => {
            const raw = (e.target as HTMLSelectElement).value
            const next = raw ? Number(raw) : undefined
            emit('update:value', next)
            emit('change', next)
          },
        },
        (props.options || []).map((opt: { label: string; value: number }) =>
          h('option', { value: opt.value }, opt.label),
        ),
      )
  },
})

const globalStubs = {
  ...Object.fromEntries(
    ['AAlert', 'ACard', 'ACol', 'AProgress', 'ARow', 'ASpace', 'ASpin', 'AStatistic', 'ATable', 'ATag'].map((name) => [name, passthrough]),
  ),
  AButton: defineComponent({
    props: ['disabled', 'loading'],
    emits: ['click'],
    setup(_props, { slots, emit }) {
      return () => h('button', { type: 'button', onClick: () => emit('click') }, slots.default?.())
    },
  }),
  ASelect: SelectStub,
}

describe('AIHealingStatsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    projectList.mockResolvedValue([{ id: 1, name: '核心项目' }])
    getFunnelStats.mockResolvedValue({
      generated_sessions: 4,
      generated_drafts: 10,
      saved_drafts: 5,
      failed_generations: 0,
      warning_count: 1,
      save_rate: 50,
      latest_event_at: null,
    })
  })

  it('guards zero denominators with em-dash vs 0.0% when feedback exists', async () => {
    getStats.mockResolvedValueOnce({
      total_feedback_count: 0,
      adopted_count: 0,
      rejected_count: 0,
      adopted_rate: 0,
      high_quality_example_count: 0,
      by_case_type: [],
      top_error_fingerprints: [],
      recent_trend: [],
      production_feedback: {
        regression_triggered_count: 0,
        regression_success_count: 0,
        regression_success_rate: 0,
        latest_feedback_aggregated_at: null,
      },
    })

    const wrapper = mount(AIHealingStatsView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.get('[data-test="kpi-adopted-rate"]').text()).toContain('—')
    expect(wrapper.get('[data-test="kpi-regression-pass-rate"]').text()).toContain('—')
    expect(wrapper.get('[data-test="platform-scope-tag"]').text()).toContain('全平台')
    expect(wrapper.find('[data-test="secondary-panels"]').exists()).toBe(false)
    wrapper.unmount()

    getStats.mockResolvedValueOnce({
      total_feedback_count: 5,
      adopted_count: 0,
      rejected_count: 5,
      adopted_rate: 0,
      high_quality_example_count: 1,
      by_case_type: [],
      top_error_fingerprints: [],
      recent_trend: [],
      production_feedback: {
        regression_triggered_count: 2,
        regression_success_count: 0,
        regression_success_rate: 0,
        latest_feedback_aggregated_at: null,
      },
    })

    const wrapper2 = mount(AIHealingStatsView, { global: { stubs: globalStubs } })
    await flushPromises()
    expect(wrapper2.get('[data-test="kpi-adopted-rate"]').text()).toContain('0.0%')
    expect(wrapper2.get('[data-test="kpi-regression-pass-rate"]').text()).toContain('0.0%')
    wrapper2.unmount()
  })

  it('expands secondary panels on demand and updates funnel project scope label', async () => {
    getStats.mockResolvedValue({
      total_feedback_count: 8,
      adopted_count: 6,
      rejected_count: 2,
      adopted_rate: 75,
      high_quality_example_count: 3,
      by_case_type: [],
      top_error_fingerprints: [],
      recent_trend: [],
      production_feedback: {
        regression_triggered_count: 4,
        regression_success_count: 3,
        regression_success_rate: 75,
        latest_feedback_aggregated_at: '2026-12-18T08:00:00Z',
      },
    })

    const wrapper = mount(AIHealingStatsView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.find('[data-test="secondary-panels"]').exists()).toBe(false)
    await wrapper.get('[data-test="toggle-secondary-panels"]').trigger('click')
    expect(wrapper.find('[data-test="secondary-panels"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="funnel-scope-tag"]').text()).toContain('全平台')

    const selects = wrapper.findAll('select')
    await selects[1].setValue('1')
    await flushPromises()
    expect(getFunnelStats).toHaveBeenLastCalledWith({ days: 30, project_id: 1 })
    expect(wrapper.get('[data-test="funnel-scope-tag"]').text()).toContain('项目级 · 核心项目')
    wrapper.unmount()
  })

  it('marks error state on loadStats failure, guards stale responses, and formats aggregate times locally', async () => {
    getStats.mockRejectedValueOnce(new Error('stats failed'))
    const errWrapper = mount(AIHealingStatsView, { global: { stubs: globalStubs } })
    await flushPromises()
    expect(errWrapper.find('[data-test="healing-stats-error"]').exists()).toBe(true)
    expect(errWrapper.get('[data-test="healing-stats-error"]').attributes('message')).toBe('stats failed')
    errWrapper.unmount()

    let resolveStats1!: (val: unknown) => void
    let resolveStats2!: (val: unknown) => void
    getStats
      .mockImplementationOnce(() => new Promise((r) => { resolveStats1 = r }))
      .mockImplementationOnce(() => new Promise((r) => { resolveStats2 = r }))
    const baseStats = {
      total_feedback_count: 1,
      adopted_count: 1,
      rejected_count: 0,
      adopted_rate: 100,
      high_quality_example_count: 1,
      by_case_type: [],
      top_error_fingerprints: [],
      recent_trend: [],
      production_feedback: {
        regression_triggered_count: 0,
        regression_success_count: 0,
        regression_success_rate: 0,
        latest_feedback_aggregated_at: '2026-12-18T08:00:00Z',
      },
    }
    const wrapper = mount(AIHealingStatsView, { global: { stubs: globalStubs } })
    const vm = wrapper.vm as any
    const s2 = vm.loadStats()
    resolveStats2({ ...baseStats, total_feedback_count: 88 })
    await s2
    resolveStats1({ ...baseStats, total_feedback_count: 11 })
    await flushPromises()
    expect(vm.stats.total_feedback_count).toBe(88)
    expect(vm.formatAggregateTime('2026-12-18T08:00:00Z')).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/)
    expect(vm.formatAggregateTime(null)).toBe('—')
    wrapper.unmount()
  })
})
