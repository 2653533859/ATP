import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { expect, it, vi } from 'vitest'
import zhCN from '@/locales/zh-CN'
import HermesDraftDrawer from './HermesDraftDrawer.vue'

const draftApi = vi.hoisted(() => ({
  list: vi.fn(), start: vi.fn(), create: vi.fn(), edit: vi.fn(), confirm: vi.fn(),
}))
vi.mock('@/api/aiChat', () => ({ draftApi }))
vi.mock('ant-design-vue', () => ({ message: { success: vi.fn(), error: vi.fn() } }))

it('confirms only the saved revision and exposes the confirmed summary for download', async () => {
  const draft = {
    id: 'd1', draft_type: 'summary', status: 'pending_confirmation', created_at: '2026-12-15',
    payload: { content: '初稿' },
  }
  draftApi.list.mockResolvedValue([])
  draftApi.start.mockResolvedValue({ id: 3, title: 'Hermes Drafts', drafts: [] })
  draftApi.create.mockResolvedValue(draft)
  draftApi.edit.mockResolvedValue({ ...draft, updated_at: 'later', payload: { content: '已核对' } })
  draftApi.confirm.mockResolvedValue({ status: 'confirmed', resource_id: 3 })
  const container = { template: '<div><slot /></div>' }
  const wrapper = mount(HermesDraftDrawer, {
    props: { projectId: 9 },
    global: {
      plugins: [createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })],
      stubs: {
        'a-drawer': container, 'a-space': container, 'a-spin': container, 'a-popconfirm': container,
        'a-tag': container, 'a-select': true, 'a-input': true, 'a-input-number': true,
        'a-button': { template: '<button><slot /></button>' },
        'a-textarea': {
          props: ['value'], emits: ['update:value'],
          template: `<textarea :value="value" @input="$emit('update:value', $event.target.value)" />`,
        },
      },
    },
  })
  await wrapper.vm.open('初稿')
  const button = (label: string) => wrapper.findAll('button').find(item => item.text() === label)!
  await button('保存草稿').trigger('click')
  await flushPromises()
  expect(draftApi.create).toHaveBeenCalledWith(3, 9, 'summary', { title: '', content: '初稿' })
  await wrapper.get('textarea').setValue('已核对')
  expect(button('确认执行').attributes('disabled')).toBeDefined()
  await button('保存草稿').trigger('click')
  await flushPromises()
  await button('确认执行').trigger('click')
  await flushPromises()
  expect(draftApi.confirm).toHaveBeenCalledWith(3, 9, expect.objectContaining({ updated_at: 'later' }))
  expect(button('下载总结')).toBeDefined()
  expect(wrapper.emitted('confirmed')).toHaveLength(1)
  wrapper.unmount()
})
