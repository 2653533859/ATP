import http from './http'
import type {
  CaseType,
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
  DashboardAlertRuleItem,
  DashboardAlertRulePayload,
  DashboardAlertEventItem,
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

export const statisticsApi = {
  overview: (params?: { project_id?: number; days?: number; case_type?: CaseType }) =>
    http.get<unknown, { total_cases: number; pending_reviews: number; total_runs: number; pass_rate: number; recent_runs_7d: number }>(
      '/statistics/overview', { params },
    ),
  passRateTrend: (params?: { project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly' | 'monthly' }) =>
    http.get<unknown, Array<{ date: string; total: number; passed: number; rate: number }>>(
      '/statistics/pass-rate-trend', { params },
    ),
  durationTrend: (params?: { project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly' | 'monthly' }) =>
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
  planTrend: (params?: { project_id?: number; days?: number; aggregate?: 'daily' | 'weekly' | 'monthly' }) =>
    http.get<unknown, StatisticsAggregateTrendItem[]>('/statistics/plan-trend', { params }),
  suiteTrend: (params?: { project_id?: number; days?: number; aggregate?: 'daily' | 'weekly' | 'monthly' }) =>
    http.get<unknown, StatisticsAggregateTrendItem[]>('/statistics/suite-trend', { params }),
  moduleDefects: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, { project_id: number; module_id: number | null; module_name: string | null; total: number }[]>(
      '/statistics/module-defects', { params },
    ),
  caseTypeDistribution: (params?: { project_id?: number; days?: number }) =>
    http.get<unknown, StatisticsCaseTypeDistributionItem[]>('/statistics/case-type-distribution', { params }),
  exportCsv: (params: { chart: string; project_id?: number; days?: number; case_type?: string; aggregate?: 'daily' | 'weekly' | 'monthly'; top?: number }) =>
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
