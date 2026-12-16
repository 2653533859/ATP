import http, { handleUnauthorizedSession, refreshSession } from '@/api/http'
import { getClientInfoSnapshot } from '@/composables/useClientApp'
import { extractApiError } from '@/utils/apiError'

export interface AiChatToolEvent {
  tool: string
  label: string
  summary: string
}

export type ChatActionType =
  | 'run_case'
  | 'run_suite'
  | 'create_case'
  | 'update_case'
  | 'create_defect'
  | 'update_defect'
  | 'create_knowledge'

export interface AiChatActionProposal {
  projectId?: number
  action: ChatActionType
  title: string
  summary: string
  params: Record<string, unknown>
  status?: 'pending' | 'executing' | 'executed' | 'cancelled' | 'failed'
  resultMessage?: string
  resultRoute?: string
}

export type DraftKind = 'summary' | 'api' | 'regression' | 'android'
export interface ProjectDraft {
  id: string
  draft_type: DraftKind
  payload: Record<string, unknown>
  status: 'pending_confirmation' | 'confirmed'
  resource_id?: number
  resource_ids?: number[]
  updated_at?: string
  created_at: string
}
interface DraftSession { id: number; title: string; drafts: ProjectDraft[] }

const sessionsUrl = '/hermes/sessions'
export const draftApi = {
  list: (project_id: number) => http.get<unknown, DraftSession[]>(sessionsUrl, { params: { project_id } }),
  start: (project_id: number, title: string) => http.post<unknown, DraftSession>(sessionsUrl, { project_id, title }),
  create: (session: number, project_id: number, draft_type: DraftKind, payload: Record<string, unknown>) =>
    http.post<unknown, ProjectDraft>(`${sessionsUrl}/${session}/drafts`, { project_id, draft_type, payload }),
  edit: (session: number, project_id: number, draft: ProjectDraft, payload: Record<string, unknown>) =>
    http.patch<unknown, ProjectDraft>(`${sessionsUrl}/${session}/drafts/${draft.id}`, {
      project_id, payload, expected_revision: draft.updated_at ?? draft.created_at,
    }),
  remove: (session: number, project_id: number, id: string) =>
    http.delete(`${sessionsUrl}/${session}/drafts/${id}`, { params: { project_id } }),
  confirm: (session: number, project_id: number, draft: ProjectDraft) =>
    http.post<unknown, Pick<ProjectDraft, 'status' | 'resource_id' | 'resource_ids'>>(`${sessionsUrl}/${session}/drafts/confirm`, {
      project_id, draft_id: draft.id, confirmation: 'CONFIRM', expected_revision: draft.updated_at ?? draft.created_at,
    }),
}

export interface AiChatStreamPayload {
  query: string
  project_id?: number
  history?: Array<{ role: 'user' | 'assistant'; content: string }>
}

export interface AiChatStreamCallbacks {
  onToolEvent?: (event: AiChatToolEvent) => void
  onActionProposal?: (proposal: AiChatActionProposal) => void
  onReasoning?: (reasoning: string) => void
}

export async function executeAiChatAction(data: {
  project_id: number
  action: ChatActionType
  params: Record<string, unknown>
}) {
  return http.post<
    unknown,
    {
      ok: boolean
      action: ChatActionType
      message: string
      resource_id?: number | null
      route?: string | null
    }
  >('/ai/chat/execute-action', data, { timeout: 120_000 })
}

export async function streamAiChat(
  payload: AiChatStreamPayload,
  onToken: (token: string) => void,
  signal?: AbortSignal,
  callbacks?: AiChatStreamCallbacks,
): Promise<string> {
  const desktopBridge = typeof window !== 'undefined' ? window.__ATP_DESKTOP__ : undefined
  const isClient = Boolean(getClientInfoSnapshot()?.is_client || desktopBridge?.isDesktop)
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Requested-With': 'XMLHttpRequest',
    'X-ATP-Client-Mode': isClient ? 'client' : 'server',
  }
  if (desktopBridge?.localToken) {
    headers['X-Local-Token'] = desktopBridge.localToken
  }

  const doFetch = () =>
    fetch('/api/v1/ai/chat/stream', {
      method: 'POST',
      headers,
      credentials: 'include',
      body: JSON.stringify(payload),
      signal,
    })

  let response = await doFetch()
  if (response.status === 401 && !signal?.aborted) {
    if (await refreshSession()) {
      response = await doFetch()
    }
  }

  if (response.status === 401 && !signal?.aborted) {
    await handleUnauthorizedSession('/api/v1/ai/chat/stream')
  }

  if (!response.ok) {
    const errorText = await response.text()
    let parsed: unknown = errorText
    try {
      const json = JSON.parse(errorText) as { detail?: unknown; message?: unknown }
      parsed = json?.detail ?? json?.message ?? errorText
    } catch {
      // keep raw text fallback when payload is not JSON
    }
    throw new Error(extractApiError(parsed, `请求失败 (HTTP ${response.status})`))
  }

  const reader = response.body?.getReader()
  if (!reader) throw new Error('流式读取器不可用')

  const decoder = new TextDecoder()
  let fullText = ''
  let buffer = ''
  let drained = false

  const processSseLine = (line: string): boolean => {
    const trimmed = line.trim()
    if (!trimmed || !trimmed.startsWith('data:')) return false
    const dataStr = trimmed.slice(5).trim()
    if (dataStr === '[DONE]') {
      return true
    }
    let parsed: {
      token?: string
      reasoning?: string
      error?: string
      tool_event?: AiChatToolEvent
      action_proposal?: AiChatActionProposal
    }
    try {
      parsed = JSON.parse(dataStr)
    } catch {
      // 忽略非 JSON 心跳或截断帧，继续读取后续事件
      return false
    }
    if (parsed.error) {
      throw new Error(parsed.error)
    }
    if (parsed.tool_event) {
      callbacks?.onToolEvent?.(parsed.tool_event)
    }
    if (parsed.action_proposal) {
      callbacks?.onActionProposal?.(parsed.action_proposal)
    }
    if (parsed.reasoning) {
      callbacks?.onReasoning?.(parsed.reasoning)
    }
    if (parsed.token) {
      fullText += parsed.token
      onToken(parsed.token)
    }
    return false
  }

  try {
    readStream: while (true) {
      const { done, value } = await reader.read()
      if (done) {
        drained = true
        buffer += decoder.decode()
        if (buffer) {
          for (const tailLine of buffer.split('\n')) {
            if (processSseLine(tailLine)) break readStream
          }
          buffer = ''
        }
        break
      }
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (processSseLine(line)) {
          // 服务端已表示结束：主动取消读取器，避免连接与后续读取悬挂。
          break readStream
        }
      }
    }
  } finally {
    if (!drained) {
      try {
        await reader.cancel()
      } catch {
        // 连接可能已被服务端关闭，取消失败无需上抛。
      }
    }
  }

  return fullText
}
