import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import LoginView from './LoginView.vue'

const { getLocale, login, messageError, push, routeQuery, setLocale } = vi.hoisted(() => ({
  getLocale: vi.fn(() => 'zh-CN'),
  login: vi.fn(),
  messageError: vi.fn(),
  push: vi.fn(),
  routeQuery: {} as Record<string, unknown>,
  setLocale: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: routeQuery }),
  useRouter: () => ({ push }),
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ login }),
}))

vi.mock('@/locales', () => ({
  getLocale,
  setLocale,
}))

vi.mock('ant-design-vue', () => ({
  message: { error: messageError },
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))

const formValidateFields = vi.fn().mockResolvedValue(undefined)

const FormStub = defineComponent({
  emits: ['finish', 'validate'],
  setup(_props, { emit, expose, slots }) {
    expose({ validateFields: formValidateFields })
    return () =>
      h(
        'form',
        {
          'data-test': 'login-form',
          onSubmit: (e: Event) => {
            e.preventDefault()
            emit('finish')
          },
        },
        slots.default?.(),
      )
  },
})

const FormItemStub = defineComponent({
  name: 'AFormItem',
  props: ['name', 'rules'],
  template: '<div><slot /></div>',
})

const InputStub = defineComponent({
  props: ['value'],
  emits: ['update:value'],
  template: '<input data-test="username" :value="value" @input="$emit(\'update:value\', $event.target.value)" />',
})

const PasswordStub = defineComponent({
  props: ['value'],
  emits: ['update:value'],
  template: '<input data-test="password" :value="value" @input="$emit(\'update:value\', $event.target.value)" />',
})

const ButtonStub = defineComponent({
  props: ['loading'],
  template: '<button data-test="submit" type="submit" :data-loading="String(Boolean(loading))"><slot /></button>',
})

function mountPage() {
  return mount(LoginView, {
    global: {
      stubs: {
        AForm: FormStub,
        AFormItem: FormItemStub,
        AInput: InputStub,
        AInputPassword: PasswordStub,
        AButton: ButtonStub,
        ARadioGroup: { template: '<div><slot /></div>' },
        ARadioButton: { template: '<button type="button"><slot /></button>' },
        UserOutlined: true,
        LockOutlined: true,
        ThunderboltFilled: true,
      },
    },
  })
}

describe('LoginView', () => {
  beforeEach(() => {
    formValidateFields.mockClear()
    login.mockReset()
    messageError.mockReset()
    push.mockReset()
    setLocale.mockReset()
    getLocale.mockReturnValue('zh-CN')
    for (const key of Object.keys(routeQuery)) delete routeQuery[key]
  })

  it('declares required validation for username and password', () => {
    const items = mountPage().findAllComponents(FormItemStub)

    expect(items).toHaveLength(3)
    expect(items[0].props('rules')).toEqual([{ required: true, message: 'login.required_username' }])
    expect(items[1].props('rules')).toEqual([{ required: true, message: 'login.required_password' }])
  })

  it('submits credentials, shows loading, and honors the redirect query', async () => {
    let resolveLogin!: () => void
    login.mockReturnValue(new Promise<void>((resolve) => {
      resolveLogin = resolve
    }))
    routeQuery.redirect = '/cases?project_id=7'
    const wrapper = mountPage()

    await wrapper.find('[data-test="username"]').setValue('alice')
    await wrapper.find('[data-test="password"]').setValue('secret')
    await wrapper.find('[data-test="login-form"]').trigger('submit')

    expect(login).toHaveBeenCalledWith('alice', 'secret')
    expect(wrapper.find('[data-test="submit"]').attributes('data-loading')).toBe('true')

    resolveLogin()
    await flushPromises()

    expect(push).toHaveBeenCalledWith('/cases?project_id=7')
    expect(wrapper.find('[data-test="submit"]').attributes('data-loading')).toBe('false')
  })

  it('redirects to the application root when no redirect query is present', async () => {
    login.mockResolvedValue(undefined)
    const wrapper = mountPage()

    await wrapper.find('[data-test="login-form"]').trigger('submit')
    await flushPromises()

    expect(push).toHaveBeenCalledWith('/')
  })

  it('reports login failures, clears loading, and does not navigate', async () => {
    login.mockRejectedValue(new Error('invalid credentials'))
    const wrapper = mountPage()

    await wrapper.find('[data-test="login-form"]').trigger('submit')
    await flushPromises()

    expect(messageError).toHaveBeenCalledWith('invalid credentials')
    expect(push).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="submit"]').attributes('data-loading')).toBe('false')
  })

  it('revalidates only failed fields when switching locale after validation failure', async () => {
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    await vm.onLocaleChange('en-US')
    expect(setLocale).toHaveBeenCalledWith('en-US')
    expect(formValidateFields).not.toHaveBeenCalled()

    wrapper.findComponent(FormStub).vm.$emit('validate', 'username', false)
    await vm.onLocaleChange('zh-CN')
    expect(setLocale).toHaveBeenLastCalledWith('zh-CN')
    expect(formValidateFields).toHaveBeenCalledWith(['username'])

    formValidateFields.mockClear()
    wrapper.findComponent(FormStub).vm.$emit('validate', 'username', true)
    await vm.onLocaleChange('en-US')
    expect(formValidateFields).not.toHaveBeenCalled()
  })
})
