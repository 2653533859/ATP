/**
 * 统一从前端异常对象中提取用户可读的后端错误说明。
 *
 * `http.ts` 响应拦截器会直接 reject 后端 `detail` 纯字符串，
 * 因此必须优先处理 `typeof err === 'string'`，再兼容 AxiosError / Error / 普通对象。
 */
function formatDetailObject(detail: Record<string, unknown>): string {
  const base = typeof detail.message === 'string' ? detail.message.trim() : ''
  const rawIssues = Array.isArray(detail.issues) ? detail.issues : []
  const issueTexts = rawIssues
    .map((item) => {
      if (typeof item === 'string') return item.trim()
      if (item && typeof item === 'object') {
        const obj = item as { message?: unknown; reason?: unknown }
        if (typeof obj.message === 'string' && obj.message.trim()) return obj.message.trim()
        if (typeof obj.reason === 'string' && obj.reason.trim()) return obj.reason.trim()
      }
      return ''
    })
    .filter(Boolean)
  if (base && issueTexts.length > 0) {
    return `${base}: ${issueTexts.slice(0, 3).join('; ')}`
  }
  if (base) return base
  if (issueTexts.length > 0) return issueTexts.slice(0, 3).join('; ')
  return ''
}

export function extractApiError(err: unknown, fallback = '操作失败'): string {
  if (typeof err === 'string') {
    const trimmed = err.trim()
    return trimmed || fallback
  }
  if (Array.isArray(err)) {
    const msgs = err
      .map((item) => {
        if (typeof item === 'string') return item.trim()
        if (item && typeof item === 'object' && typeof (item as { msg?: unknown }).msg === 'string') {
          return ((item as { msg: string }).msg || '').trim()
        }
        return ''
      })
      .filter(Boolean)
    if (msgs.length > 0) {
      return msgs.join('; ')
    }
    return fallback
  }
  if (err && typeof err === 'object') {
    const record = err as {
      response?: { data?: { detail?: unknown; message?: unknown } }
      detail?: unknown
      message?: unknown
    }
    const responseDetail = record.response?.data?.detail
    if (typeof responseDetail === 'string' && responseDetail.trim()) {
      return responseDetail.trim()
    }
    if (Array.isArray(responseDetail) && responseDetail.length > 0) {
      const first = responseDetail[0] as { msg?: unknown; loc?: unknown }
      if (typeof first?.msg === 'string' && first.msg.trim()) {
        return first.msg.trim()
      }
    }
    if (responseDetail && typeof responseDetail === 'object' && !Array.isArray(responseDetail)) {
      const formatted = formatDetailObject(responseDetail as Record<string, unknown>)
      if (formatted) return formatted
    }
    const responseMessage = record.response?.data?.message
    if (typeof responseMessage === 'string' && responseMessage.trim()) {
      return responseMessage.trim()
    }
    if (typeof record.detail === 'string' && record.detail.trim()) {
      return record.detail.trim()
    }
    if (Array.isArray(record.detail) && record.detail.length > 0) {
      const first = record.detail[0] as { msg?: unknown }
      if (typeof first?.msg === 'string' && first.msg.trim()) {
        return first.msg.trim()
      }
    }
    if (record.detail && typeof record.detail === 'object' && !Array.isArray(record.detail)) {
      const formatted = formatDetailObject(record.detail as Record<string, unknown>)
      if (formatted) return formatted
    }
    if (typeof record.message === 'string' && record.message.trim()) {
      return record.message.trim()
    }
  }
  return fallback
}
