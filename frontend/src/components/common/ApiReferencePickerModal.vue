<template>
  <a-modal
    :open="open"
    :title="textOnly ? '插入引用（标量值）' : '插入引用'"
    width="680px"
    @update:open="emit('update:open', $event)"
    @cancel="emit('update:open', false)"
  >
    <a-tabs v-model:activeKey="activeTab" size="small">
      <a-tab-pane key="steps" tab="前序步骤响应">
        <a-input-search
          v-model:value="filterText"
          placeholder="搜索字段名或 JSONPath"
          allow-clear
          size="small"
          style="margin-bottom: 10px"
        />
        <div v-if="filteredTreeData.length" class="ref-tree-box">
          <a-tree
            :tree-data="filteredTreeData"
            default-expand-all
            block-node
            :selected-keys="selectedNodeKey ? [selectedNodeKey] : []"
            @select="handleTreeSelect"
          >
            <template #title="{ dataRef }">
              <div class="ref-tree-row" :class="{ 'is-disabled': dataRef.disabled }">
                <span class="ref-node-label">{{ dataRef.title }}</span>
                <code v-if="dataRef.path" class="ref-node-path">{{ dataRef.path }}</code>
                <span v-if="dataRef.existingVar" class="ref-var-badge">{{ formatToken(dataRef.existingVar) }}</span>
                <span v-if="dataRef.preview" class="ref-node-preview">{{ dataRef.preview }}</span>
              </div>
            </template>
          </a-tree>
        </div>
        <a-empty v-else description="暂无可用的前序步骤响应，请先添加步骤并调试或配置提取变量" />

        <div v-if="selectedField" class="ref-selection-detail">
          <div class="ref-selection-header">
            <code>{{ selectedField.path }}</code>
            <a-button v-if="selectedField.preview" type="link" size="small" @click="copyPreview">复制示例值</a-button>
          </div>
          <p v-if="selectedField.disabled" class="ref-warn-text">
            当前输入位置仅支持文本或单个标量值，不能引用整个对象或数组，请展开选择其内部具体字段。
          </p>
          <div v-else class="ref-var-name-row">
            <span>引用变量名:</span>
            <a-input
              v-model:value="customVarName"
              size="small"
              style="width: 220px"
              placeholder="如 token / user_id"
            />
            <span class="ref-hint">
              {{ selectedField.existingVar ? '将复用已有提取变量' : '确认后将自动在前序步骤创建该提取变量' }}
            </span>
          </div>
          <pre v-if="selectedField.preview" class="ref-preview-pre">{{ selectedField.preview }}</pre>
        </div>
      </a-tab-pane>

      <a-tab-pane key="env" tab="环境变量">
        <div v-if="envVariables.length" class="ref-var-list">
          <div
            v-for="ev in envVariables"
            :key="ev.key"
            class="ref-var-item"
            @click="chooseSimple('env', `{{${ev.key}}}`)"
          >
            <code class="ref-var-token">{{ formatToken(ev.key) }}</code>
            <span class="ref-var-val">{{ ev.is_secret ? '敏感变量（执行时解密注入）' : (ev.value || ev.description || '—') }}</span>
            <a-button type="link" size="small">选择</a-button>
          </div>
        </div>
        <div v-else class="ref-empty-env">
          <span>当前环境暂无变量。</span>
          <a-button type="link" size="small" @click="handleManageEnv">查看环境变量</a-button>
        </div>
      </a-tab-pane>

      <a-tab-pane key="dynamic" tab="内置动态变量">
        <div class="ref-var-list">
          <div
            v-for="dv in dynamicPresets"
            :key="dv.token"
            class="ref-var-item"
            @click="chooseSimple('dynamic', dv.token)"
          >
            <code class="ref-var-token">{{ dv.token }}</code>
            <span class="ref-var-val">{{ dv.label }}</span>
            <a-button type="link" size="small">选择</a-button>
          </div>
        </div>
      </a-tab-pane>
    </a-tabs>

    <template #footer>
      <a-space>
        <a-button @click="emit('update:open', false)">取消</a-button>
        <a-button
          v-if="activeTab === 'steps'"
          type="primary"
          :disabled="!selectedField || selectedField.disabled || !effectiveVarName"
          @click="confirmStepSelection"
        >
          引用此字段
        </a-button>
      </a-space>
    </template>
  </a-modal>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { message } from 'ant-design-vue'

export interface UpstreamFieldItem {
  path: string
  displayValue: string
  valueType: 'string' | 'number' | 'boolean' | 'object' | 'array' | 'null'
}

export interface UpstreamStepSource {
  stepUid: string
  stepIndex: number
  stepName: string
  fields: UpstreamFieldItem[]
  extractions: Array<{ variable: string; expression: string }>
}

export interface RefPickPayload {
  kind: 'step_field' | 'env' | 'dynamic'
  token: string
  stepUid?: string
  path?: string
  suggestedVarName?: string
}

const props = withDefaults(
  defineProps<{
    open: boolean
    upstreamSources: UpstreamStepSource[]
    envVariables?: Array<{ key: string; value: string; is_secret?: boolean; description?: string }>
    dynamicPresets?: ReadonlyArray<{ token: string; label: string }>
    textOnly?: boolean
    preferredTab?: 'steps' | 'env' | 'dynamic'
  }>(),
  {
    envVariables: () => [],
    dynamicPresets: () => [],
    textOnly: false,
    preferredTab: 'steps',
  },
)

const emit = defineEmits<{
  'update:open': [value: boolean]
  select: [payload: RefPickPayload]
  'manage-env': []
}>()

interface TreeNodeData {
  key: string
  title: string
  stepUid: string
  stepIndex: number
  path?: string
  preview?: string
  valueType?: UpstreamFieldItem['valueType']
  existingVar?: string
  disabled?: boolean
  selectable?: boolean
  children?: TreeNodeData[]
}

const activeTab = ref<'steps' | 'env' | 'dynamic'>('steps')
const filterText = ref('')
const selectedNodeKey = ref('')
const selectedField = ref<TreeNodeData | null>(null)
const customVarName = ref('')

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      activeTab.value = props.preferredTab || 'steps'
      filterText.value = ''
      selectedNodeKey.value = ''
      selectedField.value = null
      customVarName.value = ''
    }
  },
)

function formatToken(name: string): string {
  return `{{${name}}}`
}

function deriveVarName(stepIndex: number, path: string): string {
  const leaf = path.replace(/^\$\.?/, '').split('.').pop() || 'val'
  const cleaned = leaf.replace(/\[\d+\]/g, '').replace(/[^a-zA-Z0-9_]/g, '_') || 'val'
  return `step${stepIndex + 1}_${cleaned}`
}

const filteredTreeData = computed<TreeNodeData[]>(() => {
  const kw = filterText.value.trim().toLowerCase()
  const groups: TreeNodeData[] = []

  for (const src of props.upstreamSources) {
    const extByPath = new Map(
      (src.extractions || [])
        .filter((ex) => ex.expression && ex.variable)
        .map((ex) => [ex.expression.trim(), ex.variable.trim()]),
    )
    const leafNodes: TreeNodeData[] = []

    for (const field of src.fields || []) {
      const existingVar = extByPath.get(field.path)
      if (kw && !field.path.toLowerCase().includes(kw) && !(existingVar || '').toLowerCase().includes(kw)) {
        continue
      }
      const isContainer = field.valueType === 'object' || field.valueType === 'array'
      leafNodes.push({
        key: `${src.stepUid}::${field.path}`,
        title: field.path.split('.').pop() || field.path,
        stepUid: src.stepUid,
        stepIndex: src.stepIndex,
        path: field.path,
        preview: field.displayValue,
        valueType: field.valueType,
        existingVar,
        disabled: Boolean(props.textOnly && isContainer),
        selectable: true,
      })
    }

    // Fallback nodes for manually configured extractions that don't have debug fields yet
    for (const ext of src.extractions || []) {
      const expr = (ext.expression || '').trim()
      const varName = (ext.variable || '').trim()
      if (!varName) continue
      const alreadyListed = leafNodes.some((node) => node.path === expr && node.existingVar === varName)
      if (alreadyListed) continue
      if (kw && !varName.toLowerCase().includes(kw) && !expr.toLowerCase().includes(kw)) continue
      leafNodes.push({
        key: `${src.stepUid}::ext::${varName}`,
        title: varName,
        stepUid: src.stepUid,
        stepIndex: src.stepIndex,
        path: expr || `{{${varName}}}`,
        preview: expr,
        valueType: 'string',
        existingVar: varName,
        disabled: false,
        selectable: true,
      })
    }

    if (leafNodes.length) {
      groups.push({
        key: `group::${src.stepUid}`,
        title: `${src.stepIndex + 1}. ${src.stepName}`,
        stepUid: src.stepUid,
        stepIndex: src.stepIndex,
        selectable: false,
        disabled: true,
        children: leafNodes,
      })
    }
  }
  return groups
})

const effectiveVarName = computed(() =>
  customVarName.value.trim().replace(/^\{\{|\}\}$/g, ''),
)

function handleTreeSelect(
  keys: Array<string | number>,
  info: { node?: { dataRef?: Record<string, unknown> } },
) {
  const node = info?.node?.dataRef as TreeNodeData | undefined
  if (!node || !node.path) return
  selectedNodeKey.value = String(keys[0] || node.key)
  selectedField.value = node
  customVarName.value = node.existingVar || deriveVarName(node.stepIndex, node.path)
}

function confirmStepSelection() {
  if (!selectedField.value || selectedField.value.disabled || !effectiveVarName.value) return
  const varName = effectiveVarName.value
  emit('select', {
    kind: 'step_field',
    token: `{{${varName}}}`,
    stepUid: selectedField.value.stepUid,
    path: selectedField.value.path,
    suggestedVarName: varName,
  })
  emit('update:open', false)
}

function chooseSimple(kind: 'env' | 'dynamic', token: string) {
  emit('select', { kind, token })
  emit('update:open', false)
}

function handleManageEnv() {
  emit('update:open', false)
  emit('manage-env')
}

async function copyPreview() {
  if (!selectedField.value?.preview) return
  try {
    await navigator.clipboard.writeText(selectedField.value.preview)
    message.success('已复制示例值')
  } catch {
    message.warning('复制失败，请手动选中复制')
  }
}
</script>

<style scoped>
.ref-tree-box {
  max-height: 290px;
  overflow-y: auto;
  border: 1px solid var(--c-border);
  border-radius: var(--radius-sm);
  padding: 6px 8px;
  background: var(--c-bg-subtle);
}

.ref-tree-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 12px;
}

.ref-tree-row.is-disabled {
  opacity: 0.55;
}

.ref-node-label {
  font-weight: 600;
  color: var(--c-text);
  flex-shrink: 0;
}

.ref-node-path {
  font-size: 11px;
  color: var(--c-primary);
}

.ref-var-badge {
  font-size: 11px;
  padding: 0 5px;
  border-radius: var(--radius-xs);
  background: var(--c-primary-soft);
  color: var(--c-primary);
  font-family: monospace;
}

.ref-node-preview {
  color: var(--c-text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}

.ref-selection-detail {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--c-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ref-selection-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.ref-var-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
}

.ref-hint {
  font-size: 11.5px;
  color: var(--c-text-tertiary);
}

.ref-warn-text {
  margin: 0;
  font-size: 12px;
  color: var(--c-warning);
}

.ref-preview-pre {
  margin: 0;
  padding: 8px;
  max-height: 110px;
  overflow: auto;
  border-radius: var(--radius-xs);
  background: var(--c-bg-subtle);
  border: 1px solid var(--c-border);
  font-size: 11.5px;
}

.ref-var-list {
  max-height: 300px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.ref-var-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 10px;
  border-radius: var(--radius-xs);
  border: 1px solid var(--c-border-subtle);
  background: var(--c-bg-subtle);
  cursor: pointer;
}

.ref-var-item:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
}

.ref-var-token {
  font-size: 12px;
  font-weight: 600;
  color: var(--c-primary);
}

.ref-var-val {
  flex: 1;
  font-size: 12px;
  color: var(--c-text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ref-empty-env {
  padding: 18px 8px;
  font-size: 12.5px;
  color: var(--c-text-secondary);
}
</style>
