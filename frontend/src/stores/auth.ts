import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '@/api'
import { useAiChatStore } from './aiChat'

export const useAuthStore = defineStore('auth', () => {
  // JWT 仅保存在同源 HttpOnly Cookie，前端不持有也不读取 token。
  const user = ref<{ id: number; username: string; email: string; role: string; is_active?: boolean } | null>(null)
  const initialized = ref(false)
  let sessionEpoch = 0

  async function login(username: string, password: string) {
    sessionEpoch += 1
    await authApi.login(username, password)
    if (!(await fetchMe())) {
      throw new Error('登录会话建立失败')
    }
  }

  async function fetchMe(): Promise<boolean> {
    const epoch = sessionEpoch
    const prevUserId = user.value?.id ?? null
    try {
      const nextUser = await authApi.me()
      if (epoch !== sessionEpoch) {
        return false
      }
      const nextUserId = nextUser?.id ?? null
      user.value = nextUser
      initialized.value = true
      if (prevUserId !== nextUserId) {
        useAiChatStore().reset()
      }
      return true
    } catch {
      if (epoch === sessionEpoch) {
        clearSession()
      }
      return false
    }
  }

  async function restoreSession() {
    if (!initialized.value) await fetchMe()
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch {
      // 服务端不可用时仍清理本地会话状态。
    }
    clearSession()
  }

  function clearSession() {
    sessionEpoch += 1
    user.value = null
    initialized.value = true
    useAiChatStore().reset()
  }

  return { user, initialized, login, logout, clearSession, fetchMe, restoreSession }
})
