import http, { blocksPrototypeWrite } from './http'

// 仅在发起释放后保存待确认的 ID。刷新或断网丢失响应时，下次启动浏览器前重试。
const releaseKey = 'atp:web-trial:release'
let pending = ''
function pendingId() {
  try { return sessionStorage.getItem(releaseKey) || pending } catch { return pending }
}

function remember(id: string) {
  pending = id
  try {
    if (id) sessionStorage.setItem(releaseKey, id)
    else sessionStorage.removeItem(releaseKey)
  } catch { /* 浏览器存储被禁用时仍在当前页面重试 */ }
}

export async function releaseTrial(id: string, unloading = false) {
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) throw new Error('Invalid trial ID')
  const path = '/web-recordings/' + id
  remember(id)
  try {
    if (unloading && typeof fetch === 'function' && !blocksPrototypeWrite('DELETE', path)) {
      const bridge = window.__ATP_DESKTOP__
      const headers: Record<string, string> = {
        'X-Requested-With': 'XMLHttpRequest',
        'X-ATP-Client-Mode': bridge?.isDesktop ? 'client' : 'server',
      }
      if (bridge?.localToken) headers['X-Local-Token'] = bridge.localToken
      const reply = await fetch('/api/v1' + path, {
        method: 'DELETE', credentials: 'include', keepalive: true, headers,
      })
      if (!reply.ok && reply.status !== 404) throw new Error('Trial release failed')
    } else {
      await http.delete(path)
    }
  } catch (error) {
    if ((error as { status?: number })?.status !== 404) throw error
  }
  if (pendingId() === id) remember('')
}

export async function retryTrialRelease() {
  const id = pendingId()
  if (!id) return
  // 旧 Worker 暂时离线时，让新请求仍有机会使用其他可用节点。
  try { await releaseTrial(id) } catch { /* 保留待释放 ID，由会话空闲回收兜底 */ }
}
