import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAuthStore } from '@/stores/auth'

import { useScenarioDraft } from './useScenarioDraft'

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))

describe('useScenarioDraft', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  it('partitions scenario drafts by user id and refuses anonymous storage access', () => {
    const auth = useAuthStore()
    const draft = useScenarioDraft(() => 5)
    draft.steps.value = [{ uid: 's1', name: '匿名草稿', headers: { Authorization: 'Secret' } } as any]
    draft.saveDraftToStorage()
    expect(localStorage.length).toBe(0)

    auth.user = { id: 10, username: 'alice', email: 'a@example.com', role: 'engineer' }
    draft.steps.value = [{ uid: 's1', name: '用户10草稿', headers: { Authorization: 'Bearer A' } } as any]
    draft.saveDraftToStorage()
    expect(localStorage.getItem('atp_api_scenario_draft_10_5')).toContain('Bearer A')

    // Switch to user 11: must NOT restore user 10's draft
    auth.user = { id: 11, username: 'bob', email: 'b@example.com', role: 'engineer' }
    const draftBob = useScenarioDraft(() => 5)
    expect(draftBob.restoreDraftFromStorage()).toBe(false)
    expect(draftBob.steps.value).toEqual([])
  })
})
