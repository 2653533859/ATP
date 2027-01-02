import http from './http'
import type {
  ProjectTemplate,
  ProjectExportPayload,
  ProjectImportPreview,
  ProjectItem,
  ModuleTreeItem,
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
  MockRuleLogItem,
} from '@/types/api'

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
  getModules: (projectId: number, moduleType?: import('@/types/api').ModuleDomainType) =>
    http.get<unknown, ModuleTreeItem[]>(
      `/projects/${projectId}/modules`,
      moduleType ? { params: { module_type: moduleType } } : undefined,
    ),
}

export const moduleApi = {
  create: (data: {
    name: string
    module_code?: string
    module_type?: import('@/types/api').ModuleDomainType
    project_id: number
    parent_id?: number | null
    sort_order?: number
  }) => http.post('/modules', data),
  update: (
    id: number,
    data: {
      name?: string
      module_code?: string
      module_type?: import('@/types/api').ModuleDomainType
      parent_id?: number | null
      sort_order?: number
    },
  ) => http.patch(`/modules/${id}`, data),
  reorder: (
    projectId: number,
    items: Array<{ id: number; parent_id: number | null; sort_order: number }>,
    moduleType?: import('@/types/api').ModuleDomainType,
  ) =>
    http.put<unknown, ModuleTreeItem[]>(
      `/projects/${projectId}/modules/reorder`,
      moduleType ? { items, module_type: moduleType } : { items },
    ),
  delete: (id: number) => http.delete(`/modules/${id}`),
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
