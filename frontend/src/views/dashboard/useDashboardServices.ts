import { computed, ref, watch, type Ref } from 'vue'
import { remoteToolboxApi, type RemoteToolboxCheckItem, type RemoteToolboxOverview } from '@/api'
import { useClientApp } from '@/composables/useClientApp'

// 网关默认每 15 秒同步一次。只在首次注册期间等待，最多两个心跳周期。
const REGISTRATION_TIMEOUT = 30_000
const LOCAL_PROBE_INTERVAL = 2_000

function isRegistrationWarning(check: RemoteToolboxCheckItem) {
  return check.status === 'warning' && check.code === 'no_worker'
    && (check.key === 'android_worker' || check.key === 'adb')
}

const priority = { error: 0, warning: 1, ok: 2 }

export function useDashboardServices(canSeeServices: Readonly<Ref<boolean>>) {
  const { clientInfo, isClientMode, refreshClientInfo } = useClientApp()
  const serviceChecks = ref<RemoteToolboxCheckItem[]>([])
  const serviceOverviewStatus = ref<RemoteToolboxOverview['status'] | null>(null)
  const servicesLoading = ref(false)
  const registrationPending = ref(false)
  const isSyncing = (check: RemoteToolboxCheckItem) => registrationPending.value && isRegistrationWarning(check)
  const degradedServiceCount = computed(() =>
    serviceChecks.value.filter(check => check.status !== 'ok' && !isSyncing(check)).length,
  )

  // 该接口需要工程师权限。离开页面或权限变化时，停止探测并丢弃尚未返回的结果。
  watch(canSeeServices, (allowed, _, onCleanup) => {
    serviceChecks.value = []
    serviceOverviewStatus.value = null
    registrationPending.value = false
    servicesLoading.value = false
    if (!allowed) return

    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let deadline: ReturnType<typeof setTimeout>
    let disposed = false

    function stopProbing() {
      clearTimeout(timer)
      controller.abort()
    }

    onCleanup(() => {
      disposed = true
      clearTimeout(deadline)
      stopProbing()
    })

    async function confirmRegistration() {
      if (controller.signal.aborted) return
      stopProbing()
      // 本机有 ADB 不等于服务端已注册。只有新的服务端检查才能将告警改为正常。
      await loadOverview(false)
      clearTimeout(deadline)
    }

    async function probeLocalNode() {
      const info = await refreshClientInfo(controller.signal)
      if (controller.signal.aborted) return
      if (info?.last_error || info?.is_client === false) {
        registrationPending.value = false
        void confirmRegistration()
      } else if (info?.last_sync_at) {
        void confirmRegistration()
      } else {
        timer = setTimeout(probeLocalNode, LOCAL_PROBE_INTERVAL)
      }
    }

    async function loadOverview(initial: boolean) {
      const waitingForFirstSync = initial && isClientMode.value
        && !clientInfo.value?.last_sync_at && !clientInfo.value?.last_error
      servicesLoading.value = initial
      try {
        const overview = await remoteToolboxApi.overview()
        if (disposed) return
        serviceOverviewStatus.value = overview.status
        serviceChecks.value = [...overview.checks].sort((a, b) => priority[a.status] - priority[b.status])
        registrationPending.value = waitingForFirstSync && overview.checks.some(isRegistrationWarning)
        if (registrationPending.value) {
          // 即使复查请求还没返回，也只能在限时内暂缓展示服务端告警。
          deadline = setTimeout(() => {
            registrationPending.value = false
            void confirmRegistration()
          }, REGISTRATION_TIMEOUT)
          timer = setTimeout(probeLocalNode, LOCAL_PROBE_INTERVAL)
        }
      } catch {
        if (disposed) return
        registrationPending.value = false
        if (!isClientMode.value && initial && import.meta.env.VITE_ENABLE_PROTOTYPE_DATA === 'true') {
          serviceOverviewStatus.value = 'ok'
          serviceChecks.value = [
            { key: 'postgres', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.2, resources: [] },
            { key: 'redis', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 2.1, resources: [] },
            { key: 'minio', category: 'infrastructure', status: 'ok', code: 'ok', latency_ms: 1.5, resources: [] },
            { key: 'android_worker', category: 'execution', status: 'ok', code: 'online', latency_ms: 1.8, resources: [] },
          ]
          return
        }
        serviceOverviewStatus.value = null
        serviceChecks.value = []
      } finally {
        if (!disposed) servicesLoading.value = false
      }
    }

    void loadOverview(true)
  }, { immediate: true })

  return { serviceChecks, serviceOverviewStatus, servicesLoading, registrationPending, isSyncing, degradedServiceCount }
}
