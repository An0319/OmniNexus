<img src="dashboard/public/brand/OmniNexus-logo.svg" alt="OmniNexus" width="96">

# OmniNexus · 脉络

**Turn cross-domain transmission hypotheses into pre-registered, reproducible, ledger-backed verdicts.** A personal-use project; not investment advice.

[![Tests and build guards](https://github.com/An0319/OmniNexus/actions/workflows/test.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/test.yml)
[![validate · verify only, never produce](https://github.com/An0319/OmniNexus/actions/workflows/validate.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/validate.yml)
[![T1 unattended daily update](https://github.com/An0319/OmniNexus/actions/workflows/daily-update.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/daily-update.yml)

English | [中文](README.md)

Product positioning lives in [POSITION.md](POSITION.md) (single source of truth, Chinese).

[What this is](#what-this-is) · [Features](#features) · [Quick start](#quick-start) · [Where data lives](#where-data-lives) · [Security boundaries and limits](#security-boundaries-and-limits) · [License](#license) · [Development and tests](#development-and-tests)

## What this is

For researchers, students and developers who want to test "does A lead B?" with public data. This is a personal-use project: there are no external users, and no support is promised.

The workflow has four steps: test the lead–lag association between two public data series → write the window, lag range, verdict threshold and fallback path into config first → run the verdict under the frozen rules → keep sources, parameters, rules and run records for review.

**What it does not do**

- **Not investment advice**: no buy/sell calls, price targets or return promises, and no implied lead time or profit. Past correlation does not imply future returns; everything here is for research-methodology reference only.
- **Does not decide for you**: it only provides pre-registered verdicts and process records. The validation budget, methods and decisions are yours.
- **No post-hoc tuning**: verdict thresholds are written into the `judgement` block of `chains/*.yaml` before the data and frozen there. Any revision must be registered and consumes attempt budget; failures, grey zones and falsifications are kept as they are. Early concepts "arbitrage engine" and "real-time expectation gap" are retired and no longer capabilities or promises.
- **Not a background service, and uploads nothing**: the desktop shell only calls a local Python pipeline; the dashboard is a static page; the project has no server.

## Features

- **Desktop shell (Windows)**: enter a topic, or a company/ticker, pick a date range, sources and a per-source cap, then run one fetch and extraction. Results are shown in seven separate tiers (completed / genuinely empty / entity zero-hit / cannot judge / partial coverage / failed / unknown status) that are never merged.
- **Clickable sources**: every event carries a source URL; clicking opens it in your default browser. If opening fails, the UI says so instead of pretending it worked.
- **My judgments**: register a one-sentence claim with structured criteria. Criteria freeze at registration time, and a rejected registration leaves nothing half-written. Due items are verified with one click and settled as `hit` / `miss` / `undetermined` in an append-only ledger.
- **Composable workspace**: blocks can be added, swapped and moved; layouts are saved per page (`home` / `judgments`); the header switches the UI time zone (system zone by default).
- **Cross-domain chain kernel**: alignment, transmission (lead–lag correlation) and gap (rolling OLS baseline); every chain verdict writes a five-field trace, and a checker rejects traces with missing fields.
- **Static dashboard**: <https://an0319.github.io/OmniNexus/> (Chinese UI) reads `data/` and `chains/` snapshots only, showing the three Stage-0 chains and data-quality disclosures. It is not yet connected to the Chinese event-criteria pipeline.
- **Pluggable data sources**: 14 declarations under `phase0/timeline/sources/*.json` (13 active: 6 Chinese sources + 7 English sources; 1 retired). Adding a source means adding a declaration file only. Contracts for source plugins, judge/factor plugins, panels and AI operators all have validators wired into CI.
- **Discipline guards**: CI runs dependency-direction, regression, ruleset and source-contract, snapshot-contract, docs and positioning-consistency checks on push/PR. The daily-update workflow runs at UTC 00:30 / 12:30 and only monitors data freshness and discloses degradation; it issues no verdicts.

## Quick start

> There is no downloadable installer or Release yet; the desktop shell must be built from source. To just look at results, open the online dashboard.

### Desktop shell (Windows)

Prerequisites: Windows + WebView2; Node.js `^20.19.0 || >=22.12.0`; Rust toolchain; a build-time Python 3 (used to prepare the bundled runtime).

```bash
# 1) Prepare the bundled embedded Python 3.12.10 runtime (requests 2.34.2 / pandas 2.3.3 / numpy 2.3.5)
python desktop/tools/prepare_runtime.py

# 2) Build the frontend
cd desktop/ui
npm install
npm run build

# 3) Start the desktop shell (dev mode)
cd ../src-tauri
cargo run
```

To produce a Windows installer, install `tauri-cli` and build from `desktop/src-tauri`:

```bash
cargo install tauri-cli --version "^2" --locked
cargo tauri build
```

The installer is written to `desktop/src-tauri/target/release/bundle/nsis/OmniNexus_0.1.0_x64-setup.exe` (about 26.8 MiB, unsigned); the main binary is `OmniNexus.exe`. To work on the UI only, run `cd desktop/ui && npm run dev`; in a plain browser there is no process bridge, so the UI shows "进程桥未接入" (process bridge not connected) — that is expected. See [desktop/README.md](desktop/README.md) for details.

### Minimal runnable example (without the desktop shell)

Python 3.11 or 3.12 (CI runs the guards on 3.11; the desktop shell bundles 3.12.10):

```bash
pip install -r requirements.txt
python phase0/timeline/timeline.py --list-sources
python phase0/timeline/timeline.py --topic "clinical trial" --lang en --start 2026-12-15 --end 2026-12-30 --max-per-source 10 --out-dir phase0/timeline/out
```

The first command lists the 13 available sources; the second fetches and extracts events, writing `events.json`, `events.md` and `raw_items.json` to `--out-dir`. For Chinese topics use `--lang zh` with Chinese sources (one run can only mix sources of the same language).

### Dashboard

Online: <https://an0319.github.io/OmniNexus/>. Local (Node 22 + pnpm 10):

```bash
cd dashboard
pnpm install
pnpm dev    # http://localhost:5173
```

On Windows you can also double-click `start-dashboard.bat`.

## Where data lives

- **Desktop shell (installed mode)**: layouts go to `%APPDATA%\com.omninexus.desktop\layouts\`; run artifacts and the ledger go to `%APPDATA%\com.omninexus.desktop\workspace\`. Neither lives inside the install directory (which is read-only).
- **Source mode**: engine and workspace share the repository root; default outputs go to `phase0/timeline/out/`, and the ledger is `phase0/registry/registry.ledger.jsonl`.
- **Dashboard and daily update**: snapshots and run state go to `data/`; each commit is versioned history.
- This is a personal-use stage; no migration or compatibility promises for older versions.

## Security boundaries and limits

**When you should not use it**

- **You want investment advice or return forecasts**: don't use it. There are no buy/sell calls, price targets or return promises, and no implied lead time or profit.
- **You need validated Chinese event-extraction accuracy**: don't use it yet. The Chinese event criteria are still in pre-registered validation: the latest sample `zh_fresh_20261213` has 95 items; agreement between the author's practical intuition and the written criteria is 71.58% (68/95), κ 0.3903, below the 90% first gate; 0/5 exit criteria are met (checked 2026-12-27), and engine numbers from this batch must not be cited.
- **You want Chinese and English sources in one run**: not supported. A run can only use sources of one language, matched to the corresponding ruleset (`rulesets/zh.json` / `rulesets/en.json`).
- **You need an always-on background service or offline-time verification**: it is not a background service; due items are re-checked once when you next open it.
- **A non-Windows desktop shell, or a clean-machine double-click install**: the desktop shell has only been run on Windows; the installer is unsigned, has no auto-update, and clean-Windows installation and click-through have not been verified.
- **You need a stable release**: there are no Releases and no tags; version `0.1.0` exists only in `package.json` / `Cargo.toml` / `tauri.conf.json`.

**Permissions and network boundaries**

- The desktop shell only spawns local Python subprocesses and reads/writes local files; fetches go directly to public data sources, never through a project server.
- The installer bundles embedded Python 3.12.10 plus the `phase0/timeline` and `phase0/registry` sources. It is not code-signed, so Windows SmartScreen may warn.
- The dashboard is a purely static page; at runtime it only reads snapshots inlined at build time and (if present) `run_state.json`.
- News body text is not distributed with the repository: the 590 fresh/benchmark samples keep only `excerpt_raw_sha256`, `excerpt_norm_sha256` and `excerpt_norm_len`. Rights in third-party content — news titles/ledes and market snapshots under `data/` — remain with their owners and are not licensed by this project.

**Known failures and unfinished work**

- All three Stage-0 pre-registered chains failed: chain01 showed no transmission; chain10 failed; chain20's best in-window k=1 gave ρ +0.215, below the 0.3 threshold. The 3/3 attempt budget is exhausted, and no new chain is opened for that hypothesis family.
- Batch 1 (clinical XBI): validation-window peak +0.2035 (k=13, n=91) fell in the grey zone, not established; the holdout is unopened. See [phase0/batch1_report.md](phase0/batch1_report.md).
- The UI is Chinese-only (desktop shell and dashboard); notification plugins are not built; command-line-free installation has not been accepted yet.
- T1 daily update currently has a 26-day streak (starting 2026-12-06, last success 2026-12-31), after breaks on 2026-11-15, 12-04 and 12-05; it only monitors data freshness and issues no verdicts.

## License

Code and executable rulesets are licensed under [GNU AGPL-3.0-only](LICENSE); author-original documentation and annotated data are licensed under [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt); third-party content is not licensed by this project. See [DATASETS.md](DATASETS.md) for the per-file rights list and [NOTICE](NOTICE) for the full notice; commercial dual licensing can be discussed via repository issues.

## Acknowledgements

Thanks to public data sources including OpenAlex, AkShare, ClinicalTrials.gov and Federal Register, and to open-source projects including Tauri, React, Vite and Tailwind CSS.

## Security

Please do not post vulnerability details in a public issue. Use GitHub private reporting at <https://github.com/An0319/OmniNexus/security/advisories/new>; if that entry is not enabled, open an issue with no details asking the maintainer for a private channel.

---

## Development and tests

> For people changing code, running tests or checking evidence. Product positioning lives in [POSITION.md](POSITION.md).

### Repository layout

```
chains/       pre-registered chain configs (thresholds + revisions) and run ledger
data/         daily snapshots and run state (a snapshot is history)
omninexus/    computation layer: alignment / transmission / gap / scoring and trace checks
tools/        unattended daily entrypoint (daily_update.py) and source probes
tests/        guards: dependency direction / regression / discipline / snapshot contract / plugin contract / T1 idempotency
phase0/       Stage-0 validation, batch-1 report, Chinese event criteria (timeline/, registry/)
desktop/      Windows desktop shell (Tauri + React; calls the local Python pipeline)
dashboard/    dashboard (Vite + React + TS, purely static snapshot reader)
schemas/      JSON schemas for trace, report and layout
contracts/    plugin contracts (judge/factor, panel, AI operator)
plugins/      example plugin declarations
evidence/     external timestamp proof and notes
audit/        data migration and sanitization summaries, SHA map
scripts/      profile materialization scripts
content/      falsification retrospective long-form article
```

> Design documents, reasoning notes and internal audit records are not distributed with the public repository (`docs/`, `AGENTS.md` and similar files are in `.gitignore` and stay local to the author).

### How to read a verdict

1. **Threshold before data**: the `judgement` block in `chains/*.yaml` is registered before data is written. Once frozen, any change must add a `revisions` entry and consume attempt budget (enforced by tooling, not by trust).
2. **Hash chain**: every run checks the previous commit SHA recorded in `data/streak.json`. A rewritten ledger fails loudly (`rewritten`). The latest check status is `gap` (the recorded SHA is not the direct parent of HEAD but is still in history, due to interleaved manual commits; checked 2026-12-31).
3. **Degradation disclosure**: when a data source is unavailable, the existing fallback chain is used (akshare → Eastmoney direct → index proxy → single-stock proxy), and the exact path is disclosed in the dashboard's "data quality" block. Degradation is not a cover-up.
4. **Look-ahead diagnostic**: same-week co-movement at k=0 is disclosed as a diagnostic only and is never counted as a tradable conclusion.

### Current status (checked 2026-12-31)

| Item | Fact |
|---|---|
| Online dashboard | <https://an0319.github.io/OmniNexus/> (Chinese UI; English UI not built. Reads the three-chain snapshots only; not connected to the Chinese event-criteria pipeline) |
| Engineering loop (T1) | 30/30 consecutive days of unattended daily updates were reached from 2026-09-30 to 2026-10-29; breaks were recorded on 2026-11-15, 12-04 and 12-05. Current streak: **26 days**, starting 2026-12-06, last success 2026-12-31 |
| Schedule | GitHub Actions, two cron slots (UTC 00:30 / 12:30); one fully successful run per day is enough. The job only monitors data freshness and discloses degradation; it issues no verdicts |
| Stage-0 pre-registered verdicts | 3 chains, all failed (details below); 3/3 attempt budget used; no new chain for the same hypothesis family |
| Batch 1 (clinical XBI) | Validation-window peak +0.2035 (k=13, n=91), in the grey zone, not established; holdout unopened; report: [phase0/batch1_report.md](phase0/batch1_report.md) |
| Chinese event criteria (current mainline) | Latest sample `zh_fresh_20261213`, 95 items; agreement 71.58% (68/95), κ 0.3903, below the 90% first gate; engine numbers from this batch must not be cited; 0/5 exit criteria met (checked 2026-12-27) |
| Delivered components | Kernel trio (alignment, transmission, gap), trace recording and missing-field rejection, local Windows desktop shell (launches; blocks can be composed by the user; NSIS installer can be built but is unsigned and not verified on a clean machine), static dashboard, four plugin contracts with validators; command-line-free installation not yet accepted |
| Data snapshots | Written to `data/` on every run; each commit is versioned history |

#### Stage 0: three pre-registered verdicts (historical)

| # | Chain | Hypothesis | Result |
|---|---|---|---|
| 1 | chain01 | AI academic heat (LLM / inference optimization) → optical module sector | No transmission: return ρ −0.108 @7 weeks / turnover ρ −0.123 @1 week |
| 2 | chain10 | Humanoid-robot academic heat → China A-share robot sector | Failed: return ρ +0.149 @20 weeks / turnover ρ +0.167 @26 weeks (grey zone) |
| 3 | chain20 | Philadelphia Semiconductor Index → China A-share semiconductor ETF (overnight fast transmission) | Failed: best k=1 in window [1,2], ρ +0.215, below the 0.3 threshold; peak k=0, ρ +0.263 is a look-ahead diagnostic, excluded from the verdict |

Verdict threshold `pass_corr = 0.3`; the weak-signal band `noise_band` is 0.15 for chain01 / chain10 and 0.19 for chain20. Candidate ≠ conclusion: the chain-level conclusion is decided by the author; metric badges only indicate whether a metric reaches the threshold. The Stage-0 attempt budget is 3/3 and is now exhausted; later validations (batch 1 and the Chinese event criteria) proceed under their own pre-registrations and budgets.

### Local reproduction and tests

```bash
# Python guards (full list in .github/workflows/test.yml and validate.yml)
pip install -r requirements.txt
python tests/run_dep_direction_test.py
python tests/run_m0_regression.py
python tests/run_m1_guard_test.py
python tests/run_p0_guard_adversarial.py
python tests/run_t1_streak_test.py
python tests/check_ruleset_contract.py
python tests/check_source_contract.py
python tests/check_plugin_contracts.py
python -m unittest tests.test_c3_plugins tests.test_ai_operator
python tests/replay_sources.py
python tests/run_snapshot_contract_test.py
python tests/check_positioning_consistency.py
python -m compileall -q omninexus tools tests phase0

# Dashboard build (type check + bundle)
cd dashboard && pnpm install && pnpm build

# Desktop UI and Rust tests
cd desktop/ui && npm ci && npx tsc --noEmit && npm run build
cd ../src-tauri && cargo test -- --test-threads=1   # 23 tests

# Run one full daily update (monitoring only, no verdicts; writes data/)
python tools/daily_update.py
```

### Environment variables

| Variable | Purpose |
|---|---|
| `OPENALEX_API_KEY` | OpenAlex API key; raises quota only (without it you may hit 429 and fail that day) |
| `OPENALEX_MAILTO` | OpenAlex polite-pool email; a real contact address is recommended |
| `MNX_PYTHON` | Python interpreter for the desktop shell (order: caller-supplied → `MNX_PYTHON` → bundled interpreter → `PATH` → common install locations) |
| `MNX_REPO_ROOT` | Repository root for the desktop shell in source mode (otherwise it walks up from the current directory to find `phase0/timeline/timeline.py`) |

### Data sources and plugin contracts

- Leading side: **OpenAlex** (data released under CC0 1.0); lagging side: Eastmoney / Sina Finance and others, fetched through **AkShare** (MIT) and other open-source libraries; event-criteria samples come from public news sources.
- `phase0/timeline/sources/*.json` holds 14 declarations; `--list-sources` reports 13 active sources:
  - Chinese (6): Eastmoney, Sina Finance, 36Kr, CNINFO, Beijing Stock Exchange, National Bureau of Statistics
  - English (7): Google News, Bing News, Yahoo Finance, CNBC, arXiv, ClinicalTrials.gov, Federal Register
  - Retired (1): Wallstreetcn (`wallstreetcn.json`, `status: retired`)
- Adding a source means adding a declaration file, not touching the engine; contract: [phase0/timeline/contract_source_plugin.md](phase0/timeline/contract_source_plugin.md); check: `python tests/check_source_contract.py` (all 14 pass).
- Rulesets: `phase0/timeline/rulesets/zh.json` (`rules_v2-zh.8`) and `en.json` (`rules_v2`); language is data and the engine has no language branches; check: `python tests/check_ruleset_contract.py`.
- Out-of-catalog plugin contracts: [contracts/plugin_judge_factor.md](contracts/plugin_judge_factor.md), [contracts/plugin_panel.md](contracts/plugin_panel.md), [contracts/plugin_ai_operator.md](contracts/plugin_ai_operator.md); five example declarations in `plugins/`; check: `python tests/check_plugin_contracts.py`; notification plugins are not built.
- **Rights in the data itself do not belong to this project**, and this project grants you no rights in third-party data. Verify the data source's terms of service before any commercial use of outputs.

### Data evidence and BYOD

- Full local evidence bundle: `OmniNexus-full-evidence-20261205.tar.gz`, 12,839,393 bytes, SHA-256 `1bfe3a755903ee1290b49d25006f1cc32e8cd55f4c63567f92ef01b27097339b`. It is kept locally and is not distributed with the repository.
- External timestamp: the fingerprint has been submitted to a public calendar server (`evidence/OmniNexus-full-evidence-20261205.tar.gz.ots`, pending); final blockchain anchoring has not been completed.
- Since the clean repository, the 590 fresh/benchmark samples and 14 third-party `lead` entries keep no body text, only SHA-256 and normalized lengths; 58 title-derived strings and 8 empty strings are kept as-is with their source type labelled (see [NOTICE](NOTICE), section 6).
- BYOD tool: `python phase0/timeline/byod_verify.py --help`; local input only, no network, no repository writes.

### Contributing

- See [CONTRIBUTING.md](CONTRIBUTING.md): code and executable rulesets are licensed under GNU AGPL-3.0; author-original documentation and annotated data under CC BY-SA 4.0. The lightweight CLA will be enabled when the first external PR arrives; until then external code merges are not accepted.
- Do not modify the `judgement` block in `chains/*.yaml`, `chains/project_budget.json` or the run ledgers; these are pre-registration discipline assets.
- Changelog: no Release yet; once published, GitHub Releases will be the single source, with no separate `CHANGELOG.md`.
