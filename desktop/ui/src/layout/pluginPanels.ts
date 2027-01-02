/*
 * 面板插件通用加载器（C3-4，契约见 contracts/plugin_panel.md）
 *
 * 构建期用 import.meta.glob 收集 plugins/*.json 中 kind=panel 的声明，按 surface
 * 合并进 LayoutCanvas 的面板表。新增面板插件只需加一份声明 JSON，不改 App.tsx
 * 与页面内建面板登记表；面板是自由字符串，不设品类白名单（R24）。
 */
import { createElement, type ReactNode } from 'react'
import type { PanelMap, PanelSpec } from './types'

interface PanelPluginItem {
  label?: string
  key?: string
  value?: string
}

interface PanelPluginContent {
  type?: string
  title?: string
  text?: string
  items?: PanelPluginItem[]
}

interface PanelPluginDecl {
  protocol?: string
  default_enabled?: boolean
  schema_version?: number
  kind?: string
  id?: string
  name?: string
  surface?: string
  min_w?: number
  min_h?: number
  default_w?: number
  default_h?: number
  content?: PanelPluginContent
}

const PANEL_ID = /^[a-z0-9][a-z0-9_-]*$/
const SURFACES = new Set(['home', 'judgments', 'any'])
const PLUGIN_PROTOCOL = 'mnx-plugin/1'

/* 构建期静态收集；新增 plugins/*.json 即被发现，无需改这里。 */
const modules = import.meta.glob('../../../../plugins/*.json', { eager: true }) as Record<
  string,
  { default?: unknown }
>

function positiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1
}

function parseDecl(entry: { default?: unknown }): PanelPluginDecl | null {
  const raw = entry && typeof entry === 'object' && 'default' in entry ? entry.default : entry
  if (!raw || typeof raw !== 'object') return null
  const decl = raw as PanelPluginDecl
  if (decl.protocol !== PLUGIN_PROTOCOL) return null
  if (typeof decl.default_enabled !== 'boolean') return null
  if (decl.kind !== 'panel' || decl.schema_version !== 1) return null
  if (typeof decl.id !== 'string' || !PANEL_ID.test(decl.id)) return null
  if (typeof decl.name !== 'string' || decl.name.length === 0) return null
  if (typeof decl.surface !== 'string' || !SURFACES.has(decl.surface)) return null
  if (!positiveInt(decl.min_w) || !positiveInt(decl.min_h)) return null
  if (!positiveInt(decl.default_w) || !positiveInt(decl.default_h)) return null
  if (decl.min_w > decl.default_w || decl.min_h > decl.default_h) return null
  const content = decl.content
  if (!content || typeof content !== 'object') return null
  if (content.type === 'text' && (typeof content.text !== 'string' || content.text.length === 0)) return null
  if (content.type === 'list' || content.type === 'kv') {
    if (!Array.isArray(content.items) || content.items.length === 0) return null
    for (const item of content.items) {
      if (!item || typeof item !== 'object') return null
      if (content.type === 'list' && (typeof item.label !== 'string' || typeof item.value !== 'string')) return null
      if (content.type === 'kv' && (typeof item.key !== 'string' || typeof item.value !== 'string')) return null
    }
  } else if (content.type !== 'text') {
    return null
  }
  return decl
}

const pluginDecls: PanelPluginDecl[] = Object.values(modules)
  .map(parseDecl)
  .filter((decl): decl is PanelPluginDecl => decl !== null)

function renderContent(decl: PanelPluginDecl): ReactNode {
  const content = decl.content
  if (!content) return null
  const title =
    content.title && content.title.length > 0
      ? createElement('div', { className: 'mnx-field-help' }, content.title)
      : null
  if (content.type === 'text') {
    return createElement('div', { className: 'mnx-neutral-note' }, createElement('span', null, content.text ?? ''))
  }
  if (content.type === 'list') {
    const items = (content.items ?? []).map((item, index) =>
      createElement('li', { key: index }, `${item.label ?? ''}: ${item.value ?? ''}`),
    )
    return createElement('div', null, title, createElement('ul', null, items))
  }
  if (content.type === 'kv') {
    const rows = (content.items ?? []).map((item, index) =>
      createElement('div', { key: index, className: 'mnx-field-help' }, `${item.key ?? ''}: ${item.value ?? ''}`),
    )
    return createElement('div', null, title, rows)
  }
  return null
}

/**
 * 把 plugins/*.json 中属于该工作面的面板合并进内建面板表。
 * 同名冲突时内建面板优先（插件不覆盖壳的内建块）。
 */
export function withPluginPanels(base: PanelMap, surface: string): PanelMap {
  if (pluginDecls.length === 0) return base
  const merged: PanelMap = { ...base }
  for (const decl of pluginDecls) {
    const id = decl.id as string
    if (decl.default_enabled === false) continue
    if (decl.surface !== 'any' && decl.surface !== surface) continue
    if (Object.prototype.hasOwnProperty.call(merged, id)) continue
    const spec: PanelSpec = {
      label: decl.name as string,
      minW: decl.min_w as number,
      minH: decl.min_h as number,
      defaultW: decl.default_w as number,
      defaultH: decl.default_h as number,
      render: () => renderContent(decl),
    }
    merged[id] = spec
  }
  return merged
}
