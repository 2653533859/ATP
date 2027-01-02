import type {
  PlanRunStatus,
  PlanStatus,
  ScheduleType,
  SuiteExecutionMode,
  SuiteFailStrategy,
  SuiteRunStatus,
  SuiteStatus,
  TriggerType,
} from './common'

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
