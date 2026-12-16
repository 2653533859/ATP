import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '@/stores/auth'
import type { OrchestratorStep } from './orchestratorStep'

export function useScenarioDraft(projectId: () => number | null) {
  const { t } = useI18n()
  const authStore = useAuthStore()
  const storageKey = (): string | null => {
    const uid = authStore.user?.id
    if (uid == null) return null
    return `atp_api_scenario_draft_${uid}_${projectId() || 'default'}`
  }
  const scenarioName = ref(t('api_scenario.ui_default_scenario_name'))
  const scenarioDescription = ref('')
  const editingCaseId = ref<number | null>(null)
  const editingScenarioVersion = ref<number>()
  const selectedEnvId = ref<number>()
  const steps = ref<OrchestratorStep[]>([])
  const selectedStepUid = ref<string | null>(null)
  const isDirty = ref(false)

  function saveDraftToStorage() {
    const key = storageKey()
    if (!key) return
    try {
      const snapshot = {
        editingCaseId: editingCaseId.value,
        editingScenarioVersion: editingCaseId.value ? editingScenarioVersion.value : undefined,
        scenarioName: scenarioName.value,
        scenarioDescription: scenarioDescription.value,
        selectedEnvId: selectedEnvId.value,
        selectedStepUid: selectedStepUid.value,
        isDirty: isDirty.value,
        steps: steps.value,
      }
      window.localStorage.setItem(key, JSON.stringify(snapshot))
    } catch {
      // 存储已满或不可用时，仍可继续编辑并提交到服务端。
    }
  }

  function restoreDraftFromStorage(): boolean {
    const key = storageKey()
    if (!key) return false
    try {
      const raw = window.localStorage.getItem(key)
      if (!raw) return false
      const draft = JSON.parse(raw)
      if (!Array.isArray(draft?.steps) || !draft.steps.length) return false
      if (!draft.steps.every((step: OrchestratorStep) => typeof step?.uid === 'string' && step.uid)) return false

      editingCaseId.value = draft.editingCaseId ?? null
      // 旧草稿没有版本号，保留原有的无版本提交方式。
      editingScenarioVersion.value = draft.editingScenarioVersion ?? undefined
      scenarioName.value = draft.scenarioName || t('api_scenario.ui_default_scenario_name')
      scenarioDescription.value = draft.scenarioDescription || ''
      if (draft.selectedEnvId != null) {
        selectedEnvId.value = draft.selectedEnvId
      }
      steps.value = draft.steps
      selectedStepUid.value = steps.value.find((step) => step.uid === draft.selectedStepUid)?.uid ?? steps.value[0].uid
      isDirty.value = Boolean(draft.isDirty)
      return true
    } catch {
      return false
    }
  }

  return {
    scenarioName, scenarioDescription, editingCaseId, editingScenarioVersion, selectedEnvId,
    steps, selectedStepUid, isDirty, saveDraftToStorage, restoreDraftFromStorage,
  }
}
