import { contextBridge, ipcRenderer } from 'electron'

function readLocalTokenIpc(): string {
  try {
    const token = ipcRenderer.sendSync('atp:get-local-token')
    return typeof token === 'string' ? token : ''
  } catch {
    return ''
  }
}

contextBridge.exposeInMainWorld('__ATP_DESKTOP__', {
  isDesktop: true,
  platform: process.platform,
  localToken: readLocalTokenIpc(),
  getClientInfo: () => ipcRenderer.invoke('atp:get-client-info'),
  updateServerUrl: (serverUrl: string) => ipcRenderer.invoke('atp:update-server-url', serverUrl),
  openSetupWindow: () => ipcRenderer.invoke('atp:open-setup-window'),
  openMirrorWindow: (payload: { deviceId: number; serial: string; title?: string }) =>
    ipcRenderer.invoke('atp:open-mirror-window', payload),
  setAlwaysOnTop: (flag: boolean) => ipcRenderer.invoke('atp:set-always-on-top', Boolean(flag)),
  syncNow: () => ipcRenderer.invoke('atp:sync-now'),
})
