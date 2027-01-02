import type { CasePriority, ProjectRoleType, ProjectStatus } from './common'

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

export type MockRuleLogItem = Record<string, unknown>
