import { describe, expect, it } from 'vitest'
import * as api from './index'

const EXPECTED_API_EXPORTS = [
  'adminRunRetentionApi',
  'aiCaseGenerationApi',
  'aiHealingExampleApi',
  'aiHealingPatchApi',
  'aiHealingStatsApi',
  'aiLLMConfigApi',
  'androidAgentApi',
  'apiContractApi',
  'apiContractAssetApi',
  'apiScenarioApi',
  'apiSchemaAssetApi',
  'apkApi',
  'auditLogApi',
  'authApi',
  'bugTrackerApi',
  'caseApi',
  'caseReviewApi',
  'compatPageSetApi',
  'configurationCenterApi',
  'dashboardAlertApi',
  'datasetApi',
  'defectApi',
  'deviceApi',
  'draftApi',
  'environmentApi',
  'globalVariableApi',
  'groupExecutionApi',
  'healthApi',
  'iosApi',
  'knowledgeApi',
  'mobileSpecialApi',
  'mockRuleApi',
  'moduleApi',
  'notificationApi',
  'performanceApi',
  'planApi',
  'projectApi',
  'projectMemberApi',
  'recordingRecordApi',
  'remoteToolboxApi',
  'reportApi',
  'requirementsApi',
  'runApi',
  'scriptApi',
  'securityApi',
  'statisticsApi',
  'storageApi',
  'suiteApi',
  'tracingApi',
  'userApi',
  'userSettingsApi',
  'webAssetsApi',
  'webFilesApi',
  'webRecordingApi',
  'webVisualApi',
  'workbenchApi',
] as const

describe('api barrel exports', () => {
  it('re-exports every domain API client object', () => {
    for (const key of EXPECTED_API_EXPORTS) {
      expect(api[key], `missing export: ${key}`).toBeDefined()
      expect(typeof api[key]).toBe('object')
    }
  })
})
