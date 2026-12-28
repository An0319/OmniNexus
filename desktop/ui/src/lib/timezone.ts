/*
 * 时区（D2-4）
 *
 * 时间戳存绝对时刻，另存 IANA 时区标识；偏移不是配置项，也不单独存成字段，
 * 而是由「这一刻 × 这个时区」现算出来的渲染结果。
 * 默认取系统时区；用户改过的选择存在 localStorage，改完立即对显示与后续写入生效。
 * 历史记录不批改：解析按字符串自带的偏移换算成同一瞬间，显示再按当前所选时区渲染。
 *
 * 本文件只做换算；存到哪、什么时候写由调用方决定。
 */

export const TIMEZONE_KEY = 'mnx-timezone'

/* 拿不到 Intl.supportedValuesOf 时的兜底列表：只求「能选到常用时区」，不冒充完整 IANA 表。 */
const FALLBACK_ZONES = [
  'UTC',
  'Asia/Shanghai',
  'Asia/Seoul',
  'Asia/Tokyo',
  'Asia/Hong_Kong',
  'Asia/Singapore',
  'Asia/Kolkata',
  'Asia/Dubai',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Moscow',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Sao_Paulo',
  'Australia/Sydney',
  'Pacific/Auckland',
]

function pad2(value: number): string {
  return String(Math.floor(Math.abs(value))).padStart(2, '0')
}

/** 这个字符串是不是 Intl 认得的 IANA 时区名；认不出就 false，不做猜测。 */
export function isValidTimeZone(zone: string): boolean {
  if (!zone) return false
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: zone })
    return true
  } catch {
    return false
  }
}

/** 系统时区（IANA 名，如 Asia/Seoul）；取不到或认不出时退回 UTC。 */
export function systemTimeZone(): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
  return zone && isValidTimeZone(zone) ? zone : 'UTC'
}

/**
 * 可选的时区列表：优先用运行环境的 IANA 表（Intl.supportedValuesOf）。
 * 无论走哪条路，都保证列表里有 UTC、系统时区与当前已选时区，免得下拉框显示空白。
 */
export function listTimeZones(): string[] {
  const supported = (
    Intl as unknown as { supportedValuesOf?: (key: 'timeZone') => string[] }
  ).supportedValuesOf
  let zones: string[] = []
  if (typeof supported === 'function') {
    try {
      zones = supported('timeZone')
    } catch {
      zones = []
    }
  }
  if (zones.length === 0) zones = [...FALLBACK_ZONES]

  const set = new Set(zones)
  set.add('UTC')
  set.add(systemTimeZone())
  set.add(loadTimeZone())
  return Array.from(set)
}

/** 当前已选时区：存过且认得就用它，否则按系统时区。 */
export function loadTimeZone(): string {
  try {
    const stored = localStorage.getItem(TIMEZONE_KEY)
    if (stored && isValidTimeZone(stored)) return stored
  } catch {
    /* localStorage 不可用（或无痕模式拒绝写入）：按系统时区，不报错。 */
  }
  return systemTimeZone()
}

/** 记住用户的选择；存不下只在这次会话生效，界面不因此拦人。 */
export function saveTimeZone(zone: string): void {
  try {
    localStorage.setItem(TIMEZONE_KEY, zone)
  } catch {
    /* 同上：存不下不算失败，下一次打开回到系统时区。 */
  }
}

interface ZoneParts {
  year: number
  month: number
  day: number
  hour: number
  minute: number
  second: number
}

function zoneParts(at: Date, zone: string): ZoneParts {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).formatToParts(at)
  const pick = (type: string): number => Number(parts.find((part) => part.type === type)?.value ?? '0')
  return {
    year: pick('year'),
    month: pick('month'),
    day: pick('day'),
    hour: pick('hour'),
    minute: pick('minute'),
    second: pick('second'),
  }
}

/** 该时区在这一刻相对 UTC 的偏移（分钟，东为正）；由 IANA 时区现算，不读死值。 */
export function offsetMinutesAt(at: Date, zone: string): number {
  const parts = zoneParts(at, zone)
  const asUtc = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second)
  const atSecond = Math.floor(at.getTime() / 1000) * 1000
  return Math.round((asUtc - atSecond) / 60000)
}

function offsetLabel(minutes: number): string {
  const sign = minutes >= 0 ? '+' : '-'
  const abs = Math.abs(minutes)
  return `${sign}${pad2(Math.trunc(abs / 60))}:${pad2(abs % 60)}`
}

/**
 * 把绝对时刻写成该时区的 ISO 8601（带偏移）。
 * 字符串表示的仍是同一瞬间：换成别的时区读，换算回 UTC 完全相等。
 */
export function isoInZone(at: Date = new Date(), zone: string = systemTimeZone()): string {
  const parts = zoneParts(at, zone)
  return (
    `${parts.year}-${pad2(parts.month)}-${pad2(parts.day)}` +
    `T${pad2(parts.hour)}:${pad2(parts.minute)}:${pad2(parts.second)}` +
    offsetLabel(offsetMinutesAt(at, zone))
  )
}

/**
 * 显示用：把任意带偏移（或 Z）的时刻按所选时区渲染。
 * 解析失败就原样返回，不猜、不补一个当前时间。
 */
export function formatInZone(iso: string, zone: string): string {
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return iso
  const parts = zoneParts(at, zone)
  const offset = offsetMinutesAt(at, zone)
  return (
    `${parts.year}-${pad2(parts.month)}-${pad2(parts.day)} ` +
    `${pad2(parts.hour)}:${pad2(parts.minute)}:${pad2(parts.second)} ` +
    `(${zone}, ${offsetLabel(offset)})`
  )
}

/**
 * 界面显示用：按所选时区渲染 UTC 时刻（复用 formatInZone）。
 * 时区取不到/非法或值无法解析时回退原值，不返回空白；空值原样返回空串。
 */
export function renderInZone(iso: string | null | undefined, zone: string | null | undefined): string {
  const raw = (iso ?? '').trim()
  if (!raw) return ''
  if (!zone || !isValidTimeZone(zone)) return raw
  try {
    return formatInZone(raw, zone)
  } catch {
    return raw
  }
}
