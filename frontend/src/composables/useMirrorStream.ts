import { onBeforeUnmount, ref, watch, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { deviceApi, type DeviceItem } from '@/api'
import { getRuntimeMode } from '@/runtimeMode'
import { isWebCodecsSupported, useWebCodecsDecoder } from './useWebCodecsDecoder'

interface MirrorStreamOptions {
  isClientMode: ComputedRef<boolean>
  isRemoteClientOnly: ComputedRef<boolean>
  remoteClientOnlyMessage: ComputedRef<string>
  effectiveLeaseToken: ComputedRef<string | null>
  syncEffectiveResolution: (width: number, height: number) => void
  removeWindowMouseListeners: () => void
}

type MirrorControl =
  | { type: 'touch'; action: 0 | 1 | 2; x: number; y: number; w: number; h: number }
  | { type: 'key'; keycode: number }
  | { type: 'text'; text: string }

export function useMirrorStream(
  props: { open: boolean; device: DeviceItem | null; canModify: boolean },
  options: MirrorStreamOptions,
) {
  const { t } = useI18n()
  const { isClientMode, isRemoteClientOnly, remoteClientOnlyMessage, effectiveLeaseToken,
    syncEffectiveResolution, removeWindowMouseListeners } = options
  const scrcpyCanvasRef = ref<HTMLCanvasElement | null>(null)
  const mirrorSrc = ref<string | null>(null)
  const mirrorError = ref('')
  const streamFallbackReason = ref('')
  const previewMode = ref<'live' | 'static'>('live')
  function describeStreamFallback(): string {
    if (typeof window === 'undefined') return ''
    if (!window.isSecureContext) return t('device.mirror_modal.fallback_insecure')
    return t('device.mirror_modal.fallback_no_webcodecs')
  }
  let mirrorTimer: ReturnType<typeof setInterval> | null = null
  let mirrorSession = 0
  let mirrorRefreshingSession: number | null = null

  const isScrcpyLive = ref(false)
  const currentFps = ref(0)
  let scrcpyDecoder: ReturnType<typeof useWebCodecsDecoder> | null = null
  let scrcpyWs: WebSocket | null = null
  // 同一设备重连时，旧解码器和 WebSocket 的回调也必须失效。
  let connection = 0
  let fpsTimer: ReturnType<typeof setInterval> | null = null
  let scrcpyFallbackTimer: ReturnType<typeof setTimeout> | null = null
  let scrcpyInitTimer: ReturnType<typeof setTimeout> | null = null

  let actionRefreshTimer: ReturnType<typeof setTimeout> | null = null

  function scheduleActionRefresh(delay = 150) {
    if (actionRefreshTimer) {
      clearTimeout(actionRefreshTimer)
      actionRefreshTimer = null
    }
    const session = mirrorSession
    actionRefreshTimer = setTimeout(() => {
      actionRefreshTimer = null
      if (!props.open || session !== mirrorSession || !props.device) return
      void refreshMirror(session)
    }, delay)
  }

  function triggerScreenshotFallback(session: number) {
    if (!props.open || session !== mirrorSession || isScrcpyLive.value) return
    void refreshMirror(session)
    if (previewMode.value === 'live') startMirrorPolling()
  }

  function initScrcpyStream(serial: string) {
    if (isRemoteClientOnly.value) {
      mirrorError.value = remoteClientOnlyMessage.value
      return
    }
    const activeSession = mirrorSession
    if (previewMode.value === 'static') {
      void refreshMirror(activeSession)
      return
    }
    const runtime = getRuntimeMode()
    const deviceWorkerId = props.device?.worker_id?.trim()
    const useDeviceScopedScrcpy = Boolean(
      props.device?.id &&
        (isClientMode.value ||
          runtime?.android_multi_node_enabled ||
          runtime?.adb_scan_mode === 'worker' ||
          (deviceWorkerId && deviceWorkerId !== 'local')),
    )
    if (!isWebCodecsSupported() || !scrcpyCanvasRef.value) {
      streamFallbackReason.value = describeStreamFallback()
      triggerScreenshotFallback(activeSession)
      return
    }
    streamFallbackReason.value = ''

    const activeConnection = connection
    let fpsCount = 0
    function disconnect() {
      if (activeConnection !== connection) return
      closeScrcpyStream()
      triggerScreenshotFallback(activeSession)
    }

    scrcpyDecoder = useWebCodecsDecoder({
      canvas: scrcpyCanvasRef.value,
      fpsHint: 60,
      onFrameDecoded: () => {
        if (activeConnection !== connection) return
        fpsCount++
        if (!isScrcpyLive.value) {
          isScrcpyLive.value = true
          stopMirrorPolling()
          if (scrcpyFallbackTimer) {
            clearTimeout(scrcpyFallbackTimer)
            scrcpyFallbackTimer = null
          }
        }
        if (scrcpyCanvasRef.value?.width && scrcpyCanvasRef.value?.height) {
          const w = scrcpyCanvasRef.value.width
          const h = scrcpyCanvasRef.value.height
          if (w > 300 || h > 150) syncEffectiveResolution(w, h)
        }
      },
      onFallback: disconnect,
    })

    fpsTimer = setInterval(() => {
      currentFps.value = fpsCount
      fpsCount = 0
    }, 1000)

    const fallbackWaitMs = useDeviceScopedScrcpy ? 10000 : 5000
    scrcpyFallbackTimer = setTimeout(() => {
      if (activeConnection === connection && !isScrcpyLive.value) {
        triggerScreenshotFallback(activeSession)
      }
    }, fallbackWaitMs)

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const localToken = window.__ATP_DESKTOP__?.localToken
    const params = new URLSearchParams()
    let path = encodeURIComponent(serial)
    if (useDeviceScopedScrcpy && props.device?.id) {
      path = `devices/${props.device.id}`
      if (effectiveLeaseToken.value) params.set('lease_token', effectiveLeaseToken.value)
    }
    if (localToken) params.set('local_token', localToken)
    const query = params.toString()
    const wsUrl = `${proto}//${window.location.host}/ws/scrcpy/${path}${query ? `?${query}` : ''}`
    try {
      scrcpyWs = new WebSocket(wsUrl)
    } catch {
      disconnect()
      return
    }
    scrcpyWs.binaryType = 'arraybuffer'

    scrcpyWs.onmessage = (event) => {
      if (activeConnection !== connection) return
      if (event.data instanceof ArrayBuffer) {
        scrcpyDecoder?.push(new Uint8Array(event.data))
        return
      }
      if (typeof event.data === 'string') {
        try {
          const msg = JSON.parse(event.data) as {
            type?: string
            width?: number
            height?: number
            code?: string
            message?: string
          }
          if (msg.type === 'metadata' && msg.width && msg.height) {
            syncEffectiveResolution(Number(msg.width), Number(msg.height))
          } else if (msg.type === 'error') {
            if (msg.code === 'control_denied') {
              if (msg.message) message.warning(msg.message)
            } else if (msg.message) {
              streamFallbackReason.value = msg.message
            }
          }
        } catch {}
      }
    }

    scrcpyWs.onclose = disconnect
    scrcpyWs.onerror = disconnect
  }

  function sendControl(command: MirrorControl) {
    if (!scrcpyWs || scrcpyWs.readyState !== WebSocket.OPEN) return false
    const token = effectiveLeaseToken.value
    scrcpyWs.send(JSON.stringify(token ? { ...command, lease_token: token } : command))
    return true
  }

  function closeScrcpyStream() {
    connection++
    if (scrcpyInitTimer) {
      clearTimeout(scrcpyInitTimer)
      scrcpyInitTimer = null
    }
    if (scrcpyFallbackTimer) {
      clearTimeout(scrcpyFallbackTimer)
      scrcpyFallbackTimer = null
    }
    if (fpsTimer) {
      clearInterval(fpsTimer)
      fpsTimer = null
    }
    if (scrcpyWs) {
      try {
        scrcpyWs.onmessage = null
        scrcpyWs.onclose = null
        scrcpyWs.onerror = null
        scrcpyWs.close()
      } catch {}
      scrcpyWs = null
    }
    if (scrcpyDecoder) {
      scrcpyDecoder.destroy()
      scrcpyDecoder = null
    }
    removeWindowMouseListeners()
    isScrcpyLive.value = false
    currentFps.value = 0
  }

  async function handleReconnectStream() {
    if (!props.device) return
    if (isRemoteClientOnly.value) {
      mirrorError.value = remoteClientOnlyMessage.value
      return
    }
    const activeDevice = props.device
    mirrorError.value = ''
    streamFallbackReason.value = ''
    stopMirrorPolling()
    closeScrcpyStream()
    const attempt = connection
    if (previewMode.value === 'static') {
      await refreshMirror()
      return
    }
    if (!isWebCodecsSupported() || !scrcpyCanvasRef.value) {
      initScrcpyStream(activeDevice.serial)
      return
    }
    if (props.canModify !== false && typeof deviceApi.reconnectStream === 'function') {
      try {
        await deviceApi.reconnectStream(activeDevice.id, true)
      } catch {}
    }
    if (!props.open || attempt !== connection || props.device?.id !== activeDevice.id) return
    initScrcpyStream(activeDevice.serial)
  }

  watch(previewMode, () => {
    if (!props.open || !props.device) return
    stopMirrorPolling()
    closeScrcpyStream()
    initScrcpyStream(props.device.serial)
  })

  function startStream() {
    if (scrcpyInitTimer) {
      clearTimeout(scrcpyInitTimer)
      scrcpyInitTimer = null
    }
    if (isRemoteClientOnly.value) {
      mirrorError.value = remoteClientOnlyMessage.value
      return
    }
    const activeSession = mirrorSession
    scrcpyInitTimer = setTimeout(() => {
      scrcpyInitTimer = null
      if (!props.open || activeSession !== mirrorSession || !props.device) return
      initScrcpyStream(props.device.serial)
    }, 60)
  }

  function stopStream() {
    mirrorSession++
    mirrorError.value = ''
    streamFallbackReason.value = ''
    if (actionRefreshTimer) {
      clearTimeout(actionRefreshTimer)
      actionRefreshTimer = null
    }
    closeScrcpyStream()
    stopMirrorPolling()
    revokeMirrorUrl()
  }

  onBeforeUnmount(() => {
    stopStream()
  })

  function revokeMirrorUrl() {
    if (mirrorSrc.value) URL.revokeObjectURL(mirrorSrc.value)
    mirrorSrc.value = null
  }

  async function refreshMirror(session = mirrorSession) {
    if (!props.open || !props.device || mirrorRefreshingSession === session || session !== mirrorSession) return false
    if (isRemoteClientOnly.value) {
      mirrorError.value = remoteClientOnlyMessage.value
      stopMirrorPolling()
      return false
    }
    mirrorRefreshingSession = session
    try {
      const blob = await deviceApi.screenshot(props.device.id, { maxWidth: 540, format: 'jpeg' })
      if (session !== mirrorSession) return false
      const nextUrl = URL.createObjectURL(blob)
      const prevUrl = mirrorSrc.value
      mirrorSrc.value = nextUrl
      mirrorError.value = ''
      if (prevUrl) URL.revokeObjectURL(prevUrl)
      return true
    } catch (err: unknown) {
      if (session === mirrorSession && !isScrcpyLive.value) {
        const apiDetail = (err as { detail?: unknown; response?: { data?: { detail?: unknown } } })?.response?.data?.detail
          ?? (err as { detail?: unknown })?.detail
        const baseMsg = t('device.mirror_modal.screenshot_failed')
        mirrorError.value = typeof apiDetail === 'string' && apiDetail.trim() ? `${baseMsg}（${apiDetail.trim()}）` : baseMsg
        stopMirrorPolling()
      }
      return false
    } finally {
      if (mirrorRefreshingSession === session) mirrorRefreshingSession = null
    }
  }

  async function retryScreenshot() {
    const session = mirrorSession
    mirrorError.value = ''
    if ((await refreshMirror(session)) && session === mirrorSession && !isScrcpyLive.value && previewMode.value === 'live') {
      startMirrorPolling()
    }
  }

  function onMirrorError() {
    revokeMirrorUrl()
    mirrorError.value = t('device.mirror_modal.display_failed')
    stopMirrorPolling()
  }

  function startMirrorPolling() {
    stopMirrorPolling()
    if (previewMode.value === 'static' || isRemoteClientOnly.value) return
    const activeSession = mirrorSession
    mirrorTimer = setInterval(() => {
      void refreshMirror(activeSession)
    }, 350)
  }

  function stopMirrorPolling() {
    if (mirrorTimer !== null) {
      clearInterval(mirrorTimer)
      mirrorTimer = null
    }
  }

  return {
    scrcpyCanvasRef,
    mirrorSrc,
    mirrorError,
    streamFallbackReason,
    previewMode,
    isScrcpyLive,
    currentFps,
    startStream,
    stopStream,
    scheduleActionRefresh,
    handleReconnectStream,
    closeScrcpyStream,
    sendControl,
    refreshMirror,
    retryScreenshot,
    onMirrorError,
    startMirrorPolling,
  }
}
