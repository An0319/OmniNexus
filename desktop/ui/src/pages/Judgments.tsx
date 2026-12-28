import { useState } from 'react'
import { ResultBanner, SectionLabel } from '../components/ds'
import { strings } from '../i18n'
import {
  DEFAULTS,
  registryRegister,
  registryVerify,
  utcNowIso,
  utcToday,
  type BridgeResult,
  type RegistryRow,
  type VerifyPayload,
} from '../lib/bridge'
import { byExpiryAsc, groupRecords, type JudgmentState } from '../lib/records'
import { mapVerdict, reasonInfo } from '../lib/status-map'
import { renderInZone } from '../lib/timezone'
import LayoutCanvas from '../layout/LayoutCanvas'
import type { StoreState } from '../layout/store'
import type { LayoutBlock, LayoutDoc, PanelMap } from '../layout/types'

const EXAMPLE_PAYLOAD = {
  id: 'REG-UI-001',
  claim: strings.judgments.form.exampleClaim,
  registered_at: '2026-11-07T23:00:00Z',
  expires_on: '2026-11-30',
  criterion: {
    syntax_version: 'criterion/v1',
    source: { provider: 'fred', id: 'DGS10', field: 'value' },
    window: { start: '2026-10-01', end: '2026-10-31' },
    aggregate: 'max',
    comparator: 'gte',
    threshold: 4.0,
    unit: 'percent',
    min_observations: 15,
    coverage_slack_days: 5,
    settlement_lag_days: 3,
  },
}

interface Notice {
  tone: 'warn' | 'neg' | 'info'
  title: string
  tags: string[]
}

/** 三个工作块共用的状态：拆块之后状态仍在页面这一层，块只是渲染入口。 */
interface JudgmentsModel {
  loading: boolean
  error: string | null
  timeZone: string
  ledger: string
  onLedgerChange: (path: string) => void
  grouped: ReturnType<typeof groupRecords>
  total: number
  verifying: boolean
  verifyResult: BridgeResult<VerifyPayload> | null
  verifyNotice: Notice | null
  verifyDueRecords: () => void
  registering: boolean
  registerNotice: Notice | null
  formId: string
  setFormId: (value: string) => void
  formClaim: string
  setFormClaim: (value: string) => void
  formExpires: string
  setFormExpires: (value: string) => void
  formAt: string
  setFormAt: (value: string) => void
  formCriterion: string
  setFormCriterion: (value: string) => void
  loadExample: () => void
  submitJudgment: () => void
}

/* 默认布局：块表见 docs/面板拼装口径.md 第 3 节；5 块固定框架不进布局。 */
export function createJudgmentBlocks(): LayoutBlock[] {
  return [
    { id: 'records', panel: 'records', x: 0, y: 0, w: 12, h: 6 },
    { id: 'record-form', panel: 'record-form', x: 0, y: 6, w: 12, h: 4, collapsed: true },
    { id: 'ledger-path', panel: 'ledger-path', x: 0, y: 10, w: 12, h: 2, collapsed: true },
  ]
}

function buildJudgmentPanels(model: JudgmentsModel): PanelMap {
  return {
    records: {
      label: strings.panels.records,
      minW: 4,
      minH: 3,
      defaultW: 12,
      defaultH: 6,
      render: () => <RecordsPanel model={model} />,
    },
    'record-form': {
      label: strings.panels.recordForm,
      minW: 4,
      minH: 3,
      defaultW: 12,
      defaultH: 4,
      render: () => <RecordFormPanel model={model} />,
    },
    'ledger-path': {
      label: strings.panels.ledgerPath,
      minW: 4,
      minH: 2,
      defaultW: 12,
      defaultH: 2,
      render: () => <LedgerPathPanel model={model} />,
    },
  }
}

export default function Judgments({
  layout,
  onLayoutChange,
  storage,
  timeZone,
  rows,
  loading,
  error,
  ledger,
  onLedgerChange,
  reload,
  bootVerify,
}: {
  layout: LayoutDoc
  onLayoutChange: (next: LayoutDoc) => void
  storage: StoreState | null
  timeZone: string
  rows: RegistryRow[] | null
  loading: boolean
  error: string | null
  ledger: string
  onLedgerChange: (path: string) => void
  reload: () => Promise<void>
  bootVerify: BridgeResult<VerifyPayload> | null
}) {
  const today = utcToday()
  const grouped = groupRecords(rows ?? [], today)
  const total = rows?.length ?? 0

  const [verifying, setVerifying] = useState(false)
  const [verifyResult, setVerifyResult] = useState<BridgeResult<VerifyPayload> | null>(null)
  const [registerNotice, setRegisterNotice] = useState<Notice | null>(null)
  const [registering, setRegistering] = useState(false)

  const [formId, setFormId] = useState('')
  const [formClaim, setFormClaim] = useState('')
  const [formExpires, setFormExpires] = useState('')
  const [formAt, setFormAt] = useState(utcNowIso())
  const [formCriterion, setFormCriterion] = useState('')

  async function verifyDueRecords() {
    if (verifying) return
    setVerifying(true)
    setVerifyResult(null)
    const result = await registryVerify({ at: utcNowIso(), ledger })
    setVerifyResult(result)
    setVerifying(false)
    await reload()
  }

  async function submitJudgment() {
    if (registering) return
    setRegisterNotice(null)

    let criterion: unknown
    try {
      criterion = JSON.parse(formCriterion)
    } catch (err) {
      setRegisterNotice({
        tone: 'neg',
        title: strings.judgments.notice.criterionParseFailed,
        tags: [err instanceof Error ? err.message : String(err)],
      })
      return
    }

    const missing = [
      !formId.trim() ? strings.judgments.notice.missingFields.id : null,
      !formClaim.trim() ? strings.judgments.notice.missingFields.claim : null,
      !formExpires.trim() ? strings.judgments.notice.missingFields.expires : null,
      !formAt.trim() ? strings.judgments.notice.missingFields.at : null,
    ].filter(Boolean) as string[]

    if (missing.length > 0) {
      setRegisterNotice({
        tone: 'neg',
        title: strings.judgments.notice.missing(missing.join(strings.common.listSeparator)),
        tags: [],
      })
      return
    }

    setRegistering(true)
    const result = await registryRegister({
      payload: {
        id: formId.trim(),
        claim: formClaim.trim(),
        registered_at: formAt.trim(),
        expires_on: formExpires.trim(),
        criterion,
      },
      at: formAt.trim(),
      ledger,
    })
    setRegistering(false)

    if (!result.ok) {
      setRegisterNotice({
        tone: 'neg',
        title: result.message ?? strings.common.bridgeNoResult,
        tags: [result.code ?? ''],
      })
      return
    }

    if (result.exitCode !== 0) {
      setRegisterNotice({
        tone: 'neg',
        title: strings.judgments.notice.rejected(result.exitCode),
        tags: [result.stderr.trim() || strings.common.stderrEmpty],
      })
      return
    }

    setRegisterNotice({ tone: 'info', title: strings.judgments.notice.registered(formId.trim()), tags: [] })
    setFormId('')
    setFormClaim('')
    setFormExpires('')
    setFormCriterion('')
    setFormAt(utcNowIso())
    await reload()
  }

  function loadExample() {
    setFormId(EXAMPLE_PAYLOAD.id)
    setFormClaim(EXAMPLE_PAYLOAD.claim)
    setFormExpires(EXAMPLE_PAYLOAD.expires_on)
    setFormAt(utcNowIso())
    setFormCriterion(JSON.stringify(EXAMPLE_PAYLOAD.criterion, null, 2))
  }

  const model: JudgmentsModel = {
    loading,
    error,
    timeZone,
    ledger,
    onLedgerChange,
    grouped,
    total,
    verifying,
    verifyResult,
    verifyNotice: buildVerifyNotice(verifyResult ?? bootVerify),
    verifyDueRecords: () => void verifyDueRecords(),
    registering,
    registerNotice,
    formId,
    setFormId,
    formClaim,
    setFormClaim,
    formExpires,
    setFormExpires,
    formAt,
    setFormAt,
    formCriterion,
    setFormCriterion,
    loadExample,
    submitJudgment: () => void submitJudgment(),
  }

  return (
    <>
      <SectionLabel index="01" title={strings.judgments.sectionTitle} />

      <div className="mnx-page-head">
        <h1 className="mnx-page-title">{strings.judgments.title}</h1>
        <p className="mnx-page-lede">{strings.judgments.lede}</p>
      </div>

      <LayoutCanvas
        layout={layout}
        panels={buildJudgmentPanels(model)}
        storage={storage}
        timeZone={timeZone}
        onChange={onLayoutChange}
      />
    </>
  )
}

/* ── 块 1：六组记录与汇总 ───────────────────────────────────── */
function RecordsPanel({ model }: { model: JudgmentsModel }) {
  const { grouped, loading, error, total, verifying, verifyNotice } = model
  return (
    <>
      <div className="mnx-result-head" style={{ marginBottom: 0 }}>
        <div>
          <div className="mnx-result-title">
            {loading
              ? strings.judgments.loading
              : total === 0
                ? strings.judgments.noRecords
                : strings.judgments.recordCount(total)}
          </div>
          <div className="mnx-result-meta">
            {strings.judgments.summary({
              hit: grouped.hit.length,
              miss: grouped.miss.length,
              undetermined: grouped.undetermined.length,
              due: grouped.due.length,
              notDue: grouped.notDue.length,
            })}
          </div>
        </div>
        <div className="mnx-ask-row" style={{ marginTop: 0 }}>
          <button
            type="button"
            className="mnx-btn is-primary"
            onClick={model.verifyDueRecords}
            disabled={verifying || grouped.due.length === 0}
          >
            {verifying
              ? strings.judgments.verifyRunning
              : grouped.due.length > 0
                ? strings.judgments.verifyDue(grouped.due.length)
                : strings.judgments.verifyNothingDue}
          </button>
        </div>
      </div>

      {verifyNotice && (
        <div style={{ marginTop: 16 }}>
          <ResultBanner tone={verifyNotice.tone} title={verifyNotice.title} tags={verifyNotice.tags} />
        </div>
      )}

      {error && (
        <div style={{ marginTop: 16 }}>
          <ResultBanner tone="neg" title={strings.judgments.readFailed} tags={[error]} />
        </div>
      )}

      {!loading && total === 0 && !error && (
        <div className="mnx-empty" style={{ marginTop: 24 }}>
          <strong>{strings.judgments.empty.title}</strong>
          {strings.judgments.empty.before}
          <span style={{ fontFamily: 'var(--font-mono)' }}> {model.ledger}</span>
          {strings.judgments.empty.after}
        </div>
      )}

      {grouped.due.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.due} count={grouped.due.length} />
          <div className="mnx-list">
            {grouped.due.sort(byExpiryAsc).map((row) => (
              <RecordItem key={row.id} row={row} state="due" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}

      {grouped.undetermined.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.undetermined} count={grouped.undetermined.length} />
          <div className="mnx-list">
            {grouped.undetermined.map((row) => (
              <RecordItem key={row.id} row={row} state="undetermined" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}

      {grouped.miss.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.miss} count={grouped.miss.length} />
          <div className="mnx-list">
            {grouped.miss.map((row) => (
              <RecordItem key={row.id} row={row} state="miss" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}

      {grouped.hit.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.hit} count={grouped.hit.length} />
          <div className="mnx-list">
            {grouped.hit.map((row) => (
              <RecordItem key={row.id} row={row} state="hit" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}

      {grouped.notDue.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.notDue} count={grouped.notDue.length} />
          <div className="mnx-list">
            {grouped.notDue.sort(byExpiryAsc).map((row) => (
              <RecordItem key={row.id} row={row} state="not_due" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}

      {grouped.pending.length > 0 && (
        <section className="mnx-section-gap">
          <GroupHeading title={strings.judgments.groups.pending} count={grouped.pending.length} />
          <div className="mnx-list">
            {grouped.pending.map((row) => (
              <RecordItem key={row.id} row={row} state="pending" timeZone={model.timeZone} />
            ))}
          </div>
        </section>
      )}
    </>
  )
}

/* ── 块 2：登记一条判断 ─────────────────────────────────────── */
function RecordFormPanel({ model }: { model: JudgmentsModel }) {
  return (
    <>
      {model.registerNotice && (
        <div style={{ marginBottom: 16 }}>
          <ResultBanner
            tone={model.registerNotice.tone}
            title={model.registerNotice.title}
            tags={model.registerNotice.tags}
          />
        </div>
      )}

      <div className="mnx-grid">
        <div className="mnx-field is-wide">
          <label htmlFor="mnx-claim">{strings.judgments.form.claimLabel}</label>
          <input
            id="mnx-claim"
            value={model.formClaim}
            onChange={(e) => model.setFormClaim(e.target.value)}
            placeholder={strings.judgments.form.claimPlaceholder}
          />
        </div>
        <div className="mnx-field">
          <label htmlFor="mnx-expires">{strings.judgments.form.expiresLabel}</label>
          <input
            id="mnx-expires"
            value={model.formExpires}
            onChange={(e) => model.setFormExpires(e.target.value)}
            placeholder="YYYY-MM-DD"
          />
        </div>
        <div className="mnx-field">
          <label htmlFor="mnx-reg-id">{strings.judgments.form.idLabel}</label>
          <input
            id="mnx-reg-id"
            value={model.formId}
            onChange={(e) => model.setFormId(e.target.value)}
            placeholder="REG-2026-001"
          />
        </div>
        <div className="mnx-field is-wide">
          <label htmlFor="mnx-reg-at">{strings.judgments.form.atLabel}</label>
          <input
            id="mnx-reg-at"
            value={model.formAt}
            onChange={(e) => model.setFormAt(e.target.value)}
            placeholder="2026-11-08T09:00:00Z"
          />
        </div>
        <div className="mnx-field is-full">
          <label htmlFor="mnx-criterion">{strings.judgments.form.criterionLabel}</label>
          <textarea
            id="mnx-criterion"
            value={model.formCriterion}
            onChange={(e) => model.setFormCriterion(e.target.value)}
            spellCheck={false}
            placeholder='{"syntax_version":"criterion/v1", ...}'
          />
          <div className="mnx-field-help">
            {strings.judgments.form.criterionHelp}{' '}
            <button type="button" className="mnx-btn is-quiet" onClick={model.loadExample}>
              {strings.judgments.form.loadExample}
            </button>
          </div>
        </div>
      </div>
      <div className="mnx-ask-row">
        <button
          type="button"
          className="mnx-btn is-primary"
          onClick={model.submitJudgment}
          disabled={model.registering}
        >
          {model.registering ? strings.judgments.form.submitRunning : strings.judgments.form.submit}
        </button>
        <span className="mnx-ask-hint">{strings.judgments.form.submitHint}</span>
      </div>
    </>
  )
}

/* ── 块 3：记录文件路径与核验技术信息 ───────────────────────── */
function LedgerPathPanel({ model }: { model: JudgmentsModel }) {
  return (
    <>
      <div className="mnx-field is-full">
        <label htmlFor="mnx-ledger">{strings.judgments.ledgerLabel}</label>
        <input
          id="mnx-ledger"
          value={model.ledger}
          onChange={(e) => model.onLedgerChange(e.target.value)}
          spellCheck={false}
        />
        <div className="mnx-field-help">{strings.judgments.ledgerHelp(DEFAULTS.ledger)}</div>
      </div>
      {model.verifyResult && (
        <dl className="mnx-details-grid" style={{ marginTop: 16 }}>
          <dt>{strings.common.dt.command}</dt>
          <dd>{model.verifyResult.command}</dd>
          <dt>{strings.common.dt.exitCode}</dt>
          <dd>{model.verifyResult.exitCode === null ? strings.common.none : model.verifyResult.exitCode}</dd>
          {model.verifyResult.code && (
            <>
              <dt>{strings.common.dt.bridgeCode}</dt>
              <dd>{model.verifyResult.code}</dd>
            </>
          )}
        </dl>
      )}
      {model.verifyResult?.stderr.trim() && <div className="mnx-log">{model.verifyResult.stderr.trim()}</div>}
    </>
  )
}

function GroupHeading({ title, count }: { title: string; count: number }) {
  return (
    <div className="mnx-group-label">
      <strong>{title}</strong>
      <span>{strings.common.itemCount(count)}</span>
    </div>
  )
}

function RecordItem({ row, state, timeZone }: { row: RegistryRow; state: JudgmentState; timeZone: string }) {
  const verdict = mapVerdict(row.verdict)
  const reason = reasonInfo(row.reason_code)
  const cls =
    state === 'due'
      ? 'is-due'
      : state === 'undetermined'
        ? 'is-undetermined'
        : state === 'miss'
          ? 'is-miss'
          : state === 'hit'
            ? 'is-hit'
            : 'is-pending'

  const flagClass =
    state === 'due'
      ? 'is-due'
      : state === 'undetermined'
        ? 'is-undetermined'
        : state === 'miss'
          ? 'is-miss'
          : state === 'hit'
            ? 'is-hit'
            : 'is-neutral'
  const flagText =
    state === 'due'
      ? strings.judgments.record.dueFlag
      : state === 'undetermined'
        ? strings.judgments.record.undeterminedFlag(reason.bucketMeta.label)
        : verdict.label
  const flagIcon = state === 'due' ? '!' : verdict.icon

  return (
    <details className={`mnx-judgment ${cls}`}>
      <summary>
        <div className="mnx-judgment-head">
          <span className={`mnx-flag ${flagClass}`}>
            <i>{flagIcon}</i>
            {flagText}
          </span>
          <span className="mnx-judgment-meta">{row.id}</span>
        </div>
        <div className="mnx-judgment-claim">{row.claim_canonical}</div>
        <div className="mnx-judgment-meta">
          <span title={row.registered_at ? strings.common.utcRaw(row.registered_at) : undefined}>
            {strings.judgments.record.expiryLine(
              row.expires_on || strings.common.notFilled,
              row.registered_at ? renderInZone(row.registered_at, timeZone) : strings.common.notFilled,
            )}
          </span>
          {state === 'due' ? strings.judgments.record.dueTail : ''}
        </div>
      </summary>
      <div className="mnx-judgment-body">
        <dl className="mnx-details-grid">
          <dt>verdict</dt>
          <dd>{row.verdict ?? strings.common.emptyValue}</dd>
          <dt>reason_code</dt>
          <dd>{row.reason_code ?? strings.common.none}</dd>
          <dt>{strings.common.dt.reason}</dt>
          <dd>
            {reason.label} · {reason.explain}
          </dd>
          <dt>id</dt>
          <dd>{row.id}</dd>
          <dt>registered_at</dt>
          <dd title={row.registered_at ? strings.common.utcRaw(row.registered_at) : undefined}>
            {row.registered_at ? renderInZone(row.registered_at, timeZone) : strings.common.notFilled}
          </dd>
          <dt>expires_on</dt>
          <dd>{row.expires_on || strings.common.notFilled}</dd>
          <dt>provenance</dt>
          <dd>{row.provenance || strings.common.notRecorded}</dd>
        </dl>
      </div>
    </details>
  )
}

function buildVerifyNotice(result: BridgeResult<VerifyPayload> | null): Notice | null {
  if (!result) return null
  if (!result.ok) {
    return { tone: 'neg', title: result.message ?? strings.judgments.notice.verifyFailed, tags: [result.code ?? ''] }
  }
  if (result.exitCode !== 0) {
    return {
      tone: 'neg',
      title: strings.judgments.notice.verifyExit(result.exitCode ?? strings.common.unknown),
      tags: [result.stderr.trim() || strings.common.stderrEmpty],
    }
  }

  const counts = result.data?.counts ?? {}
  const hit = counts.hit ?? 0
  const miss = counts.miss ?? 0
  const undetermined = counts.undetermined ?? 0
  const notDue = counts.not_due ?? 0
  const notDueDetails = (result.data?.results ?? [])
    .filter((r) => r.status === 'not_due' && r.detail)
    .map((r) => r.detail as string)
    .slice(0, 3)
  const settled = hit + miss + undetermined

  if (settled === 0) {
    if (notDue > 0) {
      return {
        tone: 'info',
        title: strings.judgments.notice.verifyAllNotDue(notDue),
        tags: notDueDetails,
      }
    }
    return { tone: 'info', title: strings.judgments.notice.verifyNothingDue, tags: [] }
  }

  const tail = notDue > 0 ? strings.judgments.notice.notDueTail(notDue) : ''

  if (undetermined > 0) {
    return {
      tone: 'warn',
      title: strings.judgments.notice.settledWithUndetermined({ settled, hit, miss, undetermined, tail }),
      tags: [strings.judgments.notice.undeterminedTag, ...(notDue > 0 ? notDueDetails : [])],
    }
  }

  return {
    tone: 'info',
    title: strings.judgments.notice.settled({ settled, hit, miss, tail }),
    tags: notDue > 0 ? notDueDetails : [],
  }
}
