import { ref, type ComputedRef, type Ref } from 'vue'
import { message } from 'ant-design-vue'
import {
  deviceApi,
  type AndroidWorkerItem,
  type DeviceItem,
  type DeviceLeaseItem,
} from '@/api'
import { errorMessage } from './appWorkbenchHelpers'

interface UseAppDeviceLeaseOptions {
  devices: Ref<DeviceItem[]>
  displayDevices: ComputedRef<DeviceItem[]>
  workers: Ref<AndroidWorkerItem[]>
  selectedProjectId: Ref<number | null>
  selectedDeviceId: Ref<number | null>
  selectedDevice: ComputedRef<DeviceItem | null>
  canManageDevices: ComputedRef<boolean>
  isDesktopClient: ComputedRef<boolean>
  effectiveDeviceStatus: (device: DeviceItem) => DeviceItem['status']
  syncLocalDevicesNow: () => Promise<unknown>
  loadWorkers: (projectId: number, sequence: number) => Promise<void>
  loadDevices: (projectId: number, sequence: number) => Promise<void>
  getProjectDataSequence: () => number
  isUnmounted: () => boolean
  t: (key: string, params?: Record<string, unknown>) => string
}

export function useAppDeviceLease({
  devices,
  displayDevices,
  workers,
  selectedProjectId,
  selectedDeviceId,
  selectedDevice,
  canManageDevices,
  isDesktopClient,
  effectiveDeviceStatus,
  syncLocalDevicesNow,
  loadWorkers,
  loadDevices,
  getProjectDataSequence,
  isUnmounted,
  t,
}: UseAppDeviceLeaseOptions) {
  const scanning = ref(false)
  const leaseLoading = ref(false)
  const lease = ref<DeviceLeaseItem | null>(null)
  const deletingDeviceId = ref<number | null>(null)
  const purgingOffline = ref(false)
  let leaseHeartbeatTimer: number | null = null

  async function waitForScan(scanId: string) {
    for (let attempt = 0; attempt < 20; attempt += 1) {
      if (isUnmounted()) return
      await new Promise((resolve) => window.setTimeout(resolve, 500))
      if (isUnmounted()) return
      const result = await deviceApi.scanStatus(scanId)
      if (isUnmounted()) return
      devices.value = result.devices
      if (result.status === 'completed') {
        message.success(t('app_workbench.scan_success', { count: devices.value.length }))
        return
      }
      if (result.status === 'partial_failed') {
        message.warning(`部分节点扫描失败（失败 ${result.failed_workers ?? 1}/${result.total_workers ?? 1}），已同步在线节点设备`)
        return
      }
      if (result.status === 'failed') throw new Error(result.error || t('app_workbench.scan_failed'))
    }
    message.info(t('app_workbench.scan_pending'))
  }

  async function scanDevices() {
    if (!canManageDevices.value) return
    scanning.value = true
    try {
      if (isDesktopClient.value) {
        await syncLocalDevicesNow()
        if (selectedProjectId.value) {
          await loadWorkers(selectedProjectId.value, getProjectDataSequence())
        }
        if (workers.value.length === 0) {
          if (selectedProjectId.value) {
            await loadDevices(selectedProjectId.value, getProjectDataSequence())
          } else {
            devices.value = await deviceApi.list()
          }
          message.success(t('app_workbench.scan_success', { count: devices.value.length }))
          return
        }
      }
      const result = await deviceApi.scan()
      devices.value = result.devices
      if (result.status === 'failed') {
        if (
          typeof result.error === 'string'
          && result.error.includes('no_online_android_worker')
          && devices.value.some((d) => d.status === 'online' && Boolean(d.client_id))
        ) {
          message.success(t('app_workbench.scan_success', { count: devices.value.length }))
          return
        }
        throw new Error(result.error || t('app_workbench.scan_failed'))
      }
      if (result.status === 'queued' || result.status === 'running') {
        if (!result.scan_id) throw new Error(t('app_workbench.scan_pending'))
        message.info(t('app_workbench.scan_queued'))
        await waitForScan(result.scan_id)
      } else {
        message.success(t('app_workbench.scan_success', { count: devices.value.length }))
      }
    } catch (error: unknown) {
      message.error(errorMessage(error, t('app_workbench.scan_failed')))
    } finally {
      scanning.value = false
    }
  }

  async function deleteOfflineDevice(device: DeviceItem) {
    if (!canManageDevices.value) return
    deletingDeviceId.value = device.id
    try {
      await deviceApi.delete(device.id)
      message.success('已删除离线设备记录')
      devices.value = devices.value.filter((d) => d.id !== device.id)
      if (selectedDeviceId.value === device.id) {
        selectedDeviceId.value = displayDevices.value[0]?.id ?? null
      }
    } catch (err: unknown) {
      message.error(errorMessage(err, '删除设备失败'))
    } finally {
      deletingDeviceId.value = null
    }
  }

  async function purgeOfflineDevices() {
    if (!canManageDevices.value) return
    purgingOffline.value = true
    try {
      const res = await deviceApi.purgeOffline()
      message.success(`已清理 ${res.deleted_count} 台离线设备`)
      devices.value = devices.value.filter((d) => effectiveDeviceStatus(d) !== 'offline')
      if (selectedDevice.value && effectiveDeviceStatus(selectedDevice.value) === 'offline') {
        selectedDeviceId.value = devices.value[0]?.id ?? null
      }
    } catch (err: unknown) {
      message.error(errorMessage(err, '清理离线设备失败'))
    } finally {
      purgingOffline.value = false
    }
  }

  function stopLeaseHeartbeat() {
    if (leaseHeartbeatTimer !== null) {
      window.clearInterval(leaseHeartbeatTimer)
      leaseHeartbeatTimer = null
    }
  }

  async function heartbeatLease() {
    const current = lease.value
    if (!current?.lease_token) return
    try {
      const result = await deviceApi.heartbeatLease(current.device_id, current.lease_token, 120)
      lease.value = { ...result, lease_token: current.lease_token }
    } catch {
      stopLeaseHeartbeat()
      lease.value = null
      message.warning(t('app_workbench.lease_expired'))
    }
  }

  function startLeaseHeartbeat() {
    stopLeaseHeartbeat()
    leaseHeartbeatTimer = window.setInterval(() => { void heartbeatLease() }, 30000)
  }

  async function acquireLease() {
    const device = selectedDevice.value
    if (!device || !canManageDevices.value) return
    leaseLoading.value = true
    try {
      const result = await deviceApi.acquireLease(device.id, { ttl_seconds: 120, owner_label: 'app-workbench' })
      if (!result.lease_token) throw new Error(t('app_workbench.lease_token_missing'))
      lease.value = result
      startLeaseHeartbeat()
      message.success(t('app_workbench.reserve_success'))
    } catch (error: unknown) {
      message.error(errorMessage(error, t('app_workbench.reserve_failed')))
    } finally {
      leaseLoading.value = false
    }
  }

  async function releaseLease(silent = false) {
    if (!canManageDevices.value && !silent) return
    const current = lease.value
    if (!current?.lease_token) return
    leaseLoading.value = true
    try {
      await deviceApi.releaseLease(current.device_id, current.lease_token)
      lease.value = null
      stopLeaseHeartbeat()
      if (!silent) message.success(t('app_workbench.release_success'))
    } catch (error: unknown) {
      if (!silent) message.error(errorMessage(error, t('app_workbench.release_failed')))
    } finally {
      leaseLoading.value = false
    }
  }

  function releaseLeaseOnPageHide() {
    const current = lease.value
    if (!current?.lease_token || typeof fetch !== 'function') return
    lease.value = null
    stopLeaseHeartbeat()
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
      'X-ATP-Client-Mode': isDesktopClient.value ? 'client' : 'server',
    }
    const localToken = window.__ATP_DESKTOP__?.localToken
    if (localToken) headers['X-Local-Token'] = localToken
    void fetch(`/api/v1/devices/${current.device_id}/lease`, {
      method: 'DELETE',
      credentials: 'include',
      keepalive: true,
      headers,
      body: JSON.stringify({ lease_token: current.lease_token }),
    }).catch(() => undefined)
  }

  return {
    scanning,
    leaseLoading,
    lease,
    deletingDeviceId,
    purgingOffline,
    scanDevices,
    waitForScan,
    deleteOfflineDevice,
    purgeOfflineDevices,
    acquireLease,
    startLeaseHeartbeat,
    stopLeaseHeartbeat,
    heartbeatLease,
    releaseLease,
    releaseLeaseOnPageHide,
  }
}
