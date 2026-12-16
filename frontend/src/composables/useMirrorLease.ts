import { computed, onBeforeUnmount, onMounted, ref, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { deviceApi, type DeviceItem } from '@/api'
import { publishMirrorSyncEvent } from '@/utils/mirrorSync'

interface MirrorLeaseProps {
  open: boolean
  device: DeviceItem | null
  leaseToken?: string | null
}

// 父组件提供的租约只用于控制设备。仅续期和释放当前投屏实例申请的租约。
export function useMirrorLease(props: MirrorLeaseProps, isRemoteClientOnly: ComputedRef<boolean>) {
  const { t } = useI18n()
  const internalLeaseToken = ref<string | null>(null)
  const leaseAcquiring = ref(false)
  const leaseError = ref('')
  const leaseExpiresAt = ref<number | null>(null)
  const leaseRemainingSeconds = ref(0)
  let leaseCountdownTimer: ReturnType<typeof setInterval> | null = null
  let leaseHeartbeatTimer: ReturnType<typeof setInterval> | null = null
  let leaseHeartbeatSeq = 0
  let leaseDeviceId: number | null = null
  let leaseDeviceSerial: string | undefined
  let disposed = false
  let inFlightAcquire: Promise<void> | null = null
  let inFlightAcquireSeq = 0
  const LEASE_TTL_SECONDS = 90

  const effectiveLeaseToken = computed(() => props.leaseToken || internalLeaseToken.value || null)
  const hasControlLease = computed(() => Boolean(effectiveLeaseToken.value))

  const leaseRemainingText = computed(() => {
    if (leaseRemainingSeconds.value <= 0) return t('device.mirror_modal.lease_valid')
    const mins = Math.floor(leaseRemainingSeconds.value / 60)
    const secs = leaseRemainingSeconds.value % 60
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`
  })

  const leaseTooltip = computed(() =>
    hasControlLease.value ? t('device.mirror_modal.lease_tooltip_active') : t('device.mirror_modal.lease_tooltip_readonly'),
  )

  function leaseErrorText(err: unknown): string {
    if (typeof err === 'string' && err.trim()) return err.trim()
    const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
    if (typeof detail === 'string' && detail.trim()) return detail.trim()
    const msg = (err as { message?: unknown })?.message
    if (typeof msg === 'string' && msg.trim()) return msg.trim()
    return t('device.mirror_modal.lease_default_reason')
  }

  function isLeaseTargetCurrent(deviceId: number) {
    return !disposed && props.open && props.device?.id === deviceId && !props.leaseToken && !isRemoteClientOnly.value
  }

  async function acquireInteractiveLease(silent = false, takeoverOwn = false): Promise<void> {
    if (inFlightAcquire) {
      await inFlightAcquire
    }
    if (!props.device || hasControlLease.value || leaseAcquiring.value || isRemoteClientOnly.value) return
    const deviceId = props.device.id
    let stale = false
    leaseAcquiring.value = true
    leaseError.value = ''
    const seq = ++inFlightAcquireSeq
    const runAcquire = (async () => {
      try {
        const res = await deviceApi.acquireLease(deviceId, {
          ttl_seconds: LEASE_TTL_SECONDS,
          owner_label: '投屏控制',
          ...(takeoverOwn ? { takeover_own: true } : {}),
        })
        const token = res.lease_token || null
        if (!isLeaseTargetCurrent(deviceId)) {
          stale = true
          if (token) void deviceApi.releaseLease(deviceId, token).catch(() => {})
          return
        }
        internalLeaseToken.value = token
        leaseDeviceId = token ? deviceId : null
        leaseDeviceSerial = token ? props.device?.serial : undefined
        if (token) {
          startLeaseHeartbeat(LEASE_TTL_SECONDS)
          publishMirrorSyncEvent({ type: 'lease-acquired', deviceId, serial: leaseDeviceSerial })
        }
        if (!silent) message.success(t('device.mirror_modal.acquire_success'))
      } catch (err: unknown) {
        if (!isLeaseTargetCurrent(deviceId)) {
          stale = true
          return
        }
        leaseError.value = leaseErrorText(err)
        if (!silent) message.warning(t('device.mirror_modal.acquire_failed', { reason: leaseError.value }))
      } finally {
        leaseAcquiring.value = false
        if (seq === inFlightAcquireSeq) {
          inFlightAcquire = null
        }
      }
    })()
    inFlightAcquire = runAcquire
    await runAcquire
    if (stale && !disposed && props.open && props.device && !props.leaseToken && !isRemoteClientOnly.value && !hasControlLease.value) {
      await acquireInteractiveLease(true, takeoverOwn)
    }
  }

  function startLeaseHeartbeat(ttl = LEASE_TTL_SECONDS) {
    stopLeaseHeartbeat()
    leaseExpiresAt.value = Date.now() + ttl * 1000
    leaseRemainingSeconds.value = ttl

    leaseCountdownTimer = setInterval(() => {
      if (!leaseExpiresAt.value) return
      const diff = Math.max(0, Math.round((leaseExpiresAt.value - Date.now()) / 1000))
      leaseRemainingSeconds.value = diff
      if (diff <= 0) {
        stopLeaseHeartbeat()
        internalLeaseToken.value = null
        leaseDeviceId = null
        leaseDeviceSerial = undefined
      }
    }, 1000)

    leaseHeartbeatTimer = setInterval(async () => {
      const token = internalLeaseToken.value
      const deviceId = leaseDeviceId
      if (deviceId === null || !token) return
      const attempt = ++leaseHeartbeatSeq
      try {
        await deviceApi.heartbeatLease(deviceId, token, LEASE_TTL_SECONDS)
        if (attempt !== leaseHeartbeatSeq || internalLeaseToken.value !== token) return
        leaseExpiresAt.value = Date.now() + LEASE_TTL_SECONDS * 1000
        leaseRemainingSeconds.value = LEASE_TTL_SECONDS
      } catch {
        if (attempt !== leaseHeartbeatSeq || internalLeaseToken.value !== token) return
        if ((leaseExpiresAt.value ?? 0) > Date.now()) return
        stopLeaseHeartbeat()
        internalLeaseToken.value = null
        leaseDeviceId = null
        leaseDeviceSerial = undefined
        leaseError.value = t('device.mirror_modal.lease_renew_failed')
      }
    }, 25000)
  }

  function stopLeaseHeartbeat() {
    leaseHeartbeatSeq += 1
    if (leaseCountdownTimer) {
      clearInterval(leaseCountdownTimer)
      leaseCountdownTimer = null
    }
    if (leaseHeartbeatTimer) {
      clearInterval(leaseHeartbeatTimer)
      leaseHeartbeatTimer = null
    }
    leaseExpiresAt.value = null
    leaseRemainingSeconds.value = 0
  }

  async function releaseInteractiveLease() {
    const token = internalLeaseToken.value
    const deviceId = leaseDeviceId
    const serial = leaseDeviceSerial
    internalLeaseToken.value = null
    leaseDeviceId = null
    leaseDeviceSerial = undefined
    stopLeaseHeartbeat()
    if (deviceId === null || !token) return
    try {
      await deviceApi.releaseLease(deviceId, token)
    } catch {}
    publishMirrorSyncEvent({ type: 'lease-released', deviceId, serial })
  }

  function releaseLeaseOnPageHide() {
    const token = internalLeaseToken.value
    const deviceId = leaseDeviceId
    const serial = leaseDeviceSerial
    if (deviceId === null || !token) return
    internalLeaseToken.value = null
    leaseDeviceId = null
    leaseDeviceSerial = undefined
    stopLeaseHeartbeat()
    if (typeof fetch === 'function') {
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        'X-Requested-With': 'XMLHttpRequest',
      }
      const localToken = window.__ATP_DESKTOP__?.localToken
      if (localToken) headers['X-Local-Token'] = localToken
      void fetch(`/api/v1/devices/${deviceId}/lease`, {
        method: 'DELETE',
        headers,
        body: JSON.stringify({ lease_token: token }),
        credentials: 'include',
        keepalive: true,
      }).catch(() => {})
    }
    publishMirrorSyncEvent({ type: 'lease-released', deviceId, serial })
  }

  onMounted(() => window.addEventListener('pagehide', releaseLeaseOnPageHide))
  onBeforeUnmount(() => {
    disposed = true
    window.removeEventListener('pagehide', releaseLeaseOnPageHide)
    void releaseInteractiveLease()
  })

  return {
    effectiveLeaseToken,
    hasControlLease,
    leaseAcquiring,
    leaseError,
    leaseRemainingText,
    leaseTooltip,
    acquireInteractiveLease,
    releaseInteractiveLease,
  }
}
