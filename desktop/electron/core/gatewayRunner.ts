import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import crypto from 'node:crypto'
import path from 'node:path'

import { parseGatewayReadyLine, type GatewayReadyPayload } from './gatewayProtocol'
import { resolveBundledEnvOverrides, resolveGatewayLaunchSpec } from './pythonLocator'

export interface GatewayRunnerOptions {
  desktopRoot: string
  resourcesPath?: string
  serverUrl?: string
  frontendDistDir?: string
  startupTimeoutMs?: number
}

/**
 * Spawns and manages the lifecycle of the local ``127.0.0.1`` Python gateway.
 */
export class GatewayRunner {
  readonly localToken: string
  private readonly options: GatewayRunnerOptions
  private proc: ChildProcessWithoutNullStreams | null = null
  private readyInfo: GatewayReadyPayload | null = null
  private stderrTail: string[] = []

  constructor(options: GatewayRunnerOptions) {
    this.options = options
    this.localToken = crypto.randomBytes(24).toString('base64url')
  }

  get baseUrl(): string {
    return this.readyInfo?.url || ''
  }

  get isRunning(): boolean {
    return Boolean(this.proc && !this.proc.killed && this.proc.exitCode === null)
  }

  async start(): Promise<GatewayReadyPayload> {
    if (this.readyInfo && this.isRunning) {
      return this.readyInfo
    }

    const launchSpec = resolveGatewayLaunchSpec({
      platform: process.platform,
      env: process.env,
      desktopRoot: this.options.desktopRoot,
      resourcesPath: this.options.resourcesPath,
    })
    const bundledEnv = resolveBundledEnvOverrides({
      platform: process.platform,
      env: process.env,
      desktopRoot: this.options.desktopRoot,
      resourcesPath: this.options.resourcesPath,
    })

    const args = [...launchSpec.prefixArgs, '--host', '127.0.0.1', '--port', '0']
    if (this.options.serverUrl) {
      args.push('--server-url', this.options.serverUrl)
    }
    if (this.options.frontendDistDir) {
      args.push('--frontend-dist', this.options.frontendDistDir)
    }

    const pythonPath = [...launchSpec.pythonPathEntries, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)
    const env: NodeJS.ProcessEnv = {
      ...bundledEnv,
      ...process.env,
      ATP_DESKTOP_LOCAL_TOKEN: this.localToken,
      ...(pythonPath ? { PYTHONPATH: pythonPath } : {}),
      PYTHONUNBUFFERED: '1',
    }

    const proc = spawn(launchSpec.command, args, {
      cwd: launchSpec.cwd,
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    })
    this.proc = proc
    this.stderrTail = []

    const timeoutMs = this.options.startupTimeoutMs ?? 15000
    return new Promise<GatewayReadyPayload>((resolve, reject) => {
      let settled = false
      let stdoutBuf = ''

      const timer = setTimeout(() => {
        if (!settled) {
          settled = true
          reject(new Error(`本地引擎网关启动超时 (${timeoutMs}ms): ${this.stderrTail.join('')}`))
        }
      }, timeoutMs)

      proc.stdout.on('data', (chunk: Buffer) => {
        stdoutBuf += chunk.toString('utf8')
        const lines = stdoutBuf.split(/\r?\n/)
        stdoutBuf = lines.pop() || ''
        for (const line of lines) {
          const parsed = parseGatewayReadyLine(line)
          if (parsed && !settled) {
            settled = true
            clearTimeout(timer)
            this.readyInfo = parsed
            resolve(parsed)
          }
        }
      })

      proc.stderr.on('data', (chunk: Buffer) => {
        const text = chunk.toString('utf8')
        this.stderrTail.push(text)
        if (this.stderrTail.length > 30) {
          this.stderrTail.shift()
        }
      })

      proc.once('exit', (code) => {
        if (!settled) {
          settled = true
          clearTimeout(timer)
          reject(new Error(`本地引擎网关提前退出 (code=${code}): ${this.stderrTail.join('')}`))
        }
        this.proc = null
        this.readyInfo = null
      })
    })
  }

  async requestLocalJson<T = unknown>(
    endpoint: string,
    init: { method?: string; body?: unknown } = {},
  ): Promise<T> {
    if (!this.readyInfo) {
      throw new Error('本地引擎尚未就绪')
    }
    const resp = await fetch(`${this.readyInfo.url}${endpoint}`, {
      method: init.method || 'GET',
      headers: {
        'Content-Type': 'application/json',
        'X-Local-Token': this.localToken,
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    })
    const text = await resp.text()
    const payload = text ? JSON.parse(text) : {}
    if (!resp.ok) {
      const detail = typeof payload?.detail === 'string' ? payload.detail : `HTTP ${resp.status}`
      throw new Error(detail)
    }
    return payload as T
  }

  async stopGracefully(): Promise<void> {
    if (this.readyInfo) {
      try {
        await Promise.race([
          this.requestLocalJson('/api/v1/client/logout', { method: 'POST', body: {} }),
          new Promise((resolve) => setTimeout(resolve, 2500)),
        ])
      } catch {
        // Ignore network errors while tearing down
      }
    }
    if (this.proc && !this.proc.killed) {
      try {
        this.proc.kill('SIGTERM')
      } catch {
        // Ignore if already exited
      }
    }
    this.proc = null
    this.readyInfo = null
  }
}
