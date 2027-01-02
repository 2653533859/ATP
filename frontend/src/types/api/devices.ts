export type DeviceStatus = 'online' | 'offline' | 'busy'
export type DeviceScanStatus = 'queued' | 'running' | 'completed' | 'failed'

export interface DeviceItem {
  id: number
  serial: string
  worker_id?: string | null
  worker_hostname?: string | null
  client_id?: string | null
  owner_id?: number | null
  connection_mode?: string
  name?: string | null
  model?: string | null
  brand?: string | null
  os_version?: string | null
  sdk_version?: string | null
  resolution?: string | null
  status: DeviceStatus
  ip_address?: string | null
  port?: number | null
  description?: string | null
  last_seen_at?: string | null
  created_at: string
  updated_at: string
}

export interface DevicePackagesResult {
  device_id: number
  serial: string
  current_package: string | null
  current_activity: string | null
  packages: string[]
  read_at: string | null
  stale: boolean
  source?: string | null
}

export interface DevicePackageSnapshotItem {
  id: number
  device_id: number
  serial: string
  current_package: string | null
  current_activity: string | null
  packages: string[]
  source: string
  triggered_by: number | null
  read_at: string
}

export interface DeviceGroupItem {
  id: number
  name: string
  description?: string | null
  devices: DeviceItem[]
  created_at: string
  updated_at: string
}

export interface DeviceScanItem {
  worker_id: string
  scan_id: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'timed_out'
  count: number
  error?: string | null
}

export interface DeviceScanResult {
  status: DeviceScanStatus | 'partial_failed'
  scan_id?: string | null
  total_workers?: number
  completed_workers?: number
  failed_workers?: number
  items?: DeviceScanItem[]
  devices: DeviceItem[]
  error?: string | null
}

export interface AndroidWorkerItem {
  worker_id: string
  status: 'online'
  queues: string[]
  capabilities: string[]
  hostname?: string | null
  pid?: number | null
  instance_generation?: number | null
  adb_ok?: boolean | null
  busy?: boolean | null
  updated_at: number
  expires_at: number
}

export interface DeviceLeaseItem {
  device_id: number
  owner_id?: number | null
  owner_label: string
  acquired_at: string
  heartbeat_at: string
  expires_at: string
  lease_token?: string | null
}

export interface IosDeviceItem {
  id: number
  udid: string
  name?: string | null
  model?: string | null
  platform_version?: string | null
  status: DeviceStatus
  appium_server_url: string
  wda_local_port?: number | null
  description?: string | null
  last_seen_at?: string | null
  created_at: string
  updated_at: string
}

export interface IosAppItem {
  id: number
  project_id: number
  filename: string
  bundle_id?: string | null
  version_name?: string | null
  file_size: number
  signing_identity?: string | null
  provisioning_profile?: string | null
  description?: string | null
  created_at: string
  updated_at: string
}

export interface AndroidUiTarget {
  text?: string | null
  resourceId?: string | null
  contentDesc?: string | null
  className?: string | null
  bounds?: { left: number; top: number; right: number; bottom: number } | null
  clickable?: boolean
  enabled?: boolean
}

export interface AndroidUiTargetDiagnostic {
  status: 'found' | 'not_found' | 'unavailable'
  code?: string | null
}

export interface AndroidUiHierarchyNode {
  bounds: { left: number; top: number; right: number; bottom: number }
  area?: number
  text?: string
  resourceId?: string
  contentDesc?: string
  className?: string
  packageName?: string
  clickable?: boolean
  enabled?: boolean
  isLeaf?: boolean
}

export interface DeviceTransportMetricOp {
  count: number
  failures: number
  timeouts: number
  bytes: number
  dropped: number
  max_queue_depth: number
  sample_count: number
  p50_ms: number | null
  p95_ms: number | null
  updated_at: number
}

export interface DeviceTransportMetricsOut {
  serial: string
  operations: Record<string, DeviceTransportMetricOp>
}

export interface DeviceExecuteStepOut {
  success: boolean
  error?: string | null
  duration_ms: number
  data?: Record<string, unknown> | null
}

export interface AndroidUiAnchors {
  text?: string | null
  resourceId?: string | null
  contentDesc?: string | null
  packageName?: string | null
}

export interface ApkItem {
  id: number
  project_id: number
  filename: string
  package_name?: string | null
  version_name?: string | null
  version_code?: number | null
  file_size: number
  object_name: string
  description?: string | null
  uploaded_by: number
  created_at: string
  updated_at: string
}

// ---- Mobile Special Testing ----
export type TaskType = 'performance' | 'stability' | 'fluency'
export type SourceType = 'apk_only' | 'case' | 'suite' | 'monkey'
export type DeviceScopeType = 'single_device' | 'device_group' | 'manual_pick'
export type MobileRunStatus = 'pending' | 'running' | 'completed' | 'failed' | 'stopped'
export type MobileTriggerType = 'manual' | 'schedule' | 'webhook'
export type IncidentType = 'crash' | 'anr' | 'fatal_log' | 'watchdog'
export type ArtifactType = 'csv' | 'json' | 'screenshot' | 'raw_log' | 'trace' | 'replay'

export interface MobileSpecialTaskItem {
  id: number
  name: string
  project_id: number
  task_type: TaskType
  source_type: SourceType
  source_id?: number | null
  device_scope_type: DeviceScopeType
  device_id?: number | null
  device_group_tag?: string | null
  apk_id?: number | null
  app_package?: string | null
  config_json: Record<string, unknown>
  schedule_enabled: boolean
  cron_expression?: string | null
  last_run_at?: string | null
  next_run_at?: string | null
  created_by?: number | null
  updated_by?: number | null
  created_at: string
  updated_at: string
}

export interface MobileSpecialRunItem {
  id: number
  task_id: number
  task_type: TaskType
  status: MobileRunStatus
  device_id?: number | null
  device_serial?: string | null
  apk_id?: number | null
  app_package?: string | null
  started_at?: string | null
  finished_at?: string | null
  duration_ms?: number | null
  summary_json: Record<string, unknown>
  config_snapshot: Record<string, unknown>
  trigger_type: MobileTriggerType
  triggered_by?: number | null
  created_at: string
  updated_at: string
  task_name?: string
}

export interface MobileMetricSampleItem {
  id: number
  run_id: number
  sample_time: string
  metric_type: string
  metric_value: number
  source?: string | null
  extra_json: Record<string, unknown>
}

export interface MobileIncidentItem {
  id: number
  run_id: number
  incident_type: IncidentType
  event_time: string
  title?: string | null
  detail?: string | null
  process_name?: string | null
  thread_name?: string | null
  artifact_path?: string | null
}

export interface MobileRunArtifactItem {
  id: number
  run_id: number
  artifact_type: ArtifactType
  file_path: string
  file_name: string
  file_size?: number | null
  created_at: string
}

export interface MobileRunEventItem {
  id: number
  run_id: number
  sequence: number
  event_time: string
  event_type: string
  phase?: string | null
  action?: string | null
  level?: string | null
  message?: string | null
  parameters_json: Record<string, unknown>
  result_json: Record<string, unknown>
  duration_ms?: number | null
}
