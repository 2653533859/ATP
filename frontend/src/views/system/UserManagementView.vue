<template>
  <div class="page-shell system-page user-management-page">
    <div class="page-hero user-hero">
      <div class="user-hero-heading">
        <h2 class="page-title">{{ t('user_management.title') }}</h2>
      </div>
      <div class="user-management-actions">
        <a-button :disabled="!hasAdminAccess" data-test="user-default-password-btn" @click="openDefaultPassword">
          {{ t('user_management.set_default_password') }}
        </a-button>
        <a-button type="primary" :disabled="!hasAdminAccess" data-test="user-create-btn" @click="openCreate">
          <PlusOutlined /> {{ t('user_management.create') }}
        </a-button>
      </div>
    </div>

    <a-alert
      v-if="!hasAdminAccess"
      type="warning"
      show-icon
      data-test="user-permission-alert"
      :message="isEn ? 'Administrator permission is required to view or manage user accounts.' : '仅管理员可查看或管理平台用户账号，当前为只读受限状态。'"
    />

    <div class="page-toolbar user-toolbar" data-test="user-filter-toolbar">
      <div class="page-toolbar-main user-filter-controls">
        <a-input-search
          v-model:value="keyword"
          allow-clear
          class="user-search-input"
          :placeholder="t('user_management.search_placeholder')"
          :disabled="!hasAdminAccess"
          @search="loadUsers"
        />
        <a-select
          v-model:value="roleFilter"
          allow-clear
          class="user-filter-select"
          :placeholder="t('user_management.role')"
          :disabled="!hasAdminAccess"
          :options="roleFilterOptions"
        />
        <a-select
          v-model:value="statusFilter"
          allow-clear
          class="user-filter-select"
          :placeholder="t('user_management.status')"
          :disabled="!hasAdminAccess"
          :options="statusFilterOptions"
        />
      </div>
      <div class="user-toolbar-actions">
        <a-button type="primary" ghost :loading="loading" :disabled="!hasAdminAccess" data-test="user-query-btn" @click="loadUsers">
          {{ t('common.search') }}
        </a-button>
        <a-button :disabled="!hasAdminAccess || !hasActiveFilters" data-test="user-reset-btn" @click="resetFilters">
          {{ t('common.reset') }}
        </a-button>
        <a-button :loading="loading" :disabled="!hasAdminAccess" data-test="user-refresh-btn" @click="loadUsers">
          {{ t('common.refresh') }}
        </a-button>
      </div>
    </div>

    <a-card class="table-panel" :bordered="false">
      <a-table
        :data-source="filteredUsers"
        :columns="columns"
        :loading="loading"
        row-key="id"
        :pagination="{ pageSize: 20 }"
        :scroll="{ x: 760 }"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'username'">
            <div class="username-cell">
              <span class="username-text">{{ record.username }}</span>
              <a-tag v-if="isSelf(asUser(record))" color="blue">{{ t('user_management.current_account') }}</a-tag>
            </div>
          </template>
          <template v-else-if="column.key === 'role'">
            <a-tag>{{ roleLabel(record.role) }}</a-tag>
          </template>
          <template v-else-if="column.key === 'is_active'">
            <a-tag :color="record.is_active ? 'green' : 'default'">
              {{ record.is_active ? t('common.enabled') : t('common.disabled') }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'action'">
            <a-space size="small" wrap>
              <a-button type="link" size="small" :disabled="!hasAdminAccess" @click="openEdit(asUser(record))">
                {{ t('common.edit') }}
              </a-button>
              <a-tooltip v-if="deleteDisabledReason(asUser(record))" :title="deleteDisabledReason(asUser(record))">
                <a-button type="link" size="small" danger disabled>
                  {{ t('common.delete') }}
                </a-button>
              </a-tooltip>
              <a-popconfirm
                v-else
                :title="t('user_management.delete_confirm_title', { username: record.username })"
                :description="t('user_management.delete_confirm_desc')"
                :ok-text="t('common.delete')"
                :cancel-text="t('common.cancel')"
                ok-type="danger"
                :disabled="!hasAdminAccess"
                @confirm="handleDelete(asUser(record))"
              >
                <a-button type="link" size="small" danger :disabled="!hasAdminAccess" :loading="deletingId === record.id">
                  {{ t('common.delete') }}
                </a-button>
              </a-popconfirm>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>

    <a-modal
      v-model:open="defaultPasswordOpen"
      :title="t('user_management.set_default_password')"
      :confirm-loading="defaultPasswordSaving"
      @ok="saveDefaultPassword"
    >
      <a-form layout="vertical">
        <a-form-item :label="t('user_management.new_default_password')" :help="t('user_management.default_password_hint')" required>
          <a-input-password v-model:value="defaultPassword" v-model:visible="defaultPasswordVisible" autocomplete="new-password" :minlength="8" :maxlength="128" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="modalOpen"
      :title="editing ? t('user_management.edit') : t('user_management.create')"
      :confirm-loading="saving"
      @ok="handleSave"
    >
      <a-alert
        v-if="editingSelf"
        type="info"
        show-icon
        :message="t('user_management.self_edit_hint')"
        class="modal-alert-gap"
      />
      <a-form layout="vertical">
        <a-form-item :label="t('user_management.username')" required>
          <a-input v-model:value="form.username" autocomplete="username" :disabled="editingSelf" />
        </a-form-item>
        <a-form-item :label="t('user_management.email')" required>
          <a-input v-model:value="form.email" type="email" autocomplete="email" />
        </a-form-item>
        <a-form-item
          :label="editing ? t('user_management.password_optional') : t('user_management.password')"
          :help="t('user_management.password_hint')"
          :required="!editing"
        >
          <a-input-password
            v-model:value="form.password"
            autocomplete="new-password"
            :minlength="8"
            :maxlength="128"
          />
        </a-form-item>
        <a-form-item :label="t('user_management.role')" required>
          <a-select v-model:value="form.role" style="width: 100%" :disabled="editingSelf">
            <a-select-option value="admin">{{ roleLabel('admin') }}</a-select-option>
            <a-select-option value="engineer">{{ roleLabel('engineer') }}</a-select-option>
            <a-select-option value="tester">{{ roleLabel('tester') }}</a-select-option>
            <a-select-option value="viewer">{{ roleLabel('viewer') }}</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item :label="t('user_management.status')">
          <a-switch v-model:checked="form.is_active" :disabled="editingSelf" />
        </a-form-item>
      </a-form>
    </a-modal>

    <a-modal
      v-model:open="deleteConflictOpen"
      :title="t('user_management.delete_conflict_title')"
    >
      <a-alert type="warning" show-icon :message="conflictDetail" class="modal-alert-gap-sm" />
      <p v-if="conflictUser && !conflictUser.is_active" class="muted-text">
        {{ t('user_management.delete_conflict_already_disabled') }}
      </p>
      <template #footer>
        <a-button @click="deleteConflictOpen = false">{{ t('common.cancel') }}</a-button>
        <a-button
          v-if="conflictUser?.is_active"
          type="primary"
          danger
          :loading="disablingConflict"
          @click="disableConflictUser"
        >
          {{ t('user_management.disable_instead') }}
        </a-button>
      </template>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined } from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { userApi, type AdminUserItem } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { extractApiError } from '@/utils/apiError'
import { canManageSystem } from '@/utils/permissions'

const i18n = useI18n()
const { t } = i18n
const isEn = computed(() => (i18n as { locale?: { value?: string } }).locale?.value === 'en-US')
const auth = useAuthStore()
const asUser = (record: unknown) => record as AdminUserItem
const hasAdminAccess = computed(() => canManageSystem(auth.user?.role))
const users = ref<AdminUserItem[]>([])
const loading = ref(false)
const saving = ref(false)
const deletingId = ref<number | null>(null)
const modalOpen = ref(false)
const editing = ref<AdminUserItem | null>(null)
const defaultPasswordOpen = ref(false)
const defaultPasswordSaving = ref(false)
const defaultPassword = ref('')
const defaultPasswordVisible = ref(false)
const deleteConflictOpen = ref(false)
const conflictUser = ref<AdminUserItem | null>(null)
const conflictDetail = ref('')
const disablingConflict = ref(false)
let defaultPasswordRequest = 0
let initialPasswordRequest = 0
let loadSeq = 0
const keyword = ref('')
const loadedKeyword = ref('')
const roleFilter = ref<AdminUserItem['role'] | undefined>(undefined)
const statusFilter = ref<'active' | 'disabled' | undefined>(undefined)
const form = reactive({
  username: '',
  email: '',
  password: '',
  role: 'tester' as AdminUserItem['role'],
  is_active: true,
})

const roleFilterOptions = computed(() => [
  { label: roleLabel('admin'), value: 'admin' },
  { label: roleLabel('engineer'), value: 'engineer' },
  { label: roleLabel('tester'), value: 'tester' },
  { label: roleLabel('viewer'), value: 'viewer' },
])

const statusFilterOptions = computed(() => [
  { label: t('common.enabled'), value: 'active' },
  { label: t('common.disabled'), value: 'disabled' },
])

const hasActiveFilters = computed(() => Boolean(keyword.value.trim() || roleFilter.value || statusFilter.value))

const filteredUsers = computed(() =>
  users.value.filter((item) => {
    if (roleFilter.value && item.role !== roleFilter.value) return false
    if (statusFilter.value === 'active' && !item.is_active) return false
    if (statusFilter.value === 'disabled' && item.is_active) return false
    return true
  }),
)

const columns = computed(() => [
  { title: t('user_management.username'), dataIndex: 'username', key: 'username', minWidth: 180 },
  { title: t('user_management.email'), dataIndex: 'email', key: 'email', minWidth: 200 },
  { title: t('user_management.role'), dataIndex: 'role', key: 'role', width: 130 },
  { title: t('user_management.status'), dataIndex: 'is_active', key: 'is_active', width: 100 },
  { title: t('common.actions'), key: 'action', width: 150 },
])

const activeAdminCount = computed(() => users.value.filter((item) => item.role === 'admin' && item.is_active).length)
const editingSelf = computed(() => Boolean(editing.value && isSelf(editing.value)))

function isSelf(user: AdminUserItem): boolean {
  return Boolean(auth.user?.id && user.id === auth.user.id)
}

function isLastActiveAdmin(user: AdminUserItem): boolean {
  if (loadedKeyword.value) return false
  return user.role === 'admin' && user.is_active && activeAdminCount.value <= 1
}

function deleteDisabledReason(user: AdminUserItem): string {
  if (!hasAdminAccess.value) {
    return isEn.value ? 'Administrator permission required' : '仅管理员可执行删除操作'
  }
  if (isSelf(user)) return t('user_management.cannot_delete_self')
  if (isLastActiveAdmin(user)) return t('user_management.cannot_delete_last_admin')
  return ''
}

function roleLabel(role: string) {
  return t(`user_management.roles.${role}`)
}

async function openDefaultPassword() {
  if (!hasAdminAccess.value) return
  const request = ++defaultPasswordRequest
  defaultPassword.value = ''
  defaultPasswordVisible.value = false
  defaultPasswordOpen.value = true
  try {
    const { password } = await userApi.initialPassword()
    if (request === defaultPasswordRequest && defaultPasswordOpen.value && !defaultPassword.value) {
      defaultPassword.value = password
    }
  } catch {
    if (request === defaultPasswordRequest && defaultPasswordOpen.value) {
      message.warning(t('user_management.default_password_unavailable'))
    }
  }
}

async function saveDefaultPassword() {
  if (!hasAdminAccess.value) return
  if (defaultPassword.value.length < 8 || defaultPassword.value.length > 128) {
    message.warning(t('user_management.default_password_length'))
    return
  }
  defaultPasswordSaving.value = true
  try {
    await userApi.updateInitialPassword(defaultPassword.value)
    defaultPassword.value = ''
    defaultPasswordOpen.value = false
    message.success(t('user_management.default_password_saved'))
  } catch (error: unknown) {
    message.error(errorMessage(error))
  } finally {
    defaultPasswordSaving.value = false
  }
}

function resetForm() {
  form.username = ''
  form.email = ''
  form.password = ''
  form.role = 'tester'
  form.is_active = true
}

async function openCreate() {
  if (!hasAdminAccess.value) return
  const request = ++initialPasswordRequest
  editing.value = null
  resetForm()
  modalOpen.value = true
  try {
    const { password } = await userApi.initialPassword()
    if (request === initialPasswordRequest && modalOpen.value && !editing.value && !form.password) {
      form.password = password
    }
  } catch {
    if (request === initialPasswordRequest && modalOpen.value && !editing.value) {
      message.warning(t('user_management.default_password_unavailable'))
    }
  }
}

function openEdit(user: AdminUserItem) {
  if (!hasAdminAccess.value) return
  initialPasswordRequest++
  editing.value = user
  form.username = user.username
  form.email = user.email
  form.password = ''
  form.role = user.role
  form.is_active = user.is_active
  modalOpen.value = true
}

function errorMessage(error: unknown, fallback = t('user_management.save_failed')) {
  return extractApiError(error, fallback)
}

async function loadUsers() {
  if (!hasAdminAccess.value) return
  const seq = ++loadSeq
  const queryKeyword = keyword.value.trim() || undefined
  loading.value = true
  try {
    const result = await userApi.list(queryKeyword)
    if (seq !== loadSeq) return
    users.value = result
    loadedKeyword.value = queryKeyword ?? ''
  } catch (error: unknown) {
    if (seq !== loadSeq) return
    message.error(errorMessage(error))
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

async function resetFilters() {
  keyword.value = ''
  roleFilter.value = undefined
  statusFilter.value = undefined
  await loadUsers()
}

async function handleSave() {
  if (!hasAdminAccess.value) return
  if (!form.username.trim() || !form.email.trim() || (!editing.value && !form.password)) {
    message.warning(t('user_management.required_hint'))
    return
  }
  if (form.password && form.password.length < 8) {
    message.warning(t('user_management.password_too_short'))
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      const payload = editingSelf.value
        ? {
            email: form.email.trim(),
            ...(form.password ? { password: form.password } : {}),
          }
        : {
            username: form.username.trim(),
            email: form.email.trim(),
            role: form.role,
            is_active: form.is_active,
            ...(form.password ? { password: form.password } : {}),
          }
      await userApi.update(editing.value.id, payload)
    } else {
      await userApi.create({
        username: form.username.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role,
        is_active: form.is_active,
      })
    }
    message.success(t('user_management.saved'))
    modalOpen.value = false
    await loadUsers()
  } catch (error: unknown) {
    message.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

function isConflictError(error: unknown): boolean {
  if (typeof error === 'object' && error !== null) {
    const typed = error as { status?: unknown; response?: { status?: unknown } }
    if (typed.status === 409 || typed.response?.status === 409) {
      return true
    }
  }
  return false
}

async function handleDelete(user: AdminUserItem) {
  const disabledReason = deleteDisabledReason(user)
  if (disabledReason) {
    message.warning(disabledReason)
    return
  }
  deletingId.value = user.id
  try {
    await userApi.delete(user.id)
    message.success(t('user_management.deleted'))
    await loadUsers()
  } catch (error: unknown) {
    const detail = errorMessage(error, t('user_management.delete_failed'))
    if (isConflictError(error)) {
      conflictUser.value = user
      conflictDetail.value = detail
      deleteConflictOpen.value = true
    } else {
      message.error(detail)
    }
  } finally {
    deletingId.value = null
  }
}

async function disableConflictUser() {
  if (!hasAdminAccess.value) return
  const target = conflictUser.value
  if (!target) return
  disablingConflict.value = true
  try {
    await userApi.update(target.id, { is_active: false })
    message.success(t('user_management.disabled_success', { username: target.username }))
    deleteConflictOpen.value = false
    await loadUsers()
  } catch (error: unknown) {
    message.error(errorMessage(error))
  } finally {
    disablingConflict.value = false
  }
}

onMounted(() => {
  if (!hasAdminAccess.value) return
  void loadUsers()
})
</script>

<style scoped>
.user-hero {
  flex-wrap: wrap;
}

.user-hero-heading {
  min-width: 0;
}

.user-management-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.user-toolbar {
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-3);
}

.user-filter-controls {
  flex: 1 1 360px;
  min-width: 0;
}

.user-search-input {
  flex: 1 1 220px;
  min-width: 180px;
  max-width: 300px;
}

.user-filter-select {
  flex: 0 1 150px;
  min-width: 130px;
}

.user-toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.username-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}

.username-text {
  min-width: 0;
  overflow-wrap: anywhere;
  word-break: break-word;
  color: var(--c-text);
  font-weight: 500;
}

.modal-alert-gap {
  margin-bottom: var(--space-4);
}

.modal-alert-gap-sm {
  margin-bottom: var(--space-3);
}
</style>
