declare namespace NodeJS {
  type Platform = string
  interface ProcessEnv {
    [key: string]: string | undefined
  }
  interface Process {
    readonly platform: NodeJS.Platform
    readonly env: NodeJS.ProcessEnv
    readonly argv: string[]
    resourcesPath?: string
  }
  interface Timeout {}
}

declare var __dirname: string
declare var process: NodeJS.Process

declare var Buffer: {
  from(value: string, encoding?: string): { toString(encoding?: string): string }
  prototype: { toString(encoding?: string): string }
}

interface Buffer {
  toString(encoding?: string): string
}

declare module 'node:fs' {
  export function existsSync(p: string): boolean
}

declare module 'node:path' {
  export const delimiter: string
  export function dirname(p: string): string
  export function join(...paths: string[]): string
  export function resolve(...paths: string[]): string
}

declare module 'node:crypto' {
  export function randomBytes(size: number): { toString(encoding?: string): string }
}

declare module 'node:child_process' {
  export interface ChildProcessWithoutNullStreams {
    killed: boolean
    exitCode: number | null
    stdout: { on(event: 'data', cb: (chunk: Buffer) => void): void }
    stderr: { on(event: 'data', cb: (chunk: Buffer) => void): void }
    kill(signal?: string): boolean
    once(event: 'exit', cb: (code: number | null) => void): void
  }
  export function spawn(
    command: string,
    args: string[],
    options: Record<string, unknown>,
  ): ChildProcessWithoutNullStreams
}

declare module 'electron' {
  export interface ElectronPreventableEvent {
    preventDefault(): void
  }

  export interface IpcMainInvokeEvent {
    sender: unknown
  }

  export class BrowserWindow {
    constructor(options?: Record<string, unknown>)
    loadURL(url: string): Promise<void>
    loadFile(filePath: string): Promise<void>
    show(): void
    focus(): void
    hide(): void
    close(): void
    destroy(): void
    isDestroyed(): boolean
    isVisible(): boolean
    isAlwaysOnTop(): boolean
    setAlwaysOnTop(flag: boolean): void
    setTitle(title: string): void
    readonly webContents: {
      send(channel: string, ...args: unknown[]): void
      setWindowOpenHandler(handler: (details: { url: string }) => { action: 'allow' | 'deny' }): void
      openDevTools(options?: Record<string, unknown>): void
    }
    on(event: 'close', listener: (event: ElectronPreventableEvent) => void): this
    on(event: string, listener: (...args: any[]) => void): this
    once(event: string, listener: (...args: any[]) => void): this
    static getAllWindows(): BrowserWindow[]
  }

  export class Tray {
    constructor(image: unknown)
    setToolTip(toolTip: string): void
    setContextMenu(menu: unknown): void
    on(event: string, listener: (...args: any[]) => void): this
    destroy(): void
  }

  export const app: {
    requestSingleInstanceLock(): boolean
    setAppUserModelId(id: string): void
    whenReady(): Promise<void>
    quit(): void
    exit(code?: number): void
    on(event: 'before-quit', listener: (event: ElectronPreventableEvent) => void): void
    on(event: string, listener: (...args: any[]) => void): void
    getPath(name: string): string
  }

  export const ipcMain: {
    handle(channel: string, listener: (event: IpcMainInvokeEvent, ...args: any[]) => unknown): void
  }

  export const ipcRenderer: {
    invoke(channel: string, ...args: unknown[]): Promise<unknown>
    on(channel: string, listener: (event: unknown, ...args: unknown[]) => void): void
  }

  export const contextBridge: {
    exposeInMainWorld(apiKey: string, api: Record<string, unknown>): void
  }

  export const Menu: {
    buildFromTemplate(template: Array<Record<string, unknown>>): unknown
  }

  export const nativeImage: {
    createEmpty(): unknown
    createFromDataURL(dataURL: string): unknown
  }

  export const shell: {
    openExternal(url: string): Promise<void>
  }
}
