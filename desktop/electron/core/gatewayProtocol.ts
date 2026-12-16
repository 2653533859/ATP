export interface GatewayReadyPayload {
  status: 'ready'
  host: string
  port: number
  url: string
  client_id: string
}

export interface MirrorWindowTarget {
  deviceId: number
  serial: string
  title?: string
}

/**
 * Parse a JSON readiness line emitted on stdout by ``python -m desktop.gateway``.
 */
export function parseGatewayReadyLine(line: string): GatewayReadyPayload | null {
  const trimmed = (line || '').trim()
  if (!trimmed.startsWith('{')) return null
  try {
    const parsed = JSON.parse(trimmed) as Partial<GatewayReadyPayload>
    if (
      parsed.status !== 'ready' ||
      typeof parsed.url !== 'string' ||
      typeof parsed.port !== 'number' ||
      parsed.port <= 0
    ) {
      return null
    }
    return {
      status: 'ready',
      host: String(parsed.host || '127.0.0.1'),
      port: parsed.port,
      url: parsed.url.replace(/\/+$/, ''),
      client_id: String(parsed.client_id || ''),
    }
  } catch {
    return null
  }
}

/**
 * Return true only when targetUrl strictly matches allowedBaseUrl's origin (protocol + host + port)
 * and embeds no credentials.
 */
export function isSameOriginUrl(targetUrl: string, allowedBaseUrl: string): boolean {
  if (!targetUrl || !allowedBaseUrl) return false
  try {
    const target = new URL(targetUrl)
    const allowed = new URL(allowedBaseUrl)
    if (target.username || target.password || allowed.username || allowed.password) {
      return false
    }
    return target.protocol === allowed.protocol && target.origin === allowed.origin
  } catch {
    return false
  }
}

/**
 * Normalize and validate a remote ATP server URL entered in desktop setup UI.
 */
export function normalizeServerUrl(rawUrl: string): string {
  const cleaned = (rawUrl || '').trim().replace(/\/+$/, '')
  if (!cleaned) {
    throw new Error('请输入有效的 ATP 服务端地址')
  }
  const parsed = new URL(cleaned)
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('服务端地址必须使用 http:// 或 https:// 协议')
  }
  if (parsed.username || parsed.password) {
    throw new Error('服务端地址中不能包含用户名或密码')
  }
  return cleaned
}

/**
 * Build standalone floating mirror URL inside the same-origin Electron gateway.
 */
export function buildMirrorWindowUrl(baseUrl: string, target: MirrorWindowTarget): string {
  const root = baseUrl.replace(/\/+$/, '')
  const params = new URLSearchParams({
    mirrorDeviceId: String(target.deviceId),
    standaloneMirror: '1',
    serial: target.serial,
  })
  return `${root}/devices?${params.toString()}`
}

export function formatTrayTooltip(info: {
  connected?: boolean
  local_serials?: string[]
  machine_name?: string
}): string {
  const count = Array.isArray(info.local_serials) ? info.local_serials.length : 0
  const connText = info.connected ? '已连云端' : '未连接云端'
  const host = info.machine_name ? ` (${info.machine_name})` : ''
  return `ATP Desktop${host} · ${connText} · 本地设备 ${count} 台`
}
