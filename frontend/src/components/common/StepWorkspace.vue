<template>
  <div ref="root" class="step-workspace" :class="{ 'is-split': split }">
    <div v-if="studio" class="history-bar" data-testid="step-history">
      <a-button size="small" type="text" :disabled="!canUndo || busy" data-testid="step-undo" @click="undo">
        <UndoOutlined /> {{ t('case.editing.undo') }}
      </a-button>
      <a-button size="small" type="text" :disabled="!canRedo || busy" data-testid="step-redo" @click="redo">
        <RedoOutlined /> {{ t('case.editing.redo') }}
      </a-button>
      <a-button v-if="split && modelValue.length" size="small" :disabled="busy" :aria-pressed="multi" data-testid="step-multi" @click="toggleMulti">
        {{ t(multi ? 'case.editing.exit' : 'case.editing.multi') }}
      </a-button>
      <template v-if="split && multi">
        <a-checkbox :checked="checked.length === modelValue.length" :indeterminate="!!checked.length && checked.length < modelValue.length" @change="checkAll">
          {{ t('case.editing.all') }}
        </a-checkbox>
        <span>{{ t('case.editing.count', { n: checked.length }) }}</span>
        <a-button size="small" :disabled="!checked.length || busy" data-testid="batch-copy" @click="batchCopy">{{ t('case.editing.copy') }}</a-button>
        <a-button size="small" danger :disabled="!checked.length || busy" data-testid="batch-delete" @click="batchDelete">{{ t('case.editing.remove') }}</a-button>
      </template>
      <a-tooltip v-else :title="t('case.editing.shortcuts')">
        <span class="shortcut-hint" tabindex="0">{{ t('case.editing.keys') }} · Ctrl / ⌘ Z</span>
      </a-tooltip>
    </div>
    <aside v-if="split" class="outline">
      <div class="outline-top">
        <strong>{{ t('case.studio.steps') }} · {{ modelValue.length }}</strong>
        <a-button v-if="hasRecorder" type="link" size="small" @click="recording = !recording">
          {{ recording ? t('case.studio.parameters') : t('case.android_editor.visual_title') }}
        </a-button>
      </div>
      <draggable
        :disabled="busy || multi" :model-value="modelValue" item-key="_key" handle=".drag-handle"
        @update:model-value="reorder"
      >
        <template #item="{ element, index }">
          <div class="outline-row" :class="{ current: index === selectedIndex, muted: element.disabled }">
            <input
              v-if="multi"
              type="checkbox"
              :aria-label="t('case.editing.choose', { n: index + 1 })"
              :value="element._key"
              v-model="checked"
            />
            <HolderOutlined v-else class="drag-handle" />
            <button type="button" :aria-pressed="index === selectedIndex" @focus="selectedKey = element._key" @click="selectStep(index)">
              <span
                v-if="results?.[element._key]"
                class="trial-indicator"
                :class="results[element._key].state"
                :title="results[element._key].label"
              >{{ t('case.editing.' + results[element._key].state) }}</span>
              <span class="ordinal">{{ String(index + 1).padStart(2, '0') }}</span>
              <span class="outline-name">
                <strong>{{ element.name || actionLabel(element.action) }}</strong>
                <small v-if="element.disabled || (element.name && element.name !== actionLabel(element.action))">{{ actionLabel(element.action) }}{{ element.disabled ? ' · ' + t('common.disabled') : '' }}</small>
              </span>
            </button>
          </div>
        </template>
      </draggable>
      <p v-if="!modelValue.length" class="outline-empty">{{ t('case.studio.first_hint') }}</p>
    </aside>
    <section class="properties">
      <div v-if="hasRecorder" v-show="!split || recording">
        <slot name="recorder" />
      </div>
      <template v-if="split">
        <template v-if="!recording || !hasRecorder">
          <div v-if="selected" :key="selected._key">
            <div class="outline-top">
              <strong>{{ t('case.studio.step', { index: selectedIndex + 1 }) }}</strong>
              <div class="move-actions" :inert="busy">
                <a-button size="small" type="text" :aria-label="t('case.studio.up')" :disabled="!selectedIndex" @click="move(-1)"><ArrowUpOutlined /></a-button>
                <a-button size="small" type="text" :aria-label="t('case.studio.down')" :disabled="selectedIndex === modelValue.length - 1" @click="move(1)"><ArrowDownOutlined /></a-button>
                <a-button size="small" type="text" @click="emit('duplicate', selectedIndex)"><CopyOutlined /> {{ t('case.actions.copy') }}</a-button>
              </div>
            </div>
            <slot name="item" :element="selected" :index="selectedIndex" />
          </div>
          <div v-else class="start">
            <strong>{{ t('case.studio.first') }}</strong>

            <div class="start-actions">
              <slot name="start" />
              <a-button @click="emit('add')"><PlusOutlined /> {{ t('case.studio.manual') }}</a-button>
            </div>
          </div>
        </template>
      </template>
      <template v-else>
        <a-empty v-if="!modelValue.length" :description="t('case.lowcode_editor.empty')" />
        <draggable v-else :disabled="busy" :model-value="modelValue" item-key="_key" handle=".drag-handle" @update:model-value="reorder">
          <template #item="{ element, index }">
            <div><slot name="item" :element="element" :index="index" /></div>
          </template>
        </draggable>
      </template>
    </section>
  </div>
</template>

<script setup lang="ts" generic="T extends { _key: number; action: string; name: string; disabled?: boolean }">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useStepHistory } from './useStepHistory'
import { UndoOutlined, RedoOutlined, ArrowUpOutlined, ArrowDownOutlined, CopyOutlined, HolderOutlined, PlusOutlined } from '@ant-design/icons-vue'
import draggable from 'vuedraggable'

const props = defineProps<{
  modelValue: T[]
  actions: Array<{ label: string; value: string }>
  studio?: boolean
  allocateKey: () => number
  busy?: boolean
  results?: Record<number, { state: 'passed' | 'failed' | 'running' | 'skipped'; label: string }>
  split?: boolean
  hasRecorder?: boolean
}>()
const emit = defineEmits<{ reorder: [items: T[]]; add: []; duplicate: [index: number] }>()
const { t } = useI18n()
const root = ref<HTMLElement>()
const selectedKey = ref<number>()
const recording = ref(false)
const selectedIndex = computed(() => Math.max(0, props.modelValue.findIndex(item => item._key === selectedKey.value)))
const selected = computed(() => props.modelValue[selectedIndex.value])
const actionLabel = (action: string) => props.actions.find(item => item.value === action)?.label ?? action

const { undo, redo, canUndo, canRedo } = useStepHistory(() => props.modelValue, reorder, () => Boolean(props.studio))
const checked = ref<number[]>([])
const multi = ref(false)
function toggleMulti() {
  multi.value = !multi.value
  checked.value = []
}
function checkAll() {
  checked.value = checked.value.length === props.modelValue.length ? [] : props.modelValue.map(step => step._key)
}
watch(() => props.split, () => { multi.value = false; checked.value = [] })
function batchCopy() {
  const chosen = new Set(checked.value)
  const items = props.modelValue.slice()
  const copies: T[] = []
  let after = 0
  items.forEach((item, index) => {
    if (!chosen.has(item._key)) return
    const copy = JSON.parse(JSON.stringify(item)) as T
    copy._key = props.allocateKey()
    copies.push(copy)
    after = index + 1
  })
  if (!copies.length) return
  items.splice(after, 0, ...copies)
  reorder(items)
  checked.value = copies.map(item => item._key)
}
function batchDelete() {
  const chosen = new Set(checked.value)
  if (!chosen.size) return
  reorder(props.modelValue.filter(item => !chosen.has(item._key)))
  checked.value = []
}
function shortcut(event: KeyboardEvent) {
  if (!props.studio || props.busy || event.defaultPrevented || event.isComposing) return
  const target = event.target as HTMLElement
  if (target.closest('input, textarea, select, [contenteditable=true], .ant-select, .monaco-editor')) return
  const key = event.key.toLowerCase()
  const ctrl = event.ctrlKey || event.metaKey
  if (ctrl && key === 'z') event.shiftKey ? redo() : undo()
  else if (ctrl && key === 'y') redo()
  else if (props.split && target.closest('.outline-row') && selected.value) {
    if (event.altKey && key === 'arrowup') move(-1)
    else if (event.altKey && key === 'arrowdown') move(1)
    else if (ctrl && key === 'd') {
      if (multi.value) batchCopy()
      else emit('duplicate', selectedIndex.value)
    } else if (key === 'delete') {
      if (multi.value) batchDelete()
      else reorder(props.modelValue.filter(item => item._key !== selected.value._key))
    } else return
  } else return
  event.preventDefault()
  event.stopPropagation()
}

function selectStep(index: number, reveal = false) {
  recording.value = false
  selectedKey.value = props.modelValue[index]?._key
  nextTick(() => {
    if (!reveal) {
      if (props.split && root.value && root.value.clientWidth < 776) {
        root.value.querySelector('.properties')?.scrollIntoView?.({ block: 'nearest' })
      }
      return
    }
    const container = root.value
    const card = props.split ? container?.querySelector('.properties') : container?.querySelectorAll('.step-card')[index]
    card?.scrollIntoView?.({ block: 'nearest' })
    card?.querySelector<HTMLInputElement>('.ant-card-body input:not([disabled])')?.focus()
  })
}
function showRecorder() {
  recording.value = true
  nextTick(() => root.value?.querySelector('.visual-recorder')?.scrollIntoView?.({ block: 'nearest' }))
}
function reorder(items: T[]) {
  emit('reorder', items)
}
function move(direction: number) {
  const from = selectedIndex.value
  const to = from + direction
  const copy = props.modelValue.slice()
  if (!copy[to]) return
  copy.splice(to, 0, ...copy.splice(from, 1))
  reorder(copy)
}
watch(() => props.hasRecorder, available => {
  recording.value = Boolean(available && !props.modelValue.length)
}, { immediate: true })

// 按内部键跟踪选择，排序不改变编辑对象。插入后定位新步骤，删除后选择相邻步骤。
watch(() => props.modelValue.map(item => item._key), (keys, old = []) => {
  if (!keys.length) multi.value = false
  const valid = new Set(keys)
  checked.value = checked.value.filter(key => valid.has(key))
  const previousIndex = old.indexOf(selectedKey.value ?? -1)
  const existing = new Set(old)
  const added = keys.find(key => !existing.has(key))
  if (added != null) {
    selectedKey.value = added
  } else if (selectedKey.value == null || !keys.includes(selectedKey.value)) {
    selectedKey.value = keys[Math.max(0, Math.min(previousIndex, keys.length - 1))]
  }
  if (props.split && keys.length) nextTick(() => {
    if (added != null && (old.length || keys.length === 1) && !recording.value && root.value && root.value.clientWidth < 776) {
      root.value.querySelector('.properties')?.scrollIntoView?.({ block: 'nearest' })
    }
    const row = root.value?.querySelector<HTMLElement>('.outline-row.current')
    if (!row) return
    const panel = row.closest<HTMLElement>('.outline')
    if (!panel) return
    const r = row.getBoundingClientRect()
    const p = panel.getBoundingClientRect()
    if (r.bottom > p.bottom) panel.scrollTop += r.bottom - p.bottom
    if (r.top < p.top + 44) panel.scrollTop += r.top - p.top - 44
  })
}, { immediate: true })
defineExpose({ selectStep, showRecorder, shortcut })
</script>

<style scoped>
.step-workspace { min-width: 0; }
.history-bar {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border-bottom: 1px solid var(--c-border);
  color: var(--c-text-secondary);
  font-size: 12px;
}
.shortcut-hint { margin-left: auto; cursor: help; }
.trial-indicator { font-size: 11px; white-space: nowrap; color: var(--c-text-secondary); }
.trial-indicator.failed { color: var(--c-error); }
.trial-indicator.passed { color: var(--c-success); }
.trial-indicator.running { color: var(--c-primary); }
.outline-row input { accent-color: var(--c-primary); }
.is-split {
  display: grid;
  grid-template-columns: minmax(230px, 32%) minmax(0, 1fr);
  border: 1px solid var(--c-border);
  border-radius: var(--radius-md);
  overflow: clip;
  grid-template-rows: auto 1fr;
  min-height: 290px;
}
.outline { min-width: 0; max-height: 65dvh; overflow: auto; background: var(--c-bg-subtle); }
.outline-top, .outline-row, .outline-row button, .move-actions, .start-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.outline-top {
  min-height: 46px;
  justify-content: space-between;
  padding: 9px 14px;
  border-bottom: 1px solid var(--c-border);
  font-size: 13px;
  flex-wrap: wrap;
}
.outline .outline-top { position: sticky; top: 0; z-index: 1; background: var(--c-bg-subtle); }
.outline-row { padding-left: 10px; border-bottom: 1px solid var(--c-border-subtle); }
.outline-row.current { background: var(--c-primary-soft); box-shadow: inset 3px 0 var(--c-primary); }
.outline-row.muted { opacity: .65; }
.drag-handle { cursor: grab; color: var(--c-text-tertiary); touch-action: none; }
.outline-row button {
  flex: 1;
  min-width: 0;
  padding: 10px 8px;
  border: 0;
  background: transparent;
  color: var(--c-text);
  cursor: pointer;
  text-align: left;
}
.outline-row button:hover { color: var(--c-primary); }
.ordinal { font: 12px var(--font-mono); color: var(--c-text-secondary); }
.outline-name { min-width: 0; }
.outline-name strong, .outline-name small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.outline-name strong { font-size: 13px; font-weight: 500; }
.outline-name small, .ordinal { color: var(--c-text-secondary); font-size: 12px; }
.outline-empty { padding: 18px 14px; font-size: 13px; color: var(--c-text-secondary); }
.properties { min-width: 0; }
.is-split .properties { border-left: 1px solid var(--c-border); padding: 0 16px 12px; }
.properties .outline-top { padding-inline: 0; }
.start { text-align: center; padding: 52px 10px; }
.start strong { display: block; margin-bottom: 18px; font-size: 17px; }
.start-actions { justify-content: center; flex-wrap: wrap; }
@container studio (max-width: 775px) {
  .is-split { grid-template-columns: minmax(0, 1fr); }
  .outline { max-height: 184px; }
  .is-split .properties { border: 0; border-top: 1px solid var(--c-border); padding-inline: 10px; }
  .start { padding: 22px 0; }
}
</style>
