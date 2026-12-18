import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import UserManagementView from './UserManagementView.vue'

const {
  userList,
  userCreate,
  userUpdate,
  userDelete,
  initialPassword,
  updateInitialPassword,
  authUserState,
  messageError,
  messageSuccess,
  messageWarning,
} = vi.hoisted(() => ({
  userList: vi.fn(),
  userCreate: vi.fn(),
  userUpdate: vi.fn(),
  userDelete: vi.fn(),
  initialPassword: vi.fn(),
  updateInitialPassword: vi.fn(),
  authUserState: { value: { id: 99, username: 'current-admin', role: 'admin' } as { id: number; username: string; role: string } | null },
  messageError: vi.fn(),
  messageSuccess: vi.fn(),
  messageWarning: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@ant-design/icons-vue', () => ({ PlusOutlined: defineComponent({ name: 'PlusOutlined', setup: () => () => null }) }))
vi.mock('ant-design-vue', () => ({
  message: { error: messageError, success: messageSuccess, warning: messageWarning },
}))
vi.mock('@/api', () => ({
  userApi: {
    list: userList,
    create: userCreate,
    update: userUpdate,
    delete: userDelete,
    initialPassword,
    updateInitialPassword,
  },
}))
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get user() {
      return authUserState.value
    },
  }),
}))

const passthrough = defineComponent({
  setup: (_props, { slots }) => () => h('div', slots.default?.()),
})

const USERS = [
  { id: 1, username: 'admin', email: 'admin@example.com', role: 'admin' as const, is_active: true },
  { id: 2, username: 'tester', email: 'tester@example.com', role: 'tester' as const, is_active: false },
]

function mountPage() {
  const names = [
    'AAlert', 'ACard', 'AForm', 'AFormItem', 'AInput', 'AInputSearch', 'AInputPassword', 'AModal',
    'APopconfirm', 'ASelect', 'ASelectOption', 'ASpace', 'ASwitch', 'ATable', 'ATag', 'ATooltip',
  ]
  const AButton = defineComponent({
    name: 'AButton',
    props: { disabled: Boolean },
    emits: ['click'],
    setup: (props, { slots, attrs, emit }) => () =>
      h('button', { ...attrs, disabled: props.disabled, onClick: (e: MouseEvent) => emit('click', e) }, slots.default?.()),
  })
  return mount(UserManagementView, {
    global: {
      stubs: {
        ...Object.fromEntries(names.map((name) => [name, passthrough])),
        AButton,
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  authUserState.value = { id: 99, username: 'current-admin', role: 'admin' }
  userList.mockResolvedValue(USERS)
  userCreate.mockResolvedValue(USERS[0])
  userUpdate.mockResolvedValue(USERS[0])
  userDelete.mockResolvedValue(undefined)
  initialPassword.mockResolvedValue({ password: 'example-default' })
  updateInitialPassword.mockResolvedValue({ success: true })
})

describe('UserManagementView', () => {
  it('validates and saves a new default password', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    await vm.openDefaultPassword()
    expect(vm.defaultPassword).toBe('example-default')
    expect(vm.defaultPasswordVisible).toBe(false)
    vm.defaultPassword = 'short'
    await vm.saveDefaultPassword()
    expect(updateInitialPassword).not.toHaveBeenCalled()
    expect(messageWarning).toHaveBeenCalledWith('user_management.default_password_length')
    vm.defaultPassword = 'new-default-password'
    await vm.saveDefaultPassword()
    expect(updateInitialPassword).toHaveBeenCalledWith('new-default-password')
    expect(vm.defaultPasswordOpen).toBe(false)
    expect(vm.defaultPassword).toBe('')
    wrapper.unmount()
  })
  it('does not replace a manually entered default when loading finishes late', async () => {
    let resolvePassword!: (result: { password: string }) => void
    initialPassword.mockReturnValueOnce(new Promise((resolve) => { resolvePassword = resolve }))
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    const opening = vm.openDefaultPassword()
    vm.defaultPassword = 'custom-password'
    resolvePassword({ password: 'example-default' })
    await opening
    expect(vm.defaultPassword).toBe('custom-password')
    wrapper.unmount()
  })
  it('loads users, maps roles and opens create/edit forms', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(userList).toHaveBeenCalledWith(undefined)
    expect(vm.users).toEqual(USERS)
    expect(vm.roleLabel('admin')).toBe('user_management.roles.admin')
    expect(vm.roleLabel('unknown')).toBe('user_management.roles.unknown')

    vm.keyword = ' tester '
    await vm.loadUsers()
    expect(userList).toHaveBeenLastCalledWith('tester')

    await vm.openCreate()
    expect(vm.editing).toBe(null)
    expect(vm.modalOpen).toBe(true)
    expect(vm.form.role).toBe('tester')
    expect(vm.form.is_active).toBe(true)
    expect(vm.form.password).toBe('example-default')

    vm.openEdit(USERS[1])
    expect(vm.editing.id).toBe(2)
    expect(vm.form.username).toBe('tester')
    expect(vm.form.email).toBe('tester@example.com')
    expect(vm.form.password).toBe('')
    expect(vm.form.is_active).toBe(false)
  })

  it('validates required fields and password length before saving', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('user_management.required_hint')
    expect(userCreate).not.toHaveBeenCalled()

    vm.form.username = 'admin'
    vm.form.email = 'admin@example.com'
    vm.form.password = 'short'
    await vm.handleSave()
    expect(messageWarning).toHaveBeenCalledWith('user_management.password_too_short')
    expect(userCreate).not.toHaveBeenCalled()
  })

  it('creates and updates users, then reports API failures', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    await vm.openCreate()
    vm.form.username = ' new-user '
    vm.form.email = 'new@example.com'
    vm.form.password = 'password-123'
    vm.form.role = 'engineer'
    vm.form.is_active = false
    await vm.handleSave()
    expect(userCreate).toHaveBeenCalledWith({
      username: 'new-user',
      email: 'new@example.com',
      password: 'password-123',
      role: 'engineer',
      is_active: false,
    })
    expect(messageSuccess).toHaveBeenCalledWith('user_management.saved')
    expect(vm.modalOpen).toBe(false)

    vm.openEdit(USERS[0])
    vm.form.username = 'updated'
    vm.form.email = 'updated@example.com'
    vm.form.password = 'new-password-123'
    vm.form.role = 'viewer'
    vm.form.is_active = false
    await vm.handleSave()
    expect(userUpdate).toHaveBeenCalledWith(1, {
      username: 'updated',
      email: 'updated@example.com',
      role: 'viewer',
      is_active: false,
      password: 'new-password-123',
    })

    vm.openEdit(USERS[0])
    vm.form.username = 'without-password'
    vm.form.email = 'without-password@example.com'
    await vm.handleSave()
    expect(userUpdate).toHaveBeenLastCalledWith(1, {
      username: 'without-password',
      email: 'without-password@example.com',
      role: 'admin',
      is_active: true,
    })

    userUpdate.mockRejectedValueOnce(new Error('update failed'))
    await vm.handleSave()
    expect(messageError).toHaveBeenCalledWith('update failed')
    expect(vm.saving).toBe(false)

    userList.mockRejectedValueOnce(new Error('list failed'))
    await vm.loadUsers()
    expect(messageError).toHaveBeenCalledWith('list failed')
    expect(vm.loading).toBe(false)

    userList.mockRejectedValueOnce('list string failure')
    await vm.loadUsers()
    expect(messageError).toHaveBeenCalledWith('list string failure')

    userList.mockRejectedValueOnce({ code: 'unknown' })
    await vm.loadUsers()
    expect(messageError).toHaveBeenCalledWith('user_management.save_failed')
  })

  it('does not overwrite a password entered while the default is loading', async () => {
    let resolvePassword!: (result: { password: string }) => void
    initialPassword.mockReturnValueOnce(new Promise((resolve) => { resolvePassword = resolve }))
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any
    const opening = vm.openCreate()
    vm.form.password = 'custom-password'
    resolvePassword({ password: 'example-default' })
    await opening
    expect(vm.form.password).toBe('custom-password')
    wrapper.unmount()
  })

  it('deletes unused users and disables self or last active admin deletion', async () => {
    authUserState.value = { id: 1, username: 'admin', role: 'admin' }
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.deleteDisabledReason(USERS[0])).toBe('user_management.cannot_delete_self')
    expect(vm.deleteDisabledReason(USERS[1])).toBe('')

    await vm.handleDelete(USERS[0])
    expect(userDelete).not.toHaveBeenCalled()
    expect(messageWarning).toHaveBeenCalledWith('user_management.cannot_delete_self')

    await vm.handleDelete(USERS[1])
    expect(userDelete).toHaveBeenCalledWith(2)
    expect(messageSuccess).toHaveBeenCalledWith('user_management.deleted')

    authUserState.value = { id: 99, username: 'other', role: 'admin' }
    expect(vm.deleteDisabledReason(USERS[0])).toBe('user_management.cannot_delete_last_admin')
    wrapper.unmount()
  })

  it('guides disabling the account when delete hits a 409 historical asset conflict', async () => {
    const activeEngineer = { id: 3, username: 'eng', email: 'eng@example.com', role: 'engineer' as const, is_active: true }
    userList.mockResolvedValue([...USERS, activeEngineer])
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    userDelete.mockRejectedValueOnce({
      status: 409,
      response: {
        status: 409,
        data: { detail: 'User still owns historical project assets (1 project)' },
      },
    })
    await vm.handleDelete(activeEngineer)

    expect(vm.deleteConflictOpen).toBe(true)
    expect(vm.conflictUser).toEqual(activeEngineer)
    expect(vm.conflictDetail).toContain('1 project')

    await vm.disableConflictUser()
    expect(userUpdate).toHaveBeenCalledWith(3, { is_active: false })
    expect(messageSuccess).toHaveBeenCalledWith('user_management.disabled_success')
    expect(vm.deleteConflictOpen).toBe(false)
    wrapper.unmount()
  })

  it('restricts editing current signed-in admin to email and password only', async () => {
    authUserState.value = { id: 1, username: 'admin', role: 'admin' }
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openEdit(USERS[0])
    expect(vm.editingSelf).toBe(true)
    vm.form.email = 'self-new@example.com'
    await vm.handleSave()

    expect(userUpdate).toHaveBeenCalledWith(1, { email: 'self-new@example.com' })
    wrapper.unmount()
  })

  it('skips loading user list and disables management controls when mounted by a non-admin user', async () => {
    authUserState.value = { id: 2, username: 'tester', role: 'tester' }
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(userList).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="user-permission-alert"]').exists()).toBe(true)
    expect((wrapper.find('[data-test="user-create-btn"]').element as HTMLButtonElement).disabled).toBe(true)
    expect((wrapper.find('[data-test="user-default-password-btn"]').element as HTMLButtonElement).disabled).toBe(true)

    await vm.openCreate()
    expect(vm.modalOpen).toBe(false)
    await vm.openDefaultPassword()
    expect(vm.defaultPasswordOpen).toBe(false)
    wrapper.unmount()
  })

  it('filters users by role/status and resets filters cleanly', async () => {
    const wrapper = mountPage()
    await flushPromises()
    const vm = wrapper.vm as any

    expect(vm.filteredUsers).toHaveLength(2)
    vm.roleFilter = 'tester'
    expect(vm.filteredUsers).toEqual([USERS[1]])

    vm.roleFilter = undefined
    vm.statusFilter = 'active'
    expect(vm.filteredUsers).toEqual([USERS[0]])

    vm.keyword = 'admin'
    await vm.resetFilters()
    expect(vm.keyword).toBe('')
    expect(vm.roleFilter).toBeUndefined()
    expect(vm.statusFilter).toBeUndefined()
    expect(userList).toHaveBeenLastCalledWith(undefined)
    wrapper.unmount()
  })

  it('blocks admin controls and API calls when auth.user is null or non-admin', async () => {
    for (const nextUser of [null, { id: 8, username: 'viewer', role: 'viewer' }]) {
      vi.clearAllMocks()
      authUserState.value = nextUser
      const wrapper = mountPage()
      await flushPromises()
      const vm = wrapper.vm as any

      expect(vm.hasAdminAccess).toBe(false)
      expect(userList).not.toHaveBeenCalled()
      expect(wrapper.find('[data-test="user-permission-alert"]').exists()).toBe(true)
      expect((wrapper.find('[data-test="user-create-btn"]').element as HTMLButtonElement).disabled).toBe(true)
      expect((wrapper.find('[data-test="user-default-password-btn"]').element as HTMLButtonElement).disabled).toBe(true)
      expect((wrapper.find('[data-test="user-query-btn"]').element as HTMLButtonElement).disabled).toBe(true)
      expect((wrapper.find('[data-test="user-refresh-btn"]').element as HTMLButtonElement).disabled).toBe(true)

      await vm.loadUsers()
      await vm.openCreate()
      await vm.openDefaultPassword()
      vm.defaultPassword = 'password-123'
      await vm.saveDefaultPassword()
      vm.form.username = 'x'
      vm.form.email = 'x@example.com'
      vm.form.password = 'password-123'
      await vm.handleSave()
      vm.conflictUser = USERS[0]
      await vm.disableConflictUser()

      expect(userList).not.toHaveBeenCalled()
      expect(initialPassword).not.toHaveBeenCalled()
      expect(updateInitialPassword).not.toHaveBeenCalled()
      expect(userCreate).not.toHaveBeenCalled()
      expect(userUpdate).not.toHaveBeenCalled()
      wrapper.unmount()
    }
  })

  it('discards stale loadUsers responses and avoids false isLastActiveAdmin when filtered by keyword', async () => {
    let resolveSlow!: (rows: typeof USERS) => void
    userList.mockReturnValueOnce(new Promise((resolve) => { resolveSlow = resolve }))
    const wrapper = mountPage()
    const vm = wrapper.vm as any

    userList.mockResolvedValueOnce([USERS[0]])
    vm.keyword = 'admin'
    await vm.loadUsers()
    expect(vm.users).toEqual([USERS[0]])
    expect(vm.isLastActiveAdmin(USERS[0])).toBe(false)
    expect(vm.deleteDisabledReason(USERS[0])).toBe('')

    resolveSlow(USERS)
    await flushPromises()
    expect(vm.users).toEqual([USERS[0]])

    userList.mockResolvedValueOnce([USERS[0]])
    vm.keyword = ''
    await vm.loadUsers()
    expect(vm.isLastActiveAdmin(USERS[0])).toBe(true)
    expect(vm.deleteDisabledReason(USERS[0])).toBe('user_management.cannot_delete_last_admin')
    wrapper.unmount()
  })
})
