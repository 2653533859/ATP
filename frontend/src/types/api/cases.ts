import type {
  AutomationStatus,
  CaseLevel,
  CasePriority,
  CaseStatus,
  CaseType,
  ReviewStatus,
  ScriptStatus,
} from './common'

export interface CaseStepItem {
  id?: number
  step_no?: number
  action: string
  test_data?: string | null
  expected_result?: string | null
  is_key_step?: boolean
  remarks?: string | null
  created_at?: string
  updated_at?: string
}

export interface CaseFlakyStats {
  is_flaky: boolean
  total_runs: number
  passed_runs: number
  failed_runs: number
  error_runs: number
  failure_rate: number
  window_size: number
}

export interface CaseSummaryItem {
  id: number
  name: string
  description?: string | null
  case_code: string
  summary: string
  case_type: CaseType
  status: CaseStatus
  priority: CasePriority
  case_level: CaseLevel
  review_status: ReviewStatus
  automation_status: AutomationStatus
  tags: string[]
  module_id: number
  project_id?: number | null
  creator_id: number
  owner_id?: number | null
  is_ready_for_execution: boolean
  ai_generated?: boolean
  script_status?: ScriptStatus
  dataset_id?: number | null
  dataset_version?: number | null
  flaky_stats?: CaseFlakyStats
  step_count?: number
  is_scenario?: boolean
  case_mode?: 'single' | 'scenario'
  created_at: string
  updated_at: string
}

export interface CaseDetailItem extends CaseSummaryItem {
  preconditions: string[]
  postconditions: string[]
  submitted_at?: string | null
  reviewed_at?: string | null
  reviewed_by?: number | null
  review_comment?: string | null
  steps: CaseStepItem[]
  config: Record<string, unknown>
}

export interface CaseSnapshotItem {
  id: number
  case_id: number
  version: number
  name: string
  description?: string | null
  tags: string[]
  config: Record<string, unknown>
  snapshot_data: Record<string, unknown>
  updated_by: number
  updated_by_name: string
  created_at: string
}

export interface CaseReviewQueueItem {
  id: number
  project_id: number
  project_name: string
  module_id: number
  module_name: string
  name: string
  case_code: string
  summary: string
  case_type: string
  priority: string
  case_level: string
  review_status: ReviewStatus
  automation_status: AutomationStatus
  creator_id: number
  owner_id?: number | null
  submitted_at?: string | null
  reviewed_at?: string | null
  reviewed_by?: number | null
  reviewer_name?: string | null
  review_comment?: string | null
  step_count: number
  snapshot_count: number
  latest_snapshot_version?: number | null
  created_at: string
  updated_at: string
}

export interface CaseReviewQueueResult {
  items: CaseReviewQueueItem[]
  total: number
  page: number
  page_size: number
  counts: { all: number; pending: number; approved: number; rejected: number }
}

export interface CaseReviewBatchResult {
  requested: number
  processed: number
  processed_ids: number[]
  skipped_ids: number[]
}

export interface CaseReviewHistoryItem {
  id: number
  case_id: number
  action: string
  status: string
  comment?: string | null
  reviewer_id?: number | null
  reviewer_name: string
  source: string
  snapshot_version?: number | null
  created_at: string
}

export interface ScriptUploadResponse {
  script_path: string
  size: number
}

export interface ApiRequestFileUploadResponse {
  object_name: string
  filename: string
  content_type: string
  size: number
}

export type WebRecordingStatus = 'starting' | 'recording' | 'stopping' | 'stopped' | 'error'
export type WebRecordingSource = 'workbench' | 'case_drawer' | 'resume' | 'assets'

export interface WebRecordingStep {
  action: string
  name: string
  params: Record<string, unknown>
}

export interface WebRecordingArtifact {
  kind: 'trace' | 'har' | 'report' | string
  filename: string
  content_type: string
  size: number
  object_name?: string | null
  url: string
}

export interface WebRecordingItem {
  id: string
  status: WebRecordingStatus
  start_url: string
  current_url?: string
  browser?: 'chromium' | 'firefox' | 'webkit'
  project_id?: number | null
  steps: WebRecordingStep[]
  asset_ids?: number[]
  console_messages?: Array<{ type: string; text: string }>
  page_errors?: Array<{ message: string }>
  network_events?: Array<Record<string, unknown>>
  failed_requests?: Array<Record<string, unknown>>
  error_responses?: Array<Record<string, unknown>>
  artifacts?: Record<string, WebRecordingArtifact>
  artifact_error?: string | null
  error?: string | null
  replayed_step_count?: number
  is_resuming?: boolean
  auto_assert?: boolean
  source?: WebRecordingSource
  recording_record_id?: number | null
  page_title?: string
  dom_summary?: string
  recorder_mode?: string
  saved_storage_state?: string | null
}

export interface WebAssertionSuggestionItem {
  action: 'assert_text' | 'assert_visible'
  name: string
  params: Record<string, unknown>
  reason: string
}

export interface AIWebAssertionSuggestPayload {
  project_id?: number | null
  start_url?: string
  current_url?: string
  page_title?: string
  dom_summary?: string
  steps: Array<{
    action: string
    name: string
    params: Record<string, unknown>
  }>
}

export interface AIWebAssertionSuggestResult {
  assertions: WebAssertionSuggestionItem[]
  source: 'llm' | 'heuristic'
}

export interface WebRecordingStartPayload {
  trial_only?: boolean
  start_url: string
  project_id: number
  browser?: 'chromium' | 'firefox' | 'webkit'
  viewport_width?: number
  viewport_height?: number
  replay_steps?: Array<Record<string, unknown>>
  auto_assert?: boolean
  source?: WebRecordingSource
  use_storage_state?: string
  save_storage_state?: string
}

export interface WebRecordingWorkerStatus {
  worker_id: string
  active_sessions: number
  capacity: number
  available: boolean
  updated_at?: number | null
}

export type RecordingKind = 'web' | 'android'
export type RecordingStatus = 'draft' | 'saved' | 'stopped' | 'error'
export type RecordingSource = 'workbench' | 'case_drawer' | 'resume' | 'assets' | 'mirror' | 'visual_editor' | 'exploration'

export interface RecordingArtifactItem {
  kind: 'trace' | 'har' | 'report' | string
  filename: string
  content_type: string
  size: number
  object_name?: string | null
  url?: string | null
}

export interface RecordingRecordItem {
  id: number
  project_id: number
  owner_id?: number | null
  kind: RecordingKind
  source: RecordingSource | string
  session_id?: string | null
  title: string
  target_url?: string | null
  browser?: string | null
  device_id?: number | null
  device_serial?: string | null
  case_id?: number | null
  status: RecordingStatus
  steps: WebRecordingStep[]
  steps_count: number
  assertion_count: number
  asset_ids: number[]
  artifacts: Record<string, RecordingArtifactItem>
  summary: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface RecordingRecordCreatePayload {
  project_id: number
  kind: RecordingKind
  source?: RecordingSource
  session_id?: string | null
  title?: string | null
  target_url?: string | null
  browser?: string | null
  device_id?: number | null
  device_serial?: string | null
  case_id?: number | null
  status?: RecordingStatus
  steps: Array<Record<string, unknown>>
  asset_ids?: number[]
  summary?: Record<string, unknown>
}

export interface RecordingRecordUpdatePayload {
  title?: string | null
  status?: RecordingStatus
  case_id?: number | null
  device_id?: number | null
  device_serial?: string | null
  steps?: Array<Record<string, unknown>>
  summary?: Record<string, unknown>
}

export interface WebRecordingWorkersResponse {
  mode: string
  ready: boolean
  local_available?: boolean
  local_reason?: string | null
  remote_ready?: boolean
  workers: WebRecordingWorkerStatus[]
  registered_count: number
  available_count: number
}

export interface CaseRunStartResponse {
  id: number
}

export interface CaseQueryParams {
  project_id?: number
  module_id?: number
  case_type?: CaseType
  priority?: CasePriority
  status?: CaseStatus
  review_status?: ReviewStatus
  automation_status?: AutomationStatus
  owner_id?: number
  tag?: string
  tags?: string[]
  tag_match?: 'any' | 'all'
  keyword?: string
  case_mode?: 'single' | 'scenario'
}

export interface CaseSavePayload {
  expected_updated_at?: string
  expected_config?: Record<string, unknown>
  preserve_script_files?: boolean
  name: string
  description?: string
  summary?: string
  case_type?: CaseType
  module_id?: number
  tags?: string[]
  preconditions?: string[]
  postconditions?: string[]
  priority?: CasePriority
  case_level?: CaseLevel
  owner_id?: number | null
  automation_status?: AutomationStatus
  steps?: CaseStepItem[]
  config?: Record<string, unknown>
  dataset_id?: number | null
  dataset_version?: number | null
  auto_approve?: boolean
}

export interface CaseImportConflict {
  index: number
  module_id: number
  name: string
  reason: string
}

export interface CaseImportPreview {
  total: number
  valid_count: number
  invalid_count: number
  conflicts: CaseImportConflict[]
  errors: string[]
}

export interface CaseImportResult {
  imported: number
  skipped_count: number
  case_ids: number[]
  conflicts: CaseImportConflict[]
}
