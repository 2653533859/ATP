import type { ScopeType } from './common'

export interface EnvAuthExtractionItem {
  variable: string
  type: 'jsonpath' | 'regex' | 'xpath'
  expression: string
}

export interface EnvAuthConfig {
  enabled: boolean
  mode: 'http' | 'case'
  login_case_id?: number | null
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  url: string
  headers?: Record<string, string>
  params?: Record<string, string>
  body_type: 'none' | 'json' | 'form' | 'raw'
  body?: unknown
  extractions: EnvAuthExtractionItem[]
  inject_header_name: string
  inject_header_template: string
  persist_cookies: boolean
  cache_ttl_seconds: number
  timeout?: number
}

export interface EnvAuthCacheStatus {
  has_cache: boolean
  updated_at?: string | null
  expires_at?: string | null
  expired: boolean
  variable_keys: string[]
  cookie_names: string[]
  header_names: string[]
}

export interface EnvAuthRefreshResult extends EnvAuthCacheStatus {
  status_code?: number | null
  refreshed: boolean
}

export interface EnvironmentItem {
  id: number
  name: string
  description?: string | null
  base_url?: string | null
  web_base_url?: string | null
  auth_config?: Partial<EnvAuthConfig> | null
  auth_cache_status?: EnvAuthCacheStatus | null
  project_id: number
  created_at?: string
  updated_at?: string
}

export type ConfigurationSnapshotDomain =
  | 'environment'
  | 'global_variable'
  | 'ai_llm'
  | 'storage_policy'
  | 'notification'
  | 'performance_node'

export interface ConfigurationEntryItem {
  domain: string
  resource_id?: number | null
  project_id?: number | null
  name: string
  status: string
  updated_at?: string | null
  summary: Record<string, unknown>
  route: string
  can_manage: boolean
}

export interface ConfigurationSectionItem {
  key: string
  title: string
  description: string
  route: string
  project_scoped: boolean
  readonly: boolean
  available: boolean
  count: number
  entries: ConfigurationEntryItem[]
}

export interface ConfigurationCenterOverview {
  checked_at: string
  project_id?: number | null
  sections: ConfigurationSectionItem[]
}

export interface ConfigurationRevisionItem {
  id: number
  domain: string
  resource_id: number
  project_id?: number | null
  resource_name: string
  fingerprint: string
  reason?: string | null
  redacted_payload: Record<string, unknown>
  created_by?: number | null
  created_at: string
  updated_at: string
}

export interface ConfigurationRevisionDiffChange {
  path: string
  change_type: 'added' | 'removed' | 'changed'
  changed: boolean
  sensitive: boolean
  before?: unknown
  after?: unknown
}

export interface ConfigurationRevisionImpact {
  code: string
  title: string
  description: string
  severity: 'high' | 'medium' | 'low'
  affected_features: string[]
}

export interface ConfigurationRevisionDiff {
  revision_id: number
  domain: string
  resource_id: number
  project_id?: number | null
  resource_name: string
  historical_fingerprint: string
  current_fingerprint?: string | null
  current_available: boolean
  current_status: 'available' | 'missing'
  changed: boolean
  changed_field_count: number
  sensitive_changed_field_count: number
  truncated: boolean
  message?: string | null
  changes: ConfigurationRevisionDiffChange[]
  impacts: ConfigurationRevisionImpact[]
}

export interface ConfigurationRevisionRollbackResult {
  source_revision_id: number
  resource_id: number
  domain: string
  changed: boolean
  message: string
  revision: ConfigurationRevisionItem
}

export interface EnvVariableItem {
  id?: number
  key: string
  value: string
  is_secret: boolean
}

export type NotificationChannel = 'email' | 'wechat' | 'dingtalk'

export interface NotificationItem {
  id: number
  name: string
  channel: NotificationChannel
  config: Record<string, unknown>
  is_enabled: boolean
  updated_at?: string
}

export interface NotificationDeliveryItem {
  id: number
  project_id: number
  notification_config_id?: number | null
  notification_name: string
  channel: NotificationChannel
  status: 'sent' | 'failed'
  attempts: number
  summary: Record<string, unknown>
  error_message?: string | null
  created_at: string
}

export interface StoragePrefixStatItem {
  prefix: string
  object_count: number
  total_bytes: number
}

export interface StorageStatsItem {
  bucket: string
  total_object_count: number
  total_bytes: number
  prefixes: StoragePrefixStatItem[]
}

export interface StorageObjectPreviewItem {
  object_name: string
  last_modified?: string | null
  referenced_by_count: number
}

export interface StorageReferenceItem {
  reference_type: string
  record_id: number
  field_name: string
  object_name: string
  repairable: boolean
}

export interface StorageCleanupPreviewItem {
  prefixes: string[]
  retention_days: number
  scanned_object_count: number
  expired_object_count: number
  deletable_count: number
  blocked_count: number
  orphan_reference_count: number
  size_evicted_count?: number
  deletable_objects: StorageObjectPreviewItem[]
  blocked_objects: StorageObjectPreviewItem[]
  orphan_references: StorageReferenceItem[]
}

export interface StorageCleanupExecuteItem {
  requested_count: number
  deleted_count: number
  skipped_referenced_count: number
  missing_count: number
  repaired_reference_count: number
  deleted_objects: string[]
  skipped_objects: string[]
  repaired_references: StorageReferenceItem[]
}

export interface StorageDatasetReconcileItem {
  project_id: number
  dry_run: boolean
  scanned_count: number
  referenced_count: number
  orphan_count: number
  orphaned_objects: string[]
  truncated: boolean
  deleted_count: number
  errors: string[]
}

export interface StoragePolicyItem {
  id: number
  name: string
  prefix: string
  retention_days: number
  max_size_gb?: number | null
  enabled: boolean
  description?: string | null
  created_at: string
  updated_at: string
}

export interface StoragePolicyPayload {
  name?: string
  prefix?: string
  retention_days?: number
  max_size_gb?: number | null
  enabled?: boolean
  description?: string | null
}

export interface StorageAlertPayload {
  bucket: string
  total_bytes: number
  total_gb: number
  threshold_gb: number
  triggered_at: string
}

export interface StorageAlertResponse {
  alert: StorageAlertPayload | null
}

export interface GlobalVariableItem {
  id: number
  scope_type: ScopeType
  project_id?: number | null
  key: string
  value: string
  is_secret: boolean
  description?: string | null
  created_at: string
  updated_at: string
}
