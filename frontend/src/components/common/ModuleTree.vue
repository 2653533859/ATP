<template>
  <div class="module-tree">
    <div class="tree-header">
      <span class="tree-title">{{ title }}</span>
      <div class="tree-header-actions">
        <a-button
          v-if="showReset"
          type="link"
          size="small"
          class="tree-reset-btn"
          :disabled="resetDisabled"
          @click="handleReset"
        >
          {{ t('common.view_all') }}
        </a-button>
        <a-popconfirm
          v-if="editable && treeData.length > 1"
          :title="t('case.module_tree.sort_alpha_confirm')"
          @confirm="handleSortAlphabetical"
        >
          <a-tooltip :title="`${t('case.module_tree.sort_alpha')}（${t('case.module_tree.drag_hint')}）`">
            <button
              type="button"
              class="tree-add-btn"
              :disabled="reordering"
              :aria-label="t('case.module_tree.sort_alpha')"
            >
              <SortAscendingOutlined />
            </button>
          </a-tooltip>
        </a-popconfirm>
        <a-tooltip v-if="editable" :title="t('case.module_tree.new_root')">
          <button
            type="button"
            class="tree-add-btn"
            :aria-label="t('case.module_tree.new_root')"
            @click="showAddModal(null)"
          >
            <PlusOutlined />
          </button>
        </a-tooltip>
      </div>
    </div>

    <div class="tree-scroll-body">
      <a-spin :spinning="loading || reordering" size="small">
        <a-tree
          v-if="treeData.length"
          v-model:selectedKeys="selectedKeys"
          :tree-data="treeNodes"
          :field-names="{ title: 'name', key: 'id', children: 'children' }"
          :draggable="editable && !reordering"
          block-node
          @select="onSelect"
          @drop="handleDrop"
        >
          <template #title="node">
            <div class="tree-node">
              <span class="node-icon">
                <FolderOpenOutlined v-if="selectedKeys.includes(node.id)" />
                <FolderOutlined v-else />
              </span>
              <span class="node-name" :title="node.name">{{ node.name }}</span>
              <span v-if="editable" class="node-actions" @click.stop>
                <a-dropdown :trigger="['click']" placement="bottomRight">
                  <button
                    type="button"
                    class="action-btn-mini node-more-btn"
                    :aria-label="t('common.actions', '更多操作')"
                  >
                    <MoreOutlined />
                  </button>
                  <template #overlay>
                    <a-menu>
                      <a-menu-item
                        key="move-up"
                        :disabled="isMoveDisabled(node.id, 'up')"
                        :aria-label="t('case.module_tree.move_up')"
                        @click="handleMove(node.id, 'up')"
                      >
                        <ArrowUpOutlined />
                        <span>{{ t('case.module_tree.move_up') }}</span>
                      </a-menu-item>
                      <a-menu-item
                        key="move-down"
                        :disabled="isMoveDisabled(node.id, 'down')"
                        :aria-label="t('case.module_tree.move_down')"
                        @click="handleMove(node.id, 'down')"
                      >
                        <ArrowDownOutlined />
                        <span>{{ t('case.module_tree.move_down') }}</span>
                      </a-menu-item>
                      <a-menu-divider />
                      <a-menu-item key="rename" @click="showEditModal(node)">
                        <EditOutlined />
                        <span>{{ t('case.module_tree.rename_module') }}</span>
                      </a-menu-item>
                      <a-menu-item key="new-child" @click="showAddModal(node)">
                        <PlusOutlined />
                        <span>{{ t('case.module_tree.new_child') }}</span>
                      </a-menu-item>
                      <a-menu-divider />
                      <a-menu-item
                        key="delete"
                        danger
                        :aria-label="t('case.module_tree.delete_module')"
                        @click="confirmDelete(node)"
                      >
                        <DeleteOutlined />
                        <span>{{ t('case.module_tree.delete_module') }}</span>
                      </a-menu-item>
                    </a-menu>
                  </template>
                </a-dropdown>
              </span>
            </div>
          </template>
        </a-tree>
        <a-empty v-else :description="t('case.module_tree.empty')" :image="Empty.PRESENTED_IMAGE_SIMPLE" />
      </a-spin>
    </div>

    <a-modal
      v-model:open="addVisible"
      :title="addParent ? t('case.module_tree.new_child_under', { name: addParent.name }) : t('case.module_tree.new_root')"
      width="400px"
      @ok="handleAdd"
      :confirm-loading="adding"
    >
      <a-input
        v-model:value="newModuleName"
        :placeholder="t('case.module_tree.module_name')"
        @pressEnter="handleAdd"
      />
    </a-modal>
    <a-modal
      v-model:open="editVisible"
      :title="t('case.module_tree.rename_module')"
      width="400px"
      @ok="handleEdit"
      :confirm-loading="editing"
    >
      <a-input
        v-model:value="editModuleName"
        :placeholder="t('case.module_tree.module_name')"
        @pressEnter="handleEdit"
      />
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Empty, Modal, message, type TreeProps } from 'ant-design-vue'
import type { AntTreeNodeDropEvent } from 'ant-design-vue/es/tree'
import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  DeleteOutlined,
  EditOutlined,
  FolderOpenOutlined,
  FolderOutlined,
  MoreOutlined,
  PlusOutlined,
  SortAscendingOutlined,
} from '@ant-design/icons-vue'
import { useI18n } from 'vue-i18n'
import { projectApi, moduleApi, type ModuleDomainType, type ModuleTreeItem } from '@/api'
import {
  computeAlphabeticalSort,
  computeDropReorder,
  computeSiblingMove,
  filterCompatibleModuleTree,
  findSiblingMeta,
  flattenModuleMeta,
  type ModuleReorderItem,
} from '@/utils/moduleTree'

const props = withDefaults(defineProps<{
  projectId: number
  moduleType?: ModuleDomainType
  title?: string
  showReset?: boolean
  resetDisabled?: boolean
  editable?: boolean
  selectedModuleId?: number | null
}>(), {
  moduleType: undefined,
  title: undefined,
  showReset: false,
  resetDisabled: true,
  editable: true,
  selectedModuleId: undefined,
})
const emit = defineEmits<{ select: [moduleId: number | null]; reset: []; changed: [] }>()
const { locale, t } = useI18n()
const title = computed(() => props.title ?? t('case.module_tree.title'))

const treeData = ref<ModuleTreeItem[]>([])
const moduleMeta = computed(() => flattenModuleMeta(treeData.value))

function visibleModules(tree: ModuleTreeItem[]) {
  const nodes = Array.isArray(tree) ? tree : []
  return props.moduleType ? filterCompatibleModuleTree(nodes, props.moduleType) : nodes
}
// a-tree 经 field-names 映射消费 ModuleTreeItem（name/id/children），结构对 DataNode 是设计内偏差
const treeNodes = computed(() => treeData.value as unknown as TreeProps['treeData'])
const loading = ref(false)
const reordering = ref(false)
const selectedKeys = ref<number[]>([])

const addVisible = ref(false)
const addParent = ref<ModuleTreeItem | null>(null)
const newModuleName = ref('')
const adding = ref(false)
const editVisible = ref(false)
const editTarget = ref<ModuleTreeItem | null>(null)
const editModuleName = ref('')
const editing = ref(false)

let loadSeq = 0

async function loadModules(clearBeforeLoad = false) {
  const seq = ++loadSeq
  const targetProjectId = props.projectId
  const targetModuleType = props.moduleType
  if (clearBeforeLoad) {
    treeData.value = []
    selectedKeys.value = []
  }
  loading.value = true
  try {
    const rawModules = await projectApi.getModules(targetProjectId)
    if (seq !== loadSeq || props.projectId !== targetProjectId || props.moduleType !== targetModuleType) return
    const modules = visibleModules(rawModules)
    treeData.value = modules
    if (props.selectedModuleId != null) {
      const hasSelected = (nodes: ModuleTreeItem[], id: number): boolean =>
        nodes.some((n) => n.id === id || (n.children?.length ? hasSelected(n.children, id) : false))
      selectedKeys.value = hasSelected(modules, Number(props.selectedModuleId)) ? [Number(props.selectedModuleId)] : []
    }
  } catch {
    if (seq === loadSeq) {
      treeData.value = []
    }
  } finally {
    if (seq === loadSeq) {
      loading.value = false
    }
  }
}

// a-tree 的 Key 是 string | number；本树 key 取自 module id，恒为 number
function onSelect(keys: (string | number)[]) {
  selectedKeys.value = keys.map(Number)
  emit('select', keys.length ? Number(keys[0]) : null)
}

function handleReset() {
  selectedKeys.value = []
  emit('reset')
}

watch(
  () => props.selectedModuleId,
  (val) => {
    if (val === undefined) return
    selectedKeys.value = val != null ? [Number(val)] : []
  },
  { immediate: true },
)

function showAddModal(parent: ModuleTreeItem | null) {
  addParent.value = parent
  newModuleName.value = ''
  addVisible.value = true
}

async function handleAdd() {
  if (!props.editable) return
  if (!newModuleName.value.trim()) {
    message.warning(t('case.module_tree.msg.name_required'))
    return
  }
  adding.value = true
  try {
    await moduleApi.create({
      name: newModuleName.value.trim(),
      project_id: props.projectId,
      parent_id: addParent.value?.id ?? null,
      // 子模块由后端继承父模块的测试域，通用模块也适用。
      ...(!addParent.value && props.moduleType ? { module_type: props.moduleType } : {}),
    })
    message.success(t('case.module_tree.msg.create_success'))
    addVisible.value = false
    await loadModules()
    emit('changed')
  } finally {
    adding.value = false
  }
}

function showEditModal(node: ModuleTreeItem) {
  editTarget.value = node
  editModuleName.value = node.name
  editVisible.value = true
}

async function handleEdit() {
  if (!props.editable || !editTarget.value) return
  if (!editModuleName.value.trim()) {
    message.warning(t('case.module_tree.msg.name_required'))
    return
  }
  editing.value = true
  try {
    await moduleApi.update(editTarget.value.id, { name: editModuleName.value.trim() })
    message.success(t('case.module_tree.msg.update_success'))
    editVisible.value = false
    await loadModules()
    emit('changed')
  } finally {
    editing.value = false
  }
}

function collectSubtreeIds(root: ModuleTreeItem): Set<number> {
  const ids = new Set<number>([root.id])
  for (const child of root.children || []) {
    for (const cid of collectSubtreeIds(child)) ids.add(cid)
  }
  return ids
}

function confirmDelete(node: ModuleTreeItem) {
  if (!props.editable) return
  Modal.confirm({
    title: t('case.module_tree.delete_confirm'),
    okText: t('common.delete'),
    okType: 'danger',
    cancelText: t('common.cancel'),
    onOk: () => handleDelete(node),
  })
}

async function handleDelete(node: ModuleTreeItem) {
  if (!props.editable) return
  await moduleApi.delete(node.id)
  message.success(t('case.module_tree.msg.delete_success'))
  const deletedIds = collectSubtreeIds(node)
  if (selectedKeys.value.some((id) => deletedIds.has(id))) {
    selectedKeys.value = []
    emit('select', null)
  }
  await loadModules()
  emit('changed')
}

function isMoveDisabled(nodeId: number, direction: 'up' | 'down'): boolean {
  if (!props.editable || reordering.value) return true
  const meta = findSiblingMeta(treeData.value, nodeId)
  if (!meta) return true
  return direction === 'up' ? meta.index <= 0 : meta.index >= meta.total - 1
}

async function applyReorder(items: ModuleReorderItem[]) {
  if (!props.editable || reordering.value || !items.length) return
  const requestProjectId = props.projectId
  const requestModuleType = props.moduleType
  const meta = moduleMeta.value
  if (items.some(item => item.parent_id != null &&
    meta[item.id]?.module_type !== meta[item.parent_id]?.module_type)) {
    message.warning(t('case.module_tree.msg.invalid_drop'))
    return
  }
  // 混排时只提交可见节点，单域接口会拒绝其他域并从响应中移除通用模块。
  const singleDomain = requestModuleType && Object.values(meta).every(m => m.module_type === requestModuleType)
  reordering.value = true
  try {
    const reordered = singleDomain
      ? await moduleApi.reorder(requestProjectId, items, requestModuleType)
      : await moduleApi.reorder(requestProjectId, items)
    if (props.projectId !== requestProjectId || props.moduleType !== requestModuleType) return
    treeData.value = visibleModules(reordered)
    message.success(t('case.module_tree.msg.reorder_success'))
    emit('changed')
  } catch {
    message.error(t('case.module_tree.msg.reorder_failed'))
    if (props.projectId === requestProjectId && props.moduleType === requestModuleType) {
      await loadModules()
    }
  } finally {
    reordering.value = false
  }
}

async function handleMove(nodeId: number, direction: 'up' | 'down') {
  const items = computeSiblingMove(treeData.value, nodeId, direction)
  if (!items) return
  await applyReorder(items)
}

async function handleSortAlphabetical() {
  const items = computeAlphabeticalSort(treeData.value, locale.value || 'zh-CN')
  if (!items.length) return
  await applyReorder(items)
}

async function handleDrop(info: AntTreeNodeDropEvent) {
  if (!props.editable || reordering.value) return
  const dragId = Number(info.dragNode.key)
  const dropId = Number(info.node.key)
  if (!Number.isFinite(dragId) || !Number.isFinite(dropId) || dragId === dropId) return

  const dropPosParts = String(info.node.pos || '0').split('-')
  const relativeDropPosition = info.dropPosition - Number(dropPosParts[dropPosParts.length - 1] || 0)
  const items = computeDropReorder(
    treeData.value,
    dragId,
    dropId,
    Boolean(info.dropToGap),
    relativeDropPosition,
  )
  if (!items) {
    message.warning(t('case.module_tree.msg.invalid_drop'))
    return
  }
  await applyReorder(items)
}

watch(
  [() => props.projectId, () => props.moduleType],
  ([nextProj, nextType], oldVal) => {
    const changed = oldVal !== undefined && (nextProj !== oldVal[0] || nextType !== oldVal[1])
    void loadModules(changed)
  },
  { immediate: true },
)

defineExpose({ reload: () => loadModules(false) })
</script>

<style scoped>
.module-tree {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.tree-scroll-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
}
.module-tree :deep(.ant-tree) {
  background: transparent;
  min-width: 0;
}
.module-tree :deep(.ant-tree-treenode) {
  width: 100%;
  max-width: 100%;
  padding: 1px 2px 1px 0;
  box-sizing: border-box;
  align-items: center;
}
.module-tree :deep(.ant-tree-switcher) {
  width: 18px;
  line-height: 30px;
  flex-shrink: 0;
}
.module-tree :deep(.ant-tree-switcher-noop) {
  width: 8px;
}
.module-tree :deep(.ant-tree-node-content-wrapper) {
  flex: 1;
  min-width: 0;
  min-height: 30px;
  padding: 3px 6px;
  border-radius: var(--radius-xs);
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  transition: background-color 0.15s ease;
}
.module-tree :deep(.ant-tree-node-content-wrapper:hover) {
  background: var(--c-bg-subtle);
}
.module-tree :deep(.ant-tree-node-content-wrapper.ant-tree-node-selected) {
  background: var(--c-primary-soft);
  color: var(--c-primary);
}
.module-tree :deep(.ant-tree-title) {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  display: block;
}
.tree-header {
  flex-shrink: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 0 4px 10px;
  font-weight: 600;
  font-size: 13px;
  color: var(--c-text);
  border-bottom: 1px solid var(--c-border-subtle);
  margin-bottom: 8px;
}
.tree-title {
  color: var(--c-text);
  font-weight: 600;
  font-size: 13px;
}
.tree-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.tree-reset-btn {
  padding-inline: 0;
  font-size: 12px;
  color: var(--c-primary);
}
.tree-add-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  background: transparent;
  cursor: pointer;
  color: var(--c-primary);
  font-size: 13px;
  padding: 3px 5px;
  border-radius: var(--radius-xs);
  transition: all 0.16s ease;
}
.tree-add-btn:hover:not(:disabled) {
  background: var(--c-primary-soft);
}
.tree-add-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.tree-node {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
}
.node-icon {
  color: var(--c-primary);
  font-size: 13px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
}
.node-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
  color: var(--c-text);
}
.node-actions {
  display: none;
  align-items: center;
  flex-shrink: 0;
  padding-left: 2px;
}
.tree-node:hover .node-actions,
.tree-node:focus-within .node-actions {
  display: inline-flex;
}
.node-more-btn {
  width: 22px;
  height: 22px;
  padding: 0;
}
.action-btn-mini {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  background: transparent;
  cursor: pointer;
  color: var(--c-text-secondary);
  font-size: 12px;
  padding: 2px 4px;
  border-radius: var(--radius-xs);
  transition: all 0.16s ease;
}
.action-btn-mini:hover:not(:disabled) {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}
.action-btn-mini:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.action-btn-mini.delete-btn {
  color: var(--c-error);
}
.action-btn-mini.delete-btn:hover {
  background: var(--c-error-soft);
}
</style>
