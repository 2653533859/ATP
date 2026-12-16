<template>
  <a-button size="small" @click="review">{{ t('mobile_special.explore_review') }}</a-button>
  <a-modal v-model:open="open" :title="t('mobile_special.explore_review')" :confirm-loading="saving"
    :ok-text="t('mobile_special.explore_save')" :ok-button-props="{ disabled: !selected.length || selected.length > 500 }" @ok="save">
    <p>{{ t('mobile_special.explore_hint', { skipped: path.skipped, count: selected.length }) }}</p>
    <a-empty v-if="!path.steps.length" :description="t('mobile_special.explore_empty')" />
    <a-checkbox-group v-else v-model:value="selected" class="gestures">
      <a-checkbox v-for="(step, index) in path.steps" :key="index" :value="index">
        {{ index + 1 }} · {{ step.action }} {{ step.name }}
      </a-checkbox>
    </a-checkbox-group>
  </a-modal>
</template>

<script setup lang="ts">
import { message } from 'ant-design-vue'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { recordingRecordApi, type MobileRunEventItem, type MobileSpecialRunItem } from '@/api'
import { explorationPath } from './explorationPath'

const props = defineProps<{ run: MobileSpecialRunItem; projectId: number; events: MobileRunEventItem[] }>()
const { t } = useI18n()
const open = ref(false)
const saving = ref(false)
const path = ref<ReturnType<typeof explorationPath>>({ steps: [], skipped: 0 })
const selected = ref<number[]>([])

function review() {
  path.value = explorationPath(props.events.filter(event => event.run_id === props.run.id))
  selected.value = path.value.steps.slice(0, 500).map((_, index) => index)
  open.value = true
}

async function save() {
  const steps = path.value.steps.filter((_, index) => selected.value.includes(index))
  if (saving.value || !steps.length || steps.length > 500) return
  saving.value = true
  try {
    await recordingRecordApi.create({
      project_id: props.projectId,
      kind: 'android',
      source: 'exploration',
      status: 'saved',
      title: t('mobile_special.explore_title', { id: props.run.id, app: props.run.app_package || '' }),
      summary: { run_id: props.run.id, package: props.run.app_package, seed: props.run.config_snapshot?.monkey_seed },
      steps,
    })
    message.success(t('mobile_special.explore_saved'))
    open.value = false
  } catch {
    message.error(t('mobile_special.explore_failed'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.gestures {
  display: grid;
  gap: var(--space-2);
  font-family: var(--font-mono);
  max-height: 50vh;
  overflow-y: auto;
}
</style>
