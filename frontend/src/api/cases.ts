import http from './http'
import type { WorkflowDebugSnapshot } from './devices'
import type {
  ReviewStatus,
  CaseSummaryItem,
  CaseDetailItem,
  CaseSnapshotItem,
  CaseReviewQueueResult,
  CaseReviewBatchResult,
  CaseReviewHistoryItem,
  ScriptUploadResponse,
  ApiRequestFileUploadResponse,
  AIWebAssertionSuggestPayload,
  AIWebAssertionSuggestResult,
  CaseRunStartResponse,
  CaseQueryParams,
  CaseSavePayload,
  CaseImportPreview,
  CaseImportResult,
} from '@/types/api'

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
    http.get<unknown, CaseSummaryItem[]>('/cases', { params, paramsSerializer: { indexes: null } }),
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
  batchCopy: (caseIds: number[]) =>
    http.post<unknown, { requested: number; processed: number; skipped_ids: number[] }>(
      '/cases/batch/copy', { case_ids: caseIds },
    ),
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
  recordRun: (id: number, data: { status: string; duration_ms: number; version?: number }) =>
    http.post<unknown, ApiScenarioRecord>(`/api-scenarios/${id}/record-run`, data),
  delete: (id: number, version?: number) =>
    http.delete<unknown, void>(`/api-scenarios/${id}`, { params: { version } }),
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
