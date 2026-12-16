import { computed, ref, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import type { ApiContractAssetItem, ApiSchemaAssetItem } from '@/api'
import { HEADER_PRESETS, PARAM_PRESETS } from '@/utils/apiTemplates'
import { toBodyTemplatePickerItems, toKvPresetPickerItems } from '@/utils/templatePickerItems'
import { API_BODY_TEMPLATES } from '@/utils/smartJson'
import { buildSchemaDerivedTemplates } from '@/utils/schemaSampleGenerator'
import { jsonFieldsFromStep, type OrchestratorStep } from './orchestratorStep'

interface RequestRow {
  key: string
  value: string
}

function toRows(map: Record<string, unknown> = {}): RequestRow[] {
  return Object.entries(map).map(([key, value]) => ({ key, value: String(value ?? '') }))
}

function toMap(rows: RequestRow[]) {
  const map: Record<string, string> = {}
  for (const row of rows) {
    const key = row.key.trim()
    if (key) map[key] = row.value
  }
  return map
}

function toHeaderMap(rows: RequestRow[]) {
  const map: Record<string, string> = {}
  const seenLower = new Map<string, string>()
  for (const row of rows) {
    const key = row.key.trim()
    if (!key) continue
    const lower = key.toLowerCase()
    const prevKey = seenLower.get(lower)
    if (prevKey !== undefined && prevKey !== key) {
      delete map[prevKey]
    }
    seenLower.set(lower, key)
    map[key] = row.value
  }
  return map
}

export function useScenarioRequestEditor(
  currentStep: ComputedRef<OrchestratorStep | null>,
  props: { schemaAssets: ApiSchemaAssetItem[]; contractAssets: ApiContractAssetItem[] },
  markDirty: () => void,
) {
  const { t } = useI18n()
  const stepBodyTemplates = computed(() => [
    ...API_BODY_TEMPLATES,
    ...buildSchemaDerivedTemplates(props.schemaAssets, props.contractAssets),
  ])
  const stepBodyPickerItems = computed(() =>
    toBodyTemplatePickerItems(stepBodyTemplates.value, {
      builtin: t('api_scenario.ui_builtin_template'),
      schema: t('api_scenario.ui_schema_template'),
    }),
  )
  const stepParamPickerItems = toKvPresetPickerItems(PARAM_PRESETS)
  const stepHeaderPickerItems = toKvPresetPickerItems(HEADER_PRESETS)

  const requestSubTab = ref<'params' | 'body' | 'headers' | 'auth' | 'advanced'>('body')
  const jsonEditMode = ref<'raw' | 'fields' | 'preview'>('raw')
  const queryParamRows = ref<RequestRow[]>([])
  const headerRows = ref<RequestRow[]>([])
  const formBodyRows = ref<RequestRow[]>([])
  const jsonFieldRows = ref<RequestRow[]>([])
  const currentBodyType = ref<'none' | 'json' | 'form' | 'raw'>('json')
  const jsonBodyText = ref('{\n  \n}')
  const rawBodyText = ref('')
  const jsonError = ref('')
  const bearerTokenInput = ref('{{token}}')

  function loadStepIntoEditor(step: OrchestratorStep | null) {
    if (!step) {
      queryParamRows.value = []
      headerRows.value = []
      formBodyRows.value = []
      jsonFieldRows.value = []
      currentBodyType.value = 'json'
      requestSubTab.value = 'body'
      jsonEditMode.value = 'raw'
      jsonError.value = ''
      jsonBodyText.value = '{\n  \n}'
      rawBodyText.value = ''
      return
    }
    queryParamRows.value = toRows(step.params ?? {})
    headerRows.value = toRows(step.headers ?? {})
    const type = step.body_type
    currentBodyType.value = type === 'json' || type === 'form' || type === 'raw' ? type : 'none'
    requestSubTab.value = currentBodyType.value === 'none' && queryParamRows.value.length ? 'params' : 'body'
    jsonEditMode.value = 'raw'
    jsonError.value = ''
    jsonBodyText.value = '{\n  \n}'
    jsonFieldRows.value = jsonFieldsFromStep(step)
    formBodyRows.value = []
    rawBodyText.value = ''

    if (type === 'json' && step.body != null && step.body !== '') {
      jsonBodyText.value = typeof step.body === 'string' ? step.body : JSON.stringify(step.body, null, 2)
    } else if (type === 'form' && step.body && typeof step.body === 'object') {
      formBodyRows.value = toRows(step.body as Record<string, unknown>)
    } else if (type === 'raw') {
      rawBodyText.value = typeof step.body === 'string' ? step.body : JSON.stringify(step.body ?? '')
    }
  }

  function addQueryParamRow() {
    queryParamRows.value.push({ key: '', value: '' })
  }

  function removeQueryParamRow(idx: number) {
    queryParamRows.value.splice(idx, 1)
    syncQueryParamsToStep()
  }

  function syncQueryParamsToStep() {
    if (!currentStep.value) return
    currentStep.value.params = toMap(queryParamRows.value)
    markDirty()
  }

  function addHeaderRow() {
    headerRows.value.push({ key: '', value: '' })
  }

  function removeHeaderRow(idx: number) {
    headerRows.value.splice(idx, 1)
    syncHeadersToStep()
  }

  function syncHeadersToStep() {
    if (!currentStep.value) return
    currentStep.value.headers = toHeaderMap(headerRows.value)
    markDirty()
  }

  function handleBodyTypeChange() {
    if (!currentStep.value) return
    currentStep.value.body_type = currentBodyType.value
    if (currentBodyType.value === 'none') {
      currentStep.value.body = ''
      markDirty()
    } else if (currentBodyType.value === 'json') {
      syncJsonTextToStep()
    } else if (currentBodyType.value === 'form') {
      syncFormBodyToStep()
    } else {
      syncRawBodyToStep()
    }
  }

  function syncJsonTextToStep() {
    if (!currentStep.value) return
    try {
      const parsed = JSON.parse(jsonBodyText.value)
      jsonError.value = ''
      currentStep.value.body = parsed
    } catch (error) {
      const detail = error instanceof Error ? error.message : t('api_scenario.ui_check_brackets')
      jsonError.value = t('api_scenario.ui_json_parse_error', { detail })
      currentStep.value.body = jsonBodyText.value
    }
    markDirty()
  }

  function formatCurrentJsonBody() {
    try {
      const parsed = JSON.parse(jsonBodyText.value)
      jsonBodyText.value = JSON.stringify(parsed, null, 2)
      jsonError.value = ''
      if (currentStep.value) currentStep.value.body = parsed
    } catch {
      message.warning(t('api_scenario.ui_json_invalid_format'))
    }
  }

  function switchToJsonFieldsMode() {
    try {
      const parsed = JSON.parse(jsonBodyText.value)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        message.warning(t('api_scenario.ui_json_invalid_format'))
        return
      }
      jsonFieldRows.value = Object.entries(parsed).map(([key, value]) => ({
        key,
        value: typeof value === 'string' ? value : JSON.stringify(value),
      }))
    } catch {
      // keep existing rows
    }
    jsonEditMode.value = 'fields'
  }

  function addJsonFieldRow() {
    jsonFieldRows.value.push({ key: '', value: '' })
  }

  function removeJsonFieldRow(idx: number) {
    jsonFieldRows.value.splice(idx, 1)
    syncJsonFieldsToStep()
  }

  function setJsonFieldVar(idx: number, varName: string) {
    if (varName === '__empty') return
    if (jsonFieldRows.value[idx]) {
      const token = varName.startsWith('{{') && varName.endsWith('}}') ? varName : `{{${varName}}}`
      jsonFieldRows.value[idx].value = token
      syncJsonFieldsToStep()
    }
  }

  function syncJsonFieldsToStep() {
    if (!currentStep.value) return
    const obj: Record<string, unknown> = {}
    for (const r of jsonFieldRows.value) {
      const k = r.key.trim()
      if (!k) continue
      const raw = r.value.trim()
      if (raw === 'true') obj[k] = true
      else if (raw === 'false') obj[k] = false
      else if (raw === 'null') obj[k] = null
      else if (/^-?\d+(\.\d+)?$/.test(raw)) obj[k] = Number(raw)
      else if ((raw.startsWith('{') && raw.endsWith('}')) || (raw.startsWith('[') && raw.endsWith(']'))) {
        try {
          obj[k] = JSON.parse(raw)
        } catch {
          obj[k] = r.value
        }
      } else {
        obj[k] = r.value
      }
    }
    jsonBodyText.value = JSON.stringify(obj, null, 2)
    jsonError.value = ''
    currentStep.value.body = obj
    markDirty()
  }

  function addFormBodyRow() {
    formBodyRows.value.push({ key: '', value: '' })
  }

  function removeFormBodyRow(idx: number) {
    formBodyRows.value.splice(idx, 1)
    syncFormBodyToStep()
  }

  function syncFormBodyToStep() {
    if (!currentStep.value) return
    currentStep.value.body = toMap(formBodyRows.value)
    markDirty()
  }

  function syncRawBodyToStep() {
    if (!currentStep.value) return
    currentStep.value.body = rawBodyText.value
    markDirty()
  }

  function applyBearerTokenToHeader() {
    if (!currentStep.value) return
    const tokenVal = bearerTokenInput.value.trim()
    if (!tokenVal) return
    const fullVal = tokenVal.toLowerCase().startsWith('bearer ') ? tokenVal : `Bearer ${tokenVal}`
    applyKvEntriesToRows(headerRows.value, { Authorization: fullVal })
    syncHeadersToStep()
    requestSubTab.value = 'headers'
    message.success(t('api_scenario.ui_auth_header_written'))
  }

  function insertVariableIntoUrl(varName: string) {
    if (varName === '__none' || !currentStep.value) return
    const token = varName.startsWith('{{') && varName.endsWith('}}') ? varName : `{{${varName}}}`
    currentStep.value.url = `${currentStep.value.url || ''}${token}`
    markDirty()
  }

  function applyKvEntriesToRows(rows: RequestRow[], entries: Record<string, string>) {
    for (const [k, v] of Object.entries(entries)) {
      const existing = rows.find((r) => r.key.toLowerCase() === k.toLowerCase())
      if (existing) {
        existing.value = v
      } else {
        rows.push({ key: k, value: v })
      }
    }
  }

  function applyStepParamPreset(presetId: string) {
    const preset = PARAM_PRESETS.find((item) => item.id === presetId)
    if (!preset || !currentStep.value) return
    applyKvEntriesToRows(queryParamRows.value, preset.entries)
    syncQueryParamsToStep()
    message.success(t('api_scenario.ui_preset_params_applied', { label: preset.label }))
  }

  function applyStepHeaderPreset(presetId: string) {
    const preset = HEADER_PRESETS.find((item) => item.id === presetId)
    if (!preset || !currentStep.value) return
    applyKvEntriesToRows(headerRows.value, preset.entries)
    syncHeadersToStep()
    message.success(t('api_scenario.ui_preset_headers_applied', { label: preset.label }))
  }

  function applyStepJsonBodyTemplate(templateId: string) {
    const tpl = stepBodyTemplates.value.find((item) => item.id === templateId)
    if (!tpl || !currentStep.value) return
    jsonBodyText.value = tpl.value
    syncJsonTextToStep()
    jsonFieldRows.value = jsonFieldsFromStep(currentStep.value)
    message.success(t('api_scenario.ui_body_template_applied', { label: tpl.label }))
  }

  return {
    stepBodyPickerItems, stepParamPickerItems, stepHeaderPickerItems,
    requestSubTab, jsonEditMode, queryParamRows, headerRows, formBodyRows, jsonFieldRows,
    currentBodyType, jsonBodyText, rawBodyText, jsonError, bearerTokenInput, loadStepIntoEditor,
    addQueryParamRow, removeQueryParamRow, syncQueryParamsToStep, addHeaderRow, removeHeaderRow,
    syncHeadersToStep, handleBodyTypeChange, syncJsonTextToStep, formatCurrentJsonBody,
    switchToJsonFieldsMode, addJsonFieldRow, removeJsonFieldRow, setJsonFieldVar, syncJsonFieldsToStep,
    addFormBodyRow, removeFormBodyRow, syncFormBodyToStep, syncRawBodyToStep, applyBearerTokenToHeader,
    insertVariableIntoUrl, applyStepParamPreset, applyStepHeaderPreset, applyStepJsonBodyTemplate,
  }
}
