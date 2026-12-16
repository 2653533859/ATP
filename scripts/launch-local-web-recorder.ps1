# 1. 检查 SSH 端口转发隧道
$listening = netstat -ano | Select-String -Pattern '127\.0\.0\.1:26379\s+.*LISTENING'
if (-not $listening) {
  Write-Host '>>> 正在拉起连接远端服务端的 SSH 隧道 (25432, 26379, 29000)...' -ForegroundColor Yellow
  $sshTarget = $env:ATP_WEB_RECORDER_SSH_TARGET
  if ([string]::IsNullOrWhiteSpace($sshTarget)) {
    throw '请先设置环境变量 ATP_WEB_RECORDER_SSH_TARGET（例如 user@your-atp-server）'
  }
  $tunnelArgs = @('-N','-T','-p','22','-o','BatchMode=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-L','127.0.0.1:25432:127.0.0.1:25432','-L','127.0.0.1:26379:127.0.0.1:26379','-L','127.0.0.1:29000:127.0.0.1:29000',$sshTarget)
  Start-Process -FilePath 'ssh.exe' -ArgumentList $tunnelArgs -WindowStyle Hidden
  Start-Sleep -Seconds 2
} else {
  Write-Host '>>> 远端连接隧道已就绪。' -ForegroundColor Green
}

# 2. 注入环境配置并启动录制 Worker
$RepoRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'windows-process-env.ps1')
$envPath = Resolve-AtpWebRecorderProfile -RepoRoot $RepoRoot
$vals = Get-AtpWebRecorderEnvironment -ConfiguredEnvFile $envPath
$previousEnvironment = $null
$locationPushed = $false
$workerExitCode = 1
try {
  $previousEnvironment = Push-AtpProcessEnvironment -Values $vals
  $siteUrl = $env:ATP_WEB_RECORDER_SITE_URL
  Write-Host ''
  Write-Host '===================================================' -ForegroundColor Green
  Write-Host ('>>> 本地录制服务已上线 (Worker ID: ' + $env:WEB_RECORDER_WORKER_ID + ')') -ForegroundColor Green
  if (-not [string]::IsNullOrWhiteSpace($siteUrl)) {
    Write-Host ('>>> 打开 ' + $siteUrl + ' 点击开始录制') -ForegroundColor Cyan
  } else {
    Write-Host '>>> 打开已配置的 ATP 服务端站点点击开始录制' -ForegroundColor Cyan
  }
  Write-Host '>>> 本电脑屏幕上将直接弹出真实 Chromium 浏览器窗口！' -ForegroundColor Cyan
  Write-Host '===================================================' -ForegroundColor Green
  Write-Host '提示：录制期间请保持本控制台窗口打开；录制结束关闭本窗口即可。' -ForegroundColor Gray
  Write-Host ''

  Push-Location (Join-Path $RepoRoot 'backend')
  $locationPushed = $true
  & .\.venv\Scripts\python.exe -m app.web_recording_worker
  $workerExitCode = $LASTEXITCODE
} finally {
  if ($locationPushed) { Pop-Location }
  Pop-AtpProcessEnvironment -Previous $previousEnvironment
}
exit $workerExitCode
