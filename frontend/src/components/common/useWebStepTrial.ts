import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { webRecordingApi, type WebRecordingStartPayload, type WebRecordingStep } from '@/api'
import { normalizeRecordingUrl, recordingErrorMessage } from '@/utils/webRecording'

export type TrialSettings = Omit<WebRecordingStartPayload, 'project_id' | 'replay_steps' | 'save_storage_state'>
type Step = WebRecordingStep & { _key: number }
type Result = { state: 'passed' | 'failed' | 'running'; label: string }
const allowed = new Set(['goto', 'click', 'fill', 'hover', 'select', 'press', 'wait', 'assert_visible', 'assert_text'])

export function useWebStepTrial(
  settings: () => TrialSettings | undefined,
  project: () => number | null | undefined,
  steps: () => Step[],
  select: (i: number) => void,
) {
  const { t } = useI18n()
  const session = ref('')
  const busy = ref(false)
  const stopping = ref(false)
  const results = ref<Record<number, Result>>({})
  const error = ref('')
  const summary = ref('')
  let generation = 0
  let disposed = false

  let closing = false
  let releaseFailed = false
  async function end(unloading = false) {
    ++generation
    const id = session.value
    summary.value = ''
    if (!id || (closing && !unloading)) return
    closing = true
    try {
      await webRecordingApi.releaseTrial(id, unloading)
      if (session.value === id) {
        session.value = ''
        if (releaseFailed) error.value = ''
        releaseFailed = false
      }
    } catch {
      if (!disposed && session.value === id) {
        releaseFailed = true
        error.value = t('case.editing.close_failed')
      }
    } finally {
      closing = false
    }
  }

  function pageHide() { void end(true) }
  if (typeof window !== 'undefined') window.addEventListener('pagehide', pageHide)
  function invalidate() {
    results.value = {}
    if (!releaseFailed) error.value = ''
    summary.value = ''
    if (busy.value) void end()
  }
  watch(() => JSON.stringify([settings(), project()]), () => {
    invalidate()
    if (session.value) void end()
  })
  watch(steps, invalidate, { deep: true })
  onBeforeUnmount(() => {
    disposed = true
    if (typeof window !== 'undefined') window.removeEventListener('pagehide', pageHide)
    void end()
  })

  async function run(index: number, fromHere: boolean) {
    const config = settings()
    const projectId = project()
    const list = steps().slice(index, fromHere ? undefined : index + 1)
    if (busy.value || closing || !projectId || !config || !list.length) return
    if (releaseFailed) {
      error.value = t('case.editing.close_failed')
      return
    }
    const epoch = ++generation
    busy.value = true
    stopping.value = false
    error.value = ''
    summary.value = ''
    const next = { ...results.value }
    for (const step of list) delete next[step._key]
    results.value = next
    let current = 0
    const active = () => !disposed && epoch === generation
    try {
      const navigate = (raw: unknown) => {
        const value = String(raw ?? '').trim()
        if (!value) throw new Error(t('case.editing.url'))
        if (!value.startsWith('/')) return normalizeRecordingUrl(value)
        if (!config.start_url || config.start_url.startsWith('/') || config.start_url.includes('{{')) throw new Error(t('case.editing.url'))
        return normalizeRecordingUrl(new URL(value, normalizeRecordingUrl(config.start_url)).href)
      }
      for (const step of list) {
        const p = step.params || {}
        if (!allowed.has(step.action) || JSON.stringify(p).includes('{{') ||
            (['click', 'fill', 'hover', 'select', 'assert_visible'].includes(step.action) && !String(p.selector || '').trim()) ||
            (step.action === 'assert_text' && !String(p.text || '').trim()) ||
            (step.action === 'press' && !String(p.key || '').trim())) {
          throw new Error(t('case.editing.unsupported', { n: index + current + 1 }))
        }
        if (step.action === 'goto') navigate(p.url)
        current++
      }
      current = 0
      for (const step of list) {
        if (!active() || stopping.value) break
        const params = { ...step.params }
        if (step.action === 'goto') params.url = navigate(params.url)
        results.value[step._key] = { state: 'running', label: t('case.editing.running') }
        const firstNavigation = !session.value && step.action === 'goto'
        if (!session.value) {
          const start = firstNavigation ? String(params.url) : config.start_url
          if (!start || start.includes('{{')) throw new Error(t('case.editing.url'))
          const result = await webRecordingApi.start({
            ...config, start_url: navigate(start), project_id: projectId,
            auto_assert: false, source: 'case_drawer', trial_only: true,
          })
          if (!active()) {
            session.value = result.id
            await end()
            return
          }
          session.value = result.id
          if (result.status !== 'recording' || result.error) throw new Error(result.error || t('case.drawer.web.recorder.error'))
        }
        if (!firstNavigation) {
          if (stopping.value) {
            delete results.value[step._key]
            break
          }
          const reply = await webRecordingApi.interact(session.value, 'trial_step', { action: step.action, params })
          if (!active()) return
          if (!reply.ok) throw new Error(t('case.drawer.web.recorder.error'))
        }
        results.value[step._key] = { state: 'passed', label: t('case.editing.passed') }
        current++
      }
      if (active()) summary.value = t(stopping.value ? 'case.editing.stopped' : 'case.editing.completed', { n: current })
    } catch (err) {
      if (!active()) return
      const failed = list[current]
      error.value = t('case.editing.fail', { n: index + current + 1 }) + ' · ' + recordingErrorMessage(err, t('case.drawer.web.recorder.error'))
      if (failed) {
        results.value[failed._key] = { state: 'failed', label: error.value }
        select(index + current)
      }
      await end()
    } finally {
      busy.value = false
      stopping.value = false
    }
  }

  return { run, end: () => end(), busy, stopping, results, error, summary, connected: computed(() => Boolean(session.value)) }
}
