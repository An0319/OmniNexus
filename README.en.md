# OmniNexus

[中文](README.md) | English

> **Product positioning**: the single source of truth is [POSITION.md](POSITION.md) (Chinese; not duplicated here).
> The product only finds cross-domain transmission relations; validation is done with the user's own budget.
>
> **In one sentence**: OmniNexus (脉络) turns cross-domain transmission relations into pre-registered, checkable verdicts; its positioning is governed solely by [POSITION.md](POSITION.md).

This is an open-source experiment that turns "pre-registered verdicts" into an engineering artifact: **the decision threshold is fixed before the data, every revision leaves a trace, and failure must be loud**. Falsification is a normal output, not an accident.

### What this is / is not

- **It is**: a methodology tool that turns cross-domain transmission hypotheses into checkable verdicts — find a relation, pre-register it, get a verdict, keep the ledger.
- **It is not**: a signal service (no buy/sell calls, no price targets); not a backtesting platform (no parameter tuning for prettier curves); not investment advice (research reference only).
- **It does not promise**: "arbitrage engine" or "real-time expectation gap" — both are retired early concepts; the project no longer issues new signal verdicts, and its 3/3 attempt budget is sealed.

---

## Current status

| Item | Fact |
|---|---|
| Online dashboard | **https://an0319.github.io/OmniNexus/** (Chinese UI; English version pending) |
| Engineering loop (T1) | **30 consecutive days** of unattended daily updates, 2026-09-30 → 2026-10-29, 30/30, no gaps |
| Schedule | GitHub Actions, two cron slots (UTC 00:30 / 12:30); one fully successful run per day is enough |
| Pre-registered verdicts | 3 chains, all failed (details below) |
| Attempt budget | 3/3 used; no further parameter tuning on verdict parameters |
| Data snapshots | Written to `data/` on every run; each commit is versioned history |

### Three verdicts (pre-registered)

| # | Chain | Hypothesis | Result |
|---|---|---|---|
| 1 | chain01 | AI academic heat (LLM / inference optimization) → optical module sector | ❌ No transmission: return ρ −0.108 @7 weeks / turnover ρ −0.123 @1 week |
| 2 | chain10 | Humanoid-robot academic heat → China A-share robot sector | Failed: return ρ +0.149 @20 weeks ❌ / turnover ρ +0.167 @26 weeks (grey zone) |
| 3 | chain20 | Philadelphia Semiconductor Index → China A-share semiconductor ETF (overnight fast transmission) | Failed: best k=1 in window [1,2], ρ +0.215, below the 0.3 threshold; peak k=0, ρ +0.263 is a look-ahead diagnostic, excluded from the verdict |

Verdict threshold `pass_corr = 0.3`, weak-signal band `noise_band = 0.15`. Candidate ≠ conclusion: the chain-level conclusion is decided by the author; metric badges only indicate whether a metric reaches the threshold.

## How to read a verdict

1. **Threshold before data**: the `judgement` block in `chains/*.yaml` is registered before data is written. Once frozen, any change must add a `revisions` entry and consume attempt budget (enforced by tooling, not by trust).
2. **Hash chain**: every run checks the previous commit SHA recorded in `data/streak.json`. A rewritten ledger fails loudly (`rewritten`).
3. **Degradation disclosure**: when a data source is unavailable, the existing fallback chain is used (akshare → Eastmoney direct → index proxy → single-stock proxy), and the exact path is disclosed in the dashboard's "data quality" block. Degradation is not a cover-up.
4. **Look-ahead diagnostic**: same-week co-movement at k=0 is disclosed as a diagnostic only and is never counted as a tradable conclusion.

## Repository layout

```
chains/       chain configs (pre-registration carriers) + verdict traces + run ledger
data/         daily snapshots (a snapshot is history)
omninexus/    computation layer: fetch adapters / alignment / normalization / cross-correlation / verdict engine
tools/        unattended daily entrypoint (daily_update.py) and source probes
tests/        guards: dependency direction / M0 regression / discipline tests / snapshot contract / T1 idempotency
phase0/       original scripts and outputs of the two manual phase-0 validations (audit scene)
content/      falsification retrospective long-form article
dashboard/    dashboard (Vite + React + TS, purely static snapshot reader)
scripts/      profile materialization scripts
```

> Design documents, reasoning notes, and internal audit records **are not distributed with the public repository**; they remain local to the author.

## Local reproduction

```bash
# 1. Python side (3.11)
pip install -r requirements.txt
python tools/daily_update.py          # run one full daily update

# 2. Dashboard
cd dashboard
pnpm install
pnpm dev                              # http://localhost:5173
```

On Windows, double-click `start-dashboard.bat`.

Optional environment variables:

| Variable | Purpose |
|---|---|
| `OPENALEX_API_KEY` | Free OpenAlex API key; raises quota only (without it you may hit 429 and fail that day) |
| `OPENALEX_MAILTO` | OpenAlex polite-pool email; a real contact address is recommended |

## Data sources

- Leading side: **OpenAlex** (data released under CC0 1.0).
- Lagging side: Eastmoney / Sina Finance, fetched through **AkShare** (MIT) and other open-source libraries.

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
