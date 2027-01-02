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

export type ScopeType = 'global' | 'project'
