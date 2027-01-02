import http from './http'
import { releaseTrial, retryTrialRelease } from './webTrialRelease'
import type {
  WebRecordingItem,
  WebRecordingStartPayload,
  RecordingKind,
  RecordingStatus,
  RecordingRecordItem,
  RecordingRecordCreatePayload,
  RecordingRecordUpdatePayload,
  WebRecordingWorkersResponse,
} from '@/types/api'

export const webRecordingApi = {
  workers: () => http.get<unknown, WebRecordingWorkersResponse>('/web-recordings/workers'),
  releaseTrial,
  start: async (data: WebRecordingStartPayload, options?: { recorderTarget?: 'auto' | 'local' | 'server' }) => {
    await retryTrialRelease()
    return http.post<unknown, WebRecordingItem>(
      '/web-recordings',
      data,
      {
        timeout: 65_000,
        ...(options?.recorderTarget ? { headers: { 'X-ATP-Web-Recorder-Target': options.recorderTarget } } : {}),
      },
    )
  },
  get: (id: string) => http.get<unknown, WebRecordingItem>(`/web-recordings/${id}`),
  screenshot: (id: string) => http.post<unknown, Blob>(`/web-recordings/${id}/screenshot`, undefined, { responseType: 'blob' }),
  interact: (id: string, action: string, params?: Record<string, unknown>) =>
    http.post<unknown, { ok: boolean; snapshot?: WebRecordingItem }>(
      `/web-recordings/${id}/interact`,
      { action, params: params || {} },
      action === 'trial_step' ? { timeout: 65_000 } : undefined,
    ),
  stop: (id: string) => http.post<unknown, WebRecordingItem>(`/web-recordings/${id}/stop`),
  delete: (id: string) => http.delete<unknown, void>(`/web-recordings/${id}`),
}

export const recordingRecordApi = {
  list: (params: { project_id: number; kind?: RecordingKind; status?: RecordingStatus; limit?: number }) =>
    http.get<unknown, RecordingRecordItem[]>('/recording-records', { params }),
  create: (data: RecordingRecordCreatePayload) =>
    http.post<unknown, RecordingRecordItem>('/recording-records', data),
  get: (recordId: number) =>
    http.get<unknown, RecordingRecordItem>(`/recording-records/${recordId}`),
  update: (recordId: number, data: RecordingRecordUpdatePayload) =>
    http.patch<unknown, RecordingRecordItem>(`/recording-records/${recordId}`, data),
  delete: (recordId: number) =>
    http.delete(`/recording-records/${recordId}`),
}

// ---- Reusable Web assets ----
export interface WebElementAssetItem {
  id: number
  project_id: number
  name: string
  page_url?: string | null
  locator: Record<string, unknown>
  fallback_locators: Array<Record<string, unknown>>
  description?: string | null
  version: number
  owner_id?: number | null
  last_failed_at?: string | null
  last_failure_reason?: string | null
  created_at: string
  updated_at: string
}

export interface WebLocatorRepairCandidate {
  locator: Record<string, unknown>
  confidence: number
  reason: string
}

export interface WebPageObjectItem {
  id: number
  project_id: number
  name: string
  url_pattern?: string | null
  description?: string | null
  element_refs: Array<Record<string, unknown>>
  actions: Array<Record<string, unknown>>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export interface WebStorageStateItem {
  name: string
  size: number
  updated_at?: string | null
  object_name: string
}

export const webAssetsApi = {
  listElements: (projectId: number) => http.get<unknown, WebElementAssetItem[]>(`/projects/${projectId}/web-elements`),
  createElement: (projectId: number, body: { name: string; page_url?: string | null; locator: Record<string, unknown>; fallback_locators?: Array<Record<string, unknown>>; description?: string | null }) =>
    http.post<unknown, WebElementAssetItem>(`/projects/${projectId}/web-elements`, body),
  updateElement: (id: number, body: Record<string, unknown>) => http.patch<unknown, WebElementAssetItem>(`/web-elements/${id}`, body),
  previewElementRepair: (id: number, observed_locators: Array<Record<string, unknown>> = []) =>
    http.post<unknown, { element_id: number; candidates: WebLocatorRepairCandidate[] }>(`/web-elements/${id}/repair-preview`, { observed_locators }),
  deleteElement: (id: number) => http.delete<unknown, void>(`/web-elements/${id}`),
  listPageObjects: (projectId: number) => http.get<unknown, WebPageObjectItem[]>(`/projects/${projectId}/web-page-objects`),
  createPageObject: (projectId: number, body: { name: string; url_pattern?: string | null; description?: string | null; element_refs?: Array<Record<string, unknown>>; actions?: Array<Record<string, unknown>> }) =>
    http.post<unknown, WebPageObjectItem>(`/projects/${projectId}/web-page-objects`, body),
  updatePageObject: (id: number, body: Record<string, unknown>) => http.patch<unknown, WebPageObjectItem>(`/web-page-objects/${id}`, body),
  deletePageObject: (id: number) => http.delete<unknown, void>(`/web-page-objects/${id}`),
  listStorageStates: (projectId: number) =>
    http.get<unknown, WebStorageStateItem[]>(`/projects/${projectId}/web-storage-states`),
  saveStorageState: (projectId: number, name: string, storage_state: Record<string, unknown>) =>
    http.put<unknown, WebStorageStateItem>(`/projects/${projectId}/web-storage-states/${encodeURIComponent(name)}`, { storage_state }),
  deleteStorageState: (projectId: number, name: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/web-storage-states/${encodeURIComponent(name)}`),
}

export interface WebFileUploadResponse {
  object_name: string
  filename: string
  content_type: string
  size: number
}

export const webFilesApi = {
  upload: (projectId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<unknown, WebFileUploadResponse>(`/projects/${projectId}/web-files`, form)
  },
  list: (projectId: number) =>
    http.get<unknown, Array<{ object_name: string; filename: string; size: number; last_modified?: string | null }>>(
      `/projects/${projectId}/web-files`,
    ),
  rename: (projectId: number, data: { object_name: string; filename: string }) =>
    http.patch<unknown, WebFileUploadResponse & { old_object_name: string }>(`/projects/${projectId}/web-files`, data),
  delete: (projectId: number, objectName: string) =>
    http.delete<unknown, void>(`/projects/${projectId}/web-files`, { params: { object_name: objectName } }),
}

export interface WebVisualBaselineItem {
  id: number
  project_id: number
  name: string
  page_url?: string | null
  object_name: string
  content_type: string
  width?: number | null
  height?: number | null
  threshold: number
  pixel_threshold: number
  ignore_regions: Array<Record<string, unknown>>
  version: number
  owner_id?: number | null
  created_at: string
  updated_at: string
}

export const webVisualApi = {
  listBaselines: (projectId: number) =>
    http.get<unknown, WebVisualBaselineItem[]>(`/projects/${projectId}/web-visual-baselines`),
  uploadBaseline: (projectId: number, body: {
    name: string
    page_url?: string
    threshold?: number
    pixel_threshold?: number
    ignore_regions?: Array<Record<string, unknown>>
    file: File
  }) => {
    const form = new FormData()
    form.append('name', body.name)
    if (body.page_url) form.append('page_url', body.page_url)
    form.append('threshold', String(body.threshold ?? 0.01))
    form.append('pixel_threshold', String(body.pixel_threshold ?? 10))
    form.append('ignore_regions', JSON.stringify(body.ignore_regions ?? []))
    form.append('file', body.file)
    return http.post<unknown, WebVisualBaselineItem>(`/projects/${projectId}/web-visual-baselines`, form)
  },
  updateBaseline: (
    id: number,
    body: { threshold: number; pixel_threshold: number; ignore_regions: Array<Record<string, unknown>> },
  ) => http.patch<unknown, WebVisualBaselineItem>(`/web-visual-baselines/${id}`, body),
  deleteBaseline: (id: number) => http.delete<unknown, void>(`/web-visual-baselines/${id}`),
}
