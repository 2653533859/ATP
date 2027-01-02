import { computed, ref, watch, type ComputedRef, type Ref } from 'vue'
import { message } from 'ant-design-vue'
import {
  apiScenarioApi,
  type EnvVariableItem,
  type WorkflowDebugSnapshot,
} from '@/api'
import { extractApiError } from '@/utils/apiError'
import { hasValidDependencies, type OrchestratorStep } from './orchestratorStep'
import { normalizeScenarioNodeBody, normalizeScenarioNodeUrl } from './orchestratorEval'

interface UseScenarioDebugAndDagOptions {
  steps: Ref<OrchestratorStep[]>
  selectedEnvBaseUrl: ComputedRef<string>
  nonSecretEnvVariables: ComputedRef<EnvVariableItem[]>
  runtimeVariables: Ref<Record<string, string>>
  projectId: () => number | null
  scenarioCount: () => number
  t: (key: string, params?: Record<string, unknown>) => string
}

export function useScenarioDebugAndDag({
  steps,
  selectedEnvBaseUrl,
  nonSecretEnvVariables,
  runtimeVariables,
  projectId,
  scenarioCount,
  t,
}: UseScenarioDebugAndDagOptions) {
  const dagDrawerOpen = ref(false)
  const validatingDag = ref(false)
  const dagValidationError = ref('')
  const dagResult = ref<{ valid: boolean; total_nodes: number; execution_order: string[] } | null>(null)
  const dataflowResult = ref<{
    valid: boolean
    total_variables: number
    missing_variable_count: number
    reverse_reference_count: number
    unused_variable_count: number
    missing_variables: Array<Record<string, unknown>>
    reverse_references: Array<Record<string, unknown>>
    unused_variables: Array<Record<string, unknown>>
  } | null>(null)

  const debugDrawerOpen = ref(false)
  const debugBusy = ref(false)
  const debugSession = ref<WorkflowDebugSnapshot | null>(null)
  const debugBreakpoints = ref<string[]>([])
  const debugWatchersText = ref('')

  const debugNodeOptions = computed(() =>
    steps.value.map((step, idx) => ({
      label: `${idx + 1}. ${step.name || t('api_scenario.ui_step_n', { index: idx + 1 })}`,
      value: `step_${idx + 1}`,
    })),
  )

  function buildScenarioDagNodes() {
    if (!hasValidDependencies(steps.value)) throw new Error(t('api_scenario.ui_invalid_dependencies'))
    return steps.value.map((step, idx) => {
      const id = `step_${idx + 1}`
      const dependsOn = (step.depends_on ?? []).map((d) => 'step_' + (d + 1))
      const extractions: Record<string, string> = {}
      for (const ex of step.extractions || []) {
        const varName = ex.variable?.trim()
        if (varName) {
          extractions[varName] = ex.expression?.trim() || '$'
        }
      }
      return {
        id,
        name: step.name || t('api_scenario.ui_step_n', { index: idx + 1 }),
        type: 'http',
        depends_on: dependsOn,
        config: {
          method: step.method || 'GET',
          url: normalizeScenarioNodeUrl(step.url || '', selectedEnvBaseUrl.value),
          headers: step.headers || {},
          params: step.params || {},
          body: normalizeScenarioNodeBody(step),
          extractions,
          assertions: step.assertions || [],
        },
      }
    })
  }

  function buildInitialScenarioContext() {
    const ctx: Record<string, unknown> = {}
    for (const ev of nonSecretEnvVariables.value) {
      if (ev.key) ctx[ev.key] = ev.value
    }
    if (!ctx.base_url && selectedEnvBaseUrl.value) {
      ctx.base_url = selectedEnvBaseUrl.value
    }
    Object.assign(ctx, runtimeVariables.value)
    return ctx
  }

  async function releaseActiveDebugSession(silent = true) {
    const sid = debugSession.value?.session_id
    debugSession.value = null
    if (!sid) return
    try {
      await apiScenarioApi.stopDebug(sid)
    } catch (err: unknown) {
      if (!silent) {
        message.error(extractApiError(err, t('api_scenario.ui_stop_debug_failed')))
      }
    }
  }

  watch(debugDrawerOpen, (open) => {
    if (!open && debugSession.value) {
      void releaseActiveDebugSession(true)
    }
  })

  watch(
    () => [projectId(), scenarioCount()] as const,
    ([nextProjectId], [prevProjectId]) => {
      if (nextProjectId !== prevProjectId && debugSession.value) {
        void releaseActiveDebugSession(true)
      }
    },
  )

  async function handleValidateDagAndDataflow() {
    if (!steps.value.length) return
    dagDrawerOpen.value = true
    validatingDag.value = true
    dagValidationError.value = ''
    dagResult.value = null
    dataflowResult.value = null
    try {
      const nodes = buildScenarioDagNodes()
      const [dagRes, dfRes] = await Promise.all([
        apiScenarioApi.validateDag(nodes),
        apiScenarioApi.validateDataflow({ nodes, initial_context: buildInitialScenarioContext(), strict: false }),
      ])
      dagResult.value = dagRes
      dataflowResult.value = dfRes
    } catch (err: unknown) {
      dagValidationError.value = extractApiError(err, t('api_scenario.ui_topology_failed'))
    } finally {
      validatingDag.value = false
    }
  }

  function openDebugSessionDrawer() {
    debugDrawerOpen.value = true
  }

  async function handleStartDebug() {
    if (!steps.value.length) return
    debugBusy.value = true
    try {
      if (debugSession.value) {
        await releaseActiveDebugSession(true)
      }
      const watchers = debugWatchersText.value
        .split(',')
        .map((w) => w.trim())
        .filter(Boolean)
      debugSession.value = await apiScenarioApi.startDebug({
        nodes: buildScenarioDagNodes(),
        breakpoints: debugBreakpoints.value,
        initial_context: buildInitialScenarioContext(),
        watchers,
      })
    } catch (err: unknown) {
      message.error(extractApiError(err, t('api_scenario.ui_start_debug_failed')))
    } finally {
      debugBusy.value = false
    }
  }

  async function handleStepDebug() {
    if (!debugSession.value) return
    debugBusy.value = true
    try {
      debugSession.value = await apiScenarioApi.stepDebug(debugSession.value.session_id)
    } catch (err: unknown) {
      message.error(extractApiError(err, t('api_scenario.ui_step_over_failed')))
    } finally {
      debugBusy.value = false
    }
  }

  async function handleResumeDebug() {
    if (!debugSession.value) return
    debugBusy.value = true
    try {
      debugSession.value = await apiScenarioApi.resumeDebug(debugSession.value.session_id)
    } catch (err: unknown) {
      message.error(extractApiError(err, t('api_scenario.ui_resume_failed')))
    } finally {
      debugBusy.value = false
    }
  }

  async function handleStopDebug() {
    if (!debugSession.value) return
    debugBusy.value = true
    try {
      await releaseActiveDebugSession(false)
      message.info(t('api_scenario.ui_debug_stopped'))
    } finally {
      debugBusy.value = false
    }
  }

  return {
    dagDrawerOpen,
    validatingDag,
    dagValidationError,
    dagResult,
    dataflowResult,
    debugDrawerOpen,
    debugBusy,
    debugSession,
    debugBreakpoints,
    debugWatchersText,
    debugNodeOptions,
    buildScenarioDagNodes,
    buildInitialScenarioContext,
    releaseActiveDebugSession,
    handleValidateDagAndDataflow,
    openDebugSessionDrawer,
    handleStartDebug,
    handleStepDebug,
    handleResumeDebug,
    handleStopDebug,
  }
}
