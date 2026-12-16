import type { PerformanceScenario } from '@/utils/performanceScriptGenerator'

export type SelectOption<T = string | number> = {
  label: string
  value: T
  disabled?: boolean
  title?: string
}

export type PerformanceExecutorName = 'k6' | 'locust' | 'grpc' | 'jmeter'
export type PerformanceCreationMode = 'visual' | 'script'
export type TargetMetricSource = 'url' | 'env'

export interface TargetMetricQuery {
  name: string
  query: string
}

export interface TargetMetricsForm {
  enabled: boolean
  source: TargetMetricSource
  prometheus_url: string
  url_env: string
  timeout_seconds: number
  queries: TargetMetricQuery[]
}

export interface PerformanceTestForm {
  mode: PerformanceCreationMode
  executor: PerformanceExecutorName
  name: string
  description: string
  script_object_name: string
  dataset_id?: number
  defaultOptionsText: string
  scenario: PerformanceScenario
  targetMetrics: TargetMetricsForm
}

export interface PerformanceNodeForm {
  node_id: string
  name: string
  queue_name: string
  enabled: boolean
  executors: string[]
  max_vus?: number
  max_concurrency?: number
  egress_allowlist: string
}

export interface PerformanceRunForm {
  environment_id?: number
  performance_node_ids: number[]
  dispatch: 'celery' | 'ha' | 'kubernetes'
  shards: number
  circuit_breaker: boolean
  idempotency_key: string
  optionsText: string
}

export interface PerformanceScheduleForm {
  enabled: boolean
  cron_expression: string
  timezone: string
  environment_id?: number
  performance_node_id?: number
  optionsText: string
}

export interface PerformanceCapacityForm {
  max_error_rate_percent: number
  max_p95_ms?: number
  min_stable_runs: number
}

export interface PerformanceCompareRow {
  id: number
  status: string
  rps: string
  p95: string
  p99: string
  errorRate: string
  duration: string
  delta: string
  deltaClass: string
}

export interface PerformanceScriptItem {
  object_name: string
  filename: string
  size: number
  last_modified?: string | null
}
