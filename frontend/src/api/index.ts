import http from './http'

export * from './hermes'
export * from './aiChat'
export * from './cloudSync'
export * from './androidAgent'

export * from '@/types/api'

import type {
  CasePriority,
  CaseLevel,
  ReviewStatus,
  CaseType,
  ProjectRoleType,
  ProjectTemplate,
  ProjectExportPayload,
  ProjectImportPreview,
  ProjectItem,
  EnvAuthConfig,
  EnvAuthRefreshResult,
  EnvironmentItem,
  ConfigurationSnapshotDomain,
  ConfigurationCenterOverview,
  ConfigurationRevisionItem,
  ConfigurationRevisionDiff,
  ConfigurationRevisionRollbackResult,
  EnvVariableItem,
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
  ModuleTreeItem,
  CaseSummaryItem,
  CaseDetailItem,
  CaseSnapshotItem,
  CaseReviewQueueResult,
  CaseReviewBatchResult,
  CaseReviewHistoryItem,
  ScriptUploadResponse,
  ApiRequestFileUploadResponse,
  WebRecordingItem,
  AIWebAssertionSuggestPayload,
  AIWebAssertionSuggestResult,
  WebRecordingStartPayload,
  RecordingKind,
  RecordingStatus,
  RecordingRecordItem,
  RecordingRecordCreatePayload,
  RecordingRecordUpdatePayload,
  WebRecordingWorkersResponse,
  RemoteAgentItem,
  CaseRunStartResponse,
  CaseQueryParams,
  CaseSavePayload,
  CaseImportPreview,
  CaseImportResult,
  RequirementStatusType,
  RequirementCaseLinkItem,
  RequirementDetailItem,
  RequirementListResult,
  RequirementImpactItem,
  RequirementParseResult,
  RequirementCreatePayload,
  RequirementUpdatePayload,
  RequirementCaseLinkPayload,
  KnowledgeSourceType,
  KnowledgeStatusType,
  KnowledgeDetailItem,
  KnowledgeListResult,
  KnowledgeSavePayload,
  KnowledgeUpdatePayload,
  SuiteItem,
  SuiteSavePayload,
  SuiteRunItem,
  SuiteRunListPage,
  PlanItem,
  PlanSavePayload,
  PlanRunItem,
  StatisticsExecutorTopItem,
  StatisticsTriggerTypeStatItem,
  StatisticsAggregateTrendItem,
  StatisticsCaseTypeDistributionItem,
  ReportOverviewItem,
  ReportCompareItem,
  RunRetentionPreview,
  RunRetentionExecuteResult,
  RunRetentionPerProjectPreview,
  MockRuleItem,
  MockRuleSnapshotItem,
  MockAIGenerateResult,
  BugTrackerType,
  BugTrackerItem,
  DefectStatus,
  DefectPriority,
  DefectSeverity,
  DefectRunType,
  DefectRunLinkItem,
  DefectExternalLinkItem,
  DefectItem,
  DefectMutationResult,
  TaskType,
  MobileRunStatus,
  ScopeType,
  MobileSpecialTaskItem,
  MobileSpecialRunItem,
  MobileMetricSampleItem,
  MobileIncidentItem,
  MobileRunArtifactItem,
  MobileRunEventItem,
  NotificationItem,
  NotificationDeliveryItem,
  MockRuleLogItem,
  StorageStatsItem,
  StorageCleanupPreviewItem,
  StorageCleanupExecuteItem,
  StorageDatasetReconcileItem,
  StoragePolicyItem,
  StoragePolicyPayload,
  StorageAlertResponse,
  DashboardAlertRuleItem,
  DashboardAlertRulePayload,
  DashboardAlertEventItem,
  GlobalVariableItem,
  RunDetailItem,
  RunTriageIn,
  WorkbenchTaskType,
  WorkbenchAction,
  WorkbenchTodoSnoozeIn,
  WorkbenchTodoSnoozeOut,
  WorkbenchTaskArchiveOut,
  WorkbenchTodoBatchOut,
  WorkbenchTodoBatchDeleteOut,
  WorkbenchOverviewItem,
  WorkbenchTaskPage,
  WorkbenchTaskActionResult,
  WorkbenchBatchActionResult,
  FailureDiagnosisResult,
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

export interface RemoteNodeItem {
  client_id: string
  machine_name: string
  local_api_origin: string | null
  status: 'online' | 'offline'
  last_seen_at: string
  capabilities: string[]
}

export interface RemoteNodeGrantItem {
  id: number
  node_client_id: string
  subject_type: 'user' | 'project'
  subject_id: number
  subject_name: string
  access_level: 'read_only' | 'read_write'
  created_by: string
  created_at: string
  revoked_at: string | null
  revoked_by: string | null
}

export const remoteNodesApi = {
  list: () => http.get<unknown, RemoteNodeItem[]>('/remote-nodes'),
  grants: (clientId: string, includeRevoked = false) =>
    http.get<unknown, RemoteNodeGrantItem[]>(`/remote-nodes/${clientId}/grants`, {
      params: { include_revoked: includeRevoked },
    }),
  createGrant: (
    clientId: string,
    data: { subject_type: 'user' | 'project'; subject_id: number; access_level: 'read_only' | 'read_write' },
  ) => http.post<unknown, RemoteNodeGrantItem>(`/remote-nodes/${clientId}/grants`, data),
  updateGrant: (clientId: string, grantId: number, data: { access_level: 'read_only' | 'read_write' }) =>
    http.patch<unknown, RemoteNodeGrantItem>(`/remote-nodes/${clientId}/grants/${grantId}`, data),
  revokeGrant: (clientId: string, grantId: number) =>
    http.delete<unknown, RemoteNodeGrantItem>(`/remote-nodes/${clientId}/grants/${grantId}`),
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

export const projectApi = {
  list: () => http.get<unknown, ProjectItem[]>('/projects'),
  get: (id: number) => http.get<unknown, ProjectItem>(`/projects/${id}`),
  create: (data: { name: string; description?: string; project_code?: string; ai_llm_config_id?: number | null; template?: ProjectTemplate }) =>
    http.post<unknown, ProjectItem>('/projects', data),
  update: (id: number, data: { name?: string; description?: string; project_code?: string; ai_llm_config_id?: number | null }) =>
    http.patch(`/projects/${id}`, data),
  delete: (id: number) => http.delete(`/projects/${id}`),
  archive: (id: number) => http.post<unknown, ProjectItem>(`/projects/${id}/archive`),
  restore: (id: number) => http.post<unknown, ProjectItem>(`/projects/${id}/restore`),
  copy: (id: number, data: { name: string }) => http.post<unknown, ProjectItem>(`/projects/${id}/copy`, data),
  export: (id: number) => http.get<unknown, ProjectExportPayload>(`/projects/${id}/export`),
  previewImport: (data: { payload: ProjectExportPayload; conflict_policy: 'fail' | 'rename' }) =>
    http.post<unknown, ProjectImportPreview>('/projects/import/preview', data),
  importProject: (data: { payload: ProjectExportPayload; conflict_policy: 'fail' | 'rename' }) =>
    http.post<unknown, { project: ProjectItem; imported: Record<string, number>; warnings: string[] }>('/projects/import', data),
  getModules: (projectId: number) => http.get<unknown, ModuleTreeItem[]>(`/projects/${projectId}/modules`),
}

export const moduleApi = {
  create: (data: { name: string; module_code?: string; project_id: number; parent_id?: number | null; sort_order?: number }) => http.post('/modules', data),
  update: (id: number, data: { name?: string; module_code?: string; parent_id?: number | null; sort_order?: number }) => http.patch(`/modules/${id}`, data),
  delete: (id: number) => http.delete(`/modules/${id}`),
}

export interface ApiRequestPreviewPayload {
  method: string
  url: string
  headers: Record<string, string>
  params: Record<string, string>
  cookies: Record<string, string>
  body_type: string
  body: unknown
  multipart: Array<Record<string, unknown>>
  auth: Record<string, unknown>
  timeout: number
  env_id?: number | null
  status_code?: number
  response_body?: unknown
  response_headers?: Record<string, string>
}

export interface ApiRequestPreviewResult {
  status_code: number
  reason: string
  duration_ms: number
  size_bytes: number
  truncated: boolean
  headers: Record<string, string>
  body: string
}

export interface AIAssertionSuggestion {
  target: 'status_code' | 'body' | 'header' | 'duration'
  operator: 'eq' | 'ne' | 'contains' | 'gt' | 'lt' | 'exists'
  expected: string
  expression: string
  description: string
}

export interface AIExtractionSuggestion {
  variable: string
  type: 'jsonpath' | 'regex' | 'header'
  expression: string
  description: string
}

export interface AIAssertionSuggestPayload {
  project_id?: number | null
  method: string
  url: string
  status_code?: number | null
  response_body?: unknown
  response_headers?: Record<string, string> | null
  request_body?: unknown
  existing_assertions?: Array<Record<string, unknown>>
  existing_extractions?: Array<Record<string, unknown>>
  business_goal?: string
  downstream_referenced_paths?: string[]
}

export interface AIAssertionSuggestResult {
  assertions: AIAssertionSuggestion[]
  extractions: AIExtractionSuggestion[]
  source: 'llm' | 'heuristic'
  filtered_count?: number
  filtered_reasons?: string[]
  already_exists_count?: number
  truncated_count?: number
}

export interface AIScenarioBatchStepSuggestion {
  step_uid: string
  step_index: number
  step_name: string
  failure_kind: 'none' | 'response_error' | 'assertion_mismatch' | 'not_executed'
  note: string
  assertions: AIAssertionSuggestion[]
  extractions: AIExtractionSuggestion[]
  filtered_count: number
  filtered_reasons: string[]
  already_exists_count: number
}

export interface AIScenarioBatchSuggestResult {
  debug_session_id: string
  items: AIScenarioBatchStepSuggestion[]
  source: 'llm' | 'heuristic'
}

export interface AndroidPrecheckItem {
  scope: 'device' | 'platform' | 'app' | 'step' | 'variable' | 'environment'
  status: 'PASS' | 'WARNING' | 'FAIL'
  code: string
  message: string
  suggestion: string
  step_index?: number | null
  step_id?: string | null
  step_action?: string | null
}

export interface AndroidPrecheckSummary {
  total_steps: number
  passed_steps: number
  failed_steps: number
  warning_steps: number
  has_blocking_issue: boolean
}

export interface AndroidPrecheckResponse {
  ok: boolean
  device_serial?: string | null
  platform: string
  summary: AndroidPrecheckSummary
  items: AndroidPrecheckItem[]
}

export const caseApi = {
  list: (params?: CaseQueryParams) =>
    http.get<unknown, CaseSummaryItem[]>('/cases', { params }),
  create: (data: CaseSavePayload) => http.post<unknown, CaseDetailItem>('/cases', data),
  previewRequest: (projectId: number, data: ApiRequestPreviewPayload, signal?: AbortSignal) =>
    http.post<unknown, ApiRequestPreviewResult>(`/projects/${projectId}/api-request-preview`, data, { signal, timeout: 65000 }),
  suggestAssertions: (data: AIAssertionSuggestPayload) =>
    http.post<unknown, AIAssertionSuggestResult>('/ai/cases/suggest-assertions', data, { timeout: 120_000 }),
  suggestScenarioAssertions: (data: { project_id: number; debug_session_id: string; steps: Array<Record<string, unknown>>; business_goal?: string }) =>
    http.post<unknown, AIScenarioBatchSuggestResult>('/ai/cases/suggest-scenario-assertions', data, { timeout: 180_000 }),
  suggestWebAssertions: (data: AIWebAssertionSuggestPayload) =>
    http.post<unknown, AIWebAssertionSuggestResult>('/ai/cases/suggest-web-assertions', data, { timeout: 120_000 }),
  previewImport: (projectId: number, cases: CaseSavePayload[]) =>
    http.post<unknown, CaseImportPreview>(`/projects/${projectId}/cases/import-preview`, { cases }),
  importCases: (projectId: number, cases: CaseSavePayload[], conflict_policy: 'fail' | 'skip' | 'replace' = 'fail') =>
    http.post<unknown, CaseImportResult>(
      `/projects/${projectId}/cases/import`, { cases, conflict_policy },
    ),
  get: (id: number) => http.get<unknown, CaseDetailItem>(`/cases/${id}`),
  update: (id: number, data: Partial<CaseSavePayload>) => http.patch<unknown, CaseDetailItem>(`/cases/${id}`, data),
  uploadRequestFile: (projectId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, ApiRequestFileUploadResponse>(`/projects/${projectId}/api-request-files`, form)
  },
  listRequestFiles: (projectId: number) =>
    http.get<unknown, Array<{ object_name: string; filename: string; size: number; last_modified?: string | null }>>(
      `/projects/${projectId}/api-request-files`,
    ),
  renameRequestFile: (projectId: number, data: { object_name: string; filename: string }) =>
    http.patch<unknown, ApiRequestFileUploadResponse & { old_object_name: string }>(
      `/projects/${projectId}/api-request-files`,
      data,
    ),
  deleteRequestFile: (projectId: number, objectName: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/api-request-files`, {
      params: { object_name: objectName },
    }),
  delete: (id: number) => http.delete(`/cases/${id}`),
  copy: (id: number) => http.post<unknown, CaseDetailItem>(`/cases/${id}/copy`),
  exportAutojs: (id: number, strict = false) =>
    http.get<unknown, Blob>(`/cases/${id}/export-autojs`, {
      params: { strict },
      responseType: 'blob',
    }),
  autofillIos: (
    id: number,
    data?: {
      ios_bundle_id?: string
      app_mapping?: Record<string, string>
      create_ios_case?: boolean
      ios_device_id?: number
    },
  ) =>
    http.post<
      unknown,
      {
        source_case_id: number
        summary: {
          total: number
          ready_count: number
          converted_count: number
          excluded_count: number
          blocker_count: number
        }
        blockers: Array<{ step_index: number; step_name: string; action: string; reason: string }>
        warnings: string[]
        ios_steps: Array<{ action: string; name: string; params: Record<string, unknown> }>
        created_case?: CaseDetailItem
      }
    >(`/cases/${id}/autofill-ios`, data ?? {}),
  submitReview: (id: number, data?: { comment?: string }) => http.post<unknown, CaseDetailItem>(`/cases/${id}/submit-review`, data ?? {}),
  approve: (id: number, data?: { comment?: string }) => http.post<unknown, CaseDetailItem>(`/cases/${id}/approve`, data ?? {}),
  reject: (id: number, data?: { comment?: string }) => http.post<unknown, CaseDetailItem>(`/cases/${id}/reject`, data ?? {}),
  deprecate: (id: number, data?: { comment?: string }) => http.post<unknown, CaseDetailItem>(`/cases/${id}/deprecate`, data ?? {}),
  reactivate: (id: number, data?: { comment?: string }) => http.post<unknown, CaseDetailItem>(`/cases/${id}/reactivate`, data ?? {}),
  run: (id: number, data?: { env_id?: number; extra_vars?: object; execution_target?: 'auto' | 'client' | 'server'; client_id?: string }) =>
    http.post<unknown, CaseRunStartResponse>(`/cases/${id}/run`, data ?? {}),
  precheck: (id: number, data?: { device_id?: number; device_serial?: string; lease_token?: string | null; env_id?: number; extra_vars?: object; steps?: unknown[]; config?: object }) =>
    http.post<unknown, AndroidPrecheckResponse>(`/cases/${id}/precheck`, data ?? {}),
  precheckAndroidDraft: (data: { project_id: number; device_id?: number; device_serial?: string; lease_token?: string | null; env_id?: number; extra_vars?: object; steps?: unknown[]; config?: object }) =>
    http.post<unknown, AndroidPrecheckResponse>('/cases/android/precheck', data),
  listSnapshots: (caseId: number, params?: { page?: number; page_size?: number }) =>
    http.get<unknown, { items: CaseSnapshotItem[]; total: number; page: number; page_size: number }>(
      `/cases/${caseId}/snapshots`, { params },
    ),
  createSnapshot: (caseId: number, data?: { remark?: string | null }) =>
    http.post<unknown, CaseSnapshotItem>(`/cases/${caseId}/snapshots`, data ?? {}),
  updateSnapshot: (caseId: number, snapshotId: number, data: { name?: string; description?: string | null; remark?: string | null }) =>
    http.patch<unknown, CaseSnapshotItem>(`/cases/${caseId}/snapshots/${snapshotId}`, data),
  deleteSnapshot: (caseId: number, snapshotId: number) =>
    http.delete<unknown, void>(`/cases/${caseId}/snapshots/${snapshotId}`),
  cloneFromSnapshot: (caseId: number, snapshotId: number, data?: { name?: string | null; module_id?: number | null }) =>
    http.post<unknown, CaseDetailItem>(`/cases/${caseId}/snapshots/${snapshotId}/clone`, data ?? {}),
  rollback: (caseId: number, snapshotId: number) =>
    http.post<unknown, CaseDetailItem>(`/cases/${caseId}/rollback/${snapshotId}`),
  batchDelete: (caseIds: number[]) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/cases/batch/delete',
      { case_ids: caseIds },
    ),
  batchMove: (caseIds: number[], targetModuleId: number) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/cases/batch/move',
      { case_ids: caseIds, target_module_id: targetModuleId },
    ),
  batchExportCsv: (caseIds: number[]) =>
    http.get<unknown, Blob>('/cases/batch/export', {
      params: { case_ids: caseIds.join(',') },
      responseType: 'blob',
    }),
  batchExportZip: (caseIds: number[]) =>
    http.get<unknown, Blob>('/cases/batch/export-zip', {
      params: { case_ids: caseIds.join(',') },
      responseType: 'blob',
    }),
  downloadImportTemplate: () =>
    http.get<unknown, Blob>('/cases/batch/import-template', {
      responseType: 'blob',
    }),
  previewImportZip: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, {
      total: number
      valid_count: number
      invalid_count: number
      preview_cases: Array<{ row: number; name: string; case_type: string; priority: string; step_count: number }>
      errors: string[]
    }>('/cases/batch/import-preview', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  batchImportZip: (file: File, targetModuleId: number) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, {
      imported: number
      skipped_count: number
      target_module_id: number
      created_ids: number[]
      errors: string[]
    }>('/cases/batch/import-zip', form, {
      params: { target_module_id: targetModuleId },
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
}

export interface ApiContractChange {
  severity: 'breaking' | 'warning'
  location: string
  message: string
}

export interface ApiContractCompareResult {
  compatible: boolean
  breaking_changes: ApiContractChange[]
  warnings: ApiContractChange[]
  summary: string
}

export interface SpecCaseImpactPreview {
  additions_count: number
  modifications_count: number
  deprecations_count: number
  diffs: Array<{
    endpoint: string
    change_type: 'addition' | 'modification' | 'deprecation'
    case_id: number | null
    case_name: string | null
    details: string[]
  }>
  scenario_impacts: Array<{
    scenario_id: number
    scenario_name: string
    step_index: number
    step_name: string
    endpoint: string
    source_case_id: number | null
    review_reason: string
  }>
}

export const apiContractApi = {
  compare: (projectId: number, baseline: Record<string, unknown>, current: Record<string, unknown>) =>
    http.post<unknown, ApiContractCompareResult>(`/projects/${projectId}/api-contracts/compare`, { baseline, current }),
  compareAssets: (projectId: number, baselineAssetId: number, currentAssetId: number) =>
    http.post<unknown, ApiContractCompareResult>(`/projects/${projectId}/api-contracts/compare-assets`, {
      baseline_asset_id: baselineAssetId,
      current_asset_id: currentAssetId,
  }),
  previewImpact: (projectId: number, spec: Record<string, unknown>, baseline?: Record<string, unknown>) =>
    http.post<unknown, SpecCaseImpactPreview>(`/projects/${projectId}/api-contracts/sync-cases`, { spec, baseline }),
}

export const caseReviewApi = {
  list: (params?: {
    project_id?: number
    module_id?: number
    review_status?: 'all' | ReviewStatus
    keyword?: string
    page?: number
    page_size?: number
  }) => http.get<unknown, CaseReviewQueueResult>('/case-reviews', { params }),
  batch: (data: { case_ids: number[]; action: 'approve' | 'reject'; comment?: string }) =>
    http.post<unknown, CaseReviewBatchResult>('/case-reviews/batch', data),
  history: (caseId: number) => http.get<unknown, CaseReviewHistoryItem[]>(`/case-reviews/${caseId}/history`),
}

export interface ApiContractAssetItem {
  id: number
  project_id: number
  name: string
  role: 'provider' | 'consumer'
  format: 'openapi' | 'swagger' | 'json_schema'
  description?: string | null
  definition: Record<string, unknown>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export const apiContractAssetApi = {
  list: (projectId: number, role?: 'provider' | 'consumer') =>
    http.get<unknown, ApiContractAssetItem[]>(`/projects/${projectId}/api-contract-assets`, { params: { role } }),
  create: (
    projectId: number,
    body: {
      name: string
      role: 'provider' | 'consumer'
      format: 'openapi' | 'swagger' | 'json_schema'
      description?: string
      definition: Record<string, unknown>
    },
  ) => http.post<unknown, ApiContractAssetItem>(`/projects/${projectId}/api-contract-assets`, body),
  update: (id: number, body: Record<string, unknown>) =>
    http.patch<unknown, ApiContractAssetItem>(`/api-contract-assets/${id}`, body),
  delete: (id: number) => http.delete<unknown, void>(`/api-contract-assets/${id}`),
}

export interface ApiSchemaAssetItem {
  id: number
  project_id: number
  name: string
  description?: string | null
  definition: Record<string, unknown>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export interface GraphqlIntrospectionField {
  operation_type: 'query' | 'mutation' | 'subscription'
  parent_type: string
  name: string
  arguments: string[]
}

export interface GraphqlIntrospectionResult {
  query_type?: string | null
  mutation_type?: string | null
  subscription_type?: string | null
  fields: GraphqlIntrospectionField[]
}

export const apiSchemaAssetApi = {
  list: (projectId: number) =>
    http.get<unknown, ApiSchemaAssetItem[]>(`/projects/${projectId}/api-schema-assets`),
  create: (projectId: number, body: { name: string; description?: string; definition: Record<string, unknown> }) =>
    http.post<unknown, ApiSchemaAssetItem>(`/projects/${projectId}/api-schema-assets`, body),
  update: (id: number, body: Record<string, unknown>) =>
    http.patch<unknown, ApiSchemaAssetItem>(`/api-schema-assets/${id}`, body),
  delete: (id: number) => http.delete<unknown, void>(`/api-schema-assets/${id}`),
  introspectGraphql: (projectId: number, body: { endpoint: string; headers?: Record<string, string>; timeout?: number }) =>
    http.post<unknown, GraphqlIntrospectionResult>(`/projects/${projectId}/graphql/introspect`, body),
}

export const runApi = {
  list: (params?: {
    case_id?: number; project_id?: number; case_type?: CaseType; module_id?: number; keyword?: string
    page?: number; page_size?: number
  }) =>
    http.get<unknown, { items: RunDetailItem[]; total: number; page: number; page_size: number }>('/runs', { params }),
  get: (id: number) => http.get<unknown, RunDetailItem>(`/runs/${id}`),
  stop: (id: number) => http.post<unknown, RunDetailItem>(`/runs/${id}/stop`),
  generateFailureDiagnosis: (id: number) =>
    http.post<unknown, FailureDiagnosisResult>(`/runs/${id}/failure-diagnosis`),
  exportHtml: (id: number) =>
    http.get<unknown, Blob>(`/runs/${id}/export/html`, { responseType: 'blob' }),
  exportPdf: (id: number) =>
    http.get<unknown, Blob>(`/runs/${id}/export/pdf`, { responseType: 'blob' }),
  exportJunit: (id: number) =>
    http.get<unknown, Blob>(`/runs/${id}/junit`, { responseType: 'blob' }),
  exportRunsZip: (data: { run_ids: number[]; template?: 'full' | 'summary'; cover_title?: string }) =>
    http.post<unknown, Blob>('/runs/export/zip', data, { responseType: 'blob' }),
  submitHealingFeedback: (runId: number, stepId: number, action: 'adopted' | 'rejected') =>
    http.post<unknown, void>(`/runs/${runId}/steps/${stepId}/healing/feedback`, { action }),
  updateTriage: (id: number, data: RunTriageIn) =>
    http.patch<unknown, RunDetailItem>(`/runs/${id}/triage`, data),
  generateGif: (id: number) =>
    http.post<unknown, RunDetailItem>(`/runs/${id}/generate-gif`),
  delete: (id: number) => http.delete<unknown, void>(`/runs/${id}`),
}

export const workbenchApi = {
  overview: (params?: { project_id?: number; todo_limit?: number; todo_offset?: number; task_limit?: number; snooze_filter?: string }) =>
    http.get<unknown, WorkbenchOverviewItem>('/workbench/overview', { params }),
  tasks: (params?: { project_id?: number; status?: string; task_type?: WorkbenchTaskType; archived_filter?: string; limit?: number; offset?: number }) =>
    http.get<unknown, WorkbenchTaskPage>('/workbench/tasks', { params }),
  failureDiagnosis: (taskType: WorkbenchTaskType, runId: number) =>
    http.post<unknown, FailureDiagnosisResult>(`/workbench/tasks/${taskType}/${runId}/failure-diagnosis`),
  retry: (taskType: WorkbenchTaskType, runId: number, commandId = `workbench:retry:${taskType}:${runId}`) =>
    http.post<unknown, WorkbenchTaskActionResult>(`/workbench/tasks/${taskType}/${runId}/retry`, undefined, {
      headers: { 'Idempotency-Key': commandId },
    }),
  stop: (taskType: WorkbenchTaskType, runId: number, commandId = `workbench:stop:${taskType}:${runId}`) =>
    http.post<unknown, WorkbenchTaskActionResult>(`/workbench/tasks/${taskType}/${runId}/stop`, undefined, {
      headers: { 'Idempotency-Key': commandId },
    }),
  batchAction: (
    action: WorkbenchAction,
    tasks: Array<{ task_type: WorkbenchTaskType; run_id: number; command_id?: string }>,
  ) =>
    http.post<unknown, WorkbenchBatchActionResult>('/workbench/tasks/batch-action', { action, tasks }),
  snoozeTodo: (todoId: string, data: WorkbenchTodoSnoozeIn) =>
    http.post<unknown, WorkbenchTodoSnoozeOut>(`/workbench/todos/${encodeURIComponent(todoId)}/snooze`, data),
  batchSnoozeTodos: (todoIds: string[], data: WorkbenchTodoSnoozeIn) =>
    http.post<unknown, WorkbenchTodoBatchOut>('/workbench/todos/batch-snooze', { todo_ids: todoIds, ...data }),
  unsnoozeTodo: (todoId: string) =>
    http.post<unknown, { status: string; unsnoozed: boolean }>(`/workbench/todos/${encodeURIComponent(todoId)}/unsnooze`),
  batchUnsnoozeTodos: (todoIds: string[]) =>
    http.post<unknown, WorkbenchTodoBatchOut>('/workbench/todos/batch-unsnooze', { todo_ids: todoIds }),
  deleteTodo: (todoId: string) =>
    http.delete<unknown, { status: string; todo_id: string; deleted: boolean }>(`/workbench/todos/${encodeURIComponent(todoId)}`),
  batchDeleteTodos: (todoIds: string[]) =>
    http.post<unknown, WorkbenchTodoBatchDeleteOut>('/workbench/todos/batch-delete', { todo_ids: todoIds }),
  archiveTasks: (tasks: Array<{ task_type: WorkbenchTaskType; run_id: number }>) =>
    http.post<unknown, WorkbenchTaskArchiveOut>('/workbench/tasks/archive', { tasks }),
  unarchiveTasks: (tasks: Array<{ task_type: WorkbenchTaskType; run_id: number }>) =>
    http.post<unknown, WorkbenchTaskArchiveOut>('/workbench/tasks/unarchive', { tasks }),
}

export const scriptApi = {
  upload: (caseId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, ScriptUploadResponse>(`/cases/${caseId}/script`, form)
  },
  get: (caseId: number) =>
    http.get<unknown, { content: string; exists: boolean; script_path?: string }>(`/cases/${caseId}/script`),
  saveContent: (caseId: number, content: string) => {
    const blob = new Blob([content], { type: 'text/x-python' })
    const file = new File([blob], 'test_case.py', { type: 'text/x-python' })
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, ScriptUploadResponse>(`/cases/${caseId}/script`, form)
  },
  delete: (caseId: number) => http.delete(`/cases/${caseId}/script`),
  getRequirements: (caseId: number) =>
    http.get<unknown, { content: string; exists: boolean; requirements_path?: string }>(`/cases/${caseId}/script/requirements`),
  saveRequirements: (caseId: number, content: string) =>
    http.put<unknown, { content: string; requirements_path: string }>(`/cases/${caseId}/script/requirements`, { content }),
}

export const webRecordingApi = {
  workers: () => http.get<unknown, WebRecordingWorkersResponse>('/web-recordings/workers'),
  start: (data: WebRecordingStartPayload, options?: { recorderTarget?: 'auto' | 'local' | 'server' }) =>
    http.post<unknown, WebRecordingItem>(
      '/web-recordings',
      data,
      {
        timeout: 65_000,
        ...(options?.recorderTarget ? { headers: { 'X-ATP-Web-Recorder-Target': options.recorderTarget } } : {}),
      },
    ),
  get: (id: string) => http.get<unknown, WebRecordingItem>(`/web-recordings/${id}`),
  screenshot: (id: string) => http.post<unknown, Blob>(`/web-recordings/${id}/screenshot`, undefined, { responseType: 'blob' }),
  interact: (id: string, action: string, params?: Record<string, unknown>) =>
    http.post<unknown, { ok: boolean; snapshot?: WebRecordingItem }>(`/web-recordings/${id}/interact`, { action, params: params || {} }),
  stop: (id: string) => http.post<unknown, WebRecordingItem>(`/web-recordings/${id}/stop`),
  delete: (id: string) => http.delete<unknown, void>(`/web-recordings/${id}`),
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

export const recordingRecordApi = {
  list: (params: { project_id: number; kind?: RecordingKind; status?: RecordingStatus; limit?: number }) =>
    http.get<unknown, RecordingRecordItem[]>('/recording-records', { params }),
  create: (data: RecordingRecordCreatePayload) =>
    http.post<unknown, RecordingRecordItem>('/recording-records', data),
  get: (recordId: number) =>
    http.get<unknown, RecordingRecordItem>(`/recording-records/${recordId}`),
  update: (recordId: number, data: RecordingRecordUpdatePayload) =>
    http.patch<unknown, RecordingRecordItem>(`/recording-records/${recordId}`, data),
  delete: (recordId: number) =>
    http.delete(`/recording-records/${recordId}`),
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

export const desktopClientApi = {
  getInfo: () => http.get('/client/info'),
  syncNow: () => http.post('/client/sync-now', {}),
  updateConfig: (data: { server_url: string; machine_name?: string }) => http.put('/client/config', data),
  uploadTemplate: (projectId: number, clientId: string, file: Blob, filename = 'template.png') => {
    const formData = new FormData()
    formData.append('project_id', String(projectId))
    formData.append('client_id', clientId)
    formData.append('file', file, filename)
    return http.post('/client-templates', formData)
  },
}

export const deviceApi = {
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
  getAgents: () => http.get<unknown, { items: RemoteAgentItem[] }>('/device-agents/'),
  deleteAgent: (agentId: number) => http.delete<{ message: string; released_ports: number[] }>(`/device-agents/${agentId}`),
  probeAgentLink: (agentId: number) => http.post<unknown, { bps: number; bytes: number; elapsed_ms: number; at: string }>(`/device-agents/${agentId}/link-probe`),
  downloadAgentScript: () => http.get('/device-agents/agent-script', { responseType: 'blob' }),
}

export interface ApiScenarioRecord {
  id: number
  scenario_code: string
  project_id: number
  module_id?: number | null
  name: string
  description: string
  env_id?: number | null
  version?: number
  stale_step_count?: number
  conflict_step_count?: number
  steps: Array<Record<string, unknown>>
  step_count: number
  last_run_status?: string | null
  last_run_duration_ms?: number | null
  last_run_at?: string | null
  created_at: string
  updated_at: string
}

export interface ApiScenarioSavePayload {
  project_id: number
  module_id?: number | null
  name: string
  description?: string
  env_id?: number | null
  version?: number
  steps: Array<Record<string, unknown>>
}

export interface SourceCaseScenarioUsageOut {
  case_id: number
  case_name: string
  latest_fingerprint: string
  total_scenarios: number
  total_steps: number
  stale_steps: number
  conflict_steps: number
  scenarios: Array<{
    scenario_id: number
    scenario_code: string
    scenario_name: string
    scenario_version: number
    steps: Array<{
      step_uid: string
      step_index: number
      step_name: string
      sync_status: 'up_to_date' | 'stale_auto_syncable' | 'conflict'
      auto_update_fields: string[]
      conflict_fields: string[]
      overridden_fields: string[]
    }>
  }>
}

export const apiScenarioApi = {
  list: (params?: { project_id?: number; module_id?: number; keyword?: string }) =>
    http.get<unknown, ApiScenarioRecord[]>('/api-scenarios', { params }),
  get: (id: number) =>
    http.get<unknown, ApiScenarioRecord>(`/api-scenarios/${id}`),
  create: (data: ApiScenarioSavePayload) =>
    http.post<unknown, ApiScenarioRecord>('/api-scenarios', data),
  update: (id: number, data: ApiScenarioSavePayload) =>
    http.put<unknown, ApiScenarioRecord>(`/api-scenarios/${id}`, data),
  recordRun: (id: number, data: { status: string; duration_ms: number }) =>
    http.post<unknown, ApiScenarioRecord>(`/api-scenarios/${id}/record-run`, data),
  delete: (id: number) =>
    http.delete<unknown, void>(`/api-scenarios/${id}`),
  validateDag: (nodes: Array<Record<string, unknown>>) =>
    http.post<unknown, { valid: boolean; total_nodes: number; execution_order: string[]; sorted_nodes: Array<Record<string, unknown>> }>(
      '/api-scenarios/validate-dag',
      { nodes },
    ),
  validateDataflow: (data: { nodes: Array<Record<string, unknown>>; initial_context?: Record<string, unknown>; strict?: boolean }) =>
    http.post<unknown, {
      valid: boolean
      total_nodes: number
      total_variables: number
      missing_variable_count: number
      reverse_reference_count: number
      unused_variable_count: number
      missing_variables: Array<Record<string, unknown>>
      reverse_references: Array<Record<string, unknown>>
      unused_variables: Array<Record<string, unknown>>
      variable_lineage: Array<Record<string, unknown>>
    }>('/api-scenarios/validate-dataflow', data),
  startDebug: (data: { nodes: Array<Record<string, unknown>>; breakpoints?: string[]; initial_context?: Record<string, unknown>; watchers?: string[] }) =>
    http.post<unknown, WorkflowDebugSnapshot>('/api-scenarios/debug/start', data),
  stepDebug: (sessionId: string) =>
    http.post<unknown, WorkflowDebugSnapshot>(`/api-scenarios/debug/${sessionId}/step`),
  resumeDebug: (sessionId: string) =>
    http.post<unknown, WorkflowDebugSnapshot>(`/api-scenarios/debug/${sessionId}/resume`),
  getDebug: (sessionId: string) =>
    http.get<unknown, WorkflowDebugSnapshot>(`/api-scenarios/debug/${sessionId}`),
  stopDebug: (sessionId: string) =>
    http.delete<unknown, void>(`/api-scenarios/debug/${sessionId}`),
  precheck: (data: {
    project_id: number
    env_id?: number | null
    mode?: 'save' | 'debug' | 'run'
    target_step_uid?: string | null
    steps: Array<Record<string, unknown>>
    extra_vars?: Record<string, unknown>
  }) =>
    http.post<unknown, {
      valid: boolean
      mode: string
      issues: Array<{
        step_uid?: string | null
        step_index?: number | null
        step_name: string
        section: string
        field: string
        message: string
      }>
    }>('/api-scenarios/precheck', data),
  createDebugSession: (data: { project_id: number; editor_id?: string; env_id?: number | null }) =>
    http.post<unknown, { session_id: string; project_id: number; editor_id: string; env_id?: number | null }>(
      '/api-scenarios/debug-sessions',
      data,
    ),
  executeDebugSession: (
    sessionId: string,
    data: { steps: Array<Record<string, unknown>>; target_step_uid?: string | null; mode?: 'single' | 'through' | 'collect'; extra_vars?: Record<string, unknown> },
  ) =>
    http.post<unknown, { session_id: string; mode: string; executed: Array<Record<string, unknown>>; results: Record<string, Record<string, unknown>>; context: Record<string, unknown> }>(
      `/api-scenarios/debug-sessions/${sessionId}/execute`,
      data,
    ),
  recheckDebugAssertions: (
    sessionId: string,
    data: { steps: Array<Record<string, unknown>>; target_step_uid: string; extra_vars?: Record<string, unknown> },
  ) =>
    http.post<unknown, { session_id: string; step_result: Record<string, unknown>; rechecked_offline: boolean }>(
      `/api-scenarios/debug-sessions/${sessionId}/recheck-assertions`,
      data,
    ),
  deleteDebugSession: (sessionId: string) =>
    http.delete<unknown, void>(`/api-scenarios/debug-sessions/${sessionId}`),
  getSourceCaseUsages: (caseId: number) =>
    http.get<unknown, SourceCaseScenarioUsageOut>(`/api-scenarios/source-cases/${caseId}/usages`),
  previewSourceCaseSync: (
    caseId: number,
    data: { scenario_id?: number; step_uid?: string; step?: Record<string, unknown> },
  ) =>
    http.post<unknown, {
      case_id: number
      latest_fingerprint: string
      sync_status: 'up_to_date' | 'stale_auto_syncable' | 'conflict'
      auto_updates: Array<{ field: string; base: unknown; latest: unknown }>
      conflicts: Array<{ field: string; base: unknown; local: unknown; latest: unknown }>
      overridden_fields: string[]
    }>(`/api-scenarios/source-cases/${caseId}/sync-preview`, data),
  applySourceCaseSync: (
    caseId: number,
    data: {
      items: Array<{
        scenario_id: number
        scenario_version: number
        step_uid: string
        choices?: Record<string, 'keep_local' | 'use_latest'>
      }>
    },
  ) =>
    http.post<unknown, {
      case_id: number
      applied: number
      failed: number
      items: Array<{
        scenario_id: number
        step_uid: string
        ok: boolean
        changed: boolean
        version?: number
        reason?: string
        conflicts?: Array<{ field: string; base: unknown; local: unknown; latest: unknown }>
      }>
    }>(`/api-scenarios/source-cases/${caseId}/sync-apply`, data),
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

export const suiteApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, SuiteItem[]>('/suites', { params }),
  get: (id: number) => http.get<unknown, SuiteItem>('/suites/' + id),
  create: (data: SuiteSavePayload) => http.post<unknown, SuiteItem>('/suites', data),
  update: (id: number, data: SuiteSavePayload) => http.patch<unknown, SuiteItem>(`/suites/${id}`, data),
  delete: (id: number) => http.delete(`/suites/${id}`),
  run: (id: number, data?: { env_id?: number; extra_vars?: object; command_id?: string }) =>
    http.post<unknown, SuiteRunItem>(`/suites/${id}/run`, data ?? {}),
  listRuns: (params?: { suite_id?: number; page?: number; page_size?: number }) =>
    http.get<unknown, SuiteRunListPage>('/suite-runs', { params }),
  getRun: (id: number) => http.get<unknown, SuiteRunItem>('/suite-runs/' + id),
  exportRunHtml: (id: number) =>
    http.get<unknown, Blob>(`/suite-runs/${id}/export/html`, { responseType: 'blob' }),
  exportRunPdf: (id: number) =>
    http.get<unknown, Blob>(`/suite-runs/${id}/export/pdf`, { responseType: 'blob' }),
  exportRunJunit: (id: number) =>
    http.get<unknown, Blob>(`/suite-runs/${id}/junit`, { responseType: 'blob' }),
  batchDelete: (suiteIds: number[]) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/suites/batch/delete',
      { suite_ids: suiteIds },
    ),
  batchCopy: (suiteIds: number[], suffix = ' - 副本') =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[]; created_ids: number[] }>(
      '/suites/batch/copy',
      { suite_ids: suiteIds, suffix },
    ),
}

export interface GroupExecutionState {
  kind: 'suite' | 'plan'
  run_id: number
  revision: string
  run_status: string
  reason: string
  requires_reconciliation: boolean
  cancel_requested_at: string | null
  can_cancel: boolean
  dispatch: null | { status: string; error_code: string | null; accepted_at: string | null; queue: string }
  lease_status: string | null
  lease_expires_at: string | null
  children: Array<{ kind: string; run_id: number; verified: boolean; status: string | null; execution_uncertain: boolean }>
  child_count: number
  children_truncated: boolean
  legacy_children_unverified: boolean
}

export const groupExecutionApi = {
  state: (kind: 'suite' | 'plan', runId: number) =>
    http.get<unknown, GroupExecutionState>(`/execution-groups/${kind}/${runId}`),
  cancel: (kind: 'suite' | 'plan', runId: number, revision: string) =>
    http.post<unknown, { requested: boolean; pending: boolean }>(`/execution-groups/${kind}/${runId}/cancel`, { expected_revision: revision }),
}

export const planApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, PlanItem[]>('/plans', { params }),
  get: (id: number) => http.get<unknown, PlanItem>('/plans/' + id),
  create: (data: PlanSavePayload) => http.post<unknown, PlanItem>('/plans', data),
  update: (id: number, data: PlanSavePayload) => http.patch<unknown, PlanItem>(`/plans/${id}`, data),
  delete: (id: number) => http.delete(`/plans/${id}`),
  run: (id: number, data?: { env_id?: number; extra_vars?: object }) =>
    http.post<unknown, PlanRunItem>(`/plans/${id}/run`, data ?? {}),
  listRuns: (params?: { plan_id?: number }) =>
    http.get<unknown, PlanRunItem[]>('/plan-runs', { params }),
  getRun: (id: number) => http.get<unknown, PlanRunItem>('/plan-runs/' + id),
  exportRunHtml: (id: number) =>
    http.get<unknown, Blob>(`/plan-runs/${id}/export/html`, { responseType: 'blob' }),
  exportRunPdf: (id: number) =>
    http.get<unknown, Blob>(`/plan-runs/${id}/export/pdf`, { responseType: 'blob' }),
  exportRunJunit: (id: number) =>
    http.get<unknown, Blob>(`/plan-runs/${id}/junit`, { responseType: 'blob' }),
  batchDelete: (planIds: number[]) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/plans/batch/delete',
      { plan_ids: planIds },
    ),
  batchToggle: (planIds: number[], isEnabled: boolean) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/plans/batch/toggle',
      { plan_ids: planIds, is_enabled: isEnabled },
    ),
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

export const statisticsApi = {
  overview: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, { total_cases: number; total_runs: number; pass_rate: number; recent_runs_7d: number }>(
      '/statistics/overview', { params },
    ),
  passRateTrend: (params?: { project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly' }) =>
    http.get<unknown, Array<{ date: string; total: number; passed: number; rate: number }>>(
      '/statistics/pass-rate-trend', { params },
    ),
  durationTrend: (params?: { project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly' }) =>
    http.get<unknown, Array<{ date: string; avg_duration_ms: number; max_duration_ms: number; run_count: number }>>(
      '/statistics/duration-trend', { params },
    ),
  failureTop: (params?: { project_id?: number; days?: number; top?: number; case_type?: string }) =>
    http.get<unknown, Array<{ case_id: number; project_id: number; module_id: number; case_name: string; case_type: string; failure_count: number }>>(
      '/statistics/failure-top', { params },
    ),
  executorTop: (params?: { project_id?: number; days?: number; top?: number; case_type?: string }) =>
    http.get<unknown, StatisticsExecutorTopItem[]>('/statistics/executor-top', { params }),
  triggerTypeStats: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, StatisticsTriggerTypeStatItem[]>('/statistics/trigger-type-stats', { params }),
  planTrend: (params?: { project_id?: number; days?: number; aggregate?: 'daily' | 'weekly' }) =>
    http.get<unknown, StatisticsAggregateTrendItem[]>('/statistics/plan-trend', { params }),
  suiteTrend: (params?: { project_id?: number; days?: number; aggregate?: 'daily' | 'weekly' }) =>
    http.get<unknown, StatisticsAggregateTrendItem[]>('/statistics/suite-trend', { params }),
  caseTypeDistribution: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, StatisticsCaseTypeDistributionItem[]>('/statistics/case-type-distribution', { params }),
  exportCsv: (params: { chart: string; project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly'; top?: number }) =>
    http.get<unknown, Blob>('/statistics/export/csv', { params, responseType: 'blob' }),
}

export const reportApi = {
  overview: (params?: { project_id?: number; days?: number; recent_limit?: number }) =>
    http.get<unknown, ReportOverviewItem>('/reports/overview', { params }),
  compare: (params: { baseline_run_id: number; current_run_id: number }) =>
    http.get<unknown, ReportCompareItem>('/reports/compare', { params }),
}

export const adminRunRetentionApi = {
  preview: (days?: number) =>
    http.get<unknown, RunRetentionPreview>('/admin/runs/retention/preview', { params: days ? { days } : undefined }),
  perProjectPreview: () =>
    http.get<unknown, RunRetentionPerProjectPreview>('/admin/runs/retention/per-project-preview'),
  run: (days?: number) =>
    http.post<unknown, RunRetentionExecuteResult>('/admin/runs/retention/run', days ? { days } : {}),
}

export const mockRuleApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, MockRuleItem[]>('/mock-rules', { params }),
  get: (id: number) => http.get<unknown, MockRuleItem>('/mock-rules/' + id),
  create: (data: object) => http.post<unknown, MockRuleItem>('/mock-rules', data),
  update: (id: number, data: object) => http.patch<unknown, MockRuleItem>(`/mock-rules/${id}`, data),
  delete: (id: number) => http.delete(`/mock-rules/${id}`),
  logs: (projectId: number) => http.get<unknown, MockRuleLogItem[]>(`/mock-rules/logs/${projectId}`),
  listSnapshots: (id: number, params?: { page?: number; page_size?: number }) =>
    http.get<unknown, { items: MockRuleSnapshotItem[]; total: number; page: number; page_size: number }>(
      `/mock-rules/${id}/snapshots`,
      { params },
    ),
  rollback: (id: number, snapshotId: number) =>
    http.post<unknown, MockRuleItem>(`/mock-rules/${id}/rollback/${snapshotId}`),
  promoteSample: (id: number, data: { sample_index: number; name?: string | null; enable?: boolean }) =>
    http.post<unknown, MockRuleItem>(`/mock-rules/${id}/promote-sample`, data),
  exportRules: (projectId: number) => http.get<unknown, { project_id: number; rules: MockRuleItem[] }>(`/mock-rules/export/${projectId}`),
  importRules: (data: { project_id: number; rules: unknown[] }) => http.post<unknown, MockRuleItem[]>('/mock-rules/import', data),
  aiGenerate: (data: { project_id: number; rule_ids?: number[]; requirement?: string; rule_count?: number }) =>
    http.post<unknown, MockAIGenerateResult>('/mock-rules/ai-generate', data, { timeout: 120_000 }),
}

export const bugTrackerApi = {
  list: (params?: { project_id?: number }) =>
    http.get<unknown, BugTrackerItem[]>('/bug-trackers', { params }),
  get: (id: number) => http.get<unknown, BugTrackerItem>('/bug-trackers/' + id),
  create: (data: object) => http.post<unknown, BugTrackerItem>('/bug-trackers', data),
  update: (id: number, data: object) => http.patch<unknown, BugTrackerItem>(`/bug-trackers/${id}`, data),
  delete: (id: number) => http.delete(`/bug-trackers/${id}`),
  testConnection: (data: { tracker_id?: number; tracker_type: BugTrackerType; config: object }) =>
    http.post<unknown, { ok: boolean; message: string }>('/bug-trackers/test-connection', data),
  getBugStatus: (runId: number) =>
    http.get<unknown, { bug_id: string; status: string; bug_url?: string }>(`/runs/${runId}/bug-status`),
  linkBug: (runId: number, data: { tracker_id: number; bug_id: string; bug_url?: string; title?: string; status?: string }) =>
    http.post<unknown, { bug_id: string; status: string; bug_url?: string }>(`/runs/${runId}/link-bug`, data),
  createBug: (runId: number, data: { tracker_id: number; step_index?: number }) =>
    http.post<unknown, { bug_id: string; bug_url: string; title: string; duplicate_of?: string | null; attachment_uploaded?: boolean }>(`/runs/${runId}/create-bug`, data),
}

export const defectApi = {
  list: (params?: {
    project_id?: number
    case_id?: number
    run_type?: DefectRunType
    run_id?: number
    status?: DefectStatus
    priority?: DefectPriority
    severity?: DefectSeverity
    keyword?: string
    page?: number
    page_size?: number
  }) => http.get<unknown, { items: DefectItem[]; total: number; page: number; page_size: number }>('/defects', { params }),
  get: (id: number) => http.get<unknown, DefectItem>(`/defects/${id}`),
  create: (data: {
    project_id: number
    case_id?: number | null
    title: string
    description?: string | null
    priority?: DefectPriority
    severity?: DefectSeverity
    assignee_id?: number | null
    labels?: string[]
  }) => http.post<unknown, DefectMutationResult>('/defects', data),
  createFromRun: (runType: DefectRunType, runId: number, data?: {
    title?: string
    description?: string | null
    priority?: DefectPriority
    severity?: DefectSeverity
    assignee_id?: number | null
  }) => http.post<unknown, DefectMutationResult>(`/defects/from-run/${runType}/${runId}`, data ?? {}),
  update: (id: number, data: Partial<{
    title: string
    description: string | null
    status: DefectStatus
    priority: DefectPriority
    severity: DefectSeverity
    resolution: string | null
    labels: string[]
    assignee_id: number | null
  }>) => http.patch<unknown, DefectItem>(`/defects/${id}`, data),
  linkRun: (id: number, data: { run_type: DefectRunType; run_id: number; case_id?: number | null }) =>
    http.post<unknown, DefectRunLinkItem>(`/defects/${id}/links`, data),
  unlinkRun: (id: number, linkId: number) => http.delete<unknown, void>(`/defects/${id}/links/${linkId}`),
  linkExternal: (id: number, data: {
    tracker_id: number
    external_key: string
    external_url?: string
    external_title?: string
    external_status?: string
  }) => http.post<unknown, DefectExternalLinkItem>(`/defects/${id}/external-links`, data),
  createExternal: (id: number, data: { tracker_id: number }) =>
    http.post<unknown, DefectExternalLinkItem>(`/defects/${id}/external-links/create`, data),
  syncExternal: (id: number, linkId: number, data?: { apply_status?: boolean }) =>
    http.post<unknown, { link: DefectExternalLinkItem; defect_status: DefectStatus }>(
      `/defects/${id}/external-links/${linkId}/sync`, data ?? {},
    ),
  pushExternal: (id: number, linkId: number) =>
    http.post<unknown, Record<string, unknown>>(`/defects/${id}/external-links/${linkId}/push`),
  unlinkExternal: (id: number, linkId: number) => http.delete(`/defects/${id}/external-links/${linkId}`),
  delete: (id: number) => http.delete<unknown, void>(`/defects/${id}`),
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

export const dashboardAlertApi = {
  listRules: (params?: { project_id?: number; enabled?: boolean }) =>
    http.get<unknown, DashboardAlertRuleItem[]>('/dashboard-alert-rules', { params }),
  createRule: (data: DashboardAlertRulePayload) =>
    http.post<unknown, DashboardAlertRuleItem>('/dashboard-alert-rules', data),
  updateRule: (id: number, data: DashboardAlertRulePayload) =>
    http.patch<unknown, DashboardAlertRuleItem>(`/dashboard-alert-rules/${id}`, data),
  deleteRule: (id: number) => http.delete<unknown, void>(`/dashboard-alert-rules/${id}`),
  listEvents: (params?: { project_id?: number; rule_id?: number; limit?: number }) =>
    http.get<unknown, DashboardAlertEventItem[]>('/dashboard-alert-events', { params }),
  updateEvent: (id: number, data: { actual_value?: number; snoozed_until?: string | null }) =>
    http.patch<unknown, DashboardAlertEventItem>(`/dashboard-alert-events/${id}`, data),
  deleteEvent: (id: number) => http.delete<unknown, void>(`/dashboard-alert-events/${id}`),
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

// ---- AI LLM Config ----
export type LLMProvider =
  | 'openai_compatible'
  | 'openai_responses'
  | 'anthropic'
  | 'deepseek'
  | 'claude'
  | 'openai'
  | 'qwen'
  | 'ollama'

export interface AILLMConfigItem {
  id: number
  name: string
  provider: LLMProvider
  endpoint?: string | null
  model_name: string
  default_params: Record<string, unknown>
  enabled: boolean
  supports_vision: boolean
  description?: string | null
  has_api_key: boolean
  created_at: string
  updated_at: string
}

export interface AILLMConfigCreatePayload {
  name: string
  provider: LLMProvider
  api_key: string
  endpoint?: string | null
  model_name: string
  default_params?: Record<string, unknown>
  enabled?: boolean
  supports_vision?: boolean
  description?: string | null
}

export interface AILLMConfigUpdatePayload {
  name?: string
  provider?: LLMProvider
  api_key?: string
  endpoint?: string | null
  model_name?: string
  default_params?: Record<string, unknown>
  enabled?: boolean
  supports_vision?: boolean
  description?: string | null
}

export interface AILLMModelOption {
  id: string
  label: string
  owned_by?: string | null
  supports_vision?: boolean | null
  supports_reasoning?: boolean | null
  capability_source: string
  capabilities: string[]
}

export interface AILLMModelDiscoveryResult {
  provider: LLMProvider
  endpoint: string
  models: AILLMModelOption[]
}

export interface AILLMConnectionTestResult {
  provider: LLMProvider
  model_name: string
  latency_ms: number
  response_received: boolean
  message: string
}

export const aiLLMConfigApi = {
  list: () => http.get<unknown, AILLMConfigItem[]>('/ai/llm-configs'),
  get: (id: number) => http.get<unknown, AILLMConfigItem>(`/ai/llm-configs/${id}`),
  discoverModels: (data: { config_id?: number; provider: LLMProvider; api_key?: string; endpoint?: string | null }) =>
    http.post<unknown, AILLMModelDiscoveryResult>('/ai/llm-configs/models', data, { timeout: 120_000 }),
  testConnection: (data: {
    config_id?: number
    provider?: LLMProvider
    api_key?: string
    endpoint?: string | null
    model_name?: string
    default_params?: Record<string, unknown>
  }) => http.post<unknown, AILLMConnectionTestResult>('/ai/llm-configs/test-connection', data, { timeout: 120_000 }),
  create: (data: AILLMConfigCreatePayload) => http.post<unknown, AILLMConfigItem>('/ai/llm-configs', data),
  update: (id: number, data: AILLMConfigUpdatePayload) =>
    http.patch<unknown, AILLMConfigItem>(`/ai/llm-configs/${id}`, data),
  delete: (id: number) => http.delete(`/ai/llm-configs/${id}`),
}

// ---- AI Healing Prompt Examples ----
export interface HealingPromptExampleItem {
  id: number
  error_fingerprint: string
  case_type: string
  step_context_json: Record<string, unknown>
  suggestion_text: string
  source_step_result_id?: number | null
  marked_high_quality: boolean
  marked_by?: number | null
  marked_at?: string | null
  created_at: string
  updated_at: string
}

export const aiHealingExampleApi = {
  list: (params?: {
    error_fingerprint?: string
    case_type?: string
    high_quality?: boolean
    limit?: number
  }) => http.get<unknown, HealingPromptExampleItem[]>('/ai-healing/examples', { params }),
  createFromStep: (stepResultId: number) =>
    http.post<unknown, HealingPromptExampleItem>(`/ai-healing/examples/from-step/${stepResultId}`),
  update: (id: number, data: { marked_high_quality?: boolean; suggestion_text?: string }) =>
    http.patch<unknown, HealingPromptExampleItem>(`/ai-healing/examples/${id}`, data),
  delete: (id: number) => http.delete<unknown, void>(`/ai-healing/examples/${id}`),
}

export interface HealingPatchPreviewRequest {
  case_id: number
  raw_suggestion?: string
  suggestion?: Record<string, unknown>
}

export interface HealingPatchPreviewResult {
  accepted: boolean
  reasons: string[]
  normalized_patch: Record<string, unknown> | null
  preview_config: Record<string, unknown> | null
}

export interface HealingPatchApplyRequest extends HealingPatchPreviewRequest {
  trigger_regression?: boolean
  env_id?: number | null
  extra_vars?: Record<string, unknown> | null
  source_run_id?: number | null
  source_step_id?: number | null
}

export interface HealingPatchApplyResult extends HealingPatchPreviewResult {
  case_id: number
  snapshot_id?: number | null
  regression_run_id?: number | null
}

export const aiHealingPatchApi = {
  preview: (data: HealingPatchPreviewRequest) =>
    http.post<unknown, HealingPatchPreviewResult>('/ai-healing/patch-preview', data, { timeout: 120_000 }),
  apply: (data: HealingPatchApplyRequest) =>
    http.post<unknown, HealingPatchApplyResult>('/ai-healing/patch-apply', data),
}

export interface AIHealingCaseTypeStat {
  case_type: string
  total_count: number
  adopted_count: number
  rejected_count: number
  adopted_rate: number
}

export interface AIHealingTopFingerprint {
  error_fingerprint: string
  case_type: string
  total_count: number
  adopted_count: number
  rejected_count: number
  adopted_rate: number
}

export interface AIHealingTrendItem {
  date: string
  total_count: number
  adopted_count: number
  rejected_count: number
  adopted_rate: number
}

export interface AIHealingProductionFeedback {
  regression_triggered_count: number
  regression_success_count: number
  regression_success_rate: number
  latest_feedback_aggregated_at?: string | null
}

export interface AIHealingStats {
  total_feedback_count: number
  adopted_count: number
  rejected_count: number
  adopted_rate: number
  high_quality_example_count: number
  by_case_type: AIHealingCaseTypeStat[]
  top_error_fingerprints: AIHealingTopFingerprint[]
  recent_trend: AIHealingTrendItem[]
  production_feedback: AIHealingProductionFeedback
}

export const aiHealingStatsApi = {
  getStats: (params?: { days?: number }) =>
    http.get<unknown, AIHealingStats>('/ai-healing/stats', { params }),
}

// ---- AI Case Generation ----
export type SchemaSourceType = 'openapi' | 'postman' | 'curl' | 'sample'

export interface AIEndpointParameter {
  name: string
  location: 'path' | 'query' | 'header' | 'body'
  required: boolean
  schema_type?: string | null
  description?: string | null
  example?: unknown
}

export interface AIEndpointSummary {
  method: string
  path: string
  base_url?: string | null
  summary?: string | null
  description?: string | null
  operation_id?: string | null
  tags: string[]
  parameters: AIEndpointParameter[]
  request_body_example?: unknown
  response_example?: unknown
  response_status?: number | null
}

export interface AIParseSchemaPayload {
  source_type: SchemaSourceType
  content: string
  external_ref_policy?: 'warn' | 'reject'
}

export interface AIParseSchemaResult {
  endpoints: AIEndpointSummary[]
  warnings: string[]
}

export interface AICaseStepDraft {
  action: string
  test_data?: string | null
  expected_result?: string | null
  is_key_step?: boolean
  remarks?: string | null
}

export interface AICaseDraft {
  name: string
  summary?: string | null
  description?: string | null
  case_type: CaseType
  priority: CasePriority
  case_level: CaseLevel
  tags: string[]
  preconditions: string[]
  postconditions: string[]
  steps: AICaseStepDraft[]
  config: Record<string, unknown>
  dataset_id?: number | null
  dataset_version?: number | null
}

export interface AICaseGeneratePayload {
  project_id: number
  module_id?: number | null
  endpoints?: AIEndpointSummary[]
  user_requirement?: string
  case_type?: CaseType
  priority?: CasePriority
  case_level?: CaseLevel
  max_cases?: number
  dataset_id?: number | null
  dataset_version?: number | null
  mock_rule_ids?: number[]
}

export interface AICaseGenerationSource {
  config_id: number
  provider: LLMProvider
  model_name: string
  endpoint_count: number
  dataset_id?: number | null
  dataset_version?: number | null
  mock_rule_ids: number[]
  generated_at: string
}

export interface AICaseGenerateResult {
  project_id: number
  module_id?: number | null
  drafts: AICaseDraft[]
  source: AICaseGenerationSource
  raw_response?: string | null
  warnings: string[]
}

export interface AICaseFunnelStats {
  generated_sessions: number
  generated_drafts: number
  saved_drafts: number
  failed_generations: number
  warning_count: number
  save_rate: number
  latest_event_at?: string | null
}

export const aiCaseGenerationApi = {
  parseSchema: (data: AIParseSchemaPayload) =>
    http.post<unknown, AIParseSchemaResult>('/ai/cases/parse-schema', data),
  generate: (data: AICaseGeneratePayload) =>
    http.post<unknown, AICaseGenerateResult>('/ai/cases/generate', data, { timeout: 120_000 }),
  generateAndroidSteps: (data: { project_id: number; prompt: string; app_package?: string; strict_replay?: boolean }) =>
    http.post<
      unknown,
      {
        project_id: number
        steps: Array<{
          action: string
          name: string
          params: Record<string, unknown>
          error_strategy?: 'abort' | 'continue' | 'ignore'
          retry_count?: number
        }>
        source: 'llm' | 'heuristic'
        warnings: string[]
      }
    >('/ai/cases/generate-android-steps', data, { timeout: 120_000 }),
  getFunnelStats: (params?: { days?: number; project_id?: number }) =>
    http.get<unknown, AICaseFunnelStats>('/ai/cases/funnel-stats', { params }),
}

export interface TracingConfig {
  jaeger_ui_url: string
}

export interface DistributedSpanItem {
  span_id: string
  parent_span_id?: string | null
  service_name: string
  operation_name: string
  duration_ms: number
  start_time_offset_ms: number
  has_error: boolean
  tags?: Record<string, unknown>
  children?: DistributedSpanItem[]
}

export interface TraceAnomalyItem {
  span_id: string
  service_name: string
  operation_name: string
  category: string
  severity: string
  duration_ms: number
  description: string
  statement?: string | null
  http_status?: number | null
}

export interface TraceAnomalyCluster {
  trace_id: string
  root_cause_service: string
  root_cause_span?: string | null
  root_cause_category: string
  root_cause_summary: string
  error_span_count: number
  slow_span_count: number
  total_anomalies: number
  anomalies: TraceAnomalyItem[]
}

export interface DistributedTraceWaterfall {
  trace_id: string
  root_service: string
  total_duration_ms: number
  span_count: number
  service_count: number
  services: string[]
  has_errors: boolean
  spans: DistributedSpanItem[]
  anomaly_cluster?: TraceAnomalyCluster | null
}

export interface TraceDetailItem {
  trace_id: string
  total_runs: number
  created_at?: string | null
  last_seen_at?: string | null
  case_runs: Array<Record<string, unknown>>
  suite_runs: Array<Record<string, unknown>>
  plan_runs: Array<Record<string, unknown>>
  distributed_trace?: DistributedTraceWaterfall | null
}

export const tracingApi = {
  getConfig: () => http.get<unknown, TracingConfig>('/traces/config'),
  getTrace: (traceId: string) => http.get<unknown, TraceDetailItem>(`/traces/${encodeURIComponent(traceId)}`),
  getWaterfall: (traceId: string) =>
    http.get<unknown, DistributedTraceWaterfall>(`/traces/${encodeURIComponent(traceId)}/waterfall`),
  getAnomalies: (traceId: string) =>
    http.get<unknown, TraceAnomalyCluster>(`/traces/${encodeURIComponent(traceId)}/anomalies`),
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

// ---- Performance Testing ----
export type PerformanceRunStatus = 'pending' | 'running' | 'cancelling' | 'success' | 'failed' | 'cancelled'

export interface PerformanceSummary {
  executor?: string
  rps?: number | null
  p95_ms?: number | null
  p99_ms?: number | null
  error_rate?: number | null
  iterations?: number | null
  data_received?: number | null
  data_sent?: number | null
  exit_code?: number | null
  k6_error?: string | null
  locust_error?: string | null
  grpc_error?: string | null
  thresholds?: Record<string, unknown>
  [key: string]: unknown
}

export interface PerformanceTestItem {
  id: number
  project_id: number
  name: string
  description?: string | null
  executor: 'k6' | 'locust' | 'grpc' | string
  script_object_name: string
  default_options: Record<string, unknown>
  creator_id?: number | null
  baseline_run_id?: number | null
  schedule_enabled: boolean
  cron_expression?: string | null
  schedule_timezone: string
  schedule_environment_id?: number | null
  schedule_node_id?: number | null
  dataset_id?: number | null
  schedule_options: Record<string, unknown>
  last_scheduled_run_at?: string | null
  next_run_at?: string | null
  created_at: string
  updated_at: string
}

export interface PerformanceRunItem {
  id: number
  performance_test_id: number
  project_id: number
  environment_id?: number | null
  performance_node_id?: number | null
  idempotency_key?: string | null
  parent_run_id?: number | null
  dataset_id?: number | null
  dataset_version?: number | null
  status: PerformanceRunStatus | string
  triggered_by?: number | null
  started_at?: string | null
  finished_at?: string | null
  duration_ms?: number | null
  options_snapshot: Record<string, unknown>
  summary: PerformanceSummary
  raw_result_object_name?: string | null
  error_message?: string | null
  progress_percent: number
  created_at: string
  updated_at: string
}

export type PerformanceGateStatus = 'pending' | 'passed' | 'failed' | 'not_configured' | 'cancelled'

export interface PerformanceGateItem {
  status: PerformanceGateStatus
  ready: boolean
  run_status: PerformanceRunStatus | string
  total: number
  passed: number
  failed: number
}

export interface PerformanceBaselineMetricItem {
  metric: string
  preferred_direction: 'higher' | 'lower'
  baseline: number | null
  current: number | null
  delta: number | null
  delta_percent: number | null
  direction: 'improvement' | 'regression' | 'unchanged' | 'unknown'
}

export interface PerformanceBaselineComparisonItem {
  baseline_run_id: number
  run_id: number
  metrics: PerformanceBaselineMetricItem[]
  verdict?: 'passed' | 'regression' | 'improvement' | 'no_baseline' | 'insufficient_data'
  summary_verdict?: string | null
}

export interface PerformanceMetricSampleItem {
  id: number
  run_id: number
  captured_at: string
  node_id: string
  source: string
  metrics: Record<string, number>
  errors: string[]
}

export interface PerformanceTrendPointItem {
  date: string
  run_count: number
  success_count: number
  failed_count: number
  cancelled_count: number
  active_count: number
  other_count: number
  avg_rps: number | null
  avg_p95_ms: number | null
  avg_p99_ms: number | null
  avg_error_rate: number | null
  max_p95_ms: number | null
}

export interface PerformanceTrendItem {
  project_id: number
  days: number
  from_at: string
  to_at: string
  run_count: number
  success_count: number
  failed_count: number
  cancelled_count: number
  active_count: number
  other_count: number
  avg_rps: number | null
  avg_p95_ms: number | null
  avg_p99_ms: number | null
  avg_error_rate: number | null
  max_p95_ms: number | null
  points: PerformanceTrendPointItem[]
}

export type PerformanceNodeStatus = 'online' | 'offline' | 'disabled' | 'draining'

export interface PerformanceNodeItem {
  id: number
  node_id: string
  name: string
  queue_name: string
  status: PerformanceNodeStatus | string
  enabled: boolean
  labels: Record<string, unknown>
  capabilities: Record<string, unknown>
  max_vus: number | null
  max_concurrency: number | null
  egress_allowlist: string[]
  last_heartbeat_at?: string | null
  last_error?: string | null
  created_at: string
  updated_at: string
}

export interface PerformanceExecutorItem {
  name: string
  label: string
  ready: boolean
  script_extensions: string[]
  supports_visual: boolean
  supports_dataset: boolean
  supports_http: boolean
  supports_grpc: boolean
  description: string
}

export interface PerformanceCapacityObservation {
  run_id: number
  load: number | null
  status: string
  error_rate: number | null
  p95_ms: number | null
  stable: boolean
  reasons: string[]
}

export interface PerformanceCapacityAnalysis {
  status: string
  max_stable_load: number | null
  max_stable_run_id: number | null
  stable_run_count: number
  observed_run_count: number
  first_unstable_load: number | null
  bottleneck: string | null
  observations: PerformanceCapacityObservation[]
}

export interface PerformanceTestPayload {
  project_id?: number
  name?: string
  description?: string | null
  executor?: 'k6' | 'locust' | 'grpc' | 'jmeter'
  script_object_name?: string
  default_options?: Record<string, unknown>
  dataset_id?: number | null
}

export interface PerformanceScriptUploadResponse {
  script_object_name: string
  filename: string
  size: number
}

export const performanceApi = {
  listExecutors: () => http.get<unknown, PerformanceExecutorItem[]>('/performance/executors'),
  listNodes: () => http.get<unknown, PerformanceNodeItem[]>('/performance/nodes'),
  createNode: (body: {
    node_id: string
    name: string
    queue_name?: string
    enabled?: boolean
    labels?: Record<string, unknown>
    capabilities?: Record<string, unknown>
    max_vus?: number | null
    max_concurrency?: number | null
    egress_allowlist?: string[]
  }) => http.post<unknown, PerformanceNodeItem>('/performance/nodes', body),
  updateNode: (id: number, body: Record<string, unknown>) =>
    http.patch<unknown, PerformanceNodeItem>(`/performance/nodes/${id}`, body),
  deleteNode: (id: number) => http.delete<unknown, void>(`/performance/nodes/${id}`),
  listTests: (projectId: number) =>
    http.get<unknown, PerformanceTestItem[]>(`/projects/${projectId}/performance/tests`),
  uploadScript: (projectId: number, file: File, executor: 'k6' | 'locust' | 'grpc' | 'jmeter' = 'k6') => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, PerformanceScriptUploadResponse>(`/projects/${projectId}/performance/scripts`, form, {
      params: { executor },
    })
  },
  listScripts: (projectId: number) =>
    http.get<unknown, Array<{ object_name: string; filename: string; size: number; last_modified?: string | null }>>(
      `/projects/${projectId}/performance/scripts`,
    ),
  deleteScript: (projectId: number, objectName: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/performance/scripts`, {
      params: { object_name: objectName },
    }),
  createTest: (body: Required<Pick<PerformanceTestPayload, 'project_id' | 'name' | 'script_object_name'>> & PerformanceTestPayload) =>
    http.post<unknown, PerformanceTestItem>('/performance/tests', body),
  updateTest: (id: number, body: PerformanceTestPayload) =>
    http.patch<unknown, PerformanceTestItem>(`/performance/tests/${id}`, body),
  deleteTest: (id: number) => http.delete<unknown, void>(`/performance/tests/${id}`),
  setBaseline: (testId: number, runId: number) =>
    http.put<unknown, PerformanceTestItem>(`/performance/tests/${testId}/baseline`, { run_id: runId }),
  clearBaseline: (testId: number) =>
    http.delete<unknown, PerformanceTestItem>(`/performance/tests/${testId}/baseline`),
  updateSchedule: (
    testId: number,
    body: {
      enabled: boolean
      cron_expression?: string | null
      timezone: string
      environment_id?: number | null
      performance_node_id?: number | null
      options?: Record<string, unknown>
    },
  ) => http.put<unknown, PerformanceTestItem>(`/performance/tests/${testId}/schedule`, body),
  triggerRun: (id: number, body?: {
    environment_id?: number | null
    performance_node_id?: number | null
    performance_node_ids?: number[]
    idempotency_key?: string
    options?: Record<string, unknown>
  }) =>
    http.post<unknown, PerformanceRunItem>(`/performance/tests/${id}/run`, body ?? {}),
  listRuns: (projectId: number) =>
    http.get<unknown, PerformanceRunItem[]>('/performance/runs', { params: { project_id: projectId } }),
  getTrend: (projectId: number, days = 30, performanceTestId?: number) =>
    http.get<unknown, PerformanceTrendItem>(`/projects/${projectId}/performance/trend`, {
      params: { days, performance_test_id: performanceTestId },
    }),
  analyzeCapacity: (projectId: number, body: { run_ids: number[]; max_error_rate?: number; max_p95_ms?: number | null; min_stable_runs?: number }) =>
    http.post<unknown, PerformanceCapacityAnalysis>(`/projects/${projectId}/performance/capacity/analyze`, body),
  getRun: (id: number) => http.get<unknown, PerformanceRunItem>(`/performance/runs/${id}`),
  stopRun: (id: number) => http.post<unknown, PerformanceRunItem>(`/performance/runs/${id}/stop`),
  deleteRun: (id: number) => http.delete<unknown, void>(`/performance/runs/${id}`),
  getGate: (id: number) => http.get<unknown, PerformanceGateItem>(`/performance/runs/${id}/gate`),
  getBaselineComparison: (id: number) =>
    http.get<unknown, PerformanceBaselineComparisonItem>(`/performance/runs/${id}/baseline-comparison`),
  getMetrics: (id: number, limit = 2000) =>
    http.get<unknown, PerformanceMetricSampleItem[]>(`/performance/runs/${id}/metrics`, { params: { limit } }),
  exportRunJson: (id: number) =>
    http.get<unknown, Blob>(`/performance/runs/${id}/export/json`, { responseType: 'blob' }),
  exportRunCsv: (id: number) =>
    http.get<unknown, Blob>(`/performance/runs/${id}/export/csv`, { responseType: 'blob' }),
  getRawResult: (id: number) =>
    http.get<unknown, { url: string; filename: string; object_name: string }>(`/performance/runs/${id}/raw-result`),
}

// ---- Reusable Web assets ----
export interface WebElementAssetItem {
  id: number
  project_id: number
  name: string
  page_url?: string | null
  locator: Record<string, unknown>
  fallback_locators: Array<Record<string, unknown>>
  description?: string | null
  version: number
  owner_id?: number | null
  last_failed_at?: string | null
  last_failure_reason?: string | null
  created_at: string
  updated_at: string
}

export interface WebLocatorRepairCandidate {
  locator: Record<string, unknown>
  confidence: number
  reason: string
}

export interface WebPageObjectItem {
  id: number
  project_id: number
  name: string
  url_pattern?: string | null
  description?: string | null
  element_refs: Array<Record<string, unknown>>
  actions: Array<Record<string, unknown>>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export interface WebStorageStateItem {
  name: string
  size: number
  updated_at?: string | null
  object_name: string
}

export const webAssetsApi = {
  listElements: (projectId: number) => http.get<unknown, WebElementAssetItem[]>(`/projects/${projectId}/web-elements`),
  createElement: (projectId: number, body: { name: string; page_url?: string | null; locator: Record<string, unknown>; fallback_locators?: Array<Record<string, unknown>>; description?: string | null }) =>
    http.post<unknown, WebElementAssetItem>(`/projects/${projectId}/web-elements`, body),
  updateElement: (id: number, body: Record<string, unknown>) => http.patch<unknown, WebElementAssetItem>(`/web-elements/${id}`, body),
  previewElementRepair: (id: number, observed_locators: Array<Record<string, unknown>> = []) =>
    http.post<unknown, { element_id: number; candidates: WebLocatorRepairCandidate[] }>(`/web-elements/${id}/repair-preview`, { observed_locators }),
  deleteElement: (id: number) => http.delete<unknown, void>(`/web-elements/${id}`),
  listPageObjects: (projectId: number) => http.get<unknown, WebPageObjectItem[]>(`/projects/${projectId}/web-page-objects`),
  createPageObject: (projectId: number, body: { name: string; url_pattern?: string | null; description?: string | null; element_refs?: Array<Record<string, unknown>>; actions?: Array<Record<string, unknown>> }) =>
    http.post<unknown, WebPageObjectItem>(`/projects/${projectId}/web-page-objects`, body),
  updatePageObject: (id: number, body: Record<string, unknown>) => http.patch<unknown, WebPageObjectItem>(`/web-page-objects/${id}`, body),
  deletePageObject: (id: number) => http.delete<unknown, void>(`/web-page-objects/${id}`),
  listStorageStates: (projectId: number) =>
    http.get<unknown, WebStorageStateItem[]>(`/projects/${projectId}/web-storage-states`),
  saveStorageState: (projectId: number, name: string, storage_state: Record<string, unknown>) =>
    http.put<unknown, WebStorageStateItem>(`/projects/${projectId}/web-storage-states/${encodeURIComponent(name)}`, { storage_state }),
  deleteStorageState: (projectId: number, name: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/web-storage-states/${encodeURIComponent(name)}`),
}

export interface WebFileUploadResponse {
  object_name: string
  filename: string
  content_type: string
  size: number
}

export const webFilesApi = {
  upload: (projectId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, WebFileUploadResponse>(`/projects/${projectId}/web-files`, form)
  },
  list: (projectId: number) =>
    http.get<unknown, Array<{ object_name: string; filename: string; size: number; last_modified?: string | null }>>(
      `/projects/${projectId}/web-files`,
    ),
  rename: (projectId: number, data: { object_name: string; filename: string }) =>
    http.patch<unknown, WebFileUploadResponse & { old_object_name: string }>(`/projects/${projectId}/web-files`, data),
  delete: (projectId: number, objectName: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/web-files`, { params: { object_name: objectName } }),
}

export interface WebVisualBaselineItem {
  id: number
  project_id: number
  name: string
  page_url?: string | null
  object_name: string
  content_type: string
  width?: number | null
  height?: number | null
  threshold: number
  pixel_threshold: number
  ignore_regions: Array<Record<string, unknown>>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export const webVisualApi = {
  listBaselines: (projectId: number) =>
    http.get<unknown, WebVisualBaselineItem[]>(`/projects/${projectId}/web-visual-baselines`),
  uploadBaseline: (projectId: number, body: {
    name: string
    page_url?: string
    threshold?: number
    pixel_threshold?: number
    ignore_regions?: Array<Record<string, unknown>>
    file: File
  }) => {
    const form = new FormData()
    form.append('name', body.name)
    if (body.page_url) form.append('page_url', body.page_url)
    form.append('threshold', String(body.threshold ?? 0.01))
    form.append('pixel_threshold', String(body.pixel_threshold ?? 10))
    form.append('ignore_regions', JSON.stringify(body.ignore_regions ?? []))
    form.append('file', body.file)
    return http.post<unknown, WebVisualBaselineItem>(`/projects/${projectId}/web-visual-baselines`, form)
  },
  updateBaseline: (
    id: number,
    body: { threshold: number; pixel_threshold: number; ignore_regions: Array<Record<string, unknown>> },
  ) => http.patch<unknown, WebVisualBaselineItem>(`/web-visual-baselines/${id}`, body),
  deleteBaseline: (id: number) => http.delete<unknown, void>(`/web-visual-baselines/${id}`),
}

// ─── P3.B 测试数据集 ───────────────────────────────────────
export type DatasetFormat = 'csv' | 'json'
export type DatasetValidationPolicy = 'soft' | 'hard'
export type DatasetStorageMode = 'database' | 'minio'

export interface DatasetListItem {
  id: number
  name: string
  description: string | null
  project_id: number
  format: DatasetFormat
  storage_mode?: DatasetStorageMode
  row_count: number
  schema_field_count: number
  validation_policy: DatasetValidationPolicy
  creator_id: number
  created_at: string
  updated_at: string
}

export interface DatasetDetail {
  id: number
  name: string
  description: string | null
  project_id: number
  format: DatasetFormat
  storage_mode?: DatasetStorageMode
  row_count: number
  rows: Record<string, unknown>[]
  schema_fields: DatasetSchemaField[]
  validation_policy: DatasetValidationPolicy
  creator_id: number
  created_at: string
  updated_at: string
}

export type DatasetSchemaFieldType = 'string' | 'number' | 'integer' | 'boolean' | 'object' | 'array'

export interface DatasetSchemaField {
  name: string
  type?: DatasetSchemaFieldType
  required?: boolean
  default?: unknown
}

export interface DatasetValidationIssue {
  row_index: number
  field: string
  message: string
}

export interface DatasetValidationResult {
  valid: boolean
  row_count: number
  normalized_rows: Record<string, unknown>[]
  issues: DatasetValidationIssue[]
  validation_policy?: DatasetValidationPolicy | null
  can_upload?: boolean | null
}

export interface DatasetVersionItem {
  id: number
  dataset_id: number
  version: number
  format: DatasetFormat
  storage_mode?: DatasetStorageMode
  row_count: number
  schema_field_count: number
  validation_policy: DatasetValidationPolicy
  change_type: string
  created_by?: number | null
  created_at: string
}

export interface DatasetImpactItem {
  id: number
  name: string
  reason: string
}

export interface DatasetImpact {
  dataset_id: number
  cases: DatasetImpactItem[]
  suites: DatasetImpactItem[]
  plans: DatasetImpactItem[]
  total_count: number
}

export interface DatasetAIGenerateResult {
  project_id: number
  dataset_id?: number | null
  rows: Record<string, unknown>[]
  schema_fields: DatasetSchemaField[]
  warnings: string[]
}

export const datasetApi = {
  list: (projectId: number) =>
    http.get<unknown, DatasetListItem[]>(`/projects/${projectId}/datasets`),
  get: (id: number) => http.get<unknown, DatasetDetail>(`/datasets/${id}`),
  create: (body: { name: string; project_id: number; description?: string; format?: DatasetFormat; storage_mode?: DatasetStorageMode; rows?: Record<string, unknown>[]; schema_fields?: DatasetSchemaField[]; validation_policy?: DatasetValidationPolicy }) =>
    http.post<unknown, DatasetDetail>('/datasets', body),
  update: (id: number, body: { name?: string; description?: string; storage_mode?: DatasetStorageMode; rows?: Record<string, unknown>[]; schema_fields?: DatasetSchemaField[]; validation_policy?: DatasetValidationPolicy }) =>
    http.patch<unknown, DatasetDetail>(`/datasets/${id}`, body),
  delete: (id: number) => http.delete<unknown, void>(`/datasets/${id}`),
  getImpact: (id: number) => http.get<unknown, DatasetImpact>(`/datasets/${id}/impact`),
  listVersions: (id: number) => http.get<unknown, DatasetVersionItem[]>(`/datasets/${id}/versions`),
  rollback: (id: number, version: number) =>
    http.post<unknown, DatasetDetail>(`/datasets/${id}/rollback/${version}`),
  upload: (id: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, DatasetDetail>(`/datasets/${id}/upload`, form)
  },
  previewUpload: (id: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, DatasetValidationResult>(`/datasets/${id}/upload-preview`, form)
  },
  validate: (body: { schema_fields: DatasetSchemaField[]; rows: Record<string, unknown>[]; preview_limit?: number }) =>
    http.post<unknown, DatasetValidationResult>('/datasets/validate', body),
  aiGenerate: (body: {
    project_id: number
    dataset_id?: number | null
    requirement?: string
    row_count?: number
    schema_fields?: DatasetSchemaField[]
  }) => http.post<unknown, DatasetAIGenerateResult>('/datasets/ai-generate', body, { timeout: 120_000 }),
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

export const requirementsApi = {
  list: (params?: {
    project_id?: number
    status?: RequirementStatusType
    keyword?: string
    page?: number
    page_size?: number
  }) => http.get<unknown, RequirementListResult>('/requirements', { params }),
  parse: (body: { project_id: number; text: string }) =>
    http.post<unknown, RequirementParseResult>('/requirements/parse', body),
  create: (body: RequirementCreatePayload) =>
    http.post<unknown, RequirementDetailItem>('/requirements', body),
  get: (id: number) => http.get<unknown, RequirementDetailItem>(`/requirements/${id}`),
  update: (id: number, body: RequirementUpdatePayload) =>
    http.patch<unknown, RequirementDetailItem>(`/requirements/${id}`, body),
  delete: (id: number) => http.delete<unknown, { deleted: boolean; id: number }>(`/requirements/${id}`),
  linkCase: (id: number, body: RequirementCaseLinkPayload) =>
    http.post<unknown, RequirementCaseLinkItem>(`/requirements/${id}/case-links`, body),
  unlinkCase: (id: number, linkId: number) =>
    http.delete<unknown, { deleted: boolean; id: number }>(`/requirements/${id}/case-links/${linkId}`),
  impact: (id: number) => http.get<unknown, RequirementImpactItem>(`/requirements/${id}/impact`),
}

export const knowledgeApi = {
  list: (params?: {
    project_id?: number
    keyword?: string
    source_type?: KnowledgeSourceType
    status?: KnowledgeStatusType
    page?: number
    page_size?: number
  }) => http.get<unknown, KnowledgeListResult>('/knowledge', { params }),
  get: (id: number) => http.get<unknown, KnowledgeDetailItem>(`/knowledge/${id}`),
  create: (body: KnowledgeSavePayload) => http.post<unknown, KnowledgeDetailItem>('/knowledge', body),
  update: (id: number, body: KnowledgeUpdatePayload) => http.patch<unknown, KnowledgeDetailItem>(`/knowledge/${id}`, body),
  delete: (id: number) => http.delete<unknown, { deleted: boolean; id: number }>(`/knowledge/${id}`),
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
