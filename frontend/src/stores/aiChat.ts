import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { AiChatActionProposal, AiChatToolEvent } from '@/api/aiChat'
import { useAuthStore } from './auth'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  reasoning?: string
  time: string
  toolEvents?: AiChatToolEvent[]
  actionProposal?: AiChatActionProposal
}

export interface ChatSession {
  id: string
  title: string
  messages: ChatMessage[]
  projectId?: number
  updatedAt: string
}

const STORAGE_KEY = 'atp_ai_chat_sessions'
const ACTIVE_KEY = 'atp_ai_chat_active_id'

// 会话含项目名、粘贴的凭据等敏感内容；按用户分区，未登录时拒绝读写 localStorage，避免共享浏览器上串号。
function storageKeys(): { sessions: string; active: string } | null {
  const userId = useAuthStore().user?.id
  if (userId == null) return null
  return { sessions: `${STORAGE_KEY}:${userId}`, active: `${ACTIVE_KEY}:${userId}` }
}

function nowTime(): string {
  const d = new Date()
  return `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}:${d.getSeconds().toString().padStart(2, '0')}`
}

export const useAiChatStore = defineStore('aiChat', () => {
  const sessions = ref<ChatSession[]>([])
  const currentSessionId = ref<string>('')
  const loadedUserId = ref<number | null | undefined>(undefined)

  const currentSession = computed(() => {
    return sessions.value.find((s) => s.id === currentSessionId.value) || null
  })

  const currentMessages = computed(() => {
    return currentSession.value?.messages || []
  })

  function reset() {
    sessions.value = []
    currentSessionId.value = ''
    loadedUserId.value = undefined
  }

  function loadFromStorage() {
    const currentUserId = useAuthStore().user?.id ?? null
    if (loadedUserId.value === currentUserId) return
    sessions.value = []
    currentSessionId.value = ''
    loadedUserId.value = currentUserId
    const keys = storageKeys()
    if (!keys) {
      createSession()
      return
    }
    try {
      const raw = localStorage.getItem(keys.sessions)
      if (raw) {
        const parsed = JSON.parse(raw) as unknown
        if (Array.isArray(parsed)) {
          sessions.value = parsed.filter(
            (item): item is ChatSession =>
              typeof item === 'object' &&
              item !== null &&
              typeof item.id === 'string' &&
              typeof item.title === 'string' &&
              Array.isArray(item.messages)
          )
          for (const session of sessions.value) {
            if (!session.messages.length && session.title === '新对话') session.title = ''
            for (const msg of session.messages) {
              if (msg.actionProposal?.status === 'executing') {
                msg.actionProposal.status = 'failed'
              }
            }
          }
        }
      }

      const activeId = localStorage.getItem(keys.active)
      if (activeId && sessions.value.some((s) => s.id === activeId)) {
        currentSessionId.value = activeId
      } else if (sessions.value.length > 0) {
        currentSessionId.value = sessions.value[0].id
      } else {
        createSession()
      }
    } catch {
      if (sessions.value.length === 0) {
        createSession()
      }
    }
  }

  function saveToStorage() {
    const currentUserId = useAuthStore().user?.id ?? null
    if (loadedUserId.value === undefined || loadedUserId.value !== currentUserId) {
      return
    }
    const keys = storageKeys()
    if (!keys) return
    try {
      const serializableSessions = sessions.value.map((session) => ({
        ...session,
        messages: session.messages.map((msg) =>
          msg.actionProposal?.status === 'executing'
            ? { ...msg, actionProposal: { ...msg.actionProposal, status: 'failed' as const } }
            : msg,
        ),
      }))
      localStorage.setItem(keys.sessions, JSON.stringify(serializableSessions))
      localStorage.setItem(keys.active, currentSessionId.value)
    } catch {
      // 容错处理
    }
  }

  function createSession(title = '', projectId?: number): ChatSession {
    const newSession: ChatSession = {
      id: `session-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      title,
      messages: [],
      projectId,
      updatedAt: new Date().toISOString(),
    }
    sessions.value.unshift(newSession)
    currentSessionId.value = newSession.id
    saveToStorage()
    return newSession
  }

  function switchSession(id: string) {
    if (sessions.value.some((s) => s.id === id)) {
      currentSessionId.value = id
      saveToStorage()
    }
  }

  function deleteSession(id: string) {
    const idx = sessions.value.findIndex((s) => s.id === id)
    if (idx !== -1) {
      sessions.value.splice(idx, 1)
      if (currentSessionId.value === id) {
        if (sessions.value.length > 0) {
          currentSessionId.value = sessions.value[0].id
        } else {
          createSession()
        }
      }
      saveToStorage()
    }
  }

  function appendMessage(role: 'user' | 'assistant', text: string, sessionId?: string): ChatMessage | null {
    const session = sessionId
      ? sessions.value.find((s) => s.id === sessionId) ?? null
      : (currentSession.value ?? createSession())
    if (!session) {
      return null
    }

    const msg: ChatMessage = {
      id: `msg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      role,
      text,
      time: nowTime(),
    }

    session.messages.push(msg)
    session.updatedAt = new Date().toISOString()

    // 若是用户首次发言且为默认标题，根据问题提炼会话标题
    if (role === 'user' && !session.title) {
      session.title = text.slice(0, 24).trim()
    }

    saveToStorage()
    return session.messages[session.messages.length - 1]
  }

  function clearCurrentMessages() {
    const session = currentSession.value
    if (session) {
      session.messages = []
      session.title = ''
      session.updatedAt = new Date().toISOString()
      saveToStorage()
    }
  }

  function setSessionProject(projectId?: number) {
    const session = currentSession.value
    if (session) {
      session.projectId = projectId
      saveToStorage()
    }
  }

  return {
    sessions,
    currentSessionId,
    currentSession,
    currentMessages,
    loadFromStorage,
    reset,
    createSession,
    switchSession,
    deleteSession,
    appendMessage,
    clearCurrentMessages,
    setSessionProject,
    saveToStorage,
  }
})
