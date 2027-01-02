# OmniNexus · Desktop Shell (F)

[中文](README.md) | English

> A **local** desktop shell around the command-line pipeline that already lives in this repo
> (`phase0/timeline/`, `phase0/registry/`). You type a query, run one fetch, register a claim, and re-check it
> when it comes due.
> The shell only moves arguments and results around — **it makes no verdicts**. All status classification
> happens in one place, `desktop/ui/src/lib/status-map.ts`.

## Read this first: the installer bundles its own runtime

| Form | Prerequisites | Notes |
|---|---|---|
| **Installed app (target form)** | WebView2 on Windows only | The NSIS installer bundles the official Windows embeddable Python 3.12.10 (`requests 2.34.2`, `pandas 2.3.3`, `numpy 2.3.5`) plus the engine source (`phase0/timeline`, `phase0/registry`). Double-click after install; no system Python needed |
| **Source dev / building the installer** | Node.js, Rust toolchain, a build-time Python | Dev can use system Python 3 with `requests`; to build or verify the bundled runtime, run `python desktop/tools/prepare_runtime.py` from the repo root |

### Bundled runtime: chosen route, rationale, flip conditions

- **Chosen route**: ship an embedded Python. `desktop/tools/prepare_runtime.py` downloads the official
  `python-3.12.10-embed-amd64.zip` (SHA-256 `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`),
  extracts it to `desktop/src-tauri/resources/python`, installs exact pins from `desktop/requirements-runtime.txt`,
  and Tauri `bundle.resources` packs the runtime plus the repo's single copy of the engine source into the NSIS
  installer. The generated `desktop/src-tauri/resources/` directory is git-ignored and rebuilt by the script.
- **Why**: no engine or criterion rewrite; runtime and bundled engine stay in lockstep; one reproducible build
  step with pinned versions and zip checksum; installer grows from 2.1MB to about 26.8MB.
- **Rejected routes**: (1) freeze into a standalone exe (PyInstaller/Nuitka) — adds a second Python toolchain,
  opaque output, antivirus false positives, engine source still to maintain; (2) prompt to install Python during
  setup — fails offline on a clean machine and still asks the user to act.
- **Flip conditions**: if the installer must drop below roughly 30MB with CPython hidden, or must target old
  systems without the VC runtime, re-evaluate a frozen single-file exe; first add cross-machine build and
  antivirus verification.

Two more constraints worth stating up front:

- **The Python interpreter is discovered, never hardcoded.** Order: `pythonPath` passed by the caller →
  `MNX_PYTHON` environment variable → bundled `python\python.exe` (Tauri resource dir or a `python/` folder next
  to the executable; in source dev `desktop/src-tauri/resources/python/`) → `python.exe` on `PATH` → common
  install locations (`%LOCALAPPDATA%\Programs\Python\Python3*`, `Program Files`, `Program Files (x86)`, the
  system-drive root, Conda, the `py` launcher). Every candidate is really executed once (`python -c`) and must be
  Python 3; the bundled runtime ships `requests` and `pandas`, while dependency completeness of a system fallback
  is not probed (the script's own error is passed through). If nothing is found, the error lists every location
  tried plus manual options and reinstalling the bundled runtime.
- **Engine root and workspace are split in installed mode.** In source mode (`MNX_REPO_ROOT`, else walking up
  from the current directory for `phase0/timeline/timeline.py`) engine and workspace share the repo root. In
  installed mode the read-only engine lives under `<install>\engine\`, while relative `outDir` / `ledger` paths
  resolve into the writable app-data workspace `%APPDATA%\com.omninexus.desktop\workspace\`.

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
- **No signing or auto-update.** An NSIS installer can be produced with `cargo tauri build` and now bundles the
  embedded Python runtime (see the Chinese README for commands and hashes). It is unsigned, and clean-machine
  double-click install / UI click-through verification (D3-3) has not been done yet — only an equivalent
  verification (install tree + complete timeline judgment with system Python hidden) was run.
- **Not a background service.** Nothing is checked while the machine is off; due items are re-checked once when
  you open the app.
- **Only actually run on Windows.** Tauri is cross-platform, but the window config and the "hide the child
  process console" flag are Windows-specific. Other platforms are untested.

## Running it

Prerequisites: Node.js (Vite 8 requires `^20.19.0 || >=22.12.0`), a Rust toolchain, and a build-time Python 3 (or system Python with `requests` for dev runs).

```bash
# 0. (optional but recommended) prepare the bundled embedded Python runtime from the repo root
python desktop/tools/prepare_runtime.py

# 1. Build the frontend first (the output is embedded into the binary at cargo build time)
cd desktop/ui
npm install
npm run build

# 2. Then build and launch the shell
cd ../src-tauri
cargo run

# 3. Produce the Windows installer (release build fails fast if the bundled runtime is missing)
cargo tauri build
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
| `cargo tauri build` (after `python desktop/tools/prepare_runtime.py`) | builds `target/release/OmniNexus.exe` (9,880,576 bytes, SHA-256 `54B6FC9FDC17EE28E29F7452BF8FF81C8D06B9FA953D6BA196ABCF4FB0B53DFC`) and the NSIS installer `target/release/bundle/nsis/OmniNexus_0.1.0_x64-setup.exe` (28,102,572 bytes / 26.80 MiB, SHA-256 `8ECCC1C06783016D690278D4C023A1BAE222C366C13542324364016E453CEC4E`; metadata `ProductName=OmniNexus`, `FileVersion=0.1.0`) |

`tauri.conf.json` sets `productName` and `mainBinaryName` to `OmniNexus` (matching the `Cargo.toml` package name); the window title and UI copy stay Chinese. `identifier` is `com.omninexus.desktop`, so layouts and workspace live under `%APPDATA%\com.omninexus.desktop\`; there is no compatibility alias and no dual-write to the old directory. `bundle.resources` maps the repo's `phase0/timeline` + `phase0/registry/*.py` to `engine/phase0/...`, `omninexus/plugin_state.py` to `engine/omninexus/...`, and `resources/python` to `python/` in the install tree, plus `runtime-manifest.json`. The installer is unsigned, has no auto-update, and has not been installed or launched on a clean Windows machine (D3-3, deferred until the author returns home in January 2027 with an independent Windows machine without a dev environment). An equivalent check was run instead: materialise the 4381-file install tree from `installer.nsi`, hide system Python (`PATH=""`, empty fake system dirs), then run a complete timeline judgment with the bundled Python — exit 0, `status=ok`, 23 events from 4 sources; `registry list` and `chain-check` also exit 0 (`register` was rejected as `SOURCE_UNREACHABLE` because FRED was unreachable from this network). D3 stays ✗. See the Chinese README for full output.

## Layout

```
desktop/
├── README.md / README.en.md   this file
├── requirements-runtime.txt   exact pins for the bundled embedded Python runtime
├── tools/prepare_runtime.py   build-time runtime prep (download + verify official zip, pip install, manifest)
├── src-tauri/                 Rust shell: spawns Python, streams progress lines, returns exitCode/stdout/stderr/data
│   └── resources/             generated at build time (git-ignored): python/ runtime and runtime-manifest.json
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
