import { computed, ref } from 'vue'
import type { DeviceItem } from '@/api'
import type { DesktopClientRuntimeInfo } from '@/types/desktop'

const clientInfo = ref<DesktopClientRuntimeInfo | null>(null)
const clientInfoLoaded = ref(false)
const clientSyncing = ref(false)

export function setClientInfoState(info: DesktopClientRuntimeInfo | null) {
  clientInfo.value = info
  clientInfoLoaded.value = true
}

export function getClientInfoSnapshot(): DesktopClientRuntimeInfo | null {
  return clientInfo.value
}

export function resetClientInfoState() {
  clientInfo.value = null
  clientInfoLoaded.value = false
}

function getDesktopBridge() {
  return typeof window !== 'undefined' ? window.__ATP_DESKTOP__ : undefined
}

export function useClientApp() {
  const desktopBridge = computed(() => getDesktopBridge())
  const isElectronDesktop = computed(() => Boolean(desktopBridge.value?.isDesktop))
  const isClientMode = computed(() => Boolean(clientInfo.value?.is_client || desktopBridge.value?.isDesktop))
  const localSerialSet = computed(() => new Set(clientInfo.value?.local_serials ?? []))
  const localDeviceCount = computed(() => localSerialSet.value.size)
  const webPlaywrightAvailable = computed(() => Boolean(clientInfo.value?.web_playwright_available))

  function isLocalDevice(device: Pick<DeviceItem, 'serial' | 'client_id'> | null | undefined): boolean {
    if (!device || !isClientMode.value) return false
    if (device.client_id && clientInfo.value?.client_id && device.client_id === clientInfo.value.client_id) {
      return true
    }
    return Boolean(device.serial && localSerialSet.value.has(device.serial))
  }

  function isLocalUsbConnected(device: Pick<DeviceItem, 'serial'> | null | undefined): boolean {
    if (!device || !isClientMode.value) return false
    return Boolean(device.serial && localSerialSet.value.has(device.serial))
  }

  async function refreshClientInfo(signal?: AbortSignal): Promise<DesktopClientRuntimeInfo | null> {
    try {
      const token = getDesktopBridge()?.localToken
      const response = await fetch('/api/v1/client/info', {
        credentials: 'include',
        cache: 'no-store',
        ...(signal ? { signal } : {}),
        ...(token ? { headers: { 'X-Local-Token': token } } : {}),
      })
      if (!response.ok) {
        return clientInfo.value
      }
      const payload = (await response.json()) as DesktopClientRuntimeInfo
      if (!signal?.aborted && payload && typeof payload.is_client === 'boolean') {
        setClientInfoState(payload)
      }
      return clientInfo.value
    } catch {
      return clientInfo.value
    }
  }

  async function syncLocalDevicesNow(): Promise<DesktopClientRuntimeInfo | null> {
    if (!isClientMode.value) return null
    clientSyncing.value = true
    try {
      const bridge = getDesktopBridge()
      if (bridge?.syncNow) {
        const result = (await bridge.syncNow()) as DesktopClientRuntimeInfo
        if (result && typeof result.is_client === 'boolean') {
          setClientInfoState(result)
        }
        return clientInfo.value
      }
      const headers: Record<string, string> = { 'X-Requested-With': 'XMLHttpRequest' }
      if (bridge?.localToken) {
        headers['X-Local-Token'] = bridge.localToken
      }
      const response = await fetch('/api/v1/client/sync-now', {
        method: 'POST',
        credentials: 'include',
        headers,
      })
      if (response.ok) {
        const payload = (await response.json()) as DesktopClientRuntimeInfo
        setClientInfoState(payload)
      }
      return clientInfo.value
    } finally {
      clientSyncing.value = false
    }
  }

  async function openFloatingMirror(device: Pick<DeviceItem, 'id' | 'serial' | 'model' | 'name'>): Promise<boolean> {
    const bridge = getDesktopBridge()
    if (!bridge?.openMirrorWindow) return false
    await bridge.openMirrorWindow({
      deviceId: device.id,
      serial: device.serial,
      title: device.model || device.name || device.serial,
    })
    return true
  }

  async function openServerSwitchDialog(): Promise<boolean> {
    const bridge = getDesktopBridge()
    if (!bridge?.openSetupWindow) return false
    await bridge.openSetupWindow()
    return true
  }

  async function setWindowAlwaysOnTop(flag: boolean): Promise<boolean> {
    const bridge = getDesktopBridge()
    if (!bridge?.setAlwaysOnTop) return false
    return bridge.setAlwaysOnTop(flag)
  }

  return {
    clientInfo,
    clientInfoLoaded,
    clientSyncing,
    isClientMode,
    isElectronDesktop,
    webPlaywrightAvailable,
    localDeviceCount,
    localSerialSet,
    isLocalDevice,
    isLocalUsbConnected,
    refreshClientInfo,
    syncLocalDevicesNow,
    openFloatingMirror,
    openServerSwitchDialog,
    setWindowAlwaysOnTop,
  }
}
