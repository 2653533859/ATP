import { describe, expect, it } from 'vitest'

import { getVisibleHubTabs, matchActiveHubTab } from './hubConfig'

const allFeatures = () => true

describe('hub navigation config', () => {
  it('exposes explicit capability tabs for API and UI hubs', () => {
    const apiTabs = getVisibleHubTabs('api', { role: 'tester', supportsFeature: allFeatures })
    expect(apiTabs.map((item) => item.path)).toEqual([
      '/api-workbench',
      '/mock-rules',
      '/system/api-contract-assets',
    ])

    const uiTabs = getVisibleHubTabs('ui', { role: 'viewer', supportsFeature: allFeatures })
    expect(uiTabs.map((item) => item.path)).toEqual(['/ui-workbench', '/system/web-assets'])
  })

  it('filters reports, AI healing, and remote ops by role', () => {
    const engineerReports = getVisibleHubTabs('reports', {
      role: 'engineer',
      supportsFeature: allFeatures,
    })
    expect(engineerReports.map((item) => item.path)).toEqual(['/reports'])

    const adminReports = getVisibleHubTabs('reports', {
      role: 'admin',
      supportsFeature: allFeatures,
    })
    expect(adminReports.map((item) => item.path)).toEqual(['/reports'])

    const engineerAi = getVisibleHubTabs('ai-center', {
      role: 'engineer',
      supportsFeature: allFeatures,
    })
    expect(engineerAi.map((item) => item.path)).toEqual(['/ai-workbench'])

    const adminAi = getVisibleHubTabs('ai-center', {
      role: 'admin',
      supportsFeature: allFeatures,
    })
    expect(adminAi.map((item) => item.path)).toEqual([
      '/ai-workbench',
      '/system/ai-healing-stats',
      '/system/healing-examples',
    ])

    const engineerRemote = getVisibleHubTabs('remote-ops', {
      role: 'engineer',
      supportsFeature: allFeatures,
    })
    expect(engineerRemote.map((item) => item.path)).toEqual(['/system/toolbox'])
  })

  it('filters project-settings and platform-settings tabs by role', () => {
    const engineerProjectTabs = getVisibleHubTabs('project-settings', {
      role: 'engineer',
      supportsFeature: allFeatures,
    })
    expect(engineerProjectTabs.map((item) => item.path)).toEqual([
      '/system/environments',
      '/system/global-variables',
      '/system/notifications',
    ])

    const viewerProjectTabs = getVisibleHubTabs('project-settings', {
      role: 'viewer',
      supportsFeature: allFeatures,
    })
    expect(viewerProjectTabs.map((item) => item.path)).toEqual([
      '/system/environments',
      '/system/global-variables',
    ])

    const engineerPlatformTabs = getVisibleHubTabs('platform-settings', {
      role: 'engineer',
      supportsFeature: allFeatures,
    })
    expect(engineerPlatformTabs.map((item) => item.path)).toEqual([
      '/system/config',
      '/system/storage',
    ])

    const adminPlatformTabs = getVisibleHubTabs('platform-settings', {
      role: 'admin',
      supportsFeature: allFeatures,
    })
    expect(adminPlatformTabs.map((item) => item.path)).toEqual([
      '/system/config',
      '/system/storage',
      '/system/startup-config',
    ])
  })

  it('matches active hub tab across deep project case routes', () => {
    const caseTabs = getVisibleHubTabs('cases', { role: 'engineer', supportsFeature: allFeatures })
    expect(matchActiveHubTab(caseTabs, '/projects/12/cases')).toBe('/cases')
    expect(matchActiveHubTab(caseTabs, '/case-reviews')).toBe('/case-reviews')
  })
})
