import { app, BrowserWindow, ipcMain, Menu, nativeImage, shell, Tray } from 'electron'
import path from 'node:path'

import {
  buildMirrorWindowUrl,
  formatTrayTooltip,
  normalizeServerUrl,
  type MirrorWindowTarget,
} from './core/gatewayProtocol'
import { GatewayRunner } from './core/gatewayRunner'

const DESKTOP_ROOT = path.resolve(__dirname, '..')
const SETUP_HTML_PATH = path.join(DESKTOP_ROOT, 'electron', 'setup', 'setup.html')

const runner = new GatewayRunner({
  desktopRoot: DESKTOP_ROOT,
  resourcesPath: (process as NodeJS.Process & { resourcesPath?: string }).resourcesPath,
  serverUrl: process.env.ATP_DESKTOP_SERVER_URL || undefined,
})

let mainWindow: BrowserWindow | null = null
let setupWindow: BrowserWindow | null = null
let tray: Tray | null = null
let trayRefreshTimer: ReturnType<typeof setInterval> | null = null
let isQuitting = false
const mirrorWindows = new Map<string, BrowserWindow>()

function createTrayIcon() {
  // Compact embedded 16x16 SVG data URL ensures tray renders without external icon binary in dev
  const svg =
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">' +
    '<rect x="1" y="1" width="14" height="14" rx="4" fill="#0f172a"/>' +
    '<path d="M4.3 11.8L7.3 4.2C7.6 3.6 8.4 3.6 8.7 4.2L10.8 9.6" stroke="#38bdf8" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<polygon points="7,6.8 9.6,8.2 7,9.6" fill="#38bdf8"/>' +
    '<path d="M9.8 10.6L11 11.9L13.1 9.3" stroke="#10b981" stroke-width="1.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' +
    '</svg>'
  return nativeImage.createFromDataURL(`data:image/svg+xml;base64,${Buffer.from(svg).toString('base64')}`)
}

function attachSafeNavigationGuards(win: BrowserWindow, allowedBaseUrl: string): void {
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (allowedBaseUrl && url.startsWith(allowedBaseUrl)) {
      return { action: 'allow' }
    }
    if (url.startsWith('http://') || url.startsWith('https://')) {
      void shell.openExternal(url)
    }
    return { action: 'deny' }
  })
}

async function openMainWorkbench(): Promise<void> {
  const baseUrl = runner.baseUrl
  if (!baseUrl) return

  if (!mainWindow || mainWindow.isDestroyed()) {
    mainWindow = new BrowserWindow({
      width: 1440,
      height: 900,
      minWidth: 1080,
      minHeight: 700,
      title: 'ATP Desktop',
      autoHideMenuBar: true,
      show: false,
      webPreferences: {
        preload: path.join(__dirname, 'preload.js'),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: false,
        additionalArguments: [`--atp-local-token=${runner.localToken}`],
      },
    })
    attachSafeNavigationGuards(mainWindow, baseUrl)
    mainWindow.once('ready-to-show', () => mainWindow?.show())
    mainWindow.on('close', (event) => {
      if (!isQuitting && tray) {
        event.preventDefault()
        mainWindow?.hide()
      }
    })
    mainWindow.on('closed', () => {
      mainWindow = null
    })
  }

  await mainWindow.loadURL(`${baseUrl}/`)
  mainWindow.show()
  mainWindow.focus()
}

async function openServerSetupWindow(): Promise<void> {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.show()
    setupWindow.focus()
    return
  }
  setupWindow = new BrowserWindow({
    width: 540,
    height: 430,
    resizable: false,
    title: '连接 ATP 服务端 - ATP Desktop',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      additionalArguments: [`--atp-local-token=${runner.localToken}`],
    },
  })
  setupWindow.on('closed', () => {
    setupWindow = null
  })
  await setupWindow.loadFile(SETUP_HTML_PATH)
}

async function openFloatingMirrorWindow(target: MirrorWindowTarget): Promise<void> {
  const baseUrl = runner.baseUrl
  if (!baseUrl) {
    throw new Error('本地引擎尚未启动')
  }
  const key = `${target.deviceId}:${target.serial}`
  const existing = mirrorWindows.get(key)
  if (existing && !existing.isDestroyed()) {
    existing.show()
    existing.focus()
    return
  }
  const mirrorWin = new BrowserWindow({
    width: 460,
    height: 840,
    minWidth: 360,
    minHeight: 620,
    autoHideMenuBar: true,
    title: target.title || `ATP 投屏 · ${target.serial}`,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      additionalArguments: [`--atp-local-token=${runner.localToken}`],
    },
  })
  mirrorWin.setMenuBarVisibility(false)
  attachSafeNavigationGuards(mirrorWin, baseUrl)
  mirrorWindows.set(key, mirrorWin)
  mirrorWin.on('closed', () => {
    mirrorWindows.delete(key)
  })
  await mirrorWin.loadURL(buildMirrorWindowUrl(baseUrl, target))
}

async function refreshTrayStatus(): Promise<void> {
  if (!tray) return
  try {
    const info = await runner.requestLocalJson<{
      connected?: boolean
      local_serials?: string[]
      machine_name?: string
    }>('/api/v1/client/info')
    tray.setToolTip(formatTrayTooltip(info))
  } catch {
    tray.setToolTip('ATP Desktop · 引擎运行中')
  }
}

function setupTray(): void {
  if (tray) return
  tray = new Tray(createTrayIcon())
  tray.setToolTip('ATP Desktop')
  const menu = Menu.buildFromTemplate([
    {
      label: '打开工作台',
      click: () => void openMainWorkbench(),
    },
    {
      label: '立即同步本地设备',
      click: () => void runner.requestLocalJson('/api/v1/client/sync-now', { method: 'POST', body: {} }),
    },
    {
      label: '切换 ATP 服务端地址...',
      click: () => void openServerSetupWindow(),
    },
    { type: 'separator' },
    {
      label: '退出 ATP Desktop',
      click: () => {
        isQuitting = true
        app.quit()
      },
    },
  ])
  tray.setContextMenu(menu)
  tray.on('double-click', () => {
    void openMainWorkbench()
  })
  trayRefreshTimer = setInterval(() => void refreshTrayStatus(), 10000)
}

function registerIpcHandlers(): void {
  ipcMain.handle('atp:get-client-info', async () => runner.requestLocalJson('/api/v1/client/info'))
  ipcMain.handle('atp:sync-now', async () =>
    runner.requestLocalJson('/api/v1/client/sync-now', { method: 'POST', body: {} }),
  )
  ipcMain.handle('atp:update-server-url', async (_event, rawUrl: string) => {
    const normalized = normalizeServerUrl(String(rawUrl || ''))
    const updated = await runner.requestLocalJson('/api/v1/client/config', {
      method: 'PUT',
      body: { server_url: normalized },
    })
    if (setupWindow && !setupWindow.isDestroyed()) {
      setupWindow.close()
    }
    await openMainWorkbench()
    return updated
  })
  ipcMain.handle('atp:open-setup-window', async () => {
    await openServerSetupWindow()
  })
  ipcMain.handle('atp:open-mirror-window', async (_event, payload: MirrorWindowTarget) => {
    await openFloatingMirrorWindow(payload)
  })
  ipcMain.handle('atp:set-always-on-top', async (event, flag: boolean) => {
    const sender = event?.sender
    const win = BrowserWindow.getAllWindows().find((w) => (w.webContents as unknown) === sender)
    if (win) {
      win.setAlwaysOnTop(Boolean(flag))
      return win.isAlwaysOnTop()
    }
    return false
  })
}

const gotSingleInstanceLock = app.requestSingleInstanceLock()
if (!gotSingleInstanceLock) {
  app.quit()
} else {
  if (process.platform === 'win32') {
    app.setAppUserModelId('com.atp.desktop')
  }

  app.on('second-instance', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.show()
      mainWindow.focus()
    } else {
      void openMainWorkbench()
    }
  })

  app.on('activate', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.show()
    } else if (runner.baseUrl) {
      void openMainWorkbench()
    }
  })

  app.on('before-quit', (event) => {
    if (isQuitting && !runner.isRunning) {
      return
    }
    if (!isQuitting) {
      event.preventDefault()
      isQuitting = true
      if (trayRefreshTimer !== null) {
        clearInterval(trayRefreshTimer as unknown as number)
        trayRefreshTimer = null
      }
      void runner.stopGracefully().finally(() => {
        tray?.destroy()
        tray = null
        app.quit()
      })
    }
  })

  app.on('window-all-closed', () => {
    // Keep alive in system tray unless user explicitly quits
  })

  void app.whenReady().then(async () => {
    registerIpcHandlers()
    await runner.start()
    setupTray()

    const info = await runner.requestLocalJson<{ server_url?: string }>('/api/v1/client/info')
    if (info.server_url) {
      await openMainWorkbench()
    } else {
      await openServerSetupWindow()
    }
  })
}
