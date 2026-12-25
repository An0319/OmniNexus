/*
 * 布局的纯函数：加块 / 换块 / 挪块 / 删块，以及 schema 查不了的那几条交叉规则
 * （块与块不重叠、x + w 不越列宽、块编号不重复、panel 是否真的被壳实现）。
 *
 * 这里不碰 DOM、不碰 localStorage；存在哪由调用方决定（落点归 D2-3）。
 */
import { isoInZone, systemTimeZone } from '../lib/timezone'
import type { LayoutBlock, LayoutDoc, LayoutIssue, PanelMap } from './types'

export const LAYOUT_VERSION = 'mnx-layout/1'
export const DEFAULT_COLUMNS = 12

/**
 * 带时区偏移的 ISO 8601：saved_at 无偏移不算（与 trace 的 run_at 同一口径）。
 * 偏移由所选 IANA 时区现算（D2-4），不读死值，也不随运行环境的系统偏移偷偷变化。
 */
export function isoWithOffset(date: Date = new Date(), timeZone: string = systemTimeZone()): string {
  return isoInZone(date, timeZone)
}

/**
 * 给布局盖上「这一刻 + 这个时区」：saved_at 是绝对时刻，saved_at_tz 是写入时用的 IANA 时区。
 * 显示时按当前所选时区重新渲染，字符串里的偏移只说明写入时的渲染结果。
 */
export function stampLayout(layout: LayoutDoc, timeZone: string = systemTimeZone()): LayoutDoc {
  return { ...layout, saved_at: isoWithOffset(new Date(), timeZone), saved_at_tz: timeZone }
}

/*
 * 建一份内存里的布局文档。
 * D2-2 不落盘：saved_at 记的是这份内存文档建起来的时刻；真正的保存动作归 D2-3，
 * 届时由保存那一步重写这个字段。
 */
export function createLayout(
  surface: string,
  layoutId: string,
  blocks: LayoutBlock[],
  note?: string,
  timeZone: string = systemTimeZone(),
): LayoutDoc {
  return {
    version: LAYOUT_VERSION,
    layout_id: layoutId,
    surface,
    grid: { columns: DEFAULT_COLUMNS },
    blocks,
    saved_at: isoWithOffset(new Date(), timeZone),
    saved_at_tz: timeZone,
    note,
  }
}

interface Rect {
  x: number
  y: number
  w: number
  h: number
}

function overlaps(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
}

/** 这个矩形是否压到别的块；返回压到的第一块，没有则 null。 */
export function collides(blocks: LayoutBlock[], rect: Rect, ignoreId?: string): LayoutBlock | null {
  for (const block of blocks) {
    if (ignoreId !== undefined && block.id === ignoreId) continue
    if (overlaps(rect, block)) return block
  }
  return null
}

export function maxRow(blocks: LayoutBlock[]): number {
  return blocks.reduce((max, block) => Math.max(max, block.y + block.h), 0)
}

function clampX(x: number, w: number, columns: number): number {
  return Math.max(0, Math.min(x, Math.max(0, columns - w)))
}

/**
 * 找最近的空位：以 prefer 为锚点按距离扫，扫不到就落到现有块的下方。
 * 拖到已有块上时用它把块挪到最近的空格，而不是原地不动或把别人挤掉。
 */
export function findSlot(
  blocks: LayoutBlock[],
  size: { w: number; h: number },
  prefer: { x: number; y: number },
  columns: number,
): { x: number; y: number } {
  const w = Math.min(Math.max(1, size.w), columns)
  const anchorY = Math.max(0, prefer.y)
  const anchorX = clampX(prefer.x, w, columns)
  const bottom = maxRow(blocks)
  let best: { x: number; y: number } | null = null
  let bestScore = Number.POSITIVE_INFINITY

  for (let y = 0; y <= bottom; y += 1) {
    for (let x = 0; x + w <= columns; x += 1) {
      if (collides(blocks, { x, y, w, h: size.h })) continue
      const score = Math.abs(y - anchorY) * 2 + Math.abs(x - anchorX)
      if (score < bestScore) {
        bestScore = score
        best = { x, y }
      }
    }
  }

  return best ?? { x: 0, y: bottom }
}

/** 块编号是实例编号：同一个 panel 放两块时依次编号 result、result-2。 */
export function nextBlockId(blocks: LayoutBlock[], panel: string): string {
  const base = panel
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48)
  const head = base.length > 0 ? base : 'block'
  const used = new Set(blocks.map((block) => block.id))
  if (!used.has(head)) return head
  let index = 2
  while (used.has(`${head}-${index}`)) index += 1
  return `${head}-${index}`
}

function withBlocks(layout: LayoutDoc, blocks: LayoutBlock[]): LayoutDoc {
  return { ...layout, blocks }
}

export function addBlock(
  layout: LayoutDoc,
  panels: PanelMap,
  panel: string,
  prefer?: { x: number; y: number },
): LayoutDoc {
  const spec = panels[panel]
  const w = Math.min(spec?.defaultW ?? 4, layout.grid.columns)
  const h = spec?.defaultH ?? 2
  const anchor = prefer ?? { x: 0, y: maxRow(layout.blocks) }
  const slot = findSlot(layout.blocks, { w, h }, anchor, layout.grid.columns)
  const block: LayoutBlock = { id: nextBlockId(layout.blocks, panel), panel, ...slot, w, h }
  return withBlocks(layout, [...layout.blocks, block])
}

export function removeBlock(layout: LayoutDoc, id: string): LayoutDoc {
  return withBlocks(
    layout,
    layout.blocks.filter((block) => block.id !== id),
  )
}

/** 挪块：目标格压到别的块时，落到离目标最近的空位。 */
export function moveBlock(layout: LayoutDoc, id: string, x: number, y: number): LayoutDoc {
  const block = layout.blocks.find((item) => item.id === id)
  if (!block) return layout
  const target = { ...block, x: clampX(x, block.w, layout.grid.columns), y: Math.max(0, y) }
  if (!collides(layout.blocks, target, id)) {
    return withBlocks(
      layout,
      layout.blocks.map((item) => (item.id === id ? target : item)),
    )
  }
  const slot = findSlot(
    layout.blocks.filter((item) => item.id !== id),
    { w: target.w, h: target.h },
    { x: target.x, y: target.y },
    layout.grid.columns,
  )
  return withBlocks(
    layout,
    layout.blocks.map((item) => (item.id === id ? { ...target, ...slot } : item)),
  )
}

/** 换块：换内容来源，块编号不动；新面板有最小尺寸，小于它就抬到最小尺寸。 */
export function setBlockPanel(layout: LayoutDoc, id: string, panel: string, panels: PanelMap): LayoutDoc {
  const block = layout.blocks.find((item) => item.id === id)
  if (!block) return layout
  const spec = panels[panel]
  const minW = Math.min(spec?.minW ?? 1, layout.grid.columns)
  const minH = spec?.minH ?? 1
  const resized: LayoutBlock = {
    ...block,
    panel,
    w: Math.max(block.w, minW),
    h: Math.max(block.h, minH),
  }
  resized.x = clampX(resized.x, resized.w, layout.grid.columns)
  const next = collides(layout.blocks, resized, id)
    ? { ...resized, ...findSlot(layout.blocks.filter((item) => item.id !== id), resized, resized, layout.grid.columns) }
    : resized
  return withBlocks(
    layout,
    layout.blocks.map((item) => (item.id === id ? next : item)),
  )
}

export function toggleCollapsed(layout: LayoutDoc, id: string): LayoutDoc {
  return withBlocks(
    layout,
    layout.blocks.map((block) => (block.id === id ? { ...block, collapsed: !block.collapsed } : block)),
  )
}

function hasPanel(panels: PanelMap, panel: string): boolean {
  return Object.prototype.hasOwnProperty.call(panels, panel)
}

/**
 * schema 查不了的那几条交叉规则。
 * 「panel 是否被壳实现」也在这里报，壳不静默丢块。
 */
export function validateLayout(layout: LayoutDoc, panels: PanelMap): LayoutIssue[] {
  const issues: LayoutIssue[] = []
  const seen = new Set<string>()

  for (const block of layout.blocks) {
    if (seen.has(block.id)) {
      issues.push({ code: 'duplicate-id', blockId: block.id })
    } else {
      seen.add(block.id)
    }
    if (block.x + block.w > layout.grid.columns) {
      issues.push({ code: 'overflow', blockId: block.id, detail: String(layout.grid.columns) })
    }
    if (!hasPanel(panels, block.panel)) {
      issues.push({ code: 'unknown-panel', blockId: block.id, detail: block.panel })
    } else {
      const spec = panels[block.panel]
      if (block.w < spec.minW || block.h < spec.minH) {
        issues.push({ code: 'too-small', blockId: block.id, detail: `${spec.minW}x${spec.minH}` })
      }
    }
  }

  for (let i = 0; i < layout.blocks.length; i += 1) {
    for (let j = i + 1; j < layout.blocks.length; j += 1) {
      if (overlaps(layout.blocks[i], layout.blocks[j])) {
        issues.push({ code: 'overlap', blockId: layout.blocks[i].id, detail: layout.blocks[j].id })
      }
    }
  }

  return issues
}
