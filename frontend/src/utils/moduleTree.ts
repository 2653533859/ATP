import type { CaseType, ModuleDomainType, ModuleTreeItem } from '@/api'

export interface ModuleTreeSelectNode {
  value: number
  title: string
  children?: ModuleTreeSelectNode[]
}

export interface ModuleMetaInfo {
  name: string
  module_type: ModuleDomainType
}

export interface ModuleReorderItem {
  id: number
  parent_id: number | null
  sort_order: number
}

export interface ModuleSiblingMeta {
  parentId: number | null
  index: number
  total: number
}

function cloneTree(nodes: ModuleTreeItem[]): ModuleTreeItem[] {
  return nodes.map((node) => ({
    ...node,
    children: node.children ? cloneTree(node.children) : [],
  }))
}

function findSiblingsList(
  nodes: ModuleTreeItem[],
  nodeId: number,
  parentId: number | null = null,
): { list: ModuleTreeItem[]; parentId: number | null; index: number } | null {
  for (let i = 0; i < nodes.length; i += 1) {
    const node = nodes[i]
    if (node.id === nodeId) {
      return { list: nodes, parentId, index: i }
    }
    if (node.children?.length) {
      const found = findSiblingsList(node.children, nodeId, node.id)
      if (found) return found
    }
  }
  return null
}

function findNode(nodes: ModuleTreeItem[], nodeId: number): ModuleTreeItem | null {
  for (const node of nodes) {
    if (node.id === nodeId) return node
    if (node.children?.length) {
      const found = findNode(node.children, nodeId)
      if (found) return found
    }
  }
  return null
}

function subtreeContains(node: ModuleTreeItem, targetId: number): boolean {
  if (node.id === targetId) return true
  return (node.children || []).some((child) => subtreeContains(child, targetId))
}

function toReorderItems(siblings: ModuleTreeItem[], parentId: number | null): ModuleReorderItem[] {
  return siblings.map((item, index) => ({
    id: item.id,
    parent_id: parentId,
    sort_order: index,
  }))
}

/**
 * Find the sibling position metadata for a module node, or null when missing.
 */
export function findSiblingMeta(tree: ModuleTreeItem[], nodeId: number): ModuleSiblingMeta | null {
  const located = findSiblingsList(tree, nodeId)
  if (!located) return null
  return {
    parentId: located.parentId,
    index: located.index,
    total: located.list.length,
  }
}

/**
 * Compute normalized sibling sort_order items for moving a node one step up or down.
 */
export function computeSiblingMove(
  tree: ModuleTreeItem[],
  nodeId: number,
  direction: 'up' | 'down',
): ModuleReorderItem[] | null {
  const located = findSiblingsList(cloneTree(tree), nodeId)
  if (!located) return null
  const { list, parentId, index } = located
  const targetIndex = direction === 'up' ? index - 1 : index + 1
  if (targetIndex < 0 || targetIndex >= list.length) return null

  const [moved] = list.splice(index, 1)
  list.splice(targetIndex, 0, moved)
  return toReorderItems(list, parentId)
}

/**
 * Compute atomic reorder items for a tree drag-and-drop operation, or null if invalid.
 */
export function computeDropReorder(
  tree: ModuleTreeItem[],
  dragId: number,
  dropId: number,
  dropToGap: boolean,
  relativeDropPosition: number,
): ModuleReorderItem[] | null {
  if (dragId === dropId) return null
  const working = cloneTree(tree)
  const sourceLocation = findSiblingsList(working, dragId)
  if (!sourceLocation) return null

  const dragNode = sourceLocation.list[sourceLocation.index]
  if (subtreeContains(dragNode, dropId)) return null

  // Remove first so indices in the target list account for same-parent moves.
  sourceLocation.list.splice(sourceLocation.index, 1)

  let targetList: ModuleTreeItem[]
  let targetParentId: number | null
  if (!dropToGap) {
    const targetNode = findNode(working, dropId)
    if (!targetNode) return null
    if (!targetNode.children) targetNode.children = []
    targetList = targetNode.children
    targetParentId = targetNode.id
    targetList.push(dragNode)
  } else {
    const dropLocation = findSiblingsList(working, dropId)
    if (!dropLocation) return null
    targetList = dropLocation.list
    targetParentId = dropLocation.parentId
    const insertIndex = relativeDropPosition === -1 ? dropLocation.index : dropLocation.index + 1
    targetList.splice(insertIndex, 0, dragNode)
  }

  const updates = toReorderItems(targetList, targetParentId)
  if (sourceLocation.parentId !== targetParentId) {
    updates.push(...toReorderItems(sourceLocation.list, sourceLocation.parentId))
  }
  return updates
}

/**
 * Recursively sort every module level using natural locale collation.
 */
export function computeAlphabeticalSort(tree: ModuleTreeItem[], locale = 'zh-CN'): ModuleReorderItem[] {
  const updates: ModuleReorderItem[] = []

  const visit = (nodes: ModuleTreeItem[], parentId: number | null) => {
    const sorted = [...nodes].sort((a, b) =>
      a.name.localeCompare(b.name, locale, { numeric: true, sensitivity: 'base' }),
    )
    sorted.forEach((node, index) => {
      updates.push({ id: node.id, parent_id: parentId, sort_order: index })
      if (node.children?.length) {
        visit(node.children, node.id)
      }
    })
  }

  visit(tree, null)
  return updates
}

const _DOMAIN_LABELS: Record<ModuleDomainType, string> = {
  api: 'API',
  web: 'Web',
  app: 'App',
  general: '通用',
}

export function expectedModuleDomainForCaseType(caseType: CaseType): ModuleDomainType {
  if (caseType === 'web') return 'web'
  if (caseType === 'android' || caseType === 'ios') return 'app'
  return 'api'
}

export function moduleDomainLabel(domain?: ModuleDomainType | string): string {
  if (!domain) return _DOMAIN_LABELS.general
  return _DOMAIN_LABELS[domain as ModuleDomainType] ?? String(domain)
}

export function flattenModuleIds(tree: ModuleTreeItem[]): number[] {
  const ids: number[] = []
  for (const node of tree) {
    if (typeof node.id === 'number' && node.id > 0) ids.push(node.id)
    if (node.children?.length) ids.push(...flattenModuleIds(node.children))
  }
  return ids
}

export function findModuleNode(tree: ModuleTreeItem[], nodeId: number): ModuleTreeItem | null {
  return findNode(tree, nodeId)
}

export function filterCompatibleModuleTree(
  tree: ModuleTreeItem[],
  domain: ModuleDomainType,
): ModuleTreeItem[] {
  const result: ModuleTreeItem[] = []
  for (const node of tree) {
    const type = node.module_type || 'general'
    const compatibleChildren = node.children?.length
      ? filterCompatibleModuleTree(node.children, domain)
      : []
    if (type === domain || type === 'general') {
      result.push({ ...node, children: compatibleChildren })
    } else if (compatibleChildren.length) {
      result.push(...compatibleChildren)
    }
  }
  return result
}

export function toModuleTreeSelectData(tree: ModuleTreeItem[]): ModuleTreeSelectNode[] {
  return tree.map((node) => ({
    value: node.id,
    title: node.name,
    ...(node.children?.length ? { children: toModuleTreeSelectData(node.children) } : {}),
  }))
}

export function flattenModuleMeta(
  nodes: ModuleTreeItem[],
  acc: Record<number, ModuleMetaInfo> = {},
): Record<number, ModuleMetaInfo> {
  for (const node of nodes) {
    acc[node.id] = {
      name: node.name,
      module_type: node.module_type || 'general',
    }
    if (node.children?.length) {
      flattenModuleMeta(node.children, acc)
    }
  }
  return acc
}
