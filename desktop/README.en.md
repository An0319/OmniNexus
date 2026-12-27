# OmniNexus · Desktop Shell (F)

[中文](README.md) | English

> A **local** desktop shell around the command-line pipeline that already lives in this repo
> (`phase0/timeline/`, `phase0/registry/`). You type a query, run one fetch, register a claim, and re-check it
> when it comes due.
> The shell only moves arguments and results around — **it makes no verdicts**. All status classification
> happens in one place, `desktop/ui/src/lib/status-map.ts`.

## Read this first: it needs things on your machine

Two prerequisites. If either is missing, the app will not run — that is expected, not a bug.

| Dependency | Why |
|---|---|
| **Python 3 on your machine** | No interpreter is bundled. The shell spawns an existing Python and needs `requests` (`pip install requests`, or use the repo-root `requirements.txt`) |
| **WebView2 (Windows)** | The frontend runtime Tauri uses. Usually preinstalled on Windows 10/11; otherwise install it yourself |

Two more constraints worth stating up front:

- **The Python interpreter is discovered, never hardcoded.** Order: `pythonPath` passed by the caller →
  `MNX_PYTHON` environment variable → `python.exe` on `PATH` → common install locations
  (`%LOCALAPPDATA%\Programs\Python\Python3*`, `Program Files`, `Program Files (x86)`, the system-drive root, Conda,
  the `py` launcher). Every candidate is really executed once (`python -c`) and must be Python 3; whether `requests`
  is installed is **not** checked. If nothing is found, the error lists every location it tried plus both ways to
  point at an interpreter by hand.
- **Repo root is discovered, not configured.** The shell reads `MNX_REPO_ROOT` first; otherwise it walks up from
  the current directory looking for `phase0/timeline/timeline.py`. If you move that layout, set the variable.

## What it does today

- Run one fetch for a **topic**, or for a **company / ticker**, with a date range, source list, and per-source cap.
- Show the result in one of seven tiers — completed / genuinely empty / entity zero-hit / cannot judge /
  partial coverage / failed / unknown status. **These tiers are never merged**, because "nothing was fetched"
  and "something was fetched but not recognised" are different facts.
- Every lead carries a source URL; one click hands it to your default browser. If it fails to open, the UI says
  so — it does not pretend success.
- Register a one-sentence claim together with its criteria into "my records", then re-check items once due.
  Criteria freeze at registration time; a rejected registration leaves nothing half-written.
- Switch the UI time zone from the header (defaults to the system zone). It only affects how a layout's
  "last saved" timestamp is displayed and how new timestamps are written; existing layout files are read with
  their own offset and never rewritten.

## What it does not do (yet)

- **The extraction engine is English-only, so Chinese-language queries return no usable results.** Concretely:
  the action vocabulary in `rules_v2` is English; the "not an event" rules only match English openings; the
  Google News source pins `hl=en-US&gl=US&ceid=US:en`; and two of the four sources (ClinicalTrials.gov and the
  US Federal Register) are English-language registries by nature. A Chinese query mostly yields items the
  extractor **cannot recognise** — not "no events exist".
- **The interface is Chinese-only.** User-facing copy is centralised under `desktop/ui/src/i18n/`, so an English
  string table can be added later; that table does **not** exist yet.
- **No signing or auto-update.** An NSIS installer can be produced with `cargo tauri build` (D3-1; commands and
  hashes are in the build-record section of the Chinese README). Packages are unsigned, and clean-machine install
  and launch verification (D3-3) has not been done yet.
- **Not a background service.** Nothing is checked while the machine is off; due items are re-checked once when
  you open the app.
- **Only actually run on Windows.** Tauri is cross-platform, but the window config and the "hide the child
  process console" flag are Windows-specific. Other platforms are untested.

## Running it

Prerequisites: Node.js (Vite 8 requires `^20.19.0 || >=22.12.0`), a Rust toolchain, and the two dependencies above.

```bash
# 1. Build the frontend first (the output is embedded into the binary at cargo build time)
cd desktop/ui
npm install
npm run build

# 2. Then build and launch the shell
cd ../src-tauri
cargo run
```

For layout-only work you can run `cd desktop/ui && npm run dev` in a normal browser. There is **no process
bridge** there, so the UI will show "process bridge unavailable" — that is expected.

## Windows installer (D3-1 run)

Requires a machine-level `tauri-cli` (not listed in `package.json`):

```bash
cargo install tauri-cli --version "^2" --locked
```

`--locked` is required: tauri-cli 2.13.1 declares `minisign = "0.10"`, which resolves to 0.10.1 and fails to compile (E0061); `--locked` pins the `minisign 0.10.0` from its bundled `Cargo.lock`.

Commands run in `desktop/src-tauri` (all exit code 0):

| Command | Result |
|---|---|
| `cargo tauri --version` | `tauri-cli 2.13.1` |
| `cargo tauri icon ../../dashboard/public/brand/OmniNexus-logo.svg --output icons` | regenerates `icons/` from the repo brand SVG |
| `cargo tauri build` | builds `target/release/OmniNexus.exe` (9,737,216 bytes, SHA-256 `ADFDDEA4EEBBAE7C5EE2C070B9765FB5D0002E9F1A4CBC75BF208B2FFC0242AA`) and the NSIS installer `target/release/bundle/nsis/OmniNexus_0.1.0_x64-setup.exe` (2,156,332 bytes, SHA-256 `17BDD1289C07A4A2EF98F73ABAC7D564417413E5D79D211FFD00A0C4756839F0`; metadata `ProductName=OmniNexus`, `FileVersion=0.1.0`) |

`tauri.conf.json` sets `productName` and `mainBinaryName` to `OmniNexus` (matching the `Cargo.toml` package name); the window title and UI copy stay Chinese. `identifier` remains `com.omninexus.mnx-shell` because it is the AppData directory name — changing it would orphan existing layouts. The installer is unsigned, has no auto-update, and has not been installed or launched on a clean Windows machine (D3-3, deferred until the author returns home in January 2027 with an independent Windows machine without a dev environment). See the Chinese README for warnings and full details.

## Layout

```
desktop/
├── README.md / README.en.md   this file
├── src-tauri/                 Rust shell: spawns Python, streams progress lines, returns exitCode/stdout/stderr/data
├── ui/                        React + Vite + Tailwind frontend
│   ├── src/components/        design-system-aligned primitives
│   ├── src/pages/             two pages: "what to look at" / "my judgments"
│   ├── src/lib/               bridge, status-map (the single classification point), record grouping
│   └── src/i18n/              UI string table (Chinese only for now) and a term glossary
└── tools/build_dev_data.py    builds local replay data (not committed)
```

## How it relates to the rest of the repo

This shell only puts the root-level `phase0/` pipeline behind a window. It adds no new criteria and keeps no
second copy of the status vocabulary. For what the project is and is not, see the [root README](../README.md).
