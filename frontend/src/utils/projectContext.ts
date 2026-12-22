import type { LocationQueryValue, RouteLocationNormalizedLoaded, RouteLocationRaw } from 'vue-router'

export function projectIdFromQuery(value: LocationQueryValue | LocationQueryValue[] | undefined): number | undefined {
  const raw = Array.isArray(value) ? value[0] : value
  if (!raw) return undefined
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

export function selectAvailableProjectId(
  requestedId: number | undefined,
  projects: Array<{ id: number }>,
): number | undefined {
  if (requestedId && projects.some((project) => project.id === requestedId)) return requestedId
  return projects[0]?.id
}

export function projectSelectionLocation(
  route: Pick<RouteLocationNormalizedLoaded, 'name' | 'params' | 'path' | 'query'>,
  projectId: number,
): RouteLocationRaw {
  const isDashboard = route.path === '/' || route.name === 'dashboard'
  const query = {
    ...route.query,
    project_id: String(projectId),
    ...(isDashboard ? { scope: 'project' } : {}),
  }
  if (route.params.projectId && route.name) {
    return {
      name: route.name,
      params: { ...route.params, projectId: String(projectId) },
      query,
    }
  }
  return { path: route.path, query }
}

export function projectContextRenderKey(
  route: Pick<RouteLocationNormalizedLoaded, 'name' | 'params' | 'path' | 'query'>,
): string {
  const rawProjectId = route.query.project_id ?? route.params.projectId
  const projectId = Array.isArray(rawProjectId) ? rawProjectId[0] : rawProjectId
  return `${String(route.name ?? route.path)}:${projectId || 'none'}`
}

export type RouteProjectScope = 'single' | 'cross' | 'platform'

const PLATFORM_EXACT_ROUTES = new Set([
  '/login',
  '/projects',
  '/account',
  '/devices',
  '/system/users',
  '/system/audit-logs',
  '/system/startup-config',
  '/system/storage',
  '/system/ai-llm-configs',
  '/system/toolbox',
  '/system/remote-ops',
  '/system/config',
  '/system/config-versions',
  '/system/run-retention',
  '/system/dashboard-alerts',
  '/system/security',
  '/system/security-governance',
  '/system/ai-healing-stats',
  '/system/healing-examples',
])

const CROSS_PROJECT_EXACT_ROUTES = new Set([
  '/',
  '/dashboard',
  '/workbench/todos',
  '/todos',
  '/tasks',
  '/runs',
  '/reports',
  '/bugs',
  '/defects',
  '/case-reviews',
  '/apks',
  '/mobile-special/reports',
])

const CROSS_PROJECT_PREFIX_ROUTES = ['/runs/', '/mobile-special/reports/']

function normalizeRoutePath(path: string): string {
  const clean = path.split('?')[0]?.split('#')[0] ?? '/'
  if (clean.length > 1 && clean.endsWith('/')) {
    return clean.slice(0, -1)
  }
  return clean || '/'
}

function matchesRoutePrefix(path: string, prefix: string): boolean {
  if (prefix.endsWith('/')) {
    return path.startsWith(prefix)
  }
  return path === prefix || path.startsWith(`${prefix}/`)
}

export function resolveRouteProjectScope(path: string): RouteProjectScope {
  const normalized = normalizeRoutePath(path)

  if (PLATFORM_EXACT_ROUTES.has(normalized)) {
    return 'platform'
  }
  if (
    CROSS_PROJECT_EXACT_ROUTES.has(normalized) ||
    CROSS_PROJECT_PREFIX_ROUTES.some((prefix) => matchesRoutePrefix(normalized, prefix))
  ) {
    return 'cross'
  }
  return 'single'
}

export function clearProjectSelectionLocation(
  route: Pick<RouteLocationNormalizedLoaded, 'name' | 'params' | 'path' | 'query'>,
): RouteLocationRaw {
  const query = { ...route.query }
  delete query.project_id
  if (route.path === '/' || route.name === 'dashboard') {
    delete query.scope
  }
  return { path: route.path, query }
}

export const PROJECTS_CHANGED_EVENT = 'atp:projects-changed'
const LAST_PROJECT_STORAGE_KEY = 'atp:last-project-id'
const BUSINESS_SCOPE_STORAGE_PREFIX = 'atp:business-project-scope:v1:'

export type BusinessProjectScope =
  | { mode: 'all' }
  | { mode: 'project'; projectId: number }

export type ScopeUserId = number | string | null | undefined

function lastProjectStorageKey(userId?: ScopeUserId): string {
  return userId ? `${LAST_PROJECT_STORAGE_KEY}:${userId}` : LAST_PROJECT_STORAGE_KEY
}

function businessScopeStorageKey(userId?: ScopeUserId): string {
  return `${BUSINESS_SCOPE_STORAGE_PREFIX}${userId || 'anon'}`
}

export function rememberBusinessProjectScope(scope: BusinessProjectScope, userId?: ScopeUserId): void {
  if (typeof window === 'undefined') return
  if (scope.mode === 'project') {
    if (typeof scope.projectId !== 'number' || !Number.isInteger(scope.projectId) || scope.projectId <= 0) return
  } else if (scope.mode !== 'all') {
    return
  }
  try {
    const payload: BusinessProjectScope =
      scope.mode === 'all' ? { mode: 'all' } : { mode: 'project', projectId: scope.projectId }
    window.sessionStorage?.setItem(businessScopeStorageKey(userId), JSON.stringify(payload))
  } catch {
    // Ignore storage access errors in restricted contexts.
  }
}

export function readBusinessProjectScope(userId?: ScopeUserId): BusinessProjectScope | undefined {
  if (typeof window === 'undefined') return undefined
  try {
    const raw = window.sessionStorage?.getItem(businessScopeStorageKey(userId))
    if (!raw) return undefined
    const parsed = JSON.parse(raw) as Partial<BusinessProjectScope> | null
    if (!parsed || typeof parsed !== 'object') return undefined
    if (parsed.mode === 'all') return { mode: 'all' }
    if (
      parsed.mode === 'project' &&
      typeof parsed.projectId === 'number' &&
      Number.isInteger(parsed.projectId) &&
      parsed.projectId > 0
    ) {
      return { mode: 'project', projectId: parsed.projectId }
    }
    return undefined
  } catch {
    return undefined
  }
}

export function rememberLastProjectId(projectId: number | undefined | null, userId?: ScopeUserId): void {
  if (typeof window === 'undefined') return
  if (typeof projectId !== 'number' || !Number.isInteger(projectId) || projectId <= 0) return
  try {
    window.sessionStorage?.setItem(lastProjectStorageKey(userId), String(projectId))
  } catch {
    // Ignore storage access errors in restricted contexts.
  }
}

export function readLastProjectId(userId?: ScopeUserId): number | undefined {
  if (typeof window === 'undefined') return undefined
  try {
    const raw = window.sessionStorage?.getItem(lastProjectStorageKey(userId))
    if (!raw) return undefined
    const parsed = Number(raw)
    return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
  } catch {
    return undefined
  }
}

export function notifyProjectsChanged(): void {
  if (typeof window === 'undefined') return
  window.dispatchEvent(new CustomEvent(PROJECTS_CHANGED_EVENT))
}
