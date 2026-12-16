import { setClientInfoState } from '@/composables/useClientApp'
import type { DesktopClientRuntimeInfo } from '@/types/desktop'

export interface RuntimeMode {
  mode: 'server'
  database: 'postgresql'
  storage: 'minio'
  execution: 'celery'
  adb_scan_mode?: string
  android_multi_node_enabled?: boolean
  features?: string[]
}

let runtimeMode: RuntimeMode | null = null

export function getRuntimeMode(): RuntimeMode | null {
  return runtimeMode
}

function desktopTokenHeaders(): Record<string, string> | undefined {
  const token = typeof window !== 'undefined' ? window.__ATP_DESKTOP__?.localToken : undefined
  return token ? { 'X-Local-Token': token } : undefined
}

async function probeDesktopClientInfo(): Promise<void> {
  try {
    const headers = desktopTokenHeaders()
    const resp = await fetch('/api/v1/client/info', {
      credentials: 'include',
      cache: 'no-store',
      ...(headers ? { headers } : {}),
    })
    if (!resp.ok) return
    const payload = (await resp.json()) as DesktopClientRuntimeInfo
    if (payload && typeof payload.is_client === 'boolean') {
      setClientInfoState(payload)
    }
  } catch {
    // 非桌面客户端、旧版服务端或单元测试未 mock 该端点时静默降级
  }
}

export async function verifyRuntimeMode(): Promise<void> {
  const headers = desktopTokenHeaders()
  const fetchInit: RequestInit = {
    credentials: 'include',
    cache: 'no-store',
    ...(headers ? { headers } : {}),
  }
  const response = await fetch('/api/v1/runtime', fetchInit)
  if (response.status === 404) {
    // Deployed server releases predating the runtime endpoint remain usable.
    const legacyAuth = await fetch('/api/v1/auth/me', fetchInit)
    if (![200, 401].includes(legacyAuth.status)) {
      throw new Error('无法确认旧版服务器 API，请检查服务器页面地址。')
    }
    runtimeMode = { mode: 'server', database: 'postgresql', storage: 'minio', execution: 'celery' }
    await probeDesktopClientInfo()
    return
  }
  if (!response.ok) throw new Error('无法读取后端运行模式，请检查服务连接。')
  const info = (await response.json()) as RuntimeMode
  if (info.mode !== 'server' || info.database !== 'postgresql' || info.storage !== 'minio') {
    throw new Error('后端运行模式异常，请检查服务器入口。')
  }
  runtimeMode = info
  await probeDesktopClientInfo()
}

export function supportsFeature(feature: string): boolean {
  return !runtimeMode?.features || runtimeMode.features.includes(feature)
}
