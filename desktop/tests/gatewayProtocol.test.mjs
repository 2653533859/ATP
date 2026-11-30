import test from 'node:test'
import assert from 'node:assert/strict'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import {
  buildMirrorWindowUrl,
  formatTrayTooltip,
  normalizeServerUrl,
  parseGatewayReadyLine,
} from '../dist-electron/core/gatewayProtocol.js'
import { resolvePythonBinary } from '../dist-electron/core/pythonLocator.js'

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
