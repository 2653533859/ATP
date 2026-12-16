import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import MonacoEditor from './MonacoEditor.vue'

const { initMock, createMock } = vi.hoisted(() => ({
  initMock: vi.fn(),
  createMock: vi.fn(),
}))

vi.mock('@monaco-editor/loader', () => ({
  default: {
    init: initMock,
  },
}))

describe('MonacoEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('aborts Monaco initialization cleanly when unmounted before loader resolves', async () => {
    let resolveLoader!: (val: unknown) => void
    initMock.mockReturnValue(new Promise((resolve) => { resolveLoader = resolve }))

    const wrapper = mount(MonacoEditor, { props: { modelValue: 'print(1)' } })
    wrapper.unmount()

    resolveLoader({ editor: { create: createMock } })
    await flushPromises()

    expect(createMock).not.toHaveBeenCalled()
  })

  it('renders an offline textarea fallback when loader fails', async () => {
    initMock.mockRejectedValueOnce(new Error('CDN unreachable'))

    const wrapper = mount(MonacoEditor, { props: { modelValue: 'initial code' } })
    await flushPromises()

    const textarea = wrapper.find('textarea.monaco-fallback-textarea')
    expect(textarea.exists()).toBe(true)
    await textarea.setValue('updated code')
    expect(wrapper.emitted('update:modelValue')).toEqual([['updated code']])
  })

  it('reacts to readOnly and language changes and disposes listener and model on unmount', async () => {
    const modelDispose = vi.fn()
    const listenerDispose = vi.fn()
    const editorDispose = vi.fn()
    const updateOptions = vi.fn()
    const setModelLanguage = vi.fn()
    const fakeModel = { dispose: modelDispose }
    createMock.mockReturnValueOnce({
      getValue: () => 'print(1)',
      setValue: vi.fn(),
      updateOptions,
      getModel: () => fakeModel,
      dispose: editorDispose,
      onDidChangeModelContent: () => ({ dispose: listenerDispose }),
    })
    initMock.mockResolvedValueOnce({
      editor: {
        create: createMock,
        setModelLanguage,
      },
    })

    const wrapper = mount(MonacoEditor, {
      props: { modelValue: 'print(1)', language: 'python', readOnly: false },
    })
    await flushPromises()

    await wrapper.setProps({ readOnly: true, language: 'json' })
    expect(updateOptions).toHaveBeenCalledWith({ readOnly: true })
    expect(setModelLanguage).toHaveBeenCalledWith(fakeModel, 'json')

    wrapper.unmount()
    expect(listenerDispose).toHaveBeenCalledOnce()
    expect(editorDispose).toHaveBeenCalledOnce()
    expect(modelDispose).toHaveBeenCalledOnce()
  })
})
