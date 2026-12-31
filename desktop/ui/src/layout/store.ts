/*
 * 布局落盘（D2-3）
 *
 * 存法由作者定：布局存到用户本地数据目录（Tauri app data 下的 layouts/），不写进仓库。
 * 理由：布局是个人配置，进公开仓库既外泄个人用法，又会因每次挪块产生 diff。
 * app data 不可写时退回 localStorage，代价是清缓存即丢失；退回这件事由界面显示，不静默。
 *
 * 本文件只搬运文本：解析后只核对「长得像布局」的最低几条，不重算格位、不改字段。
 */
import { invoke } from '../lib/bridge'
import type { LayoutDoc } from './types'

export type StoreBackend = 'appdata' | 'local'

export interface StoreState {
  /** 落点：app data 或退回浏览器缓存 */
  backend: StoreBackend
  /** app data 下的布局文件绝对路径；退回 localStorage 时为 null */
  path: string | null
  /** 落盘失败原因；没失败为 null */
  error: string | null
  /** 已有布局读不出来（损坏 / 形状不对）的原因；无旧布局或读取成功为 null */
  loadError: string | null
}

interface LayoutReadData {
  path?: string
  writable?: boolean
  content?: string | null
}

interface LayoutWriteData {
  path?: string
  bytes?: number
}

function localKey(surface: string, layoutId: string): string {
  return `mnx-layout:${surface}:${layoutId}`
}

/** 布局文件名：`<surface>__<layout_id>`，由 Rust 侧校验字符与长度后再拼路径。 */
export function layoutName(surface: string, layoutId: string): string {
  return `${surface}__${layoutId}`
}

/** 只做最低限度的形状核对：解析成功且像布局；失败时带回原因，不把损坏当成「没有布局」。 */
function parseLayout(text: string): { layout: LayoutDoc | null; error: string | null } {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err)
    return { layout: null, error: `不是合法 JSON（${reason}）` }
  }
  const doc = parsed as LayoutDoc
  if (!doc || typeof doc !== 'object') return { layout: null, error: '顶层不是对象' }
  if (typeof doc.version !== 'string' || typeof doc.surface !== 'string') {
    return { layout: null, error: '缺少 version 或 surface' }
  }
  if (!doc.grid || typeof doc.grid.columns !== 'number') {
    return { layout: null, error: '缺少 grid.columns' }
  }
  if (!Array.isArray(doc.blocks)) return { layout: null, error: '缺少 blocks 数组' }
  return { layout: doc, error: null }
}

export async function loadLayout(
  surface: string,
  layoutId: string,
): Promise<{ layout: LayoutDoc | null; state: StoreState }> {
  /* bridge 的 invoke 会把第二个参数再包一层 { request }，这里直接给命令参数。 */
  const result = await invoke<LayoutReadData>('layout_read', {
    name: layoutName(surface, layoutId),
  })
  const data = result.ok && result.exitCode === 0 ? result.data : null

  if (data && data.writable === true) {
    const content = typeof data.content === 'string' && data.content.trim() ? data.content : null
    if (content) {
      const parsed = parseLayout(content)
      return {
        layout: parsed.layout,
        state: { backend: 'appdata', path: data.path ?? null, error: null, loadError: parsed.error },
      }
    }
    /* 没有已存布局 = 首次打开，用壳的默认布局；落点仍是 app data。 */
    return {
      layout: null,
      state: { backend: 'appdata', path: data.path ?? null, error: null, loadError: null },
    }
  }

  const raw = localStorage.getItem(localKey(surface, layoutId))
  const parsed = raw ? parseLayout(raw) : { layout: null, error: null }
  return {
    layout: parsed.layout,
    state: {
      backend: 'local',
      path: null,
      /* 浏览器里跑（没有 Tauri）不算失败；真失败才把原因带回界面。 */
      error: result.available === false ? null : result.message ?? result.stderr ?? null,
      loadError: parsed.error,
    },
  }
}

export async function saveLayout(doc: LayoutDoc): Promise<StoreState> {
  const result = await invoke<LayoutWriteData>('layout_write', {
    name: layoutName(doc.surface, doc.layout_id),
    content: JSON.stringify(doc, null, 2),
  })

  if (result.ok && result.exitCode === 0) {
    const data = result.data as LayoutWriteData | null
    return { backend: 'appdata', path: data?.path ?? null, error: null, loadError: null }
  }

  localStorage.setItem(localKey(doc.surface, doc.layout_id), JSON.stringify(doc))
  return {
    backend: 'local',
    path: null,
    error: result.available === false ? null : result.message ?? result.stderr ?? null,
    loadError: null,
  }
}
