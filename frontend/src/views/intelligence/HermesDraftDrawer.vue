<template>
  <a-drawer v-model:open="visible" :title="t('hermes.drafts')" width="min(100%, 38rem)" :closable="!busy" :mask-closable="!busy">
    <a-spin :spinning="busy">
      <a-space direction="vertical" class="draft-fields">
        <a-select :value="selected?.id ?? ''" :options="options" @change="selectDraft" />
        <a-select v-model:value="kind" :options="types" :disabled="!!selected" />
        <template v-if="kind === 'android'">
          <a-input-number v-model:value="caseId" :placeholder="t('hermes.draft_case')" :min="1" :precision="0" :disabled="confirmed" />
          <a-input-number v-model:value="envId" :placeholder="t('hermes.draft_env')" :min="1" :precision="0" :disabled="confirmed" />
        </template>
        <template v-else-if="kind === 'api'">
          <span>{{ t('hermes.draft_api') }}</span>
          <a-textarea v-model:value="apiText" :rows="14" :readonly="confirmed" />
        </template>
        <template v-else>
          <a-input v-model:value="title" :placeholder="t('hermes.draft_name')" :maxlength="256" :readonly="confirmed" />
          <a-input v-if="kind === 'regression'" v-model:value="caseIds" :placeholder="t('hermes.draft_cases')" :readonly="confirmed" />
          <a-textarea v-model:value="content" :rows="12" :readonly="confirmed" />
        </template>
        <a-space v-if="confirmed" wrap>
          <a-tag color="success">{{ t('hermes.draft_done') }} {{ resourceLabel }}</a-tag>
          <a-button v-if="kind === 'summary'" @click="download">{{ t('hermes.draft_download') }}</a-button>
        </a-space>
        <a-space v-else wrap>
          <a-button :type="dirty ? 'primary' : 'default'" :disabled="!dirty || busy" @click="save">{{ t('hermes.draft_save') }}</a-button>
          <a-button v-if="selected" type="primary" :disabled="dirty || busy" @click="confirm">{{ t('hermes.draft_confirm') }}</a-button>
          <a-popconfirm v-if="selected" :title="t('hermes.draft_delete')" @confirm="remove">
            <a-button danger :disabled="busy">{{ t('common.delete') }}</a-button>
          </a-popconfirm>
        </a-space>
      </a-space>
    </a-spin>
  </a-drawer>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { message } from 'ant-design-vue'
import { draftApi, type DraftKind, type ProjectDraft } from '@/api/aiChat'
import { extractApiError } from '@/utils/apiError'
import { downloadBlob } from '@/utils/download'

const props = defineProps<{ projectId: number }>()
const emit = defineEmits<{ confirmed: [] }>()
const { t } = useI18n()
const visible = ref(false)
const busy = ref(false)
const sessions = ref<Awaited<ReturnType<typeof draftApi.list>>>([])
const kinds: DraftKind[] = ['summary', 'api', 'regression', 'android']
const types = computed(() => kinds.map(value => ({ value, label: t(`hermes.draft_type.${value}`) })))
const drafts = computed(() => sessions.value.flatMap(session => session.drafts
  .filter(draft => kinds.includes(draft.draft_type))
  .map(draft => ({ ...draft, session: session.id }))).reverse()
  .sort((a, b) => (b.updated_at ?? b.created_at).localeCompare(a.updated_at ?? a.created_at)))
const selectedId = ref('')
const selected = computed(() => drafts.value.find(item => item.id === selectedId.value))
const confirmed = computed(() => selected.value?.status === 'confirmed')
const resourceLabel = computed(() => {
  const draft = selected.value
  if (!draft || draft.draft_type === 'summary') return ''
  return `#${draft.resource_ids?.join(', #') ?? draft.resource_id}`
})
const options = computed(() => [
  { value: '', label: t('hermes.draft_new') },
  ...drafts.value.map(({ id, draft_type, payload, status }) => {
    const name = payload.title || payload.name || payload.case_id || id.slice(0, 8)
    const state = status === 'confirmed' ? ` · ${t('hermes.draft_done')}` : ''
    return { value: id, label: `${t(`hermes.draft_type.${draft_type}`)} · ${name}${state}` }
  }),
])
const kind = ref<DraftKind>('summary')
const title = ref('')
const content = ref('')
const caseId = ref<number>()
const envId = ref<number>()
const caseIds = ref('')
const apiText = ref('')
const saved = ref('')
const fields = computed(() => JSON.stringify([kind.value, title.value, content.value, caseId.value, envId.value, caseIds.value, apiText.value]))
const dirty = computed(() => !selected.value || saved.value !== fields.value)

function selectDraft(id: unknown) {
  selectedId.value = String(id)
  const draft = selected.value
  const data = draft?.payload ?? {}
  kind.value = draft?.draft_type ?? 'summary'
  title.value = String(data.title ?? data.name ?? '')
  content.value = String(data.content ?? data.description ?? data.summary ?? '')
  caseId.value = Number(data.case_id ?? data.caseId) || undefined
  envId.value = Number(data.env_id) || undefined
  const ids = data.case_ids ?? data.caseIds
  caseIds.value = Array.isArray(ids) ? ids.join(', ') : ''
  apiText.value = JSON.stringify(draft ? data : { name: '', module_id: null, config: { method: 'GET', url: '' } }, null, 2)
  saved.value = fields.value
}

async function perform(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
  } catch (error) {
    message.error(extractApiError(error, t('hermes.action_failed')))
  } finally {
    busy.value = false
  }
}

function open(text = '') {
  visible.value = true
  selectDraft('')
  content.value = text
  const json = text.match(/```json\s*([\s\S]*?)```/i)?.[1] ?? text.trim()
  if (json.startsWith('{') && /"(cases|module_id)"/.test(json)) {
    apiText.value = json
    kind.value = 'api'
  }
  return perform(async () => { sessions.value = await draftApi.list(props.projectId) })
}

function payload(): Record<string, unknown> {
  if (kind.value === 'api') {
    const data = JSON.parse(apiText.value)
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error()
    return data
  }
  if (kind.value === 'android') return { case_id: caseId.value, env_id: envId.value }
  if (kind.value === 'regression') {
    const ids = caseIds.value.trim().split(/[\s,，]+/).map(Number)
    if (!ids.every(id => Number.isSafeInteger(id) && id > 0)) throw new Error()
    return { name: title.value, description: content.value, case_ids: ids }
  }
  return { title: title.value, content: content.value }
}

function save() {
  let data: Record<string, unknown>
  try {
    data = payload()
  } catch {
    message.error(t('hermes.draft_invalid'))
    return
  }
  return perform(async () => {
    const draft = selected.value
    if (draft) {
      const updated = await draftApi.edit(draft.session, props.projectId, draft, data)
      replaceDraft(draft.session, draft.id, updated)
    } else {
      let session = sessions.value.find(item => item.title === 'Hermes Drafts' && item.drafts.length < 20)
      if (!session) {
        const created = await draftApi.start(props.projectId, 'Hermes Drafts')
        sessions.value.unshift(created)
        session = sessions.value[0]
      }
      const created = await draftApi.create(session.id, props.projectId, kind.value, data)
      session.drafts.push(created)
      selectDraft(created.id)
    }
    message.success(t('hermes.draft_saved'))
  })
}

function replaceDraft(sessionId: number, id: string, updated?: ProjectDraft) {
  const session = sessions.value.find(item => item.id === sessionId)
  if (!session) return
  session.drafts = session.drafts.filter(item => item.id !== id)
  if (updated) session.drafts.push(updated)
  selectDraft(updated?.id ?? '')
}

function confirm() {
  const draft = selected.value
  if (!draft || dirty.value || confirmed.value) return
  return perform(async () => {
    const result = await draftApi.confirm(draft.session, props.projectId, draft)
    replaceDraft(draft.session, draft.id, { ...draft, ...result })
    emit('confirmed')
  })
}

function remove() {
  const draft = selected.value
  if (!draft || confirmed.value) return
  return perform(async () => {
    await draftApi.remove(draft.session, props.projectId, draft.id)
    replaceDraft(draft.session, draft.id)
  })
}

function download() {
  downloadBlob(new Blob([content.value], { type: 'text/markdown;charset=utf-8' }), `${title.value || 'Hermes'}.md`)
}

defineExpose({ open })
</script>

<style scoped>
.draft-fields, .draft-fields :deep(.ant-select), .draft-fields :deep(.ant-input-number) { width: 100%; }
</style>
