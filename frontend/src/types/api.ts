// Shared API request/response types. Re-exported by `src/api/index.ts`.

export type ProjectRoleType = 'owner' | 'editor' | 'viewer'

export type CasePriority = 'P0' | 'P1' | 'P2' | 'P3'
export type CaseLevel = 'smoke' | 'core' | 'regression' | 'extended'
export type ReviewStatus = 'pending' | 'approved' | 'rejected'
export type AutomationStatus = 'manual' | 'semi_auto' | 'auto'
export type CaseStatus = 'draft' | 'active' | 'deprecated'
export type ScriptStatus = 'generated' | 'missing' | 'not_applicable'
export type CaseType = 'api' | 'graphql' | 'websocket' | 'grpc' | 'web' | 'android' | 'ios'
export type SuiteStatus = 'active' | 'archived'
export type SuiteRunStatus = 'pending' | 'running' | 'passed' | 'failed' | 'error' | 'cancelled'
export type SuiteExecutionMode = 'sequential' | 'parallel'
export type SuiteFailStrategy = 'fast-fail' | 'continue' | 'require-minimum-pass-rate'
export type PlanStatus = 'draft' | 'active' | 'archived'
export type ScheduleType = 'manual' | 'cron' | 'webhook'
export type TriggerType = 'manual' | 'cron' | 'webhook'
export type PlanRunStatus = 'pending' | 'running' | 'passed' | 'failed' | 'error' | 'cancelled'
export type ProjectStatus = 'active' | 'archived'
export type ProjectTemplate = 'blank' | 'api' | 'web' | 'android' | 'full'

export interface ProjectExportPayload {
  format_version: '1'
  exported_at: string
  project: {
    name: string
    project_code?: string | null
    description?: string | null
    run_retention_days_override?: number | null
    ai_model?: {
      name: string
      provider: string
      model_name: string
      supports_vision: boolean
    } | null
  }
  modules: Array<{
    id: number
    name: string
    module_code?: string | null
    parent_id?: number | null
    sort_order: number
  }>
  environments: Array<{
    name: string
    description?: string | null
    variables: Array<{ key: string; value?: string | null; is_secret: boolean; redacted: boolean }>
  }>
  datasets: Array<{
    name: string
    description?: string | null
    format: 'csv' | 'json'
    rows: Array<Record<string, unknown>>
    schema_fields: Array<Record<string, unknown>>
    validation_policy: 'soft' | 'hard'
  }>
  warnings: string[]
}

export interface ProjectImportPreview {
  valid: boolean
  conflicts: string[]
  warnings: string[]
  project_name: string
  project_code?: string | null
  summary: Record<string, number>
}

export interface ProjectItem {
  id: number
  name: string
  project_code?: string | null
  description?: string | null
  ai_llm_config_id?: number | null
  owner_id: number
  status: ProjectStatus
  current_user_role?: ProjectRoleType | null
  created_at: string
  updated_at: string
}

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

export type ModuleDomainType = 'api' | 'web' | 'app' | 'general'

export interface ModuleTreeItem {
  id: number
  name: string
  module_code?: string | null
  module_type?: ModuleDomainType
  project_id: number
  parent_id?: number | null
  sort_order: number
  created_at: string
  children: ModuleTreeItem[]
}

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

export type RequirementStatusType = 'draft' | 'active' | 'archived'
export type RequirementRelationType = 'covers' | 'validates'
export type CriterionStatusType = 'draft' | 'approved'

export interface AcceptanceCriterionItem {
  id: string
  text: string
  priority: CasePriority
  status: CriterionStatusType
}

export interface RequirementCaseLinkItem {
  id: number
  requirement_id: number
  case_id: number
  case_name: string
  case_code: string
  case_type: string
  case_status: string
  review_status: string
  module_id: number
  module_name: string
  relation_type: RequirementRelationType
  criterion_ids: string[]
  note?: string | null
  created_by?: number | null
  created_at: string
}

export interface RequirementListItem {
  id: number
  project_id: number
  requirement_code?: string | null
  title: string
  description?: string | null
  status: RequirementStatusType
  priority: CasePriority
  acceptance_criteria: AcceptanceCriterionItem[]
  source: string
  source_ref?: string | null
  version: number
  creator_id: number
  owner_id?: number | null
  linked_case_count: number
  covered_criterion_count: number
  coverage_rate: number
  created_at: string
  updated_at: string
}

export interface RequirementDetailItem extends RequirementListItem {
  links: RequirementCaseLinkItem[]
}

export interface RequirementListResult {
  items: RequirementListItem[]
  total: number
  page: number
  page_size: number
}

export interface RequirementImpactCandidateItem {
  case_id: number
  case_name: string
  case_code: string
  case_type: string
  module_id: number
  module_name: string
  match_terms: string[]
}

export interface RequirementImpactItem {
  requirement_id: number
  requirement_version: number
  criteria_total: number
  criteria_covered: number
  coverage_rate: number
  linked_case_count: number
  impact_level: 'high' | 'medium' | 'low'
  uncovered_criteria: AcceptanceCriterionItem[]
  candidate_cases: RequirementImpactCandidateItem[]
}

export interface RequirementParseResult {
  title: string
  description: string
  acceptance_criteria: AcceptanceCriterionItem[]
  keywords: string[]
  warnings: string[]
}

export interface RequirementCreatePayload {
  project_id: number
  title: string
  description?: string | null
  status?: RequirementStatusType
  priority?: CasePriority
  acceptance_criteria?: Array<Partial<AcceptanceCriterionItem> & { text: string }>
  source?: string
  source_ref?: string | null
  owner_id?: number | null
}

export interface RequirementUpdatePayload {
  title?: string
  description?: string | null
  status?: RequirementStatusType
  priority?: CasePriority
  acceptance_criteria?: Array<Partial<AcceptanceCriterionItem> & { text: string }>
  source?: string
  source_ref?: string | null
  owner_id?: number | null
}

export interface RequirementCaseLinkPayload {
  case_id: number
  relation_type?: RequirementRelationType
  criterion_ids?: string[]
  note?: string | null
}

export type KnowledgeSourceType = 'standard' | 'defect' | 'solution' | 'runbook' | 'experience' | 'requirement' | 'execution'
export type KnowledgeStatusType = 'draft' | 'published' | 'archived'

export interface KnowledgeSearchItem {
  key: string
  document_id?: number | null
  source_type: KnowledgeSourceType
  title: string
  excerpt: string
  project_id?: number | null
  project_name?: string | null
  source_ref?: string | null
  tags: string[]
  status: string
  match_terms: string[]
  match_score: number
  target_path?: string | null
  is_global: boolean
  is_editable: boolean
  updated_at: string
}

export interface KnowledgeDetailItem extends KnowledgeSearchItem {
  summary?: string | null
  content: string
  version: number
  author_id?: number | null
  created_at: string
}

export interface KnowledgeListResult {
  items: KnowledgeSearchItem[]
  total: number
  page: number
  page_size: number
  source_counts: Record<string, number>
}

export interface KnowledgeSavePayload {
  project_id?: number | null
  source_type: KnowledgeSourceType
  title: string
  summary?: string | null
  content: string
  source_ref?: string | null
  tags?: string[]
  status?: KnowledgeStatusType
}

export interface KnowledgeUpdatePayload {
  source_type?: KnowledgeSourceType
  title?: string
  summary?: string | null
  content?: string
  source_ref?: string | null
  tags?: string[]
  status?: KnowledgeStatusType
}

export interface SuiteCaseRef {
  case_id: number
  sort: number
}

export interface SuiteConfig {
  execution_mode?: SuiteExecutionMode
  max_workers?: number
  fail_strategy?: SuiteFailStrategy
  min_pass_rate?: number
  [key: string]: unknown
}

export interface SuiteItem {
  id: number
  name: string
  description?: string | null
  project_id: number
  status: SuiteStatus
  creator_id: number
  case_ids: SuiteCaseRef[]
  parameterization?: Record<string, unknown> | null
  config: SuiteConfig
  created_at: string
  updated_at: string
}

export interface SuiteSavePayload {
  command_id?: string
  name: string
  description?: string | null
  project_id?: number
  case_ids: SuiteCaseRef[]
  parameterization?: Record<string, unknown> | null
  config?: SuiteConfig
}

export interface SuiteRunCaseItem {
  case_id: number
  case_name?: string
  run_id?: number | null
  status: SuiteRunStatus | string
  error?: string
  flaky?: boolean
  flaky_failure_rate?: number
}

export interface SuiteRunSummary {
  total?: number
  passed?: number
  failed?: number
  error?: number
  skipped?: number
  [key: string]: unknown
}

export interface SuiteRunItem {
  id: number
  suite_id: number
  triggered_by: number
  trace_id?: string | null
  status: SuiteRunStatus
  environment?: string | null
  duration_ms?: number | null
  error_message?: string | null
  result_summary: SuiteRunSummary
  case_run_ids: SuiteRunCaseItem[]
  created_at: string
}

export interface SuiteRunListPage {
  items: SuiteRunItem[]
  total: number
  page: number
  page_size: number
}

export interface PlanSuiteRef {
  suite_id: number
  sort: number
}

export interface PlanConfig {
  execution_mode?: SuiteExecutionMode
  max_workers?: number
  fail_strategy?: SuiteFailStrategy
  min_pass_rate?: number
  [key: string]: unknown
}

export interface PlanItem {
  id: number
  name: string
  description?: string | null
  project_id: number
  status: PlanStatus
  creator_id: number
  suite_ids: PlanSuiteRef[]
  schedule_type: ScheduleType
  cron_expression?: string | null
  webhook_secret?: string | null
  is_enabled: boolean
  auto_create_bugs: boolean
  env_id?: number | null
  config?: PlanConfig
  last_run_at?: string | null
  next_run_at?: string | null
  created_at: string
  updated_at: string
}

export interface PlanSavePayload {
  name: string
  description?: string | null
  project_id?: number
  suite_ids: PlanSuiteRef[]
  schedule_type: ScheduleType
  cron_expression?: string | null
  is_enabled: boolean
  auto_create_bugs?: boolean
  env_id?: number | null
  config?: PlanConfig
}

export interface PlanRunAutoBugItem {
  case_id: number
  bug_id: string
  bug_url?: string
  duplicate?: boolean
  attachment_uploaded?: boolean
}

export interface PlanRunSummary {
  total?: number
  passed?: number
  failed?: number
  error?: number
  auto_bugs?: PlanRunAutoBugItem[]
  auto_bugs_error?: string
  [key: string]: unknown
}

export interface PlanRunItem {
  id: number
  plan_id: number
  triggered_by?: number | null
  trace_id?: string | null
  trigger_type: TriggerType
  status: PlanRunStatus
  duration_ms?: number | null
  error_message?: string | null
  suite_run_ids: Array<Record<string, unknown>>
  result_summary: PlanRunSummary
  created_at: string
}

export interface StatisticsExecutorTopItem {
  user_id: number | null
  username: string
  run_count: number
}

export interface StatisticsTriggerTypeStatItem {
  trigger_type: TriggerType
  count: number
}

export interface StatisticsAggregateTrendItem {
  date: string
  total: number
  passed: number
  rate: number
}

export interface StatisticsCaseTypeDistributionItem {
  case_type: string
  total: number
  passed: number
  failed: number
  error: number
  pass_rate: number
}

export interface ReportTrendItem {
  date: string
  total: number
  passed: number
  failed: number
  error: number
  pass_rate: number
  avg_duration_ms?: number | null
}

export interface ReportCaseTypeItem {
  case_type: string
  total_runs: number
  passed_runs: number
  failed_runs: number
  error_runs: number
  pass_rate: number
}

export interface ReportRunItem {
  id: number
  project_id: number
  case_id: number
  case_name: string
  case_type: string
  status: string
  duration_ms?: number | null
  error_message?: string | null
  created_at: string
}

export interface ReportOverviewItem {
  project_id?: number | null
  days: number
  total_cases: number
  executed_cases: number
  coverage_rate: number
  total_runs: number
  passed_runs: number
  failed_runs: number
  error_runs: number
  pass_rate: number
  avg_duration_ms?: number | null
  open_defects: number
  defect_health_rate: number
  quality_score: number
  trend: ReportTrendItem[]
  case_type_stats: ReportCaseTypeItem[]
  recent_runs: ReportRunItem[]
}

export interface ReportRunSnapshot {
  id: number
  project_id: number
  case_id: number
  case_name: string
  case_type: string
  status: string
  duration_ms?: number | null
  total_steps: number
  passed_steps: number
  failed_steps: number
  error_steps: number
  error_message?: string | null
  created_at: string
}

export interface ReportCompareMetric {
  key: string
  label: string
  baseline: number
  current: number
  delta: number
  unit?: string | null
}

export interface ReportCompareStepSide {
  id?: number | null
  step_index: number
  step_name: string
  status: string
  duration_ms?: number | null
  error_message?: string | null
}

export interface ReportCompareStepRow {
  step_order: number
  step_name: string
  change: 'regressed' | 'fixed' | 'still_failing' | 'status_changed' | 'unchanged' | 'added' | 'removed' | string
  name_changed: boolean
  duration_delta_ms?: number | null
  base?: ReportCompareStepSide | null
  current?: ReportCompareStepSide | null
}

export interface ReportCompareStepSummary {
  regressed: number
  fixed: number
  still_failing: number
  status_changed?: number
  unchanged: number
  added: number
  removed: number
}

export interface ReportCompareItem {
  project_id: number
  baseline: ReportRunSnapshot
  current: ReportRunSnapshot
  metrics: ReportCompareMetric[]
  has_regression: boolean
  step_summary?: ReportCompareStepSummary
  step_diffs?: ReportCompareStepRow[]
}

export interface RunRetentionPreview {
  cutoff: string
  retention_days: number
  plan_runs: number
  suite_runs: number
  test_runs: number
  mobile_runs: number
  performance_runs: number
  estimated_objects: number
  estimated_objects_sampled: boolean
}

export interface RunRetentionExecuteResult {
  cutoff: string
  retention_days: number
  plan_runs: number
  suite_runs: number
  test_runs: number
  mobile_runs: number
  performance_runs: number
  deleted_objects: number
  projects: RunRetentionProjectCleanup[]
}

export interface RunRetentionProjectCleanup {
  project_id: number
  project_name: string
  retention_days: number
  plan_runs: number
  suite_runs: number
  test_runs: number
  mobile_runs: number
  performance_runs: number
  deleted_objects: number
}

export interface RunRetentionPerProjectPreview {
  global: Omit<RunRetentionPreview, 'cutoff'>
  projects: Array<{
    project_id: number
    project_name: string
    retention_days: number
    plan_runs: number
    suite_runs: number
    test_runs: number
    mobile_runs: number
    performance_runs: number
    estimated_objects: number
    estimated_objects_sampled: boolean
    note?: string
  }>
}

export interface MockRuleItem {
  id: number
  name: string
  project_id: number
  method: string
  path: string
  status_code: number
  response_headers: Record<string, string>
  response_body: string | null
  match_conditions: Record<string, Record<string, unknown>>
  delay_ms: number
  is_enabled: boolean
  render_template: boolean
  record_requests: boolean
  version: number
  recorded_samples: Array<Record<string, unknown>>
  creator_id: number
  created_at: string
  updated_at: string
}

export interface MockRuleSnapshotItem {
  id: number
  rule_id: number
  version: number
  snapshot_data: Record<string, unknown>
  note?: string | null
  changed_by: number
  created_at: string
}

export interface MockAIGeneratedRule {
  name: string
  method: string
  path: string
  status_code: number
  response_headers: Record<string, string>
  response_body: string | null
  match_conditions: Record<string, Record<string, unknown>>
  delay_ms: number
  is_enabled: boolean
  render_template: boolean
  record_requests: boolean
}

export interface MockAIGenerateResult {
  project_id: number
  rules: MockAIGeneratedRule[]
  warnings: string[]
}

export type BugTrackerType = 'jira' | 'zentao' | 'github' | 'gitlab'

export interface BugTrackerItem {
  id: number
  name: string
  project_id: number
  tracker_type: BugTrackerType
  config: Record<string, unknown>
  field_mapping: Record<string, unknown>
  is_enabled: boolean
  created_at: string
  updated_at: string
}

export interface BugLinkInfo {
  bug_id: string
  bug_url: string
  title: string
  duplicate_of?: string | null
  attachment_uploaded?: boolean
  status?: string | null
  linked_manually?: boolean
}

export type DefectStatus = 'open' | 'in_progress' | 'resolved' | 'reopened' | 'closed'
export type DefectPriority = 'P0' | 'P1' | 'P2' | 'P3'
export type DefectSeverity = 'blocker' | 'critical' | 'major' | 'minor' | 'trivial'
export type DefectRunType = 'case' | 'suite' | 'plan' | 'android' | 'performance'

export interface DefectRunLinkItem {
  id: number
  run_type: DefectRunType
  run_id: number
  case_id?: number | null
  evidence: Record<string, unknown>
  linked_by?: number | null
  created_at: string
}

export type DefectExternalSyncState = 'linked' | 'synced' | 'error'

export interface DefectExternalLinkItem {
  id: number
  defect_id: number
  tracker_id: number
  tracker_name: string
  tracker_type: BugTrackerType
  external_key: string
  external_url?: string | null
  external_title?: string | null
  external_status?: string | null
  sync_state: DefectExternalSyncState
  last_synced_at?: string | null
  last_error?: string | null
  created_by?: number | null
  created_at: string
  updated_at: string
}

export interface DefectItem {
  id: number
  project_id: number
  case_id?: number | null
  title: string
  description?: string | null
  status: DefectStatus
  priority: DefectPriority
  severity: DefectSeverity
  fingerprint?: string | null
  resolution?: string | null
  labels: string[]
  occurrence_count: number
  last_seen_at?: string | null
  creator_id?: number | null
  assignee_id?: number | null
  created_at: string
  updated_at: string
  run_links: DefectRunLinkItem[]
  external_links: DefectExternalLinkItem[]
}

export interface DefectMutationResult {
  defect: DefectItem
  created: boolean
  duplicate_of?: number | null
}

// ---- Mobile Special Testing ----
export type TaskType = 'performance' | 'stability' | 'fluency'
export type SourceType = 'apk_only' | 'case' | 'suite' | 'monkey'
export type DeviceScopeType = 'single_device' | 'device_group' | 'manual_pick'
export type MobileRunStatus = 'pending' | 'running' | 'completed' | 'failed' | 'stopped'
export type MobileTriggerType = 'manual' | 'schedule' | 'webhook'
export type IncidentType = 'crash' | 'anr' | 'fatal_log' | 'watchdog'
export type ArtifactType = 'csv' | 'json' | 'screenshot' | 'raw_log' | 'trace' | 'replay'
export type ScopeType = 'global' | 'project'
export type NotificationChannel = 'email' | 'wechat' | 'dingtalk'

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

export type MockRuleLogItem = Record<string, unknown>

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

export type DashboardAlertMetric = 'pass_rate' | 'avg_duration_ms' | 'failure_count' | 'error_count' | 'total_runs'
export type DashboardAlertOperator = 'gt' | 'gte' | 'lt' | 'lte' | 'eq'

export interface DashboardAlertRuleItem {
  id: number
  name: string
  project_id: number
  metric: DashboardAlertMetric
  op: DashboardAlertOperator
  threshold: number
  window_minutes: number
  suppress_minutes: number
  notification_config_id?: number | null
  enabled: boolean
  created_at: string
  updated_at: string
}

export interface DashboardAlertRulePayload {
  name?: string
  project_id?: number
  metric?: DashboardAlertMetric
  op?: DashboardAlertOperator
  threshold?: number
  window_minutes?: number
  suppress_minutes?: number
  notification_config_id?: number | null
  enabled?: boolean
}

export interface DashboardAlertEventItem {
  id: number
  rule_id: number
  triggered_at: string
  actual_value: number
  snoozed_until?: string | null
  created_at: string
  updated_at: string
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

export interface RunStepItem {
  step_index: number
  name: string
  status: string
  duration_ms: number | null
  request_data: Record<string, unknown> | null
  response_data: Record<string, unknown> | null
  error_message: string | null
  screenshot_url: string | null
  id?: number  // iter3 反馈端点需要 step_id
  healing_suggestion?: string | null
  healing_status?: string | null
  healing_at?: string | null
  healing_cache_hit?: boolean  // 仅运行时由 WS healing_suggestion 消息附带，不持久化
  healing_feedback?: 'adopted' | 'rejected' | null
  healing_feedback_at?: string | null
}

export interface RunListItem {
  id: number
  case_id: number
  triggered_by?: number
  trace_id?: string | null
  status: string
  environment?: string | null
  duration_ms?: number | null
  error_message?: string | null
  result_summary: Record<string, unknown>
  iteration_index?: number | null
  parent_run_id?: number | null
  created_at: string
  case_name?: string | null
  case_code?: string | null
  case_type?: string | null
  project_id?: number | null
  project_name?: string | null
  case?: { name?: string | null; case_code?: string | null }
}

export interface RunDetailItem {
  id: number
  case_id: number
  trace_id?: string | null
  status: string
  environment?: string | null
  duration_ms?: number | null
  error_message?: string | null
  result_summary: Record<string, unknown>
  iteration_index?: number | null
  iteration_data?: Record<string, unknown> | null
  parent_run_id?: number | null
  created_at: string
  steps: RunStepItem[]
  case_name?: string
  case_code?: string | null
  case_type?: string | null
  project_id?: number
  project_name?: string | null
  case?: { name?: string; case_code?: string | null }
}

export type RunTriageCategory =
  | 'biz_bug'
  | 'env_issue'
  | 'script_bug'
  | 'data_issue'
  | 'false_positive'
  | 'unconfirmed'

export interface RunTriageIn {
  category: RunTriageCategory
  note?: string | null
}

export interface RunTriageInfo {
  category: RunTriageCategory
  note?: string | null
  triaged_by_id: number
  triaged_by_name: string
  triaged_at: string
}

export type WorkbenchTaskType = 'case' | 'suite' | 'plan' | 'android' | 'performance'
export type WorkbenchAction = 'retry' | 'stop'

export interface WorkbenchTodoItem {
  id: string
  kind: string
  priority: 'high' | 'medium' | 'low'
  project_id?: number | null
  project_name?: string | null
  title: string
  description?: string | null
  status: string
  created_at?: string | null
  due_at?: string | null
  path: string
  metadata: Record<string, unknown>
  is_snoozed?: boolean
  snooze_reason?: string | null
  snoozed_until?: string | null
}

export interface WorkbenchTodoSnoozeIn {
  duration_hours?: number
  reason?: string | null
}

export interface WorkbenchTodoSnoozeOut {
  todo_id: string
  user_id: number
  reason?: string | null
  snoozed_until?: string | null
  created_at: string
}

export interface WorkbenchTaskArchiveOut {
  processed: number
  archived: boolean
}

export interface WorkbenchTodoBatchFailure {
  todo_id: string
  detail: string
}

export interface WorkbenchTodoBatchOut {
  requested: number
  processed: number
  processed_ids: string[]
  failures: WorkbenchTodoBatchFailure[]
}

export interface WorkbenchTodoBatchDeleteOut {
  requested: number
  deleted: number
  deleted_ids: string[]
  failures: WorkbenchTodoBatchFailure[]
}
export interface WorkbenchTaskItem {
  id: string
  task_type: WorkbenchTaskType
  run_id: number
  source_id: number
  project_id?: number | null
  project_name?: string | null
  project_archived?: boolean
  name: string
  status: string
  created_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  duration_ms?: number | null
  error_message?: string | null
  detail_path: string
  can_retry: boolean
  can_stop: boolean
  metadata: Record<string, unknown>
  is_archived?: boolean
  archived_at?: string | null
}

export interface WorkbenchOverviewItem {
  generated_at: string
  project_id?: number | null
  counts: Record<string, number>
  todos: WorkbenchTodoItem[]
  tasks: WorkbenchTaskItem[]
  has_more_todos: boolean
  has_more_tasks: boolean
}

export interface WorkbenchTaskPage {
  generated_at: string
  project_id?: number | null
  status_filter?: string | null
  task_type?: string | null
  items: WorkbenchTaskItem[]
  total: number
  has_more: boolean
}

export interface WorkbenchTaskActionResult {
  action: WorkbenchAction
  task_type: WorkbenchTaskType
  run_id: number
  new_run_id?: number | null
  status: string
  message: string
  command_id: string
  replayed: boolean
}

export interface WorkbenchBatchActionResult {
  action: WorkbenchAction
  requested: number
  processed: number
  results: WorkbenchTaskActionResult[]
  failures: Array<{ task_type: WorkbenchTaskType; run_id: number; command_id?: string | null; detail: string }>
}

export interface FailureDiagnosisErrorSample {
  step_index?: number | null
  name?: string | null
  error_message?: string | null
  screenshot_url?: string | null
}

export interface FailureDiagnosisFact {
  id: string
  step_index?: number | null
  step_name: string
  category: string
  field_path?: string | null
  status_code?: number | null
  summary: string
}

export interface FailureDiagnosisCause {
  cause: string
  fact_ids: string[]
  confidence: number
}

export interface FailureDiagnosisResult {
  status: 'done' | 'skipped'
  source: 'llm' | 'rule' | 'rule_fallback'
  summary: string
  at: string
  failed_step_count: number
  screenshot_count: number
  facts?: FailureDiagnosisFact[]
  possible_causes?: FailureDiagnosisCause[]
  next_steps?: string[]
  repair_suggestions: Array<{
    step_index: number
    step_name: string
    suggestion_type: 'update_assertion' | 'update_request' | 'update_step' | 'investigate_environment'
    target: string
    suggested_change: string
    evidence: string
    confidence: number
  }>
  error_samples: FailureDiagnosisErrorSample[]
}
