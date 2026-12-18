import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { useAiChatStore } from './aiChat'
import { useAuthStore } from './auth'

describe('useAiChatStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  it('initializes with a default session', () => {
    const store = useAiChatStore()
    store.loadFromStorage()

    expect(store.sessions.length).toBe(1)
    expect(store.currentSessionId).toBeTruthy()
    expect(store.currentMessages.length).toBe(0)
  })

  it('appends user and assistant messages, updating session title from first user prompt', () => {
    const store = useAiChatStore()
    store.loadFromStorage()

    store.appendMessage('user', '写一个接口测试用例')
    expect(store.currentMessages.length).toBe(1)
    expect(store.currentSession?.title).toBe('写一个接口测试用例')

    store.appendMessage('assistant', '这是测试用例内容')
    expect(store.currentMessages.length).toBe(2)
  })

  it('persists sessions to localStorage and restores on next load', () => {
    const auth = useAuthStore()
    auth.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }
    const store1 = useAiChatStore()
    store1.loadFromStorage()
    store1.appendMessage('user', '第一条会话')
    store1.appendMessage('assistant', '回复')

    // Create a new store instance with fresh pinia and same signed-in user
    setActivePinia(createPinia())
    const auth2 = useAuthStore()
    auth2.user = { id: 1, username: 'demo', email: 'demo@example.com', role: 'engineer' }
    const store2 = useAiChatStore()
    store2.loadFromStorage()

    expect(store2.sessions.length).toBe(1)
    expect(store2.currentMessages.length).toBe(2)
    expect(store2.currentMessages[0].text).toBe('第一条会话')
  })

  it('migrates only empty legacy chats and preserves a literal first prompt named 新对话', () => {
    const auth = useAuthStore()
    auth.user = { id: 2, username: 'legacy', email: 'legacy@example.com', role: 'engineer' }
    const store = useAiChatStore()
    store.loadFromStorage()
    store.appendMessage('user', '新对话')
    const originalId = store.currentSessionId
    store.createSession('新对话')

    store.reset()
    store.loadFromStorage()
    expect(store.currentSession?.title).toBe('')
    store.switchSession(originalId)
    store.appendMessage('user', '第二个问题')
    expect(store.currentSession?.title).toBe('新对话')
  })

  it('refuses to read or write unscoped localStorage when unauthenticated', () => {
    localStorage.setItem('atp_ai_chat_sessions', JSON.stringify([{ id: 's-anon', title: 'secret', messages: [] }]))
    const store = useAiChatStore()
    store.loadFromStorage()
    expect(store.sessions.some((s) => s.id === 's-anon')).toBe(false)

    store.appendMessage('user', 'anonymous draft')
    expect(localStorage.getItem('atp_ai_chat_active_id')).toBeNull()
    expect(localStorage.getItem('atp_ai_chat_sessions')).not.toContain('anonymous draft')
  })

  it('scopes persisted sessions to the signed-in user', () => {
    const auth = useAuthStore()
    auth.user = { id: 7, username: 'alice', email: 'alice@example.com', role: 'engineer' }
    const store = useAiChatStore()
    store.loadFromStorage()
    store.appendMessage('user', '用户 7 的私有会话')

    expect(localStorage.getItem('atp_ai_chat_sessions:7')).toContain('用户 7 的私有会话')
    expect(localStorage.getItem('atp_ai_chat_sessions')).toBeNull()
  })

  it('supports creating, switching and deleting sessions', () => {
    const store = useAiChatStore()
    store.loadFromStorage()

    const session1 = store.currentSessionId
    const session2 = store.createSession('第二个会话')

    expect(store.sessions.length).toBe(2)
    expect(store.currentSessionId).toBe(session2.id)

    store.switchSession(session1)
    expect(store.currentSessionId).toBe(session1)

    store.deleteSession(session1)
    expect(store.sessions.length).toBe(1)
    expect(store.currentSessionId).toBe(session2.id)
  })

  it('clears in-memory chat history when switching users in the same SPA session', () => {
    const auth = useAuthStore()
    auth.user = { id: 7, username: 'alice', email: 'alice@example.com', role: 'engineer' }
    const store = useAiChatStore()
    store.loadFromStorage()
    store.appendMessage('user', '机密项目A密码')
    expect(localStorage.getItem('atp_ai_chat_sessions:7')).toContain('机密项目A密码')

    auth.clearSession()
    expect(store.sessions).toEqual([])
    expect(store.currentSessionId).toBe('')

    auth.user = { id: 8, username: 'bob', email: 'bob@example.com', role: 'engineer' }
    store.loadFromStorage()
    store.appendMessage('user', '用户8的新会话')

    expect(store.currentMessages.map((m) => m.text)).toEqual(['用户8的新会话'])
    expect(localStorage.getItem('atp_ai_chat_sessions:8')).not.toContain('机密项目A密码')
    expect(localStorage.getItem('atp_ai_chat_sessions:7')).toContain('机密项目A密码')
  })

  it('pins appendMessage to the specified sessionId even after switching sessions', () => {
    const store = useAiChatStore()
    store.loadFromStorage()
    const firstId = store.currentSessionId
    const second = store.createSession('新会话')

    store.appendMessage('assistant', '旧会话延迟响应', firstId)

    expect(store.currentSessionId).toBe(second.id)
    expect(store.currentMessages).toHaveLength(0)
    expect(store.sessions.find((s) => s.id === firstId)?.messages.map((m) => m.text)).toEqual(['旧会话延迟响应'])
  })

  it('prevents cross-account or anonymous localStorage writes after clearSession or user change and supports id=0', () => {
    const auth = useAuthStore()
    auth.user = { id: 0, username: 'root0', email: 'r0@example.com', role: 'admin' }
    const store = useAiChatStore()
    store.loadFromStorage()
    store.appendMessage('user', 'user 0 note')
    expect(localStorage.getItem('atp_ai_chat_sessions:0')).toContain('user 0 note')
    expect(localStorage.getItem('atp_ai_chat_sessions')).toBeNull()

    // Change user in-place without reloading store: stale saveToStorage must not write to user 9 or anonymous key
    auth.user = { id: 9, username: 'user9', email: 'u9@example.com', role: 'engineer' }
    store.saveToStorage()
    expect(localStorage.getItem('atp_ai_chat_sessions:9')).toBeNull()
    expect(localStorage.getItem('atp_ai_chat_sessions')).toBeNull()

    // After clearSession, saveToStorage must also no-op
    auth.clearSession()
    store.saveToStorage()
    expect(localStorage.getItem('atp_ai_chat_sessions')).toBeNull()
  })

  it('never persists transient executing status and normalizes residual executing to failed on load', () => {
    const auth = useAuthStore()
    auth.user = { id: 12, username: 'hermes', email: 'h@example.com', role: 'engineer' }
    localStorage.setItem(
      'atp_ai_chat_sessions:12',
      JSON.stringify([
        {
          id: 's1',
          title: 'Test',
          updatedAt: '2026-12-18T00:00:00Z',
          messages: [
            {
              id: 'm1',
              role: 'assistant',
              text: 'Proposal',
              time: '12:00:00',
              actionProposal: {
                action: 'run_case',
                title: 'Run #1',
                params: { case_id: 1 },
                status: 'executing',
              },
            },
          ],
        },
      ]),
    )

    const store = useAiChatStore()
    store.loadFromStorage()
    expect(store.sessions[0].messages[0].actionProposal?.status).toBe('failed')

    store.sessions[0].messages[0].actionProposal!.status = 'executing'
    store.saveToStorage()
    const rawSaved = localStorage.getItem('atp_ai_chat_sessions:12') || ''
    expect(rawSaved).not.toContain('"executing"')
    expect(rawSaved).toContain('"failed"')
  })
})
