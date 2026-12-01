[CmdletBinding()]
param(
  [switch]$SkipGatewayFreeze,
  [switch]$SkipFrontendBuild,
  [string]$Target = 'dist:win:msi',
  [string]$AdbPath = ''
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$DesktopDir = Join-Path $RepoRoot 'desktop'
$FrontendDir = Join-Path $RepoRoot 'frontend'
$PythonExe = Join-Path $RepoRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
  $PythonExe = 'python'
}

if (-not $SkipFrontendBuild) {
  Write-Host '[package-desktop] Building frontend/dist fallback...'
  npm --prefix $FrontendDir run build
  if ($LASTEXITCODE -ne 0) { throw "Frontend build failed ($LASTEXITCODE)" }
}

$gatewayArgs = @(
  (Join-Path $RepoRoot 'scripts\build-desktop-gateway.py'),
  '--python', $PythonExe,
  '--include-frontend-dist'
)
if ($SkipGatewayFreeze) {
  $gatewayArgs += '--stage-only'
}
if (-not [string]::IsNullOrWhiteSpace($AdbPath)) {
  $gatewayArgs += @('--adb-path', $AdbPath)
}

Write-Host '[package-desktop] Building/staging Python gateway, adb, and scrcpy-server...'
& $PythonExe @gatewayArgs
if ($LASTEXITCODE -ne 0) { throw "Gateway staging failed ($LASTEXITCODE)" }

Write-Host "[package-desktop] Packaging Electron installer ($Target)..."
npm --prefix $DesktopDir run $Target
if ($LASTEXITCODE -ne 0) { throw "Electron builder failed ($LASTEXITCODE)" }

Write-Host "[package-desktop] Installers ready under: $(Join-Path $DesktopDir 'release')"
