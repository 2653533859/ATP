import http from './http'
import type {
  ProjectRoleType,
  EnvAuthConfig,
  EnvAuthRefreshResult,
  EnvironmentItem,
  ConfigurationSnapshotDomain,
  ConfigurationCenterOverview,
  ConfigurationRevisionItem,
  ConfigurationRevisionDiff,
  ConfigurationRevisionRollbackResult,
  EnvVariableItem,
  ScopeType,
  NotificationItem,
  NotificationDeliveryItem,
  StorageStatsItem,
  StorageCleanupPreviewItem,
  StorageCleanupExecuteItem,
  StorageDatasetReconcileItem,
  StoragePolicyItem,
  StoragePolicyPayload,
  StorageAlertResponse,
  GlobalVariableItem,
} from '@/types/api'

export const authApi = {
  login: (username: string, password: string) =>
    http.post<unknown, { authenticated: boolean }>('/auth/login', { username, password }),

  logout: () => http.post<unknown, { authenticated: boolean }>('/auth/logout'),

  me: () => http.get<unknown, { id: number; username: string; email: string; role: string; is_active?: boolean }>('/auth/me'),

  updateMe: (data: {
    current_password: string
    username?: string
    email?: string
    new_password?: string
  }) => http.patch<unknown, { authenticated: boolean }>('/auth/me', data),
}

export type DependencyCheckStatus = 'ok' | 'error'
export type DependencyCheckCode = 'ok' | 'timeout' | 'unreachable' | 'bucket_missing'

export interface DependencyCheckItem {
  status: DependencyCheckStatus
  latency_ms: number
  code: DependencyCheckCode
}

export interface DependencyHealthResponse {
  status: 'ok' | 'degraded'
  checked_at: string
  dependencies: {
    postgres: DependencyCheckItem
    redis: DependencyCheckItem
    minio: DependencyCheckItem
  }
}

export const healthApi = {
  dependencies: () => http.get<unknown, DependencyHealthResponse>('/health/dependencies'),
}

export type RemoteToolboxCheckStatus = 'ok' | 'warning' | 'error'
export type RemoteToolboxCheckCategory = 'infrastructure' | 'execution'

export interface RemoteToolboxResourceItem {
  id: string
  name: string
  status: RemoteToolboxCheckStatus
  summary: string
  metadata: Record<string, unknown>
}

export interface RemoteToolboxCheckItem {
  key: string
  category: RemoteToolboxCheckCategory
  status: RemoteToolboxCheckStatus
  code: string
  latency_ms: number
  resources: RemoteToolboxResourceItem[]
}

export interface RemoteToolboxOverview {
  status: 'ok' | 'degraded' | 'error'
  checked_at: string
  checks: RemoteToolboxCheckItem[]
}

export const remoteToolboxApi = {
  overview: () => http.get<unknown, RemoteToolboxOverview>('/remote-toolbox/overview'),
}

export interface AdminUserItem {
  id: number
  username: string
  email: string
  role: 'admin' | 'engineer' | 'tester' | 'viewer'
  is_active: boolean
}

export const userApi = {
  list: (username?: string) => http.get<unknown, AdminUserItem[]>('/users', { params: { username } }),
  initialPassword: () => http.get<unknown, { password: string }>('/users/initial-password'),
  updateInitialPassword: (password: string) =>
    http.put<unknown, { success: boolean }>('/users/initial-password', { password }),
  create: (data: {
    username: string
    email: string
    password: string
    role: AdminUserItem['role']
    is_active: boolean
  }) => http.post<unknown, AdminUserItem>('/users', data),
  update: (id: number, data: Partial<{
    username: string
    email: string
    password: string
    role: AdminUserItem['role']
    is_active: boolean
  }>) => http.patch<unknown, AdminUserItem>(`/users/${id}`, data),
  delete: (id: number) => http.delete<unknown, void>(`/users/${id}`),
}

export const environmentApi = {
  list: (projectId: number) =>
    http.get<unknown, EnvironmentItem[]>('/environments', { params: { project_id: projectId } }),
  create: (data: {
    name: string
    description?: string
    base_url?: string | null
    web_base_url?: string | null
    auth_config?: Partial<EnvAuthConfig> | null
    project_id: number
  }) =>
    http.post<unknown, EnvironmentItem>('/environments', data),
  update: (id: number, data: {
    name?: string
    description?: string
    base_url?: string | null
    web_base_url?: string | null
    auth_config?: Partial<EnvAuthConfig> | null
  }) =>
    http.patch<unknown, EnvironmentItem>(`/environments/${id}`, data),
  delete: (id: number) => http.delete(`/environments/${id}`),
  getVariables: (id: number) => http.get<unknown, EnvVariableItem[]>(`/environments/${id}/variables`),
  saveVariables: (id: number, data: { variables: Array<{ key: string; value: string; is_secret: boolean }> }) =>
    http.put(`/environments/${id}/variables`, data),
  refreshAuth: (id: number) => http.post<unknown, EnvAuthRefreshResult>(`/environments/${id}/auth/refresh`),
  clearAuthCache: (id: number) => http.delete<unknown, void>(`/environments/${id}/auth/cache`),
}

export const configurationCenterApi = {
  overview: (projectId?: number | null) =>
    http.get<unknown, ConfigurationCenterOverview>('/configuration-center/overview', {
      params: projectId ? { project_id: projectId } : undefined,
    }),
  revisions: (params: { domain: string; resource_id: number; project_id?: number | null; limit?: number }) =>
    http.get<unknown, ConfigurationRevisionItem[]>('/configuration-center/revisions', { params }),
  diff: (revisionId: number) =>
    http.get<unknown, ConfigurationRevisionDiff>(`/configuration-center/revisions/${revisionId}/diff`),
  createRevision: (data: { domain: ConfigurationSnapshotDomain; resource_id: number; reason?: string }) =>
    http.post<unknown, ConfigurationRevisionItem>('/configuration-center/revisions', data),
  rollback: (revisionId: number) =>
    http.post<unknown, ConfigurationRevisionRollbackResult>(`/configuration-center/revisions/${revisionId}/rollback`, {
      confirmation: 'ROLLBACK',
    }),
}

export const notificationApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, NotificationItem[]>('/notifications', { params }),
  get: (id: number) => http.get('/notifications/' + id),
  create: (data: object) => http.post('/notifications', data),
  update: (id: number, data: object) => http.patch(`/notifications/${id}`, data),
  delete: (id: number) => http.delete(`/notifications/${id}`),
  test: (id: number) => http.post(`/notifications/${id}/test`),
  deliveries: (params?: { project_id?: number; config_id?: number; status?: 'sent' | 'failed'; limit?: number }) =>
    http.get<unknown, NotificationDeliveryItem[]>('/notifications/deliveries', { params }),
}

export const storageApi = {
  stats: () => http.get<unknown, StorageStatsItem>('/storage/stats'),
  previewCleanup: (data?: { prefixes?: string[]; retention_days?: number }) =>
    http.post<unknown, StorageCleanupPreviewItem>('/storage/cleanup-preview', data ?? {}),
  executeCleanup: (data: { object_names: string[]; prefixes?: string[]; repair_orphan_references?: boolean }) =>
    http.post<unknown, StorageCleanupExecuteItem>('/storage/cleanup-execute', data),
  reconcileDatasetStorage: (projectId: number, purge = false) =>
    http.post<unknown, StorageDatasetReconcileItem>(`/projects/${projectId}/datasets/storage/reconcile`, { purge }),
  listPolicies: () => http.get<unknown, StoragePolicyItem[]>('/storage/policies'),
  createPolicy: (data: StoragePolicyPayload) =>
    http.post<unknown, StoragePolicyItem>('/storage/policies', data),
  updatePolicy: (id: number, data: StoragePolicyPayload) =>
    http.patch<unknown, StoragePolicyItem>(`/storage/policies/${id}`, data),
  deletePolicy: (id: number) => http.delete(`/storage/policies/${id}`),
  getAlert: () => http.get<unknown, StorageAlertResponse>('/storage/alert'),
}

// ---- Global Variables ----
export const globalVariableApi = {
  list: (params?: { project_id?: number; scope_type?: ScopeType }) =>
    http.get<unknown, GlobalVariableItem[]>('/global-variables', { params }),
  get: (id: number, params?: { reveal_secret?: boolean }) =>
    http.get<unknown, GlobalVariableItem>(`/global-variables/${id}`, { params }),
  create: (data: object) => http.post<unknown, GlobalVariableItem>('/global-variables', data),
  update: (id: number, data: object) => http.patch<unknown, GlobalVariableItem>(`/global-variables/${id}`, data),
  delete: (id: number) => http.delete(`/global-variables/${id}`),
}

export interface UserSettingItem {
  key: string
  value: Record<string, unknown>
  updated_at?: string | null
}

export const userSettingsApi = {
  list: () => http.get<unknown, UserSettingItem[]>('/users/me/settings'),
  get: (key: string) => http.get<unknown, UserSettingItem>(`/users/me/settings/${encodeURIComponent(key)}`),
  update: (key: string, value: Record<string, unknown>) =>
    http.put<unknown, UserSettingItem>(`/users/me/settings/${encodeURIComponent(key)}`, { value }),
  delete: (key: string) => http.delete<unknown, void>(`/users/me/settings/${encodeURIComponent(key)}`),
}

// ─── P3.C 项目成员与审计日志 ─────────────────────────────

export interface ProjectMemberItem {
  id: number
  user_id: number
  username: string
  email: string
  role: ProjectRoleType
  created_at: string
}

export interface AuditLogItem {
  id: number
  action: string
  resource_type: string
  resource_id: number | null
  user_id: number | null
  username: string
  detail: string | null
  ip_address: string
  project_id: number | null
  created_at: string
}

export interface PaginatedAuditLogs {
  items: AuditLogItem[]
  total: number
  page: number
  page_size: number
}

export const projectMemberApi = {
  list: (projectId: number) =>
    http.get<unknown, ProjectMemberItem[]>(`/projects/${projectId}/members`),
  add: (projectId: number, body: { user_id: number; role: ProjectRoleType }) =>
    http.post<unknown, ProjectMemberItem>(`/projects/${projectId}/members`, body),
  update: (projectId: number, userId: number, role: ProjectRoleType) =>
    http.patch<unknown, ProjectMemberItem>(`/projects/${projectId}/members/${userId}`, { role }),
  remove: (projectId: number, userId: number) =>
    http.delete<unknown, void>(`/projects/${projectId}/members/${userId}`),
}

export const auditLogApi = {
  list: (params: {
    project_id?: number
    action?: string
    user_id?: number
    created_from?: string
    created_to?: string
    page?: number
    page_size?: number
  }) => http.get<unknown, PaginatedAuditLogs>('/audit-logs', { params }),
  export: (params: {
    project_id?: number
    action?: string
    user_id?: number
    created_from?: string
    created_to?: string
    limit?: number
  }) => http.get<unknown, Blob>('/audit-logs/export', { params, responseType: 'blob' }),
}

// ---- Security & Compliance Governance ----
export interface SecurityApiKeyCreateResult {
  id: number
  name: string
  raw_key: string
  key_prefix: string
  project_id?: number | null
  role: string
  ip_allowlist: string[]
  expires_at?: string | null
  is_active: boolean
}

export interface SecurityApiKeyAuditItem {
  key_id: number
  name: string
  key_prefix: string
  user_id: number
  project_id?: number | null
  environment_id?: number | null
  role: string
  ip_allowlist: string[]
  has_ip_restriction: boolean
  is_active: boolean
  is_expired: boolean
  expires_at?: string | null
  total_calls: number
  last_used_at?: string | null
  last_used_ip?: string | null
  created_at?: string | null
}

export interface SecurityDrSnapshotManifest {
  snapshot_id: string
  platform_version: string
  mode: string
  created_at: string
  database_type: string
  table_counts: Record<string, number>
  files: Record<string, { size: number; sha256: string }>
}

export interface SecurityDrDrillReport {
  status: 'passed' | 'failed'
  snapshot_id?: string
  platform_version?: string
  mode?: string
  drill_at: string
  duration_ms?: number
  integrity_passed: boolean
  verified_files?: string[]
  checksum_failures?: string[]
  table_counts?: Record<string, number>
  table_reconciliation?: Record<string, { expected: number; recorded: number; matched: boolean }>
  error?: string
}

export const securityApi = {
  createApiKey: (data: {
    name: string
    project_id?: number | null
    environment_id?: number | null
    role?: string
    ip_allowlist?: string[]
    expires_in_days?: number | null
  }) => http.post<unknown, SecurityApiKeyCreateResult>('/security/api-keys', data),
  getApiKeyAuditReport: (projectId?: number) =>
    http.get<unknown, SecurityApiKeyAuditItem[]>('/security/api-keys/audit-report', {
      params: projectId ? { project_id: projectId } : undefined,
    }),
  revokeApiKey: (keyId: number) => http.delete<unknown, void>(`/security/api-keys/${keyId}`),
  createDrSnapshot: (snapshotTag = 'manual') =>
    http.post<unknown, SecurityDrSnapshotManifest>('/security/disaster-recovery/snapshot', { snapshot_tag: snapshotTag }),
  performDrDrill: () => http.post<unknown, SecurityDrDrillReport>('/security/disaster-recovery/drill'),
  maskPii: (data: { payload: unknown; custom_keywords?: string[] }) =>
    http.post<unknown, { redacted: unknown; success: boolean }>('/security/mask-pii', data),
}
