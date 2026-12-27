# OmniNexus

[中文](README.md) | English

> **Product positioning**: the single source of truth is [POSITION.md](POSITION.md) (Chinese; not duplicated here).
> Positioning sub-sentence: "Find cross-domain transmission relations; validation is done with the user's own budget."
>
> **In one sentence**: OmniNexus turns cross-domain transmission hypotheses into pre-registered, checkable verdicts.

OmniNexus turns "pre-registered verdicts" into a working engineering artifact: thresholds are fixed before the data, revisions leave a trace and consume attempt budget, and failures and falsifications are recorded as they are.

### What this is / scope

OmniNexus is a tool for turning cross-domain transmission hypotheses into checkable verdicts, aimed at researchers, students and developers who want to validate ideas with public data. It provides a reproducible workflow:

1. **Find a relation**: test lead-lag association between two public data series;
2. **Pre-register**: write the window, lag range, verdict threshold and degradation path into config files first;
3. **Get a verdict**: run under the frozen rules and report passes, failures, grey zones and "not passed" as they are;
4. **Keep a ledger**: store data sources, parameters, rules and run records for external checking.

**Scope and boundaries**

- All content is for research methodology reference only. It does not constitute investment advice, and no buy/sell calls, price targets or return promises are provided.
- Verdict parameters are frozen after pre-registration; revisions must be registered and consume attempt budget, with no post-hoc tuning.
- Validation is done by the user with their own budget and methods; the project provides verdicts and process records, and leaves decisions to the user.
- The early concepts "arbitrage engine" and "real-time expectation gap" are retired and are no longer product capabilities or public promises; "signal" wording is likewise historical only.

---

## Current status

> Status checked on 2026-12-27 (numbers from `data/streak.json`, `chains/` and `phase0/timeline/` in this repository).

| Item | Fact |
|---|---|
| Online dashboard | <https://an0319.github.io/OmniNexus/> (Chinese UI; English UI pending. The dashboard reads the old three-chain snapshots only and is not yet connected to the Chinese event-criteria pipeline) |
| Engineering loop (T1) | 30/30 consecutive days of unattended daily updates were reached from 2026-09-30 to 2026-10-29; breaks were recorded afterwards (2026-11-15, 12-04, 12-05). Current streak: **22 days**, starting 2026-12-06, last success 2026-12-27 |
| Schedule | GitHub Actions, two cron slots (UTC 00:30 / 12:30); one fully successful run per day is enough. The job only monitors data freshness and discloses degradation; it does not issue verdicts |
| Stage-0 pre-registered verdicts | 3 chains, all failed (details below); 3/3 attempt budget used; no new chain for the same hypothesis family |
| Batch 1 (clinical XBI) | Validation-window peak +0.2035 (k=13, n=91), in the grey zone, not established; holdout unopened; report: [phase0/batch1_report.md](phase0/batch1_report.md) |
| Chinese event criteria (current mainline) | Latest sample `zh_fresh_20261213`, 95 items; two-annotator agreement 71.58% (68/95), κ 0.3903, below the 90% first gate; engine numbers from this batch must not be cited; exit criteria 0/5 met (checked 2026-12-27) |
| Delivered components | Kernel trio (alignment, transmission, gap), trace and recomputation checks, local Windows desktop shell (launches; users can compose panels), static dashboard; plugin contracts and command-line-free install not yet complete |
| Data snapshots | Written to `data/` on every run; each commit is versioned history |

### Stage 0: three pre-registered verdicts (historical)

| # | Chain | Hypothesis | Result |
|---|---|---|---|
| 1 | chain01 | AI academic heat (LLM / inference optimization) → optical module sector | ❌ No transmission: return ρ −0.108 @7 weeks / turnover ρ −0.123 @1 week |
| 2 | chain10 | Humanoid-robot academic heat → China A-share robot sector | Failed: return ρ +0.149 @20 weeks ❌ / turnover ρ +0.167 @26 weeks (grey zone) |
| 3 | chain20 | Philadelphia Semiconductor Index → China A-share semiconductor ETF (overnight fast transmission) | Failed: best k=1 in window [1,2], ρ +0.215, below the 0.3 threshold; peak k=0, ρ +0.263 is a look-ahead diagnostic, excluded from the verdict |

Verdict threshold `pass_corr = 0.3`; the weak-signal band `noise_band` is 0.15 for chain01 / chain10 and 0.19 for chain20. Candidate ≠ conclusion: the chain-level conclusion is decided by the author; metric badges only indicate whether a metric reaches the threshold.

The stage-0 attempt budget is 3/3 and is now exhausted; no new chain is opened for that hypothesis family. Later validations (batch 1 and the Chinese event criteria) proceed under their own pre-registrations and budgets.

## How to read a verdict

1. **Threshold before data**: the `judgement` block in `chains/*.yaml` is registered before data is written. Once frozen, any change must add a `revisions` entry and consume attempt budget (enforced by tooling, not by trust).
2. **Hash chain**: every run checks the previous commit SHA recorded in `data/streak.json`. A rewritten ledger fails loudly (`rewritten`). The latest check status is `gap` (the recorded SHA is not the direct parent of HEAD but is still in history, due to interleaved manual commits).
3. **Degradation disclosure**: when a data source is unavailable, the existing fallback chain is used (akshare → Eastmoney direct → index proxy → single-stock proxy), and the exact path is disclosed in the dashboard's "data quality" block. Degradation is not a cover-up.
4. **Look-ahead diagnostic**: same-week co-movement at k=0 is disclosed as a diagnostic only and is never counted as a tradable conclusion.

## Repository layout

```
chains/       pre-registered chain configs (thresholds + revisions) and run ledger
data/         daily snapshots and run state (a snapshot is history)
omninexus/    computation layer: fetch adapters / alignment / transmission / gap / verdict engine / trace check
tools/        unattended daily entrypoint (daily_update.py) and source probes
tests/        guards: dependency direction / regression / discipline tests / snapshot contract / T1 idempotency
phase0/       stage-0 validation scripts, batch-1 report and the Chinese event-criteria pipeline (timeline/, registry/)
desktop/      Windows desktop shell (Tauri + React; calls the local Python pipeline)
dashboard/    dashboard (Vite + React + TS, purely static snapshot reader)
schemas/      JSON schemas for trace, report and layout
evidence/     external timestamp proof and notes
audit/        data migration and sanitization summaries, SHA map
scripts/      profile materialization scripts
content/      falsification retrospective long-form article
```

> Design documents, reasoning notes, and internal audit records **are not distributed with the public repository**; they remain local to the author.

## Local reproduction

```bash
# 1. Python side (3.11)
pip install -r requirements.txt
python tools/daily_update.py          # run one full daily update (data monitoring only, no verdicts)

# 2. Dashboard
cd dashboard
pnpm install
pnpm dev                              # http://localhost:5173
```

On Windows, double-click `start-dashboard.bat`. Dependencies, build steps and boundaries of the desktop shell are in [desktop/README.md](desktop/README.md) (local Python 3, Node.js, Rust and WebView2 required; command-line build for now).

Optional environment variables:

| Variable | Purpose |
|---|---|
| `OPENALEX_API_KEY` | Free OpenAlex API key; raises quota only (without it you may hit 429 and fail that day) |
| `OPENALEX_MAILTO` | OpenAlex polite-pool email; a real contact address is recommended |

## Data sources

- Leading side: **OpenAlex** (data released under CC0 1.0).
- Lagging side: Eastmoney / Sina Finance, fetched through **AkShare** (MIT) and other open-source libraries.
- Event-criteria samples: public news sources including Eastmoney, Sina Finance, Wallstreetcn, 36Kr, Google News and CNINFO.

The code and verdict process follow this repository's license; **rights in the data itself do not belong to this project**, and this project grants you no rights in third-party data. Verify the data source's terms of service before any commercial use of outputs.

## Disclaimer

This project is a methodology demo and a public audit trail. It does **not** constitute investment advice, an offer, or a recommendation of any kind. All results are pre-registered verdicts published as-is; past correlation does not imply future returns. You are solely responsible for any decision you make based on this repository.

## License

This repository is licensed by asset type:

- **Software code and executable rulesets**: **[GNU AGPL-3.0](LICENSE)** (AGPL-3.0-only). Specific rights and obligations are governed by the license text.
- **Author-original documentation and annotated data**: **[CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt)**. Specific rights and obligations are governed by the license text.
- **Third-party content**: news titles and excerpts in sample files, market snapshots under `data/`, and third-party dependencies are not licensed by this project; rights remain with their respective owners.
- **Names and marks**: the project name and logo identify the official version only; no trademark rights are granted with them. The SVG files under `dashboard/public/brand/` are themselves distributed under AGPL-3.0; see section 7 of [NOTICE](NOTICE).

Commercial dual licensing: if you need to embed this software in a closed-source product, contact the maintainer via the repository issues; whether a license can be granted and its terms are subject to a separate agreement. The CLA process for external contributions will be enabled when the first external PR arrives; see [CONTRIBUTING.md](CONTRIBUTING.md).

See [DATASETS.md](DATASETS.md) for the per-file rights list and [NOTICE](NOTICE) for the full notice.

## Data evidence and migration breakpoint

- Full local evidence bundle: `OmniNexus-full-evidence-20261205.tar.gz`, 12,839,393 bytes, SHA-256 `1bfe3a755903ee1290b49d25006f1cc32e8cd55f4c63567f92ef01b27097339b`. It is kept locally and is not distributed with the repository.
- External timestamp: the fingerprint has been submitted to a public calendar server (pending); final blockchain anchoring has not been completed.
- Offline baseline: 75 of the 80 benchmark samples can be recomputed from title/time/source alone; 5 (A01, A04, A08, A09, A19, all Eastmoney) require BYOD input.
- All 590 fresh/benchmark samples require BYOD after text removal; the repository stores only `excerpt_raw_sha256`, `excerpt_norm_sha256`, and `excerpt_norm_len`.
- Migration breakpoint: `data/streak.json` -> `migration_breakpoint`; SHA map: `audit/sha_migration_map.json`.
- BYOD tool: `python phase0/timeline/byod_verify.py --help`; local input only, no network, no repository writes.
