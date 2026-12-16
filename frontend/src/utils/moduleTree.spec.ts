import { describe, expect, it } from 'vitest'
import type { ModuleTreeItem } from '@/api'
import {
  computeAlphabeticalSort,
  computeDropReorder,
  computeSiblingMove,
  findSiblingMeta,
} from './moduleTree'

function makeTree(): ModuleTreeItem[] {
  const created_at = '2026-12-14T12:00:00Z'
  return [
    {
      id: 1,
      name: '模块10',
      project_id: 1,
      parent_id: null,
      sort_order: 0,
      created_at,
      children: [
        { id: 11, name: '子B', project_id: 1, parent_id: 1, sort_order: 0, created_at, children: [] },
        { id: 12, name: '子A', project_id: 1, parent_id: 1, sort_order: 1, created_at, children: [] },
      ],
    },
    { id: 2, name: '模块2', project_id: 1, parent_id: null, sort_order: 1, created_at, children: [] },
    { id: 3, name: '支付中心', project_id: 1, parent_id: null, sort_order: 2, created_at, children: [] },
  ]
}

describe('moduleTree helpers', () => {
  it('finds sibling position metadata across root and child levels', () => {
    const tree = makeTree()
    expect(findSiblingMeta(tree, 1)).toEqual({ parentId: null, index: 0, total: 3 })
    expect(findSiblingMeta(tree, 12)).toEqual({ parentId: 1, index: 1, total: 2 })
    expect(findSiblingMeta(tree, 999)).toBeNull()
  })

  it('computes normalized sort orders when moving a sibling up or down', () => {
    const tree = makeTree()
    expect(computeSiblingMove(tree, 1, 'up')).toBeNull()
    expect(computeSiblingMove(tree, 3, 'down')).toBeNull()

    expect(computeSiblingMove(tree, 2, 'up')).toEqual([
      { id: 2, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
      { id: 3, parent_id: null, sort_order: 2 },
    ])
    expect(computeSiblingMove(tree, 11, 'down')).toEqual([
      { id: 12, parent_id: 1, sort_order: 0 },
      { id: 11, parent_id: 1, sort_order: 1 },
    ])
  })

  it('reorders siblings, nests into a module, and moves across parents on drop', () => {
    const tree = makeTree()

    // Drop #3 before #1 at root gap
    expect(computeDropReorder(tree, 3, 1, true, -1)).toEqual([
      { id: 3, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
      { id: 2, parent_id: null, sort_order: 2 },
    ])

    // Drop #2 onto #1 (not gap -> append as child of #1)
    expect(computeDropReorder(tree, 2, 1, false, 0)).toEqual([
      { id: 11, parent_id: 1, sort_order: 0 },
      { id: 12, parent_id: 1, sort_order: 1 },
      { id: 2, parent_id: 1, sort_order: 2 },
      { id: 1, parent_id: null, sort_order: 0 },
      { id: 3, parent_id: null, sort_order: 1 },
    ])

    // Drop child #11 after #2 at root
    expect(computeDropReorder(tree, 11, 2, true, 1)).toEqual([
      { id: 1, parent_id: null, sort_order: 0 },
      { id: 2, parent_id: null, sort_order: 1 },
      { id: 11, parent_id: null, sort_order: 2 },
      { id: 3, parent_id: null, sort_order: 3 },
      { id: 12, parent_id: 1, sort_order: 0 },
    ])

    // Reject dropping into self or own descendant
    expect(computeDropReorder(tree, 1, 1, false, 0)).toBeNull()
    expect(computeDropReorder(tree, 1, 11, false, 0)).toBeNull()
  })

  it('sorts all levels alphabetically with natural numeric collation', () => {
    const sorted = computeAlphabeticalSort(makeTree(), 'zh-CN')
    expect(sorted).toEqual([
      { id: 2, parent_id: null, sort_order: 0 },
      { id: 1, parent_id: null, sort_order: 1 },
      { id: 12, parent_id: 1, sort_order: 0 },
      { id: 11, parent_id: 1, sort_order: 1 },
      { id: 3, parent_id: null, sort_order: 2 },
    ])
  })
})
