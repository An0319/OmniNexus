import { Fragment, useEffect, useRef, useState } from 'react'
import { GlassCard, ResultBanner, SectionLabel } from '../components/ds'
import { strings } from '../i18n'
import {
  DEFAULTS,
  DEFAULT_SOURCE_IDS,
  cancelTimeline,
  listSources,
  onTimelineProgress,
  openExternal,
  runTimeline,
  shiftDays,
  utcToday,
  type BridgeResult,
  type SourceInfo,
  type TimelineData,
  type TimelineEvent,
} from '../lib/bridge'
import { classifyTimeline, type TimelineClass } from '../lib/status-map'
import { renderInZone } from '../lib/timezone'
import { detectMode, modeLabel, type QueryMode } from '../lib/mode'
import LayoutCanvas from '../layout/LayoutCanvas'
import type { StoreState } from '../layout/store'
import type { LayoutBlock, LayoutDoc, PanelMap } from '../layout/types'

interface RunState {
  mode: QueryMode
  query: string
  result: BridgeResult<TimelineData>
  cancelled: boolean
}

interface BannerSpec {
  tone: 'warn' | 'neg' | 'info'
  title: string
  tags: string[]
}

/** 四个工作块共用的状态：拆块之后状态仍在页面这一层，块只是渲染入口。 */
interface HomeModel {
  query: string
  askMode: boolean
  setAskMode: (value: boolean) => void
  changeQuery: (value: string) => void
  start: string
  end: string
  setStart: (value: string) => void
  setEnd: (value: string) => void
  sources: string[]
  allSources: SourceInfo[]
  sourcesLoading: boolean
  sourcesLoadError: string | null
  sourceError: string | null
  sourceLabel: (id: string) => string
  toggleSource: (name: string) => void
  maxPerSource: number
  setMaxPerSource: (value: number) => void
  running: boolean
  cancelling: boolean
  cancelError: string | null
  progressError: string | null
  log: { seq?: number; line: string }[]
  run: RunState | null
  detected: QueryMode | null
  cls: TimelineClass | null
  exitCode: number | null
  timeZone: string
  submit: () => void
  startRun: (mode: QueryMode) => void
  cancel: () => void
}

/* 固定高度块内的提示可能落在块体滚动区下方：提示出现时自动滚到最近可见处。 */
function useRevealOnChange(key: string | null) {
  const ref = useRef<HTMLDivElement | null>(null)
  useEffect(() => {
    if (key) ref.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [key])
  return ref
}

function useHomeModel(timeZone: string): HomeModel {
  const [query, setQuery] = useState('')
  const [askMode, setAskMode] = useState(false)
  const [end, setEnd] = useState(utcToday())
  const [start, setStart] = useState(() => shiftDays(utcToday(), -30))
  const [sources, setSources] = useState<string[]>([])
  const [allSources, setAllSources] = useState<SourceInfo[]>([])
  const [sourcesLoading, setSourcesLoading] = useState(true)
  const [sourcesLoadError, setSourcesLoadError] = useState<string | null>(null)
  const [sourceError, setSourceError] = useState<string | null>(null)
  const [maxPerSource, setMaxPerSource] = useState(DEFAULTS.maxPerSource)
  const [running, setRunning] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [cancelError, setCancelError] = useState<string | null>(null)
  const [progressError, setProgressError] = useState<string | null>(null)
  const [log, setLog] = useState<{ seq?: number; line: string }[]>([])
  const [run, setRun] = useState<RunState | null>(null)

  /* 源清单只从引擎 --list-sources 读；默认勾选中文源组里的常用四家。 */
  useEffect(() => {
    let alive = true
    void (async () => {
      const result = await listSources()
      if (!alive) return
      if (!result.ok) {
        setSourcesLoading(false)
        setSourcesLoadError(result.message ?? strings.common.bridgeNoResult)
        return
      }
      if (result.exitCode !== 0) {
        setSourcesLoading(false)
        setSourcesLoadError(result.stderr.trim() || strings.app.readExit(result.exitCode))
        return
      }
      const list = Array.isArray(result.data) ? result.data : []
      setAllSources(list)
      const ids = new Set(list.map((item) => item.id))
      const preferred = DEFAULT_SOURCE_IDS.filter((id) => ids.has(id))
      setSources(
        preferred.length > 0
          ? preferred
          : list
              .filter((item) => item.lang === 'zh')
              .slice(0, 4)
              .map((item) => item.id),
      )
      setSourcesLoading(false)
    })()
    return () => {
      alive = false
    }
  }, [])

  const detected = detectMode(query)
  const cls: TimelineClass | null =
    run && run.result.ok
      ? classifyTimeline(run.result.data?.eventsDoc, { cancelled: run.cancelled })
      : null
  const exitCode = run?.result.exitCode ?? null

  function sourceLabel(id: string): string {
    const info = allSources.find((item) => item.id === id)
    return info ? info.name : id
  }

  function toggleSource(name: string) {
    setSourceError(null)
    if (sources.includes(name)) {
      setSources((prev) => prev.filter((s) => s !== name))
      return
    }
    const info = allSources.find((item) => item.id === name)
    if (info) {
      const conflict = sources
        .map((id) => allSources.find((item) => item.id === id))
        .find((item) => item && item.lang !== info.lang)
      if (conflict && conflict.lang !== info.lang) {
        setSourceError(
          strings.home.settings.mixedLangError(
            strings.home.settings.langName(conflict.lang),
            strings.home.settings.langName(info.lang),
          ),
        )
        return
      }
    }
    setSources((prev) => [...prev, name])
  }

  function changeQuery(value: string) {
    setQuery(value)
    setAskMode(false)
  }

  async function startRun(mode: QueryMode) {
    const text = query.trim()
    if (!text || running) return
    setAskMode(false)
    setRunning(true)
    setCancelling(false)
    setCancelError(null)
    setProgressError(null)
    setLog([])
    setRun(null)

    const unsubscribe = onTimelineProgress(
      (payload) => {
        if (payload.kind === 'line' && typeof payload.line === 'string') {
          const line = payload.line
          setLog((prev) => [...prev.slice(-80), { seq: payload.seq, line }])
        }
      },
      (reason) => setProgressError(reason),
    )

    try {
      const result = await runTimeline({
        mode,
        topic: mode === 'topic' ? text : null,
        entity: mode === 'entity' ? text : null,
        start,
        end,
        sources,
        maxPerSource,
      })
      setRun({ mode, query: text, result, cancelled: result.cancelled })
    } finally {
      unsubscribe()
      setRunning(false)
      setCancelling(false)
    }
  }

  async function cancel() {
    if (!running || cancelling) return
    setCancelling(true)
    setCancelError(null)
    const result = await cancelTimeline()
    // already_finished / not_running 是竞态或已结束：不报错，等原结果按正常路径回来。
    if (result.status === 'failed') {
      setCancelling(false)
      setCancelError(result.message ?? strings.bridge.cancelNoReason)
      return
    }
    if (result.status !== 'cancelled') setCancelling(false)
  }

  function submit() {
    if (!query.trim() || running) return
    const mode = detectMode(query)
    if (!mode) {
      setAskMode(true)
      return
    }
    void startRun(mode)
  }

  return {
    query,
    askMode,
    setAskMode,
    changeQuery,
    start,
    end,
    setStart,
    setEnd,
    sources,
    allSources,
    sourcesLoading,
    sourcesLoadError,
    sourceError,
    sourceLabel,
    toggleSource,
    maxPerSource,
    setMaxPerSource,
    running,
    cancelling,
    cancelError,
    progressError,
    log,
    run,
    detected,
    cls,
    exitCode,
    timeZone,
    submit,
    startRun,
    cancel: () => void cancel(),
  }
}

/* 默认布局：块表见 docs/面板拼装口径.md 第 3 节；5 块固定框架不进布局。 */
export function createHomeBlocks(): LayoutBlock[] {
  return [
    { id: 'ask', panel: 'ask', x: 0, y: 0, w: 6, h: 2 },
    { id: 'crawl-settings', panel: 'crawl-settings', x: 6, y: 0, w: 6, h: 2, collapsed: true },
    { id: 'result', panel: 'result', x: 0, y: 2, w: 12, h: 6 },
    { id: 'result-detail', panel: 'result-detail', x: 0, y: 8, w: 12, h: 3, collapsed: true },
  ]
}

function buildHomePanels(model: HomeModel): PanelMap {
  return {
    ask: {
      label: strings.panels.ask,
      minW: 3,
      minH: 2,
      defaultW: 6,
      defaultH: 2,
      render: () => <AskPanel model={model} />,
    },
    'crawl-settings': {
      label: strings.panels.crawlSettings,
      minW: 3,
      minH: 2,
      defaultW: 6,
      defaultH: 2,
      render: () => <CrawlSettingsPanel model={model} />,
    },
    result: {
      label: strings.panels.result,
      minW: 4,
      minH: 3,
      defaultW: 12,
      defaultH: 6,
      render: () => <ResultPanel model={model} />,
    },
    'result-detail': {
      label: strings.panels.resultDetail,
      minW: 4,
      minH: 2,
      defaultW: 12,
      defaultH: 3,
      render: () => <ResultDetailPanel model={model} />,
    },
  }
}

export default function Home({
  layout,
  onLayoutChange,
  storage,
  timeZone,
  introSeen,
  onDismissIntro,
}: {
  layout: LayoutDoc
  onLayoutChange: (next: LayoutDoc) => void
  storage: StoreState | null
  timeZone: string
  introSeen: boolean
  onDismissIntro: () => void
}) {
  const model = useHomeModel(timeZone)

  return (
    <>
      <SectionLabel index="01" title={strings.home.sectionTitle} />

      <div className="mnx-page-head">
        <h1 className="mnx-page-title">{strings.home.title}</h1>
        <p className="mnx-page-lede">{strings.home.lede}</p>
      </div>

      {!introSeen && (
        <GlassCard accent style={{ marginBottom: 24 }}>
          <div className="mnx-intro-copy">
            <p>
              <strong>{strings.home.intro.abilityTitle}</strong>
              {strings.home.intro.abilityBody}
            </p>
            <p>
              <strong>{strings.home.intro.offlineTitle}</strong>
              {strings.home.intro.offlineBody}
            </p>
            <p>
              <strong>{strings.home.intro.scopeTitle}</strong>
              {strings.home.intro.scopeBody}
            </p>
          </div>
          <div className="mnx-intro-foot">
            <span>{strings.home.intro.footerNote}</span>
            <button type="button" className="mnx-btn" onClick={onDismissIntro}>
              {strings.home.intro.dismiss}
            </button>
          </div>
        </GlassCard>
      )}

      <LayoutCanvas
        layout={layout}
        panels={buildHomePanels(model)}
        storage={storage}
        timeZone={timeZone}
        onChange={onLayoutChange}
      />
    </>
  )
}

/* ── 块 1：输入与发起 ───────────────────────────────────────── */
function AskPanel({ model }: { model: HomeModel }) {
  const cancelAlertRef = useRevealOnChange(model.running ? model.cancelError : null)
  const progressAlertRef = useRevealOnChange(model.running ? model.progressError : null)
  return (
    <>
      <label className="mnx-ask-label" htmlFor="mnx-ask">
        {strings.home.askLabel}
      </label>
      <input
        id="mnx-ask"
        className="mnx-ask-input"
        value={model.query}
        placeholder={strings.home.placeholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => model.changeQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            model.submit()
          }
        }}
      />

      <div className="mnx-examples">
        <span>{strings.home.exampleLabel}</span>
        {strings.home.examples.map((item) => (
          <button
            key={item.text}
            type="button"
            className="mnx-example"
            title={strings.home.exampleTitle(item.hint)}
            onClick={() => model.changeQuery(item.text)}
          >
            {item.text}
          </button>
        ))}
      </div>

      <div className="mnx-ask-row">
        <button
          type="button"
          className="mnx-btn is-primary"
          onClick={model.submit}
          disabled={model.running || !model.query.trim()}
        >
          {model.running ? strings.home.starting : strings.home.start}
        </button>
        <span className="mnx-ask-hint">
          {model.askMode
            ? strings.home.confirmAsk
            : model.detected
              ? strings.home.willQuery(modeLabel(model.detected))
              : strings.home.enterHint}
        </span>
      </div>

      {model.askMode && (
        <div className="mnx-ask-row" role="group" aria-label={strings.home.confirmGroupLabel}>
          <span className="mnx-ask-hint">{strings.home.bothWork(model.query.trim())}</span>
          <button type="button" className="mnx-btn" onClick={() => void model.startRun('topic')}>
            {strings.home.isTopic}
          </button>
          <button type="button" className="mnx-btn" onClick={() => void model.startRun('entity')}>
            {strings.home.isEntity}
          </button>
        </div>
      )}

      {model.running && (
        <div className="mnx-ask-row">
          <div className="mnx-progress-line">
            <i />
            <span>
              {model.log.length
                ? model.log[model.log.length - 1].line
                : model.progressError
                  ? strings.home.runningNoProgress
                  : strings.home.startingCrawl}
            </span>
          </div>
          <button
            type="button"
            className="mnx-btn"
            onClick={model.cancel}
            disabled={model.cancelling}
          >
            {model.cancelling ? strings.home.stopping : strings.home.cancel}
          </button>
        </div>
      )}

      {model.running && model.progressError && (
        <div ref={progressAlertRef} className="mnx-field-help" role="status" style={{ color: 'var(--warn, #fbbf24)' }}>
          {strings.home.progressUnavailable(model.progressError)}
        </div>
      )}

      {model.running && model.cancelError && (
        <div
          ref={cancelAlertRef}
          className="mnx-field-help"
          role="alert"
          style={{ color: 'var(--neg, #f87171)' }}
        >
          {strings.home.cancelFailed(model.cancelError)}
        </div>
      )}
    </>
  )
}

/* ── 块 2：抓取设置 ─────────────────────────────────────────── */
function CrawlSettingsPanel({ model }: { model: HomeModel }) {
  const sourceErrorRef = useRevealOnChange(model.sourceError)
  const langs = Array.from(new Set(model.allSources.map((item) => item.lang)))
  const selectedLangs = new Set(
    model.sources
      .map((id) => model.allSources.find((item) => item.id === id)?.lang)
      .filter((lang): lang is string => !!lang),
  )
  const activeLang = selectedLangs.size === 1 ? Array.from(selectedLangs)[0] : null
  return (
    <div className="mnx-grid">
      <div className="mnx-field">
        <label htmlFor="mnx-start">{strings.common.startDate}</label>
        <input
          id="mnx-start"
          value={model.start}
          onChange={(e) => model.setStart(e.target.value)}
          placeholder="YYYY-MM-DD"
        />
      </div>
      <div className="mnx-field">
        <label htmlFor="mnx-end">{strings.common.endDate}</label>
        <input id="mnx-end" value={model.end} onChange={(e) => model.setEnd(e.target.value)} placeholder="YYYY-MM-DD" />
      </div>
      <div className="mnx-field">
        <label htmlFor="mnx-max">{strings.home.settings.maxPerSource}</label>
        <input
          id="mnx-max"
          type="number"
          min={1}
          max={200}
          value={model.maxPerSource}
          onChange={(e) => model.setMaxPerSource(Number(e.target.value))}
        />
      </div>
      <div className="mnx-field is-full">
        <label>{strings.home.settings.sources}</label>
        {model.sourcesLoading && (
          <div className="mnx-field-help">{strings.home.settings.sourcesLoading}</div>
        )}
        {model.sourcesLoadError && (
          <div className="mnx-field-help" role="alert">
            {strings.home.settings.sourcesLoadFailed(model.sourcesLoadError)}
          </div>
        )}
        {!model.sourcesLoading &&
          !model.sourcesLoadError &&
          langs.map((lang) => (
            <div key={lang} style={{ marginTop: 8 }}>
              <div className="mnx-field-help">
                {strings.home.settings.sourceGroups[lang] ?? strings.home.settings.langName(lang)}
              </div>
              <div className="mnx-examples" style={{ marginTop: 4 }}>
                {model.allSources
                  .filter((item) => item.lang === lang)
                  .map((item) => {
                    const on = model.sources.includes(item.id)
                    const blocked = !!activeLang && !on && item.lang !== activeLang
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className="mnx-example"
                        aria-pressed={on}
                        onClick={() => model.toggleSource(item.id)}
                        style={
                          on
                            ? {
                                color: 'var(--accent)',
                                borderColor: 'var(--border-accent)',
                                background: 'var(--accent-dim)',
                              }
                            : blocked
                              ? { opacity: 0.55 }
                              : undefined
                        }
                      >
                        {on ? '✓ ' : '＋ '}
                        {item.name}
                      </button>
                    )
                  })}
              </div>
            </div>
          ))}
        {model.sourceError && (
          <div ref={sourceErrorRef} className="mnx-field-help" role="alert" style={{ color: 'var(--neg, #f87171)' }}>
            {model.sourceError}
          </div>
        )}
        <div className="mnx-field-help">{strings.home.settings.sourceHelp}</div>
      </div>
    </div>
  )
}

/* ── 块 3：结果 ─────────────────────────────────────────────── */
function ResultPanel({ model }: { model: HomeModel }) {
  const { run, cls, exitCode } = model
  if (!run) {
    return (
      <div className="mnx-neutral-note">
        <i>·</i>
        <span>{strings.layout.emptyResult}</span>
      </div>
    )
  }

  if (!run.result.ok) {
    return (
      <ResultBanner
        tone="neg"
        title={run.result.message ?? strings.result.failedToRun}
        tags={run.result.code ? [run.result.code] : []}
      />
    )
  }

  /* 用户主动取消：单列一档，不按失败展示，也不把中间文件当完整结果。 */
  if (run.cancelled) {
    return (
      <>
        <ResultBanner tone="info" title={strings.result.cancelledTitle} tags={[strings.result.cancelledTag]} />
        <div className="mnx-result-head" style={{ marginTop: 16 }}>
          <div>
            <div className="mnx-result-title">{strings.result.quoted(run.query)}</div>
            <div className="mnx-result-meta">{modeLabel(run.mode)}</div>
          </div>
        </div>
        <div className="mnx-neutral-note" style={{ marginTop: 16 }}>
          <i>■</i>
          <span>{strings.result.cancelledBody}</span>
        </div>
      </>
    )
  }

  const banner = buildBanner(cls, exitCode, run.result.stderr, model.sourceLabel)
  const resultMeta = cls
    ? [
        modeLabel(run.mode),
        cls.windowStart && cls.windowEnd ? `${cls.windowStart} → ${cls.windowEnd}` : null,
        cls.requested.length ? strings.result.sourceCount(cls.requested.length) : null,
      ]
        .filter(Boolean)
        .join(' · ')
    : ''
  const generatedRaw = cls?.generatedAtUtc?.trim() || null

  return (
    <>
      {banner && (
        <div style={{ marginBottom: 16 }}>
          <ResultBanner tone={banner.tone} title={banner.title} tags={banner.tags} />
        </div>
      )}
      <div className="mnx-result-head">
        <div>
          <div className="mnx-result-title">{strings.result.quoted(run.query)}</div>
          <div className="mnx-result-meta">{resultMeta}</div>
          {generatedRaw && (
            <div className="mnx-result-meta" title={strings.common.utcRaw(generatedRaw)}>
              {strings.result.generatedAt(renderInZone(generatedRaw, model.timeZone))}
            </div>
          )}
        </div>
        {cls && <div className="mnx-result-meta">{cls.coverageText}</div>}
      </div>

      {cls && <ResultBody cls={cls} exitCode={exitCode} timeZone={model.timeZone} />}
    </>
  )
}

/* ── 块 4：结果详情 ─────────────────────────────────────────── */
function ResultDetailPanel({ model }: { model: HomeModel }) {
  if (!model.run) {
    return (
      <div className="mnx-neutral-note">
        <i>·</i>
        <span>{strings.layout.emptyDetail}</span>
      </div>
    )
  }
  return (
    <DetailBlock
      run={model.run}
      cls={model.cls}
      exitCode={model.exitCode}
      log={model.log}
      timeZone={model.timeZone}
    />
  )
}

/* ── 结果正文：只在这里决定「什么能读、什么不能读」 ─────────── */
function ResultBody({
  cls,
  exitCode,
  timeZone,
}: {
  cls: TimelineClass
  exitCode: number | null
  timeZone: string
}) {
  if (cls.tier === 'cancelled') {
    return (
      <div className="mnx-neutral-note">
        <i>■</i>
        <span>{strings.result.cancelledBody}</span>
      </div>
    )
  }

  if (cls.blocked || (exitCode !== null && exitCode !== 0)) {
    return (
      <div className="mnx-neutral-note">
        <i>×</i>
        <span>{strings.result.blocked(exitCode === null ? strings.common.unknown : exitCode)}</span>
      </div>
    )
  }

  if (cls.tier === 'ok') {
    return (
      <>
        <div className="mnx-neutral-note">
          <i>✓</i>
          <span>
            {strings.result.counts({
              events: cls.events.length,
              raw: cls.stats.raw,
              merged: cls.stats.merged,
              rejects: cls.stats.rejects,
            })}
          </span>
        </div>
        <div className="mnx-events">
          {cls.events.map((ev) => (
            <EventRow key={ev.event_id} event={ev} timeZone={timeZone} />
          ))}
        </div>
      </>
    )
  }

  if (cls.tier === 'empty' || cls.tier === 'entity-zero') {
    return (
      <div className="mnx-neutral-note">
        <i>∅</i>
        <span>{cls.tier === 'entity-zero' ? strings.result.emptyEntity : strings.result.emptyTopic}</span>
      </div>
    )
  }

  if (cls.tier === 'unjudged') {
    return (
      <div className="mnx-neutral-note">
        <i>≈</i>
        <span>{strings.result.unjudged(cls.stats.raw, cls.stats.rejects)}</span>
      </div>
    )
  }

  return null
}

function EventRow({ event, timeZone }: { event: TimelineEvent; timeZone: string }) {
  const [openError, setOpenError] = useState<string | null>(null)
  const value = event.value
  const valueText =
    value && value.kind === 'number' && typeof value.number === 'number'
      ? `${value.number}${value.unit ?? ''}`
      : value && value.raw
        ? value.raw
        : null

  /* 人工复核的入口：链接一律交给系统浏览器，失败就把原因写在这一条下面。 */
  async function openSource(e: { preventDefault: () => void }) {
    e.preventDefault()
    if (!event.source_url) return
    setOpenError(null)
    const error = await openExternal(event.source_url)
    if (error) setOpenError(error)
  }

  return (
    <div className="mnx-event">
      {/* 事件 time 是日粒度，不做时区换算，也不加时区后缀。 */}
      <div className="mnx-event-date">{event.time}</div>
      <div>
        <div className="mnx-event-title">
          {event.source_url ? (
            <a
              href={event.source_url}
              onClick={openSource}
              onAuxClick={openSource}
              title={strings.result.openSourceTitle}
            >
              {event.subject}
            </a>
          ) : (
            event.subject
          )}
        </div>
        <div className="mnx-event-line">
          {event.excerpt || event.action_text || event.object || strings.common.noExcerpt}
        </div>
        <div className="mnx-event-tags">
          {event.action_text && <span className="mnx-tag">{event.action_text}</span>}
          {valueText && <span className="mnx-tag is-value">{valueText}</span>}
          {event.source_name && <span className="mnx-tag">{event.source_name}</span>}
        </div>
        {event.fetched_at_utc && (
          <div className="mnx-event-meta" title={strings.common.utcRaw(event.fetched_at_utc)}>
            {strings.result.fetchedAt(renderInZone(event.fetched_at_utc, timeZone))}
          </div>
        )}
        {openError && <div className="mnx-link-error">{strings.result.openFailed(openError)}</div>}
      </div>
    </div>
  )
}

/* ── 详情：排障用，默认由块自身收起 ──────────────────────────── */
function DetailBlock({
  run,
  cls,
  exitCode,
  log,
  timeZone,
}: {
  run: RunState
  cls: TimelineClass | null
  exitCode: number | null
  log: { seq?: number; line: string }[]
  timeZone: string
}) {
  const shownLog = log.filter((item) => item.line.trim()).slice(-40)
  const generatedRaw = cls?.generatedAtUtc?.trim() || null
  return (
    <>
      <dl className="mnx-details-grid">
        <dt>{strings.common.dt.command}</dt>
        <dd>{run.result.command}</dd>
        <dt>{strings.common.dt.exitCode}</dt>
        <dd>{exitCode === null ? strings.common.none : exitCode}</dd>
        <dt>status</dt>
        <dd>{cls?.statusRaw ?? strings.detail.noStatusField}</dd>
        <dt>{strings.detail.tier}</dt>
        <dd>{cls ? `${cls.tier} · ${cls.tierMeta.label}` : strings.detail.notJudged}</dd>
        <dt>{strings.detail.coverage}</dt>
        <dd>{cls?.coverageText ?? '—'}</dd>
        {generatedRaw && (
          <>
            <dt>{strings.detail.generatedAt}</dt>
            <dd title={strings.common.utcRaw(generatedRaw)}>
              {renderInZone(generatedRaw, timeZone)}
            </dd>
          </>
        )}
        <dt>{strings.detail.artifact}</dt>
        <dd>{run.result.ok ? run.result.data?.eventsJson ?? strings.detail.noPath : strings.detail.noArtifact}</dd>
        {run.result.code && (
          <>
            <dt>{strings.common.dt.bridgeCode}</dt>
            <dd>{run.result.code}</dd>
          </>
        )}
        {run.result.message && (
          <>
            <dt>{strings.detail.bridgeMessage}</dt>
            <dd>{run.result.message}</dd>
          </>
        )}
      </dl>

      {cls && cls.requested.length > 0 && (
        <>
          <div className="mnx-details-note">{strings.detail.sourcesNote}</div>
          <dl className="mnx-details-grid">
            {cls.requested.map((name) => {
              const s = cls.sourcesStats[name]
              const text = s
                ? `fetched ${s.fetched ?? 0} · accepted ${s.accepted ?? 0} · rejected ${s.rejected ?? 0}` +
                  (s.error ? ` · error: ${s.error}` : '')
                : strings.detail.sourceMissing
              return (
                <Fragment key={name}>
                  <dt>{name}</dt>
                  <dd>{text}</dd>
                </Fragment>
              )
            })}
          </dl>
        </>
      )}

      {cls && cls.notes.length > 0 && (
        <>
          <div className="mnx-details-note">{strings.detail.notesTitle}</div>
          <dl className="mnx-details-grid">
            {cls.notes.map((note, index) => (
              <Fragment key={`${index}-${note.slice(0, 12)}`}>
                <dt>note</dt>
                <dd>{note}</dd>
              </Fragment>
            ))}
          </dl>
        </>
      )}

      {cls && Object.keys(cls.rejectReasons).length > 0 && (
        <>
          <div className="mnx-details-note">{strings.detail.rejectTitle}</div>
          <dl className="mnx-details-grid">
            {Object.entries(cls.rejectReasons).map(([code, count]) => (
              <Fragment key={code}>
                <dt>{code}</dt>
                <dd>{strings.common.itemCount(count)}</dd>
              </Fragment>
            ))}
          </dl>
        </>
      )}

      {run.result.stderr.trim() && (
        <>
          <div className="mnx-details-note">stderr</div>
          <div className="mnx-log">{run.result.stderr.trim()}</div>
        </>
      )}

      {shownLog.length > 0 && (
        <>
          <div className="mnx-details-note">{strings.detail.progressTitle(shownLog.length)}</div>
          <div className="mnx-log">
            {shownLog
              .map((item) => `${item.seq !== undefined ? `#${item.seq} ` : ''}${item.line}`)
              .join('\n')}
          </div>
        </>
      )}
    </>
  )
}

/* ── 横幅：三档失败各自独立，不合并成一句 ───────────────────── */
function firstNonEmptyLine(text: string, max = 200): string | null {
  const line = text
    .split(/\r?\n/)
    .map((item) => item.trim())
    .find((item) => item.length > 0)
  if (!line) return null
  return line.length > max ? `${line.slice(0, max)}…` : line
}

function buildBanner(
  cls: TimelineClass | null,
  exitCode: number | null,
  stderr: string,
  sourceLabel: (id: string) => string,
): BannerSpec | null {
  // 进程非零退出但没拿到可判定的产物（参数错、缺依赖、脚本崩）时，
  // 不能让界面把「没有产物」说成「旧产物缺 status 字段」。
  if (exitCode !== null && exitCode !== 0 && cls?.tier !== 'failed') {
    const tags: string[] = []
    const cause = firstNonEmptyLine(stderr)
    if (cause) tags.push(cause)
    if (cls) tags.push(cls.coverageText)
    return {
      tone: 'neg',
      title: strings.result.banner.exit(exitCode),
      tags,
    }
  }

  if (!cls) return null

  if (cls.tier === 'partial') {
    return {
      tone: 'warn',
      title: strings.result.banner.partial(cls.coveredCount, cls.requested.length),
      tags: cls.failedSources.map((name) => strings.result.banner.failedTag(sourceLabel(name))),
    }
  }

  if (cls.tier === 'failed') {
    return {
      tone: 'neg',
      title: strings.result.banner.failed(cls.requested.length),
      tags: cls.failedSources.map((name) => strings.result.banner.failedTag(sourceLabel(name))),
    }
  }

  if (cls.tier === 'unknown') {
    const title =
      cls.hasStatus && cls.statusRaw
        ? strings.status.notes.unknownStatus(cls.statusRaw)
        : strings.result.banner.missingStatus
    return { tone: 'neg', title, tags: cls.notes.slice(0, 2) }
  }

  if (cls.tier === 'unjudged') {
    return {
      tone: 'info',
      title: strings.result.banner.unjudged,
      tags: [strings.result.banner.rejectsTag(cls.stats.rejects)],
    }
  }

  return null
}
