/*
 * 进程桥 · 前端契约 omninexus-bridge/v1
 *
 * Rust 侧只搬运：spawn Python、回传 exitCode/stdout/stderr/data。
 * 前端在这里做参数校验，失败一律返回结构化的 ok:false，不伪造任何结果。
 * 时间纪律：--at 必须由调用方显式传入 ISO-8601 UTC（带 Z），不交给 Python 取系统时间。
 */

import { strings } from '../i18n'

export interface BridgeResult<T = unknown> {
  ok: boolean
  available: boolean
  code: string | null
  message: string | null
  command: string
  exitCode: number | null
  stdout: string
  stderr: string
  data: T | null
  /** 用户主动取消导致进程终止（不是失败，也不是「没有结果」）。 */
  cancelled: boolean
}

export interface TimelineRequest {
  mode: 'topic' | 'entity'
  topic?: string | null
  entity?: string | null
  start: string
  end: string
  sources?: string[] | null
  maxPerSource?: number
  outDir?: string
  pythonPath?: string
}

export interface TimelineEvent {
  event_id: string
  time: string
  time_precision?: string
  future?: boolean
  subject: string
  action: string
  action_text?: string
  object?: string | null
  value?: { kind: string; raw?: string | null; number?: number | null; unit?: string | null }
  source_url: string
  url_kind?: string
  data_quality?: string
  source_name: string
  fetched_at_utc?: string
  excerpt?: string
  excerpt_kind?: string
  extract_method?: string
  window_edge?: boolean
  view?: Record<string, unknown>
  sources?: {
    source_name?: string
    source_url?: string
    url_kind?: string
    fetched_at_utc?: string
    excerpt?: string
  }[]
}

export interface TimelineData {
  outDir: string
  eventsJson: string
  eventsMd: string
  rawItemsJson: string
  eventsJsonExists: boolean
  eventsJsonFresh?: boolean
  rawItemsJsonExists: boolean
  eventsDoc?: TimelineDoc
}

export interface TimelineDoc {
  status?: string
  meta?: {
    mode?: string
    query?: string
    window_start?: string
    window_end?: string
    generated_at_utc?: string
    extract_method?: string
    ruleset?: string
    sources?: string[]
    sources_stats?: Record<
      string,
      { fetched?: number; accepted?: number; rejected?: number; elapsed_s?: number; error?: string | null }
    >
    stats?: {
      raw_items?: number
      events?: number
      rejects?: number
      merged_duplicates?: number
      reject_reasons?: Record<string, number>
      window_excluded?: number
      window_edge_kept?: number
    }
  }
  events?: TimelineEvent[]
  rejects?: { reason?: string; title?: string; source_id?: string; url?: string; date?: string }[]
}

export interface SourceInfo {
  id: string
  name: string
  lang: string
  url_kind?: string | null
  status?: string | null
}

export interface RegistryRow {
  id: string
  expires_on: string
  registered_at: string
  provenance: string
  claim_canonical: string
  verdict: 'hit' | 'miss' | 'undetermined' | null
  reason_code: string | null
}

export interface VerifyRow {
  id: string
  status: string
  reason_code?: string | null
  detail?: string | null
  observed?: unknown
}

export interface VerifyPayload {
  at: string
  counts: Record<string, number>
  results: VerifyRow[]
}

/* ── 环境常量（与 CLI 默认值保持一致） ── */
export const CONTRACT_VERSION = 'omninexus-bridge/v1'

/* `pythonPath` 不再有前端默认值：传 null 表示交给壳自动发现解释器
   （壳的顺序是 调用方传入 → 环境变量 MNX_PYTHON → PATH → 常见安装目录）。 */

export const DEFAULTS = {
  outDir: 'phase0/timeline/out',
  ledger: 'phase0/registry/registry.ledger.jsonl',
  maxPerSource: 60,
}

/* 默认勾选偏好（不是源清单）：源清单只从引擎 --list-sources 读。
   选东财 / 新浪 / 36氪 / 巨潮：两家快讯覆盖面广、36氪更新快、巨潮是官方公告源；
   北交所与国家统计局保留可选，但更新慢、覆盖窄，不默认拖慢首次抓取。 */
export const DEFAULT_SOURCE_IDS = ['eastmoney_news', 'sina_roll', 'kr36', 'cninfo']

const ISO_AT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

type TauriCore = { invoke: (cmd: string, args?: unknown) => Promise<unknown> }
type TauriEvent = {
  listen: (name: string, cb: (event: { payload?: unknown }) => void) => Promise<() => void>
}

function tauriCore(): TauriCore | null {
  const g = globalThis as unknown as { __TAURI__?: { core?: TauriCore } }
  return g.__TAURI__?.core ?? null
}

function tauriEvent(): TauriEvent | null {
  const g = globalThis as unknown as { __TAURI__?: { event?: TauriEvent } }
  return g.__TAURI__?.event ?? null
}

export function available(): boolean {
  return !!tauriCore()
}

function fail(command: string, code: string, message: string, isAvailable: boolean): BridgeResult<never> {
  return {
    ok: false,
    available: isAvailable,
    code,
    message,
    command,
    exitCode: null,
    stdout: '',
    stderr: '',
    data: null,
    cancelled: false,
  }
}

export function invoke<T>(command: string, request: unknown): Promise<BridgeResult<T>> {
  const core = tauriCore()
  if (!core) {
    return Promise.resolve(
      fail(
        command,
        'BRIDGE_NOT_AVAILABLE',
        strings.bridge.notAvailable,
        false,
      ),
    )
  }
  return core
    .invoke(command, { request })
    .then((raw) => {
      const payload = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
      return {
        ok: true,
        available: true,
        code: null,
        message: null,
        command,
        exitCode: typeof payload.exitCode === 'number' ? payload.exitCode : null,
        stdout: typeof payload.stdout === 'string' ? payload.stdout : '',
        stderr: typeof payload.stderr === 'string' ? payload.stderr : '',
        data: (payload.data === undefined ? null : payload.data) as T | null,
        cancelled: payload.cancelled === true,
      }
    })
    .catch((err: unknown) => {
      const message = err instanceof Error ? err.message : String(err)
      return fail(command, 'BRIDGE_ERROR', message, true)
    })
}

/* 外部链接只走这一条：交给系统默认浏览器，不在应用内开新窗口。
   返回 null = 已交出去；返回字符串 = 失败原因，界面必须如实显示，不能假装打开成功。 */
export async function openExternal(url: string): Promise<string | null> {
  const text = (url || '').trim()
  if (!/^(https?):\/\/\S+$/i.test(text)) {
    return strings.bridge.openSchemeOnly
  }
  const core = tauriCore()
  if (!core) {
    return strings.bridge.openUnavailable
  }
  try {
    await core.invoke('plugin:opener|open_url', { url: text })
    return null
  } catch (err) {
    return err instanceof Error ? err.message : String(err)
  }
}

export function validateAt(value: string): string | null {
  const text = (value || '').trim()
  if (!ISO_AT.test(text)) {
    return strings.bridge.invalidAt
  }
  return null
}

export function validateDate(value: string, label: string): string | null {
  const text = (value || '').trim()
  if (!ISO_DATE.test(text)) return strings.bridge.invalidDate(label)
  const [year, month, day] = text.split('-').map(Number)
  const at = new Date(Date.UTC(year, month - 1, day))
  if (
    at.getUTCFullYear() !== year ||
    at.getUTCMonth() !== month - 1 ||
    at.getUTCDate() !== day
  ) {
    return strings.bridge.invalidCalendarDate(label)
  }
  return null
}

/** 可用源清单：由引擎扫描 phase0/timeline/sources/*.json 输出，壳里不另存名单。 */
export function listSources(request?: { pythonPath?: string }): Promise<BridgeResult<SourceInfo[]>> {
  return invoke<SourceInfo[]>('list_sources', {
    pythonPath: request?.pythonPath || null,
  })
}

export function runTimeline(request: TimelineRequest): Promise<BridgeResult<TimelineData>> {
  const command = 'run_timeline'
  const mode = request.mode === 'entity' ? 'entity' : 'topic'
  const query = mode === 'entity' ? request.entity : request.topic
  if (!query || !String(query).trim()) {
    return Promise.resolve(
      fail(
        command,
        'INVALID_REQUEST',
        mode === 'entity' ? strings.bridge.needEntity : strings.bridge.needTopic,
        true,
      ),
    )
  }
  const startErr = validateDate(request.start, strings.common.startDate)
  if (startErr) return Promise.resolve(fail(command, 'INVALID_REQUEST', startErr, true))
  const endErr = validateDate(request.end, strings.common.endDate)
  if (endErr) return Promise.resolve(fail(command, 'INVALID_REQUEST', endErr, true))
  if (request.start > request.end) {
    return Promise.resolve(fail(command, 'INVALID_REQUEST', strings.bridge.startAfterEnd, true))
  }
  const max = request.maxPerSource === undefined ? DEFAULTS.maxPerSource : Number(request.maxPerSource)
  if (!Number.isFinite(max) || max < 1 || max > 200) {
    return Promise.resolve(fail(command, 'INVALID_REQUEST', strings.bridge.maxPerSource, true))
  }
  const sources = Array.isArray(request.sources)
    ? request.sources.map((name) => String(name).trim()).filter((name) => name.length > 0)
    : []
  if (sources.length === 0) {
    return Promise.resolve(fail(command, 'INVALID_REQUEST', strings.bridge.needSource, true))
  }
  return invoke<TimelineData>(command, {
    mode,
    topic: mode === 'topic' ? String(request.topic).trim() : null,
    entity: mode === 'entity' ? String(request.entity).trim() : null,
    start: request.start.trim(),
    end: request.end.trim(),
    sources,
    maxPerSource: Math.floor(max),
    outDir: request.outDir || DEFAULTS.outDir,
    pythonPath: request.pythonPath || null,
  })
}

export function registryRegister(request: {
  payload: Record<string, unknown>
  at: string
  ledger?: string
  pythonPath?: string
}): Promise<BridgeResult<{ status: string; record: unknown; ledger: string }>> {
  const command = 'registry_register'
  const atErr = validateAt(request.at)
  if (atErr) return Promise.resolve(fail(command, 'INVALID_REQUEST', atErr, true))
  return invoke(command, {
    payload: request.payload,
    at: request.at.trim(),
    ledger: request.ledger || DEFAULTS.ledger,
    pythonPath: request.pythonPath || null,
  })
}

export function registryVerify(request: {
  at: string
  id?: string
  ledger?: string
  pythonPath?: string
}): Promise<BridgeResult<VerifyPayload>> {
  const command = 'registry_verify'
  const atErr = validateAt(request.at)
  if (atErr) return Promise.resolve(fail(command, 'INVALID_REQUEST', atErr, true))
  return invoke(command, {
    at: request.at.trim(),
    id: request.id ? request.id.trim() : null,
    ledger: request.ledger || DEFAULTS.ledger,
    pythonPath: request.pythonPath || null,
  })
}

export function registryList(request: {
  ledger?: string
  pythonPath?: string
}): Promise<BridgeResult<RegistryRow[]>> {
  return invoke('registry_list', {
    ledger: request.ledger || DEFAULTS.ledger,
    pythonPath: request.pythonPath || null,
  })
}

export function registryChainCheck(request: {
  ledger?: string
  pythonPath?: string
}): Promise<BridgeResult<{ ok?: boolean; broken_at?: number | null; total?: number; note?: string }>> {
  return invoke('registry_chain_check', {
    ledger: request.ledger || DEFAULTS.ledger,
    pythonPath: request.pythonPath || null,
  })
}

export function registryReconcile(request: {
  ledger?: string
  pythonPath?: string
}): Promise<BridgeResult<Record<string, unknown>>> {
  return invoke('registry_reconcile', {
    ledger: request.ledger || DEFAULTS.ledger,
    pythonPath: request.pythonPath || null,
  })
}

export interface ProgressPayload {
  kind: 'line' | 'exit'
  seq?: number
  line?: string
  exitCode?: number
  cancelled?: boolean
}

export type CancelStatus = 'cancelled' | 'already_finished' | 'not_running' | 'failed'

export interface CancelResult {
  status: CancelStatus
  /** status 为 failed 时给出可读原因；其余态为 null。 */
  message: string | null
}

/**
 * 请求终止当前正在跑的 timeline 子进程（不设自动超时，只有用户点击才终止）。
 * 竞态：进程已结束但界面尚未收到结果时点取消，壳返回 already_finished，不报错、不标取消。
 * 终止失败（壳报错或回执异常）返回 failed + 原因，不归成 not_running。
 */
export function cancelTimeline(): Promise<CancelResult> {
  const core = tauriCore()
  if (!core) return Promise.resolve({ status: 'failed', message: strings.bridge.notAvailable })
  return core.invoke('cancel_timeline').then(
    (raw): CancelResult => {
      const payload = (raw && typeof raw === 'object' ? raw : {}) as { status?: unknown; message?: unknown }
      const message =
        typeof payload.message === 'string' && payload.message.trim() ? payload.message : null
      if (
        payload.status === 'cancelled' ||
        payload.status === 'already_finished' ||
        payload.status === 'not_running'
      ) {
        return { status: payload.status, message: null }
      }
      if (payload.status === 'failed') {
        return { status: 'failed', message: message ?? strings.bridge.cancelNoReason }
      }
      return { status: 'failed', message: strings.bridge.cancelBadResponse }
    },
    (err: unknown): CancelResult => {
      const message = err instanceof Error ? err.message : String(err)
      return {
        status: 'failed',
        message: message.trim() ? message : strings.bridge.cancelNoReason,
      }
    },
  )
}

export function onTimelineProgress(
  callback: (payload: ProgressPayload) => void,
  onError?: (reason: string) => void,
): () => void {
  const evt = tauriEvent()
  if (!evt) {
    onError?.(strings.bridge.progressNoEvent)
    return () => {}
  }
  let unlisten: (() => void) | null = null
  let disposed = false
  evt
    .listen('timeline-progress', (event) => {
      const payload = (event?.payload ?? event) as ProgressPayload
      callback(payload)
    })
    .then((fn) => {
      if (disposed) fn()
      else unlisten = fn
    })
    .catch((err: unknown) => {
      unlisten = null
      if (disposed) return
      const message = err instanceof Error ? err.message : String(err)
      onError?.(message.trim() ? message : strings.bridge.progressNoReason)
    })
  return () => {
    disposed = true
    if (unlisten) unlisten()
  }
}

/* ── 时间工具：界面只在显示层换算，任务参数一律显式传 UTC ── */
export function utcNowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, 'Z')
}

export function utcToday(): string {
  return new Date().toISOString().slice(0, 10)
}

export function shiftDays(dateIso: string, days: number): string {
  const d = new Date(`${dateIso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}
