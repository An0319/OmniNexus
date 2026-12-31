/*
 * 拼装画布（D2-2）
 *
 * 只做四件事：按格子把块画出来、拖块挪位、下拉换块、加块 / 删块。
 * 布局只记格子（x/y/w/h），行高由这里定；像素不写进布局。
 * panel 是自由字符串：布局指向一个壳没实现的面板时，块照常画出来并如实报「没有这个面板」，
 * 不静默丢块，也不按品类写 if 分支。
 */
import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { strings } from '../i18n'
import { formatInZone } from '../lib/timezone'
import { addBlock, collides, findSlot, moveBlock, removeBlock, setBlockPanel, toggleCollapsed, validateLayout } from './grid'
import { withPluginPanels } from './pluginPanels'
import type { StoreState } from './store'
import type { LayoutBlock, LayoutDoc, LayoutIssue, PanelMap } from './types'

/* 行高与间距由壳定义；布局只记「占几行」，不记一行多少像素。 */
const ROW_H = 130
const GAP = 16

interface DragState {
  id: string
  startClientX: number
  startClientY: number
  originX: number
  originY: number
  cellW: number
  rowH: number
  previewX: number
  previewY: number
}

function describeIssue(issue: LayoutIssue): string {
  switch (issue.code) {
    case 'duplicate-id':
      return strings.layout.issue.duplicateId(issue.blockId)
    case 'overflow':
      return strings.layout.issue.overflow(issue.blockId, issue.detail ?? '?')
    case 'overlap':
      return strings.layout.issue.overlap(issue.blockId, issue.detail ?? '?')
    case 'too-small':
      return strings.layout.issue.tooSmall(issue.blockId, issue.detail ?? '?')
    case 'unknown-panel':
      return strings.layout.issue.unknownPanel(issue.blockId, issue.detail ?? '?')
    default:
      return issue.blockId
  }
}

function hasPanel(panels: PanelMap, panel: string): boolean {
  return Object.prototype.hasOwnProperty.call(panels, panel)
}

export default function LayoutCanvas({
  layout,
  panels,
  storage,
  timeZone,
  onChange,
}: {
  layout: LayoutDoc
  panels: PanelMap
  storage?: StoreState | null
  timeZone: string
  onChange: (next: LayoutDoc) => void
}) {
  /* 面板插件：plugins/*.json 的合法声明在此并入，新增面板只需加声明文件（C3-4）。 */
  const mergedPanels = withPluginPanels(panels, layout.surface)
  const [editing, setEditing] = useState(false)
  const [addPanel, setAddPanel] = useState(() => Object.keys(mergedPanels)[0] ?? '')
  const [drag, setDrag] = useState<DragState | null>(null)
  const gridRef = useRef<HTMLDivElement>(null)

  const panelIds = Object.keys(mergedPanels)
  const issues = validateLayout(layout, mergedPanels)
  const columns = layout.grid.columns

  function beginDrag(event: ReactPointerEvent<HTMLButtonElement>, block: LayoutBlock) {
    const grid = gridRef.current
    if (!grid) return
    const rect = grid.getBoundingClientRect()
    event.currentTarget.setPointerCapture(event.pointerId)
    setDrag({
      id: block.id,
      startClientX: event.clientX,
      startClientY: event.clientY,
      originX: block.x,
      originY: block.y,
      cellW: (rect.width + GAP) / columns,
      rowH: ROW_H + GAP,
      previewX: block.x,
      previewY: block.y,
    })
  }

  function dragMove(event: ReactPointerEvent<HTMLButtonElement>) {
    if (!drag) return
    const block = layout.blocks.find((item) => item.id === drag.id)
    if (!block) return
    const dx = Math.round((event.clientX - drag.startClientX) / drag.cellW)
    const dy = Math.round((event.clientY - drag.startClientY) / drag.rowH)
    const maxX = Math.max(0, columns - block.w)
    const nextX = Math.min(Math.max(0, drag.originX + dx), maxX)
    const nextY = Math.max(0, drag.originY + dy)
    /* 落点被别的块占着时，虚线框显示的是最终会落到的空位，不是鼠标所在的那一格。 */
    const others = layout.blocks.filter((item) => item.id !== drag.id)
    const blocked = collides(others, { x: nextX, y: nextY, w: block.w, h: block.h })
    const target = blocked ? findSlot(others, { w: block.w, h: block.h }, { x: nextX, y: nextY }, columns) : { x: nextX, y: nextY }
    if (target.x !== drag.previewX || target.y !== drag.previewY) {
      setDrag({ ...drag, previewX: target.x, previewY: target.y })
    }
  }

  function endDrag(event: ReactPointerEvent<HTMLButtonElement>) {
    if (!drag) return
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    const { id, previewX, previewY } = drag
    setDrag(null)
    const block = layout.blocks.find((item) => item.id === id)
    if (!block || (block.x === previewX && block.y === previewY)) return
    onChange(moveBlock(layout, id, previewX, previewY))
  }

  function addSelected() {
    if (!addPanel) return
    onChange(addBlock(layout, mergedPanels, addPanel))
  }

  const dragBlock = drag ? layout.blocks.find((item) => item.id === drag.id) : undefined

  return (
    <section className="mnx-layout-canvas" aria-label={strings.layout.canvasLabel}>
      <div className="mnx-layout-bar">
        <span className="mnx-layout-hint">
          {editing ? strings.layout.hint : strings.layout.summary(layout.blocks.length)}
        </span>
        <span className="mnx-layout-bar-right">
          {/* 最后保存时刻按顶栏所选时区渲染（D2-4）；写入时区原样标在后面。 */}
          <span className="mnx-layout-saved">
            {strings.layout.savedAt(formatInZone(layout.saved_at, timeZone), layout.saved_at_tz)}
          </span>
          <button type="button" className="mnx-btn" onClick={() => setEditing((value) => !value)}>
            {editing ? strings.layout.done : strings.layout.edit}
          </button>
        </span>
      </div>

      {storage && (
        <div className={`mnx-layout-store is-${storage.backend}`}>
          <span>{storage.backend === 'appdata' ? strings.layout.store.appdata : strings.layout.store.local}</span>
          {storage.error && <span>{strings.layout.store.failed(storage.error)}</span>}
          {storage.loadError && (
            <span role="alert" style={{ color: 'var(--neg, #f87171)' }}>
              {strings.layout.store.readFailed(storage.loadError)}
            </span>
          )}
          {storage.path && <span className="mnx-layout-store-path">{storage.path}</span>}
        </div>
      )}

      {editing && (
        <div className="mnx-layout-add">
          <span>{strings.layout.addLabel}</span>
          <select
            aria-label={strings.layout.addLabel}
            value={addPanel}
            onChange={(event) => setAddPanel(event.target.value)}
          >
            {panelIds.map((id) => (
              <option key={id} value={id}>
                {mergedPanels[id].label}
              </option>
            ))}
          </select>
          <button type="button" className="mnx-btn is-primary" onClick={addSelected} disabled={!addPanel}>
            {strings.layout.add}
          </button>
        </div>
      )}

      {editing && issues.length > 0 && (
        <div className="mnx-layout-issues" role="alert">
          <strong>{strings.layout.issuesTitle}</strong>
          <ul>
            {issues.map((issue, index) => (
              <li key={`${issue.code}-${issue.blockId}-${index}`}>{describeIssue(issue)}</li>
            ))}
          </ul>
        </div>
      )}

      <div
        ref={gridRef}
        className={`mnx-layout-grid${editing ? ' is-editing' : ''}`}
        style={{
          gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
          gridAutoRows: `${ROW_H}px`,
          gap: GAP,
        }}
      >
        {layout.blocks.map((block) => {
          const spec = hasPanel(mergedPanels, block.panel) ? mergedPanels[block.panel] : null
          const label = block.title ?? spec?.label ?? block.panel
          const isDragging = drag?.id === block.id
          return (
            <div
              key={block.id}
              className={`mnx-block${editing ? ' is-editing' : ''}${isDragging ? ' is-dragging' : ''}`}
              style={{
                gridColumn: `${block.x + 1} / span ${block.w}`,
                gridRow: `${block.y + 1} / span ${block.h}`,
              }}
            >
              <div className="mnx-block-head">
                {editing && (
                  <button
                    type="button"
                    className="mnx-block-handle"
                    title={strings.layout.drag}
                    aria-label={strings.layout.drag}
                    onPointerDown={(event) => beginDrag(event, block)}
                    onPointerMove={dragMove}
                    onPointerUp={endDrag}
                    onPointerCancel={endDrag}
                  >
                    ⋮⋮
                  </button>
                )}
                <span className="mnx-block-title">{label}</span>
                <span className="mnx-block-tools">
                  {editing && (
                    <>
                      <select
                        aria-label={strings.layout.swapLabel}
                        className="mnx-block-swap"
                        value={hasPanel(mergedPanels, block.panel) ? block.panel : ''}
                        onChange={(event) => onChange(setBlockPanel(layout, block.id, event.target.value, mergedPanels))}
                      >
                        {!hasPanel(mergedPanels, block.panel) && <option value="">{block.panel}</option>}
                        {panelIds.map((id) => (
                          <option key={id} value={id}>
                            {mergedPanels[id].label}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        className="mnx-block-icon"
                        title={strings.layout.remove}
                        aria-label={strings.layout.remove}
                        onClick={() => onChange(removeBlock(layout, block.id))}
                      >
                        ×
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className="mnx-block-icon"
                    title={block.collapsed ? strings.layout.expand : strings.layout.collapse}
                    aria-label={block.collapsed ? strings.layout.expand : strings.layout.collapse}
                    aria-expanded={!block.collapsed}
                    onClick={() => onChange(toggleCollapsed(layout, block.id))}
                  >
                    {block.collapsed ? '▸' : '▾'}
                  </button>
                </span>
              </div>
              {!block.collapsed && (
                <div className="mnx-block-body">
                  {spec ? spec.render(block) : <div className="mnx-block-missing">{strings.layout.unknownPanel(block.panel)}</div>}
                </div>
              )}
            </div>
          )
        })}

        {drag && dragBlock && (
          <div
            className="mnx-block is-ghost"
            style={{
              gridColumn: `${drag.previewX + 1} / span ${dragBlock.w}`,
              gridRow: `${drag.previewY + 1} / span ${dragBlock.h}`,
            }}
          />
        )}
      </div>

      {layout.blocks.length === 0 && <div className="mnx-empty">{strings.layout.empty}</div>}
    </section>
  )
}
