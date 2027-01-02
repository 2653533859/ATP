import http from './http'
import type {
  DeviceItem,
  DevicePackagesResult,
  DevicePackageSnapshotItem,
  DeviceGroupItem,
  DeviceScanResult,
  AndroidWorkerItem,
  DeviceLeaseItem,
  IosDeviceItem,
  IosAppItem,
  AndroidUiTarget,
  AndroidUiTargetDiagnostic,
  AndroidUiHierarchyNode,
  DeviceTransportMetricsOut,
  DeviceExecuteStepOut,
  AndroidUiAnchors,
  ApkItem,
  TaskType,
  MobileRunStatus,
  MobileSpecialTaskItem,
  MobileSpecialRunItem,
  MobileMetricSampleItem,
  MobileIncidentItem,
  MobileRunArtifactItem,
  MobileRunEventItem,
} from '@/types/api'

export interface DeviceMetrics {
  device_id: number
  battery_pct?: number | null
  temperature_c?: number | null
  available_memory_mib?: number | null
  error?: string | null
}

export const deviceApi = {
  collectMetrics: (ids: number[]) =>
    http.post<unknown, DeviceMetrics[]>('/devices/metrics/batch', { device_ids: ids }, { timeout: 45000 }),
  reboot: (id: number) => http.post<unknown, { status: string }>(`/devices/${id}/reboot`, undefined, { timeout: 25000 }),
  list: (params?: { status_filter?: string; worker_id?: string; unclaimed_only?: boolean }) =>
    http.get<unknown, DeviceItem[]>('/devices', { params }),
  workers: () => http.get<unknown, AndroidWorkerItem[]>('/devices/workers'),
  acquireLease: (id: number, data?: { ttl_seconds?: number; owner_label?: string; takeover_own?: boolean }) =>
    http.post<unknown, DeviceLeaseItem>(`/devices/${id}/lease`, data ?? {}),
  heartbeatLease: (id: number, leaseToken: string, ttlSeconds?: number) =>
    http.post<unknown, DeviceLeaseItem>(`/devices/${id}/lease/heartbeat`, {
      lease_token: leaseToken,
      ...(ttlSeconds ? { ttl_seconds: ttlSeconds } : {}),
    }),
  releaseLease: (id: number, leaseToken: string) =>
    http.delete(`/devices/${id}/lease`, { data: { lease_token: leaseToken } }),
  scan: (workerId?: string) =>
    http.post<unknown, DeviceScanResult>('/devices/scan', undefined, {
      params: workerId ? { worker_id: workerId } : undefined,
    }),
  claim: (id: number, data: { worker_id: string; worker_hostname?: string; force?: boolean }) =>
    http.post<unknown, DeviceItem>(`/devices/${id}/claim`, data),
  disconnectionRecovery: (id: number) =>
    http.post<unknown, Record<string, unknown>>(`/devices/${id}/disconnection-recovery`),
  forceTakeoverLease: (id: number, data?: { ttl_seconds?: number; owner_label?: string; reason?: string }) =>
    http.post<unknown, DeviceLeaseItem>(`/devices/${id}/lease/force-takeover`, data ?? {}),
  matchImagePreview: (
    id: number,
    data: {
      project_id?: number
      screenshot_base64?: string
      template_base64?: string
      image_object_name?: string
      image_options?: Record<string, unknown>
      platform?: 'android' | 'ios'
    },
  ) =>
    http.post<
      unknown,
      {
        status: string
        reason?: string
        error_code?: string | null
        bbox?: [number, number, number, number]
        score?: number
        point?: [number, number] | null
        candidates?: Array<{ box: [number, number, number, number]; ncc?: number; [k: string]: unknown }>
      }
    >(`/devices/${id}/match-image-preview`, data),
  cropVisualTemplate: (data: {
    project_id: number
    screenshot_base64: string
    x1: number
    y1: number
    x2: number
    y2: number
    click_x?: number
    click_y?: number
  }) =>
    http.post<unknown, {
      object_name: string
      template_sha256: string
      source_size: [number, number]
      tap_anchor: [number, number]
      quality_ok: boolean
      quality: Record<string, unknown>
      quality_error?: string | null
    }>('/devices/visual-templates/crop', data),
  scanStatus: (scanId: string) => http.get<unknown, DeviceScanResult>(`/devices/scan/${scanId}`),
  get: (id: number) => http.get('/devices/' + id),
  update: (id: number, data: { name?: string; description?: string }) =>
    http.patch(`/devices/${id}`, data),
  delete: (id: number) => http.delete(`/devices/${id}`),
  purgeOffline: () => http.delete<unknown, { deleted_count: number }>('/devices/offline/purge'),
  screenshot: (id: number, options?: { maxWidth?: number; format?: 'png' | 'jpeg' }) =>
    http.get<unknown, Blob>(`/devices/${id}/screenshot`, {
      responseType: 'blob',
      params: options
        ? {
            ...(options.maxWidth ? { max_width: options.maxWidth } : {}),
            ...(options.format ? { fmt: options.format } : {}),
          }
        : undefined,
    }),
  tap: (id: number, data: { x: number; y: number }, leaseToken?: string | null) =>
    http.post(`/devices/${id}/tap`, data, leaseToken ? { headers: { 'X-Device-Lease-Token': leaseToken } } : undefined),
  uiTarget: (id: number, data: { x: number; y: number; include_fallback_bounds?: boolean }) =>
    http.get<unknown, {
      target: AndroidUiTarget | null
      diagnostic?: AndroidUiTargetDiagnostic
      fallback_bounds?: { left: number; top: number; right: number; bottom: number } | null
    }>(`/devices/${id}/ui-target`, { params: data }),
  uiAnchors: (id: number) =>
    http.get<unknown, { anchors: AndroidUiAnchors | null; diagnostic?: AndroidUiTargetDiagnostic }>(`/devices/${id}/ui-anchors`),
  uiHierarchy: (id: number) =>
    http.get<unknown, { nodes: AndroidUiHierarchyNode[]; diagnostic?: AndroidUiTargetDiagnostic }>(`/devices/${id}/ui-hierarchy`),
  transportMetrics: (id: number) =>
    http.get<unknown, DeviceTransportMetricsOut>(`/devices/${id}/transport-metrics`),
  resetTransportMetrics: (id: number) =>
    http.post<unknown, { reset: boolean; serial: string }>(`/devices/${id}/transport-metrics/reset`),
  executeStep: (
    id: number,
    data: { action: string; params: Record<string, unknown>; project_id?: number | null; timeout_seconds?: number },
    leaseToken?: string | null,
  ) =>
    http.post<unknown, DeviceExecuteStepOut>(
      `/devices/${id}/execute-step`,
      data,
      leaseToken ? { headers: { 'X-Device-Lease-Token': leaseToken } } : undefined,
    ),
  packages: (id: number) => http.get<unknown, DevicePackagesResult>(`/devices/${id}/packages`),
  refreshPackages: (id: number, options?: { includeSystem?: boolean }) =>
    http.post<unknown, { status: string; device_id: number; serial: string }>(`/devices/${id}/packages/refresh`, undefined, {
      params: options?.includeSystem ? { include_system: true } : undefined,
    }),
  packageHistory: (id: number, limit = 10) =>
    http.get<unknown, DevicePackageSnapshotItem[]>(`/devices/${id}/packages/history`, { params: { limit } }),
  swipe: (id: number, data: { x1: number; y1: number; x2: number; y2: number; duration_ms?: number }, leaseToken?: string | null) =>
    http.post(`/devices/${id}/swipe`, data, leaseToken ? { headers: { 'X-Device-Lease-Token': leaseToken } } : undefined),
  keyevent: (id: number, keycode: string | number, leaseToken?: string | null) =>
    http.post(`/devices/${id}/keyevent`, { keycode }, leaseToken ? { headers: { 'X-Device-Lease-Token': leaseToken } } : undefined),
  inputText: (id: number, text: string, leaseToken?: string | null) =>
    http.post(`/devices/${id}/text`, { text }, leaseToken ? { headers: { 'X-Device-Lease-Token': leaseToken } } : undefined),
  screenshotUrl: (id: number) => `/api/v1/devices/${id}/screenshot`,
  reconnectStream: (id: number, force = true) =>
    http.post<unknown, { status: string; mode?: string; device_id: number; serial: string; worker_id?: string }>(
      `/devices/by-id/${id}/stream/reconnect`,
      undefined,
      { params: { force } },
    ),
  groups: () => http.get<unknown, DeviceGroupItem[]>('/device-groups'),
  createGroup: (data: { name: string; description?: string; device_ids: number[] }) =>
    http.post<unknown, DeviceGroupItem>('/device-groups', data),
  updateGroup: (id: number, data: { name: string; description?: string; device_ids: number[] }) =>
    http.put<unknown, DeviceGroupItem>(`/device-groups/${id}`, data),
  deleteGroup: (id: number) => http.delete(`/device-groups/${id}`),
  connect: (data: { host: string; port?: number; worker_id?: string }) =>
    http.post<unknown, { success: boolean; message: string; serial: string; device?: DeviceItem }>('/devices/connect', data),
  disconnect: (data: { serial: string; device_id?: number; worker_id?: string }) =>
    http.post<unknown, { success: boolean; message: string; serial: string; worker_id?: string }>('/devices/disconnect', data),
}

export interface WorkflowDebugSnapshot {
  session_id: string
  state: 'paused' | 'completed' | 'error'
  current_node_index: number
  total_nodes: number
  current_node?: Record<string, unknown> | null
  next_node?: Record<string, unknown> | null
  breakpoints: string[]
  context: Record<string, unknown>
  context_diff: Record<string, { old: unknown; new: unknown }>
  watchers: Array<{ name: string; value: unknown; type: string; changed_in_last_step: boolean }>
  history: Array<Record<string, unknown>>
  error?: string | null
}

export const iosApi = {
  recordingFrame: (udid: string) => http.get<unknown, {
    width: number
    height: number
    png: string
    controls: { name: string; x: number; y: number; width: number; height: number }[]
  }>(`/ios-devices/${encodeURIComponent(udid)}/recording-frame`),
  devices: () => http.get<unknown, IosDeviceItem[]>('/ios-devices'),
  createDevice: (data: { udid: string; name?: string; model?: string; platform_version?: string; appium_server_url: string; wda_local_port?: number }) =>
    http.post<unknown, IosDeviceItem>('/ios-devices', data),
  updateDevice: (
    id: number,
    data: Partial<Pick<IosDeviceItem, 'name' | 'model' | 'platform_version' | 'status' | 'appium_server_url' | 'description'>>,
  ) => http.patch<unknown, IosDeviceItem>(`/ios-devices/${id}`, data),
  heartbeatDevice: (id: number) => http.post<unknown, IosDeviceItem>(`/ios-devices/${id}/heartbeat`),
  deleteDevice: (id: number) => http.delete(`/ios-devices/${id}`),
  apps: (projectId?: number) => http.get<unknown, IosAppItem[]>('/ios-apps', { params: { project_id: projectId } }),
  uploadApp: (form: FormData) => http.post<unknown, IosAppItem>('/ios-apps', form),
  updateApp: (
    id: number,
    data: { bundle_id?: string | null; version_name?: string | null; signing_identity?: string | null; provisioning_profile?: string | null; description?: string | null },
  ) => http.patch<unknown, IosAppItem>(`/ios-apps/${id}`, data),
  downloadApp: (id: number) => http.get<unknown, { url: string; filename: string }>(`/ios-apps/${id}/download`),
  deleteApp: (id: number) => http.delete(`/ios-apps/${id}`),
}

export const apkApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, ApkItem[]>('/apks', { params }),
  get: (id: number) => http.get('/apks/' + id),
  upload: (data: FormData) => http.post('/apks', data),
  update: (id: number, data: { description?: string; package_name?: string; version_name?: string; version_code?: number }) =>
    http.patch(`/apks/${id}`, data),
  delete: (id: number) => http.delete(`/apks/${id}`),
  download: (id: number) =>
    http.get<unknown, { url: string; filename: string }>(`/apks/${id}/download`),
}

// ---- Mobile Special Testing ----
export const mobileSpecialApi = {
  // Tasks
  listTasks: (params?: { project_id?: number; task_type?: TaskType }) =>
    http.get<unknown, MobileSpecialTaskItem[]>('/mobile-special/tasks', { params }),
  getTask: (id: number) => http.get<unknown, MobileSpecialTaskItem>(`/mobile-special/tasks/${id}`),
  createTask: (data: object) => http.post<unknown, MobileSpecialTaskItem>('/mobile-special/tasks', data),
  updateTask: (id: number, data: object) => http.patch<unknown, MobileSpecialTaskItem>(`/mobile-special/tasks/${id}`, data),
  deleteTask: (id: number) => http.delete(`/mobile-special/tasks/${id}`),
  triggerTask: (id: number, data?: { device_id?: number; apk_id?: number; app_package?: string }) =>
    http.post<unknown, MobileSpecialRunItem>(`/mobile-special/tasks/${id}/run`, data ?? {}),
  // Runs
  listRuns: (params?: { task_id?: number; task_type?: TaskType; status_filter?: MobileRunStatus; project_id?: number; limit?: number; offset?: number }) =>
    http.get<unknown, MobileSpecialRunItem[]>('/mobile-special/runs', { params }),
  getRun: (id: number) => http.get<unknown, MobileSpecialRunItem>(`/mobile-special/runs/${id}`),
  getRunSamples: (id: number, params?: { metric_type?: string; limit?: number }) =>
    http.get<unknown, MobileMetricSampleItem[]>(`/mobile-special/runs/${id}/samples`, { params }),
  getRunIncidents: (id: number) =>
    http.get<unknown, MobileIncidentItem[]>(`/mobile-special/runs/${id}/incidents`),
  getRunEvents: (id: number, params?: { limit?: number }) =>
    http.get<unknown, MobileRunEventItem[]>(`/mobile-special/runs/${id}/events`, { params }),
  getRunArtifacts: (id: number) =>
    http.get<unknown, MobileRunArtifactItem[]>(`/mobile-special/runs/${id}/artifacts`),
  getArtifactUrl: (runId: number, artifactId: number) =>
    http.get<unknown, { url: string; file_name: string }>(`/mobile-special/runs/${runId}/artifacts/${artifactId}/url`),
  stopRun: (id: number) => http.post<unknown, MobileSpecialRunItem>(`/mobile-special/runs/${id}/stop`),
  replayRun: (id: number) => http.post<unknown, MobileSpecialRunItem>(`/mobile-special/runs/${id}/replay`),
  perfettoAnalyze: (id: number) => http.post<unknown, Record<string, unknown>>(`/mobile-special/runs/${id}/perfetto-analyze`),
  jankAiSummary: (id: number) =>
    http.post<unknown, { summary: string; source: string; cached: boolean; severity_hint?: Record<string, unknown> }>(
      `/mobile-special/runs/${id}/jank-ai-summary`,
    ),
  deleteRun: (id: number) => http.delete<unknown, void>(`/mobile-special/runs/${id}`),
  // Export
  exportRunCsv: (runId: number) =>
    http.get<unknown, Blob>(`/mobile-special/runs/${runId}/export/csv`, { responseType: 'blob' }),
  exportRunJson: (runId: number) =>
    http.get<unknown, Blob>(`/mobile-special/runs/${runId}/export/json`, { responseType: 'blob' }),
  // Statistics
  getOverview: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, { total_runs: number; completed_runs: number; failed_runs: number; running_runs: number; pass_rate: number; avg_duration_ms: number | null; total_incidents: number; recent_runs_7d: number }>('/mobile-special/statistics/overview', { params }),
  getTrend: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, Array<{ date: string; total: number; completed: number; failed: number; pass_rate: number }>>('/mobile-special/statistics/trend', { params }),
}

export interface CompatPageDef {
  key: string
  title: string
  setup_steps: Array<Record<string, unknown>>
}

export interface CompatPageSetItem {
  id: number
  project_id: number
  name: string
  description?: string | null
  app_package?: string | null
  pages: CompatPageDef[]
  device_ids: number[]
  baseline_device_id?: number | null
  created_at?: string | null
  updated_at?: string | null
}

export interface CompatPageResultItem {
  id: number
  run_id: number
  device_id?: number | null
  device_serial: string
  device_label: string
  page_key: string
  page_title: string
  screenshot_url?: string | null
  diff_url?: string | null
  diff_ratio?: number | null
  resolution?: string | null
  status: string
  reviewer_status?: string | null
  reviewer_note?: string | null
  error_message?: string | null
}

export interface CompatVisualRunItem {
  id: number
  page_set_id: number
  project_id: number
  status: string
  baseline_device_id?: number | null
  device_ids: number[]
  summary: Record<string, unknown>
  started_at?: string | null
  finished_at?: string | null
  created_at?: string | null
  results?: CompatPageResultItem[]
}

export const compatPageSetApi = {
  list: (projectId: number) =>
    http.get<unknown, CompatPageSetItem[]>(`/projects/${projectId}/compat-page-sets`),
  create: (
    projectId: number,
    data: { name: string; description?: string; app_package?: string; pages: CompatPageDef[]; device_ids: number[]; baseline_device_id?: number },
  ) => http.post<unknown, CompatPageSetItem>(`/projects/${projectId}/compat-page-sets`, data),
  remove: (setId: number) => http.delete(`/compat-page-sets/${setId}`),
  triggerRun: (setId: number) => http.post<unknown, CompatVisualRunItem>(`/compat-page-sets/${setId}/run`),
  listRuns: (setId: number) => http.get<unknown, CompatVisualRunItem[]>(`/compat-page-sets/${setId}/runs`),
  getRunDetail: (runId: number) => http.get<unknown, CompatVisualRunItem>(`/compat-visual-runs/${runId}`),
  reviewResult: (resultId: number, data: { reviewer_status: 'PASS' | 'WARNING' | 'FAIL'; reviewer_note?: string }) =>
    http.patch<unknown, CompatPageResultItem>(`/compat-visual-results/${resultId}/review`, data),
}
