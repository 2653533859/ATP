import { beforeEach, describe, expect, it } from 'vitest'

import {
  clearProjectSelectionLocation,
  projectContextRenderKey,
  projectIdFromQuery,
  projectSelectionLocation,
  readBusinessProjectScope,
  readLastProjectId,
  rememberBusinessProjectScope,
  rememberLastProjectId,
  resolveRouteProjectScope,
  selectAvailableProjectId,
} from './projectContext'

describe('project context', () => {
  it('parses a valid project query and rejects invalid values', () => {
    expect(projectIdFromQuery('12')).toBe(12)
    expect(projectIdFromQuery(['7', '8'])).toBe(7)
    expect(projectIdFromQuery('0')).toBeUndefined()
    expect(projectIdFromQuery('bad')).toBeUndefined()
  })

  it('keeps an accessible requested project and otherwise falls back', () => {
    const projects = [{ id: 3 }, { id: 7 }]
    expect(selectAvailableProjectId(7, projects)).toBe(7)
    expect(selectAvailableProjectId(99, projects)).toBe(3)
    expect(selectAvailableProjectId(undefined, [])).toBeUndefined()
  })

  it('changes the real route project context for query and parameter routes', () => {
    expect(projectSelectionLocation({ name: 'cases', params: {}, path: '/cases', query: { keyword: 'login' } }, 7)).toEqual({
      path: '/cases',
      query: { keyword: 'login', project_id: '7' },
    })
    expect(projectSelectionLocation({ name: 'project-cases', params: { projectId: '3' }, path: '/projects/3/cases', query: {} }, 7)).toEqual({
      name: 'project-cases',
      params: { projectId: '7' },
      query: { project_id: '7' },
    })
  })

  it('changes the routed page key when the selected project changes', () => {
    expect(projectContextRenderKey({ name: 'hermes', params: {}, path: '/hermes', query: { project_id: '3' } })).toBe('hermes:3')
    expect(projectContextRenderKey({ name: 'hermes', params: {}, path: '/hermes', query: { project_id: '7' } })).toBe('hermes:7')
    expect(projectContextRenderKey({ name: 'project-cases', params: { projectId: '5' }, path: '/projects/5/cases', query: {} })).toBe('project-cases:5')
  })

  it('clears project_id while preserving remaining query parameters on cross-project routes', () => {
    expect(
      clearProjectSelectionLocation({
        name: 'tasks',
        params: {},
        path: '/tasks',
        query: { project_id: '7', status: 'running' },
      }),
    ).toEqual({
      path: '/tasks',
      query: { status: 'running' },
    })
  })

  it('resolves platform, cross-project, and single-project scopes across router paths', () => {
    expect(resolveRouteProjectScope('/projects')).toBe('platform')
    expect(resolveRouteProjectScope('/account')).toBe('platform')
    expect(resolveRouteProjectScope('/devices')).toBe('platform')
    expect(resolveRouteProjectScope('/system/users')).toBe('platform')
    expect(resolveRouteProjectScope('/system/audit-logs')).toBe('platform')
    expect(resolveRouteProjectScope('/system/startup-config')).toBe('platform')
    expect(resolveRouteProjectScope('/system/storage')).toBe('platform')
    expect(resolveRouteProjectScope('/system/ai-llm-configs')).toBe('platform')
    expect(resolveRouteProjectScope('/system/toolbox')).toBe('platform')
    expect(resolveRouteProjectScope('/system/config')).toBe('platform')
    expect(resolveRouteProjectScope('/system/run-retention')).toBe('platform')
    expect(resolveRouteProjectScope('/system/dashboard-alerts')).toBe('platform')
    expect(resolveRouteProjectScope('/system/security')).toBe('platform')
    expect(resolveRouteProjectScope('/system/ai-healing-stats')).toBe('platform')
    expect(resolveRouteProjectScope('/system/healing-examples')).toBe('platform')

    expect(resolveRouteProjectScope('/')).toBe('cross')
    expect(resolveRouteProjectScope('/dashboard')).toBe('cross')
    expect(resolveRouteProjectScope('/workbench/todos')).toBe('cross')
    expect(resolveRouteProjectScope('/tasks')).toBe('cross')
    expect(resolveRouteProjectScope('/runs')).toBe('cross')
    expect(resolveRouteProjectScope('/runs/42')).toBe('cross')
    expect(resolveRouteProjectScope('/reports')).toBe('cross')
    expect(resolveRouteProjectScope('/bugs')).toBe('cross')
    expect(resolveRouteProjectScope('/case-reviews')).toBe('cross')
    expect(resolveRouteProjectScope('/apks')).toBe('cross')
    expect(resolveRouteProjectScope('/mobile-special/reports')).toBe('cross')
    expect(resolveRouteProjectScope('/mobile-special/reports/18')).toBe('cross')

    expect(resolveRouteProjectScope('/cases')).toBe('single')
    expect(resolveRouteProjectScope('/cases/99?project_id=3')).toBe('single')
    expect(resolveRouteProjectScope('/projects/3/cases')).toBe('single')
    expect(resolveRouteProjectScope('/projects/3/overview')).toBe('single')
    expect(resolveRouteProjectScope('/suites')).toBe('single')
    expect(resolveRouteProjectScope('/plans')).toBe('single')
    expect(resolveRouteProjectScope('/api-workbench')).toBe('single')
    expect(resolveRouteProjectScope('/mock-rules')).toBe('single')
    expect(resolveRouteProjectScope('/system/api-contract-assets')).toBe('single')
    expect(resolveRouteProjectScope('/ui-workbench')).toBe('single')
    expect(resolveRouteProjectScope('/system/web-assets')).toBe('single')
    expect(resolveRouteProjectScope('/mobile-special/workbench')).toBe('single')
    expect(resolveRouteProjectScope('/mobile-special/compat-page-sets')).toBe('single')
    expect(resolveRouteProjectScope('/mobile-special/tasks')).toBe('single')
    expect(resolveRouteProjectScope('/performance-workbench')).toBe('single')
    expect(resolveRouteProjectScope('/system/performance')).toBe('single')
    expect(resolveRouteProjectScope('/ai-workbench')).toBe('single')
    expect(resolveRouteProjectScope('/system/datasets')).toBe('single')
    expect(resolveRouteProjectScope('/system/environments')).toBe('single')
    expect(resolveRouteProjectScope('/system/global-variables')).toBe('single')
    expect(resolveRouteProjectScope('/system/notifications')).toBe('single')
    expect(resolveRouteProjectScope('/system/bug-trackers')).toBe('single')
    expect(resolveRouteProjectScope('/requirements')).toBe('single')
    expect(resolveRouteProjectScope('/knowledge')).toBe('single')
    expect(resolveRouteProjectScope('/hermes')).toBe('single')
    expect(resolveRouteProjectScope('/ios-assets')).toBe('single')
  })
})

describe('last project persistence', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
  })

  it('remembers and reads a positive project id from sessionStorage', () => {
    expect(readLastProjectId()).toBeUndefined()

    rememberLastProjectId(12)
    expect(readLastProjectId()).toBe(12)

    // Invalid or non-positive values do not overwrite a valid remembered id
    rememberLastProjectId(0)
    rememberLastProjectId(-3)
    rememberLastProjectId(Number.NaN)
    rememberLastProjectId(undefined)
    expect(readLastProjectId()).toBe(12)
  })

  it('returns undefined when sessionStorage contains invalid values or throws', () => {
    window.sessionStorage.setItem('atp:last-project-id', 'invalid')
    expect(readLastProjectId()).toBeUndefined()

    const originalStorage = window.sessionStorage
    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      get() {
        throw new Error('storage blocked')
      },
    })
    expect(() => rememberLastProjectId(5)).not.toThrow()
    expect(readLastProjectId()).toBeUndefined()

    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      value: originalStorage,
    })
  })

  it('isolates remembered last project id by userId when provided', () => {
    rememberLastProjectId(10, 1)
    rememberLastProjectId(20, 2)
    expect(readLastProjectId(1)).toBe(10)
    expect(readLastProjectId(2)).toBe(20)
    expect(readLastProjectId()).toBeUndefined()
  })
})

describe('business project scope persistence', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
  })

  it('distinguishes explicit all-projects mode from specific project and isolates by user', () => {
    expect(readBusinessProjectScope(1)).toBeUndefined()

    rememberBusinessProjectScope({ mode: 'project', projectId: 12 }, 1)
    expect(readBusinessProjectScope(1)).toEqual({ mode: 'project', projectId: 12 })
    expect(window.sessionStorage.getItem('atp:business-project-scope:v1:1')).toBeTruthy()
    expect(readBusinessProjectScope(2)).toBeUndefined()
    expect(readBusinessProjectScope()).toBeUndefined()

    rememberBusinessProjectScope({ mode: 'all' }, 1)
    expect(readBusinessProjectScope(1)).toEqual({ mode: 'all' })

    // Invalid project id does not overwrite explicit all-projects selection
    rememberBusinessProjectScope({ mode: 'project', projectId: 0 }, 1)
    rememberBusinessProjectScope({ mode: 'project', projectId: -5 }, 1)
    expect(readBusinessProjectScope(1)).toEqual({ mode: 'all' })

    // Anonymous fallback uses :anon
    rememberBusinessProjectScope({ mode: 'project', projectId: 7 })
    expect(readBusinessProjectScope()).toEqual({ mode: 'project', projectId: 7 })
    expect(window.sessionStorage.getItem('atp:business-project-scope:v1:anon')).toBeTruthy()
  })

  it('returns undefined when stored scope payload is malformed or storage throws', () => {
    window.sessionStorage.setItem('atp:business-project-scope:v1:9', '{bad-json')
    expect(readBusinessProjectScope(9)).toBeUndefined()

    window.sessionStorage.setItem('atp:business-project-scope:v1:9', JSON.stringify({ mode: 'project', projectId: -1 }))
    expect(readBusinessProjectScope(9)).toBeUndefined()

    const originalStorage = window.sessionStorage
    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      get() {
        throw new Error('storage blocked')
      },
    })
    expect(() => rememberBusinessProjectScope({ mode: 'all' }, 9)).not.toThrow()
    expect(readBusinessProjectScope(9)).toBeUndefined()

    Object.defineProperty(window, 'sessionStorage', {
      configurable: true,
      value: originalStorage,
    })
  })

  it('sets scope=project when selecting a project on dashboard and clears it for all projects', () => {
    const dashboardRoute = { name: 'dashboard', path: '/', params: {}, query: { days: '7' } }
    expect(projectSelectionLocation(dashboardRoute, 123)).toEqual({
      path: '/',
      query: { days: '7', project_id: '123', scope: 'project' },
    })

    const scopedRoute = { name: 'dashboard', path: '/', params: {}, query: { days: '7', project_id: '123', scope: 'project' } }
    expect(clearProjectSelectionLocation(scopedRoute)).toEqual({
      path: '/',
      query: { days: '7' },
    })
  })
})
