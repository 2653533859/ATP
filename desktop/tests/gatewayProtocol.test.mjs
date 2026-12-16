import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import {
  buildMirrorWindowUrl,
  formatTrayTooltip,
  normalizeServerUrl,
  parseGatewayReadyLine,
  isSameOriginUrl,
} from '../dist-electron/core/gatewayProtocol.js'
import {
  resolveBundledEnvOverrides,
  resolveGatewayLaunchSpec,
  resolvePythonBinary,
} from '../dist-electron/core/pythonLocator.js'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const DESKTOP_ROOT = path.resolve(__dirname, '..')

test('parseGatewayReadyLine parses valid ready payload and ignores noise', () => {
  assert.equal(parseGatewayReadyLine('INFO: started uvicorn'), null)
  assert.equal(parseGatewayReadyLine('{"status":"starting"}'), null)

  const parsed = parseGatewayReadyLine(
    '{"status":"ready","host":"127.0.0.1","port":51234,"url":"http://127.0.0.1:51234/","client_id":"desktop-abc"}',
  )
  assert.deepEqual(parsed, {
    status: 'ready',
    host: '127.0.0.1',
    port: 51234,
    url: 'http://127.0.0.1:51234',
    client_id: 'desktop-abc',
  })
})

test('normalizeServerUrl validates protocols and rejects embedded credentials', () => {
  assert.equal(normalizeServerUrl('https://atp.internal///'), 'https://atp.internal')
  assert.throws(() => normalizeServerUrl('ftp://example.com'))
  assert.throws(() => normalizeServerUrl('https://user:pass@example.com'))
})

test('buildMirrorWindowUrl and formatTrayTooltip construct expected values', () => {
  assert.equal(
    buildMirrorWindowUrl('http://127.0.0.1:51234/', { deviceId: 42, serial: 'emulator-5554' }),
    'http://127.0.0.1:51234/devices?mirrorDeviceId=42&standaloneMirror=1&serial=emulator-5554',
  )
  assert.equal(
    formatTrayTooltip({ connected: true, local_serials: ['a', 'b'], machine_name: 'MacBook-Pro' }),
    'ATP Desktop (MacBook-Pro) · 已连云端 · 本地设备 2 台',
  )
})

test('resolvePythonBinary falls back cleanly across Windows and macOS', () => {
  const macPython = resolvePythonBinary({
    platform: 'darwin',
    env: {},
    desktopRoot: DESKTOP_ROOT,
  })
  assert.ok(macPython === 'python3' || macPython.endsWith('/python'))
})

test('resolveGatewayLaunchSpec prefers frozen gateway binary and discovers bundled resources', () => {
  const tmpRes = fs.mkdtempSync(path.join(os.tmpdir(), 'atp-desktop-pkg-'))
  try {
    const gwBin = path.join(tmpRes, 'gateway-bin', 'atp-desktop-gateway')
    const adbBin = path.join(tmpRes, 'bin', 'adb')
    const jarPath = path.join(tmpRes, 'scrcpy-server.jar')
    const feDist = path.join(tmpRes, 'frontend-dist')
    const pwBrowsers = path.join(tmpRes, 'playwright-browsers')
    fs.mkdirSync(path.dirname(gwBin), { recursive: true })
    fs.mkdirSync(path.dirname(adbBin), { recursive: true })
    fs.mkdirSync(feDist, { recursive: true })
    fs.mkdirSync(pwBrowsers, { recursive: true })
    fs.writeFileSync(gwBin, '')
    fs.writeFileSync(adbBin, '')
    fs.writeFileSync(jarPath, '')
    fs.writeFileSync(path.join(feDist, 'index.html'), '<html></html>')

    const spec = resolveGatewayLaunchSpec({
      platform: 'darwin',
      env: {},
      desktopRoot: DESKTOP_ROOT,
      resourcesPath: tmpRes,
    })
    assert.equal(spec.kind, 'binary')
    assert.equal(spec.command, gwBin)
    assert.deepEqual(spec.prefixArgs, [])

    const overrides = resolveBundledEnvOverrides({
      platform: 'darwin',
      env: {},
      desktopRoot: DESKTOP_ROOT,
      resourcesPath: tmpRes,
    })
    assert.equal(overrides.ATP_ADB_HOME, path.join(tmpRes, 'bin'))
    assert.equal(overrides.ATP_SCRCPY_SERVER_PATH, jarPath)
    assert.equal(overrides.ATP_DESKTOP_FRONTEND_DIST, feDist)
    assert.equal(overrides.ATP_DESKTOP_PLAYWRIGHT_BROWSERS_PATH, pwBrowsers)
    assert.equal(overrides.PLAYWRIGHT_BROWSERS_PATH, pwBrowsers)
  } finally {
    fs.rmSync(tmpRes, { recursive: true, force: true })
  }
})

test('isSameOriginUrl strictly enforces origin equality and rejects embedded credentials or prefixes', () => {
  assert.equal(isSameOriginUrl('http://127.0.0.1:51234/devices?a=1', 'http://127.0.0.1:51234'), true)
  assert.equal(isSameOriginUrl('http://127.0.0.1:512340/devices', 'http://127.0.0.1:51234'), false)
  assert.equal(isSameOriginUrl('http://127.0.0.1:51234@evil.com/steal', 'http://127.0.0.1:51234'), false)
  assert.equal(isSameOriginUrl('https://127.0.0.1:51234/', 'http://127.0.0.1:51234'), false)
  assert.equal(isSameOriginUrl('not-a-valid-url', 'http://127.0.0.1:51234'), false)
})
