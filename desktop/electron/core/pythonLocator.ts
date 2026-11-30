import fs from 'node:fs'
import path from 'node:path'

export interface PythonCandidateEnv {
  platform: NodeJS.Platform
  env: Record<string, string | undefined>
  desktopRoot: string
  resourcesPath?: string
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
