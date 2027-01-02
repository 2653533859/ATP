import http from './http'
import type {
  CasePriority,
  CaseLevel,
  CaseType,
} from '@/types/api'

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
