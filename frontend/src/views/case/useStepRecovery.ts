import { computed, getCurrentInstance, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { sanitizeStepsForLocalDraft } from '@/utils/recordingDraft'

type Step = {
  action: string
  name: string
  params: Record<string, unknown>
  platform_overrides?: Record<string, unknown>
  ios_preview?: unknown
}
type Content = { name: string; moduleId?: number | null; steps: Step[] }
type Snapshot = Content & { updated: number; revision: string; filtered: boolean }

const expiry = 7 * 24 * 60 * 60 * 1000
const secret = /password|passwd|token|secret|authorization|credential|cookie|api[_-]?key/i

function safeCopy(source: Content, revision: string): Snapshot {
  if (source.steps.length > 300) throw new Error('draft too large')
  const steps = source.steps.map(step => {
    const safe = sanitizeStepsForLocalDraft([step])[0]
    if (!safe) throw new Error('invalid step')
    const copy = { ...step, ...safe }
    // 自动补全会把 Android 输入复制到 iOS 覆盖参数，预览也可能含有同一份明文。
    delete copy.ios_preview
    function redactInput(action: string, source: Record<string, unknown>, target: Record<string, unknown>) {
      if (!['input', 'fill', 'type'].includes(action.trim().toLowerCase()) && !source.sensitive && !source.is_password) return
      for (const key of ['value', 'text', 'input', 'content']) {
        if (key === 'value' && typeof source.strategy === 'string' && source.strategy) continue
        const value = source[key]
        if (value == null) continue
        if (typeof value === 'string' && value) copy.name = copy.name.split(value).join('…')
        target[key] = ''
      }
    }
    redactInput(copy.action, step.params, copy.params)
    if (step.platform_overrides) {
      const overrides: Record<string, unknown> = {}
      for (const [platform, raw] of Object.entries(step.platform_overrides)) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) continue
        const params = { ...raw } as Record<string, unknown>
        const action = String(params._action || '').trim() || copy.action
        redactInput(action, params, params)
        overrides[platform] = params
      }
      copy.platform_overrides = overrides
    }
    return JSON.parse(JSON.stringify(copy, (key, value) => secret.test(key) ? undefined : value))
  })
  const filtered = JSON.stringify(steps) !== JSON.stringify(source.steps)
  return { name: source.name, moduleId: source.moduleId, steps, filtered, revision, updated: Date.now() }
}

// 与录制历史隔离。编辑恢复只存当前标签页，项目、用户、用例/录制记录分别隔离。
export function useStepRecovery(options: {
  platform: 'web' | 'android'
  scope: () => { user?: number | null; project?: number | null; id?: number | null; recording?: number | null }
  active: () => boolean
  content: () => Content
  apply: (snapshot: Content) => void
}) {
  const { t } = useI18n()
  const pending = shallowRef<Snapshot>()
  const note = ref('')
  const storageKey = ref('')
  let timer: ReturnType<typeof setTimeout> | undefined
  let restoredFiltered = false
  let revision = ''
  const baseline = ref('')
  function scopeKey() {
    const { project, user, id, recording } = options.scope()
    return project && user ? ['atp:editor', user, project, options.platform, id || 'new', recording || 0].join(':') : ''
  }
  const serialized = computed(() => {
    if (!storageKey.value || storageKey.value !== scopeKey() || !options.active()) return ''
    return JSON.stringify(options.content())
  })
  const dirty = computed(() => Boolean(serialized.value && serialized.value !== baseline.value))

  function stop() {
    clearTimeout(timer)
    pending.value = undefined
    note.value = ''
    storageKey.value = ''
  }
  // 模块列表可晚于首屏载入，默认选中的模块不应触发未保存提示。
  function defaultModule(id: number | null | undefined) {
    if (!baseline.value || !storageKey.value) return
    const initial: Content = JSON.parse(baseline.value)
    baseline.value = JSON.stringify({ name: initial.name, moduleId: id, steps: initial.steps })
  }
  function forget() {
    if (!storageKey.value) return
    try { sessionStorage.removeItem(storageKey.value) } catch { /* 存储不可用 */ }
  }
  function begin(version = '') {
    clearTimeout(timer)
    pending.value = undefined
    note.value = ''
    storageKey.value = scopeKey()
    restoredFiltered = false
    revision = version
    baseline.value = JSON.stringify(options.content())
    if (!storageKey.value || !options.active()) return
    try {
      const raw = sessionStorage.getItem(storageKey.value)
      if (!raw) return
      const saved: Snapshot = JSON.parse(raw)
      if (!Number.isFinite(saved.updated) || Date.now() - saved.updated > expiry || saved.revision !== revision ||
        typeof saved.name !== 'string' || (saved.moduleId != null && !Number.isInteger(saved.moduleId)) ||
        !Array.isArray(saved.steps) || saved.steps.length > 300 ||
        !saved.steps.every(s => s && typeof s.name === 'string' && typeof s.action === 'string' && s.params && typeof s.params === 'object')) {
        forget()
        return
      }
      pending.value = saved
    } catch { note.value = t('case.editing.cannot_save') }
  }
  function flush() {
    clearTimeout(timer)
    if (!dirty.value || pending.value) return
    try {
      const draft = safeCopy(options.content(), revision)
      if (restoredFiltered) draft.filtered = true
      sessionStorage.setItem(storageKey.value, JSON.stringify(draft))
      note.value = t('case.editing.cached') + (draft.filtered ? ' · ' + t('case.editing.scope') : '')
    } catch { note.value = t('case.editing.cannot_save') }
  }
  function restore() {
    if (!pending.value || scopeKey() !== storageKey.value) return
    const snapshot = pending.value
    pending.value = undefined
    restoredFiltered = snapshot.filtered
    options.apply(snapshot)
    note.value = snapshot.filtered ? t('case.editing.filtered') : t('case.editing.cached')
  }
  function discard() {
    restoredFiltered = false
    forget()
    pending.value = undefined
    note.value = ''
  }
  function saved() {
    clearTimeout(timer)
    if (!pending.value) discard()
    storageKey.value = ''
  }
  function leave() {
    if (!dirty.value) return true
    flush()
    return window.confirm(t('case.editing.leave'))
  }
  function beforeUnload(event: BeforeUnloadEvent) {
    if (!dirty.value) return
    flush()
    event.preventDefault()
    event.returnValue = ''
  }
  watch(serialized, (value, prev) => {
    clearTimeout(timer)
    if (!value || pending.value) return
    if (!dirty.value) {
      if (prev && storageKey.value === scopeKey()) forget()
      note.value = ''
      return
    }
    if (options.content().steps.length > 300) {
      note.value = t('case.editing.cannot_save')
      return
    }
    note.value = t(restoredFiltered ? 'case.editing.filtered' : 'case.editing.dirty')
    timer = setTimeout(flush, 750)
  })
  if (getCurrentInstance()?.appContext.config.globalProperties.$router) {
    onBeforeRouteLeave(leave)
    onBeforeRouteUpdate((to, from) => {
      if (to.query.project_id !== from.query.project_id || to.params.projectId !== from.params.projectId) return leave()
    })
  }
  if (typeof window !== 'undefined') window.addEventListener('beforeunload', beforeUnload)
  if (typeof window !== 'undefined') window.addEventListener('pagehide', flush)
  onBeforeUnmount(() => {
    flush()
    clearTimeout(timer)
    if (typeof window !== 'undefined') window.removeEventListener('beforeunload', beforeUnload)
    if (typeof window !== 'undefined') window.removeEventListener('pagehide', flush)
  })
  return { begin, stop, defaultModule, restore, discard, saved, pending, note, flush, leave, dirty }
}
