import fs from 'node:fs'
import path from 'node:path'

export interface PythonCandidateEnv {
  platform: NodeJS.Platform
  env: Record<string, string | undefined>
  desktopRoot: string
  resourcesPath?: string
}

export interface GatewayLaunchSpec {
  kind: 'binary' | 'python'
  command: string
  prefixArgs: string[]
  cwd: string
  pythonPathEntries: string[]
}

export function resolveBundledEnvOverrides(ctx: PythonCandidateEnv): Record<string, string> {
  const overrides: Record<string, string> = {}
  const isWin = ctx.platform === 'win32'
  const adbExe = isWin ? 'adb.exe' : 'adb'
  const candidateRoots = [
    ...(ctx.resourcesPath ? [ctx.resourcesPath] : []),
    path.join(ctx.desktopRoot, 'resources'),
  ]

  for (const root of candidateRoots) {
    const adbInBin = path.join(root, 'bin', adbExe)
    const adbInTools = path.join(root, 'platform-tools', adbExe)
    if (!overrides.ATP_ADB_HOME) {
      if (fs.existsSync(adbInBin)) {
        overrides.ATP_ADB_HOME = path.join(root, 'bin')
      } else if (fs.existsSync(adbInTools)) {
        overrides.ATP_ADB_HOME = path.join(root, 'platform-tools')
      }
    }
    const jarCandidate = path.join(root, 'scrcpy-server.jar')
    if (!overrides.ATP_SCRCPY_SERVER_PATH && fs.existsSync(jarCandidate)) {
      overrides.ATP_SCRCPY_SERVER_PATH = jarCandidate
    }
    const frontendDistCandidate = path.join(root, 'frontend-dist')
    if (!overrides.ATP_DESKTOP_FRONTEND_DIST && fs.existsSync(path.join(frontendDistCandidate, 'index.html'))) {
      overrides.ATP_DESKTOP_FRONTEND_DIST = frontendDistCandidate
    }
    const playwrightCandidate = path.join(root, 'playwright-browsers')
    if (!overrides.ATP_DESKTOP_PLAYWRIGHT_BROWSERS_PATH && fs.existsSync(playwrightCandidate)) {
      overrides.ATP_DESKTOP_PLAYWRIGHT_BROWSERS_PATH = playwrightCandidate
      if (!overrides.PLAYWRIGHT_BROWSERS_PATH) {
        overrides.PLAYWRIGHT_BROWSERS_PATH = playwrightCandidate
      }
    }
  }
  return overrides
}

export function resolveGatewayLaunchSpec(ctx: PythonCandidateEnv): GatewayLaunchSpec {
  const isWin = ctx.platform === 'win32'
  const binName = isWin ? 'atp-desktop-gateway.exe' : 'atp-desktop-gateway'
  const repoRoot = path.resolve(ctx.desktopRoot, '..')

  const explicitBin = (ctx.env.ATP_DESKTOP_GATEWAY_BIN || '').trim()
  const binCandidates: string[] = []
  if (explicitBin) {
    binCandidates.push(explicitBin)
  }
  if (ctx.resourcesPath) {
    binCandidates.push(path.join(ctx.resourcesPath, 'gateway-bin', binName))
  }
  binCandidates.push(path.join(ctx.desktopRoot, 'resources', 'gateway-bin', binName))

  for (const candidate of binCandidates) {
    if (fs.existsSync(candidate)) {
      return {
        kind: 'binary',
        command: candidate,
        prefixArgs: [],
        cwd: path.dirname(candidate),
        pythonPathEntries: [],
      }
    }
  }

  const engineDir = ctx.resourcesPath ? path.join(ctx.resourcesPath, 'engine') : ''
  const pythonPathEntries = [repoRoot]
  if (engineDir && fs.existsSync(engineDir)) {
    pythonPathEntries.unshift(engineDir)
  }

  return {
    kind: 'python',
    command: resolvePythonBinary(ctx),
    prefixArgs: ['-m', 'desktop.gateway'],
    cwd: fs.existsSync(path.join(repoRoot, 'atp_device_engine')) ? repoRoot : ctx.desktopRoot,
    pythonPathEntries,
  }
}

/**
 * Locate the best Python 3.12+ interpreter across dev checkouts and packaged apps.
 */
export function resolvePythonBinary(ctx: PythonCandidateEnv): string {
  const isWin = ctx.platform === 'win32'
  const explicit = (ctx.env.ATP_DESKTOP_PYTHON || '').trim()
  if (explicit && fs.existsSync(explicit)) {
    return explicit
  }

  const candidates: string[] = []
  if (ctx.resourcesPath) {
    candidates.push(
      isWin
        ? path.join(ctx.resourcesPath, 'python', 'python.exe')
        : path.join(ctx.resourcesPath, 'python', 'bin', 'python3'),
    )
  }

  const repoRoot = path.resolve(ctx.desktopRoot, '..')
  candidates.push(
    isWin
      ? path.join(repoRoot, 'backend', '.venv', 'Scripts', 'python.exe')
      : path.join(repoRoot, 'backend', '.venv', 'bin', 'python'),
    isWin
      ? path.join(repoRoot, '.venv', 'Scripts', 'python.exe')
      : path.join(repoRoot, '.venv', 'bin', 'python'),
  )

  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      return candidate
    }
  }

  return isWin ? 'python' : 'python3'
}
