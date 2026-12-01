export interface DesktopClientRuntimeInfo {
  is_client: boolean
  mode?: 'client' | 'server'
  protocol_version?: string
  client_id?: string
  machine_name?: string
  platform?: string
  server_url?: string
  connected?: boolean
  authenticated?: boolean
  local_serials?: string[]
  local_device_ids?: Record<string, string>
  pending_outbox_count?: number
  adb_available?: boolean
  scrcpy_available?: boolean
  web_playwright_available?: boolean
  playwright_browser_path?: string | null
  web_playwright_reason?: string | null
  last_sync_at?: string | null
  last_error?: string | null
}

export interface AtpDesktopBridge {
  isDesktop: boolean
  platform: string
  localToken?: string
  getClientInfo?: () => Promise<DesktopClientRuntimeInfo>
  updateServerUrl?: (serverUrl: string) => Promise<unknown>
  openSetupWindow?: () => Promise<void>
  openMirrorWindow?: (payload: { deviceId: number; serial: string; title?: string }) => Promise<void>
  setAlwaysOnTop?: (flag: boolean) => Promise<boolean>
  syncNow?: () => Promise<unknown>
}

declare global {
  interface Window {
    __ATP_DESKTOP__?: AtpDesktopBridge
  }
}

export {}
