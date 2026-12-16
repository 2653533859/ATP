<template>
  <div v-if="!loadFailed" ref="el" class="monaco-host" :style="{ height }" />
  <div v-else class="monaco-fallback" :style="{ height }">
    <div class="monaco-fallback-bar">脚本编辑器离线降级模式（基础文本编辑可用）</div>
    <textarea
      class="monaco-fallback-textarea"
      :value="modelValue"
      :readonly="readOnly"
      @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
    />
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import loader from '@monaco-editor/loader'

const props = withDefaults(defineProps<{
  modelValue?: string
  language?: string
  height?: string
  readOnly?: boolean
}>(), {
  modelValue: '',
  language: 'python',
  height: '400px',
  readOnly: false,
})

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const el = ref<HTMLElement>()
const loadFailed = ref(false)
type Disposable = { dispose: () => void }
type EditorInstance = {
  getValue: () => string
  setValue: (value: string) => void
  updateOptions?: (opts: { readOnly?: boolean }) => void
  getModel?: () => (Disposable & { dispose: () => void }) | null
  dispose: () => void
  onDidChangeModelContent: (listener: () => void) => Disposable
}
type MonacoApi = {
  editor: {
    setModelLanguage?: (model: unknown, language: string) => void
  }
}

let monacoApi: MonacoApi | null = null
let editor: EditorInstance | null = null
let contentDisposable: Disposable | null = null
let disposed = false

onMounted(async () => {
  try {
    const monaco = await loader.init()
    if (disposed || !el.value) return
    monacoApi = monaco as unknown as MonacoApi
    const instance = monaco.editor.create(el.value, {
      value: props.modelValue,
      language: props.language,
      theme: 'vs',
      readOnly: props.readOnly,
      minimap: { enabled: false },
      scrollBeyondLastLine: false,
      fontSize: 13,
      tabSize: 4,
      automaticLayout: true,
      lineNumbers: 'on',
      renderLineHighlight: 'line',
    })
    if (disposed) {
      instance.dispose()
      return
    }
    editor = instance
    contentDisposable = instance.onDidChangeModelContent(() => {
      emit('update:modelValue', instance.getValue())
    })
  } catch {
    if (!disposed) {
      loadFailed.value = true
    }
  }
})

watch(() => props.modelValue, (v) => {
  const next = v ?? ''
  if (editor && editor.getValue() !== next) {
    editor.setValue(next)
  }
})

watch(() => props.readOnly, (val) => {
  editor?.updateOptions?.({ readOnly: Boolean(val) })
})

watch(() => props.language, (lang) => {
  if (!editor || !monacoApi?.editor?.setModelLanguage) return
  const model = editor.getModel?.()
  if (model) {
    monacoApi.editor.setModelLanguage(model, lang)
  }
})

onBeforeUnmount(() => {
  disposed = true
  contentDisposable?.dispose()
  contentDisposable = null
  const model = editor?.getModel?.()
  editor?.dispose()
  model?.dispose()
  editor = null
  monacoApi = null
})
</script>

<style scoped>
.monaco-host {
  width: 100%;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  overflow: hidden;
}
.monaco-fallback {
  display: flex;
  flex-direction: column;
  width: 100%;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-xs);
  overflow: hidden;
  background: var(--c-bg-surface);
}
.monaco-fallback-bar {
  padding: 4px 10px;
  font-size: 12px;
  color: var(--c-text-secondary);
  border-bottom: 1px solid var(--c-border);
  background: var(--c-bg-subtle);
}
.monaco-fallback-textarea {
  flex: 1;
  width: 100%;
  padding: 10px 12px;
  border: none;
  outline: none;
  resize: none;
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.5;
  color: var(--c-text);
  background: var(--c-bg-surface);
}
</style>
