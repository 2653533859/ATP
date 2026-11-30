export interface UiNodeBounds {
  left: number
  top: number
  right: number
  bottom: number
}

export interface UiHierarchyNode {
  bounds: UiNodeBounds
  area?: number
  text?: string
  resourceId?: string
  contentDesc?: string
  className?: string
  packageName?: string
  clickable?: boolean
  enabled?: boolean
  isLeaf?: boolean
}

export interface CropSelectionBox {
  x1: number
  y1: number
  x2: number
  y2: number
}

/**
 * Find the deepest/smallest visible hierarchy node containing point (x, y).
 */
export function findHoveredHierarchyNode(
  nodes: ReadonlyArray<UiHierarchyNode>,
  x: number,
  y: number,
): UiHierarchyNode | null {
  let best: UiHierarchyNode | null = null
  let bestArea = Number.POSITIVE_INFINITY
  for (const node of nodes) {
    const b = node?.bounds
    if (!b) continue
    if (x < b.left || x > b.right || y < b.top || y > b.bottom) continue
    const width = Math.max(0, b.right - b.left)
    const height = Math.max(0, b.bottom - b.top)
    const area = typeof node.area === 'number' && node.area > 0 ? node.area : width * height
    if (area <= 0) continue
    const hasSemantic = Boolean(node.text?.trim() || node.resourceId?.trim() || node.contentDesc?.trim())
    const effectiveArea = hasSemantic || node.isLeaf ? area : area * 1.15
    if (effectiveArea < bestArea) {
      bestArea = effectiveArea
      best = node
    }
  }
  return best
}

/**
 * Pad node bounds or point fallback to a crop selection clamped inside natural image dimensions.
 */
export function expandBoundsForImageCrop(
  bounds: UiNodeBounds | null | undefined,
  naturalW: number,
  naturalH: number,
  fallbackPoint?: { x: number; y: number } | null,
  minSize = 44,
): CropSelectionBox {
  const safeW = Math.max(1, Math.round(naturalW || 1080))
  const safeH = Math.max(1, Math.round(naturalH || 1920))

  let x1: number
  let y1: number
  let x2: number
  let y2: number
  if (bounds && bounds.right > bounds.left && bounds.bottom > bounds.top) {
    const width = bounds.right - bounds.left
    const height = bounds.bottom - bounds.top
    const padX = Math.max(12, Math.round(width * 0.35))
    const padY = Math.max(12, Math.round(height * 0.35))
    x1 = bounds.left - padX
    y1 = bounds.top - padY
    x2 = bounds.right + padX
    y2 = bounds.bottom + padY
  } else {
    const cx = Math.round(fallbackPoint?.x ?? safeW / 2)
    const cy = Math.round(fallbackPoint?.y ?? safeH / 2)
    const half = Math.round(minSize * 0.75)
    x1 = cx - half
    y1 = cy - half
    x2 = cx + half
    y2 = cy + half
  }

  if (x2 - x1 < minSize) {
    const extra = (minSize - (x2 - x1)) / 2
    x1 -= extra
    x2 += extra
  }
  if (y2 - y1 < minSize) {
    const extra = (minSize - (y2 - y1)) / 2
    y1 -= extra
    y2 += extra
  }

  x1 = Math.max(0, Math.min(safeW - 1, Math.round(x1)))
  y1 = Math.max(0, Math.min(safeH - 1, Math.round(y1)))
  x2 = Math.max(x1 + 1, Math.min(safeW, Math.round(x2)))
  y2 = Math.max(y1 + 1, Math.min(safeH, Math.round(y2)))
  return { x1, y1, x2, y2 }
}

/**
 * Normalize a pixel selection into normalized "[x1, y1, x2, y2]" OCR region string.
 */
export function normalizeOcrRegionString(box: CropSelectionBox, naturalW: number, naturalH: number): string {
  const w = Math.max(1, naturalW || 1)
  const h = Math.max(1, naturalH || 1)
  const coords = [
    Number((Math.max(0, Math.min(box.x1, box.x2)) / w).toFixed(4)),
    Number((Math.max(0, Math.min(box.y1, box.y2)) / h).toFixed(4)),
    Number((Math.min(w, Math.max(box.x1, box.x2)) / w).toFixed(4)),
    Number((Math.min(h, Math.max(box.y1, box.y2)) / h).toFixed(4)),
  ]
  return `[${coords.join(', ')}]`
}

export async function blobToBase64(blob: Blob): Promise<string> {
  if (typeof blob.arrayBuffer === 'function') {
    const buffer = await blob.arrayBuffer()
    const bytes = new Uint8Array(buffer)
    let binary = ''
    const chunkSize = 0x8000
    for (let i = 0; i < bytes.length; i += chunkSize) {
      binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
    }
    return btoa(binary)
  }
  return ''
}

export interface CroppedTemplateMeta {
  object_name: string
  template_sha256: string
  source_size: [number, number]
  tap_anchor: [number, number]
  quality_ok?: boolean
  quality_error?: string | null
}

export function buildImageOptionsFromCrop(meta: CroppedTemplateMeta): Record<string, unknown> {
  return {
    android: {
      template_sha256: meta.template_sha256,
      tap_anchor: meta.tap_anchor,
      source_size: meta.source_size,
    },
  }
}

export function buildQuickImageClickStep(meta: CroppedTemplateMeta, stepName = 'click_image') {
  return {
    action: 'click_image',
    name: stepName,
    params: {
      image_object_name: meta.object_name,
      image_options: buildImageOptionsFromCrop(meta),
      timeout: 10,
    },
  }
}
