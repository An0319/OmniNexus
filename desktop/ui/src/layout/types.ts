/*
 * 布局形状（对应 schemas/layout.schema.json 与 docs/面板拼装口径.md）
 *
 * 这里只放形状：布局只记格子，不记像素；panel 与 surface 是自由字符串，
 * 本文件不设品类白名单，加一种面板不需要改这里。
 */
import type { ReactNode } from 'react'

export interface LayoutBlock {
  id: string
  panel: string
  x: number
  y: number
  w: number
  h: number
  title?: string
  props?: Record<string, unknown>
  collapsed?: boolean
}

export interface LayoutDoc {
  version: string
  layout_id: string
  surface: string
  grid: { columns: number; rows?: number }
  blocks: LayoutBlock[]
  saved_at: string
  /*
   * 写入这份布局时用的 IANA 时区（D2-4），如 Asia/Seoul。
   * saved_at 里的偏移只是那一刻按这个时区渲染出来的结果，不是独立的配置项；
   * 历史布局没有这个字段，照读取时的显示时区渲染即可，不回填。
   */
  saved_at_tz?: string
  note?: string
}

/** 一块面板在壳里的实现：显示名、最小尺寸、加块时的默认尺寸、渲染函数。 */
export interface PanelSpec {
  label: string
  minW: number
  minH: number
  defaultW: number
  defaultH: number
  render: (block: LayoutBlock) => ReactNode
}

/** 某个工作面上「已实现的面板」登记表；键是 panel 字符串，不是品类白名单。 */
export type PanelMap = Record<string, PanelSpec>

export type LayoutIssueCode = 'duplicate-id' | 'overflow' | 'overlap' | 'too-small' | 'unknown-panel'

/** 校验结果只带编号与参数，具体措辞在 LayoutCanvas 里按 i18n 拼，不在这里写死中文。 */
export interface LayoutIssue {
  code: LayoutIssueCode
  blockId: string
  detail?: string
}
