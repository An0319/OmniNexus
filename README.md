<img src="dashboard/public/brand/OmniNexus-logo.svg" alt="OmniNexus" width="96">

# 脉络 · OmniNexus

**把跨域传导假设变成可预注册、可复算、留账本的判定工具。** 个人自用阶段，不构成投资建议。

[![测试与构建守卫](https://github.com/An0319/OmniNexus/actions/workflows/test.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/test.yml)
[![validate · 只验证不生产](https://github.com/An0319/OmniNexus/actions/workflows/validate.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/validate.yml)
[![T1 无人值守日更](https://github.com/An0319/OmniNexus/actions/workflows/daily-update.yml/badge.svg)](https://github.com/An0319/OmniNexus/actions/workflows/daily-update.yml)

中文 | [English](README.en.md)

产品定位唯一正本：[POSITION.md](POSITION.md)。

[这是什么](#这是什么) · [功能](#功能) · [快速开始](#快速开始) · [数据落在哪](#数据落在哪) · [安全边界与局限](#安全边界与局限) · [许可](#许可) · [开发与测试](#开发与测试)

## 这是什么

给想用公开数据自己验证「A 是否领先 B」的研究者、学生和开发者。项目目前处于个人自用阶段，没有外部用户，也不提供支持承诺。

流程只有四步：在两条公开数据序列之间检验领先—滞后关联 → 把窗口、滞后范围、判定线与降级路径先写进配置 → 按冻结口径跑出判定 → 留下来源、参数、规则与运行记录供复核。

**不做什么**

- **不构成投资建议**：不输出买卖点、目标价或收益承诺，也不暗示提前量或收益；历史相关性不代表未来收益，全部内容仅供研究方法参考。
- **不替使用者下结论**：只提供预注册判定的结果与过程记录，验证预算、方法与决策由使用者自己承担。
- **不做事后调参**：判定线在数据之前写进 `chains/*.yaml` 的 `judgement` 段并冻结，修订必须登记并计尝试额度；未通过、灰区、证伪都照实保留。早期概念「套利引擎」「实时预期差」已退役，不再作为能力或承诺。
- **不是后台服务，也不上传数据**：桌面壳只在本机调用 Python 流水线，看板是纯静态页面，项目没有服务器。

## 功能

- **桌面壳（Windows）**：输入一个话题，或一家公司/一只代号，选时间窗、消息源与每源上限，跑一次抓取与事件抽取；结果按七档分开显示（正常完成 / 真无数据 / 实体零命中 / 判不了 / 部分覆盖 / 失败 / 状态未知），不合并。
- **来源可点**：每条事件带来源地址，点一下交给系统浏览器打开原文；打不开会如实报错，不假装成功。
- **我的判断**：登记一句话判断与结构化判据，判据在登记时冻结、被拒不留半条；到期项一键核验，结果落 `hit` / `miss` / `undetermined`，写入 append-only 账本。
- **可拼装工作台**：块可以加、换、挪，布局按 `home` / `judgments` 两面保存；顶栏可切换界面时区（默认系统时区）。
- **跨域链内核**：对齐、传导（领先—滞后相关）、落差（滚动 OLS 基线）三件套；每次链判定留五字段 trace，缺字段会被拒绝器拒收。
- **静态看板**：<https://an0319.github.io/OmniNexus/>（中文界面）只读 `data/` 与 `chains/` 快照，展示三条阶段 0 链的结果与数据质量披露，未接入中文事件判据流水线。
- **数据源插件化**：`phase0/timeline/sources/*.json` 共 14 份声明（13 个可用：6 个中文源 + 7 个英文源；1 个已退役），新增源只加声明文件；取数、判据/因子、面板、AI 操作员四类插件契约已有校验器并接入 CI。
- **纪律守卫**：CI 在 push/PR 上跑依赖方向、回归、规则集与源插件契约、快照契约、文档与定位一致性等检查；日更作业按 UTC 00:30 / 12:30 双 cron 只做数据新鲜度监控与降级披露，不判定。

## 快速开始

> 目前没有可下载的安装包或 Release，桌面壳需要从源码构建；只想先看结果可以直接打开在线看板。

### 桌面壳（Windows）

前置：Windows + WebView2；Node.js `^20.19.0 || >=22.12.0`；Rust 工具链；构建期 Python 3（用于准备随包运行时）。

```bash
# 1) 准备随包嵌入式 Python 3.12.10 运行时（requests 2.34.2 / pandas 2.3.3 / numpy 2.3.5）
python desktop/tools/prepare_runtime.py

# 2) 构建前端
cd desktop/ui
npm install
npm run build

# 3) 启动桌面壳（开发模式）
cd ../src-tauri
cargo run
```

要产出 Windows 安装包，在 `desktop/src-tauri` 下先装 `tauri-cli` 再构建：

```bash
cargo install tauri-cli --version "^2" --locked
cargo tauri build
```

产物为 `desktop/src-tauri/target/release/bundle/nsis/OmniNexus_0.1.0_x64-setup.exe`（约 26.8 MiB，未签名），主程序名 `OmniNexus.exe`。只调界面可 `cd desktop/ui && npm run dev`；普通浏览器里没有进程桥，会显示「进程桥未接入」，属预期。更细的说明见 [desktop/README.md](desktop/README.md)。

### 最小可运行例子（不启动桌面壳）

Python 3.11 或 3.12（CI 在 3.11 上跑守卫，桌面壳随包 3.12.10）：

```bash
pip install -r requirements.txt
python phase0/timeline/timeline.py --list-sources
python phase0/timeline/timeline.py --topic "clinical trial" --lang en --start 2026-12-15 --end 2026-12-30 --max-per-source 10 --out-dir phase0/timeline/out
```

第一条列出可用源（13 个）；第二条抓取并抽取事件，产物 `events.json`、`events.md`、`raw_items.json` 落在 `--out-dir`。中文话题用 `--lang zh` 并选中文源（一次只能选同一种语言的源）。

### 看板

在线：<https://an0319.github.io/OmniNexus/>。本地（Node 22 + pnpm 10）：

```bash
cd dashboard
pnpm install
pnpm dev    # http://localhost:5173
```

Windows 也可直接双击 `start-dashboard.bat`。

## 数据落在哪

- **桌面壳（安装态）**：布局写 `%APPDATA%\com.omninexus.desktop\layouts\`；运行产物与账本写 `%APPDATA%\com.omninexus.desktop\workspace\`。这两处不在安装目录内（安装目录只读）。
- **源码模式**：引擎与工作区同根，默认产物落 `phase0/timeline/out/`，账本为 `phase0/registry/registry.ledger.jsonl`。
- **看板与日更**：快照与运行状态落仓库 `data/`，提交即版本化历史。
- 目前是个人自用阶段，不提供旧版本迁移或兼容承诺。

## 安全边界与局限

**什么时候不该用**

- **想要投资建议或收益预测**：不该用。不输出买卖点、目标价或收益承诺，也不暗示提前量或收益。
- **需要已验收的中文事件抽取准确率**：现在不该用。中文事件判据仍在预注册验证中：最新样本 `zh_fresh_20261213` 共 95 条，「作者实战直觉 vs 书面判据」一致率 71.58%（68/95）、κ 0.3903，未过 90% 第一关；出口判据 0/5 满足（2026-12-27 核验），本批引擎数字不得引用。
- **想中英文源混在一次抓取里**：不支持；一次只能选同一种语言的源，语言与规则集配套（`rulesets/zh.json` / `rulesets/en.json`）。
- **需要后台常驻或关机期间自动核验**：不是后台服务；到期项在下次打开时补核一次。
- **非 Windows 桌面壳，或要在干净机双击安装**：桌面壳只在 Windows 实际跑过；安装包未签名、无自动更新，干净 Windows 上的安装与界面点通尚未验证。
- **需要稳定发行版**：没有 Release、没有 tag；版本号 `0.1.0` 只写在 `package.json` / `Cargo.toml` / `tauri.conf.json`。

**权限与网络边界**

- 桌面壳只在本机启动 Python 子进程、读写本机文件；抓取时直接访问公开数据源，不经过本项目服务器。
- 安装包自带嵌入式 Python 3.12.10 与 `phase0/timeline`、`phase0/registry` 源码；未做代码签名，Windows SmartScreen 可能给出提示。
- 看板是纯静态页，运行时只读取随构建内联的快照与（若存在）`run_state.json`。
- 新闻样本正文不随仓库分发：590 条 fresh/benchmark 样本只保留 `excerpt_raw_sha256`、`excerpt_norm_sha256`、`excerpt_norm_len`；新闻标题/导语与 `data/` 行情快照等第三方内容的权利不归本项目，也不随本项目授权。

**已知失败与未完成**

- 阶段 0 三条预注册链全部未通过：chain01 无传导，chain10 未通过，chain20 窗口内最优 k=1、ρ +0.215 未达判定线 0.3；尝试预算 3/3 用尽，同一假设族不再开新链。
- 批次一临床 XBI：验证段峰值 +0.2035（k=13，n=91）落在灰区、不成立；留出段未开封。见 [phase0/batch1_report.md](phase0/batch1_report.md)。
- 界面只有中文（桌面壳与看板）；通知类插件未做；免命令行安装尚未验收。
- T1 日更当前连续 26 天（起于 2026-12-06，最近成功 2026-12-31），此前 2026-11-15、12-04、12-05 有断更；日更只监控数据新鲜度，不判定。

## 许可

代码与可执行规则集按 [GNU AGPL-3.0-only](LICENSE) 授权；作者原创文档与标注数据按 [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt) 授权；第三方内容不属本项目授权范围。逐文件分类见 [DATASETS.md](DATASETS.md)，完整声明见 [NOTICE](NOTICE)；商业双许可可经仓库 issue 联系维护者。

## 致谢

感谢 OpenAlex、AkShare、ClinicalTrials.gov、Federal Register 等公开数据源，以及 Tauri、React、Vite、Tailwind CSS 等开源项目。

## 安全问题

请不要在公开 issue 里贴漏洞细节：走 GitHub 私密报告 <https://github.com/An0319/OmniNexus/security/advisories/new>；若该入口未开启，请只开一条不含细节的 issue 请维护者提供私下渠道。

---

## 开发与测试

> 以下给要改代码、跑测试或核对证据的人；产品定位唯一正本见 [POSITION.md](POSITION.md)。

### 仓库结构

```
chains/       预注册链配置（判定线 + 修订登记）与运行账本
data/         日更快照与运行状态（快照即历史）
omninexus/    计算层：对齐 / 传导 / 落差 / 判分与留痕校验
tools/        无人值守日更入口（daily_update.py）与数据源探针
tests/        守卫：依赖方向 / 回归 / 纪律 / 快照契约 / 插件契约 / T1 幂等
phase0/       阶段 0 验证、批次一报告、中文事件判据（timeline/、registry/）
desktop/      Windows 桌面壳（Tauri + React；调用本机 Python 流水线）
dashboard/    看板（Vite + React + TS，纯静态读快照）
schemas/      留痕、报告与布局 JSON schema
contracts/    插件契约（判据/因子、面板、AI 操作员）
plugins/      插件示例声明
evidence/     外部时间戳凭证与说明
audit/        数据迁移与脱敏摘要、SHA 映射
scripts/      画像物化脚本
content/      证伪复盘长文
```

> 设计文档、思考逻辑与内部审计记录不随公开仓库分发（`docs/`、`AGENTS.md` 等在 `.gitignore` 中，仅作者本地保留）。

### 判定怎么读

1. **判定线先于数据**：`chains/*.yaml` 的 `judgement` 段在数据写入前注册，冻结后任何修改都必须新增 `revisions` 条目并消耗尝试额度（工具强制，不靠自觉）。
2. **哈希链**：每次运行核对 `data/streak.json` 记录的上一提交 SHA，账本历史被改写会响亮失败（`rewritten`）。最近一次核对状态为 `gap`（记录 SHA 不是 HEAD 直接父提交，但仍在历史中，由人工提交夹层造成；核对于 2026-12-31）。
3. **降级披露**：数据源不可用时按既有降级链兜底（akshare → 东财直连 → 指数代理 → 个股代理），并在看板「数据质量」块披露具体路径——降级不是故障遮掩。
4. **前视诊断**：k=0 同周共动只作诊断披露，不计入可交易结论。

### 当前状态（核验日 2026-12-31）

| 项 | 事实 |
|---|---|
| 在线看板 | <https://an0319.github.io/OmniNexus/>（中文界面；英文界面未做。只读三条链快照，未接入中文事件判据流水线） |
| 工程闭环（T1） | 2026-09-30 → 2026-10-29 曾达成连续 30 天无人值守日更（30/30）；此后 2026-11-15、12-04、12-05 有断更记录。当前连续 **26 天**，起于 2026-12-06，最近成功日 2026-12-31 |
| 运行方式 | GitHub Actions 双 cron（UTC 00:30 / 12:30），任一班次完整成功即当日达标；作业只做数据新鲜度监控与降级披露，不判定 |
| 阶段 0 预注册判定 | 3 条链全部未通过（明细见下）；尝试预算 3/3 用尽，同一假设族不再开新链 |
| 批次一（临床 XBI） | 验证段窗口内峰值 +0.2035（k=13，n=91），落在灰区、未成立；留出段未开封；报告见 [phase0/batch1_report.md](phase0/batch1_report.md) |
| 中文事件判据（当前主线） | 最新样本 `zh_fresh_20261213` 95 条，一致率 71.58%（68/95）、κ 0.3903，未过 90% 第一关，本批引擎数字不得引用；出口判据 0/5 满足（2026-12-27 核验） |
| 已落地产物 | 内核三件套（对齐、传导、落差）、trace 留痕与缺字段拒绝器、本地 Windows 桌面壳（可启动、块可由用户拼装、NSIS 安装包可产出但未签名且未做干净机验证）、静态看板、四类插件契约与校验器；免命令行安装尚未验收 |
| 数据快照 | 每次运行写入 `data/`，提交即版本化历史 |

#### 阶段 0：三次预注册判定（历史）

| # | 链 | 假设 | 结果 |
|---|---|---|---|
| 1 | chain01 | AI 学术热度（LLM / 推理优化）→ 光模块板块 | 无传导：收益 ρ −0.108 @7 周 / 成交额 ρ −0.123 @1 周 |
| 2 | chain10 | 人形机器人学术热度 → A 股机器人板块 | 未通过：收益 ρ +0.149 @20 周 / 成交额 ρ +0.167 @26 周（灰区） |
| 3 | chain20 | 费城半导体指数 → A 股半导体 ETF（隔夜快传导） | 未通过：窗口 [1,2] 内最优 k=1，ρ +0.215，未达判定线 0.3；峰值 k=0，ρ +0.263 属前视诊断，不计入结论 |

判定线 `pass_corr = 0.3`；弱信号带 `noise_band` 在 chain01 / chain10 为 0.15，在 chain20 为 0.19。候选 ≠ 结论：链级结论由作者裁定，指标徽章只表示该指标是否触达判定线。阶段 0 的尝试预算为 3/3，现已用尽；后续验证（批次一、中文事件判据）按各自的预注册单独推进。

### 本地复现与测试

```bash
# Python 守卫（完整清单见 .github/workflows/test.yml 与 validate.yml）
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

# 看板构建（类型检查 + 打包）
cd dashboard && pnpm install && pnpm build

# 桌面壳前端与 Rust 测试
cd desktop/ui && npm ci && npx tsc --noEmit && npm run build
cd ../src-tauri && cargo test -- --test-threads=1   # 23 条

# 跑一次完整日更（只做数据监控，不判定；会写 data/）
python tools/daily_update.py
```

### 环境变量

| 变量 | 用途 |
|---|---|
| `OPENALEX_API_KEY` | OpenAlex API key，仅提升配额；不配置可能 429，当日失败 |
| `OPENALEX_MAILTO` | OpenAlex 礼貌池邮箱，建议填真实可联系邮箱 |
| `MNX_PYTHON` | 桌面壳指定 Python 解释器（优先级：调用方传入 → `MNX_PYTHON` → 随包解释器 → `PATH` → 常见安装目录） |
| `MNX_REPO_ROOT` | 桌面壳源码模式指定仓库根（否则从当前目录向上找 `phase0/timeline/timeline.py`） |

### 数据源与插件契约

- 领先面：**OpenAlex**（数据以 CC0 1.0 释放）；滞后面：东方财富 / 新浪财经等，经 **AkShare**（MIT）等开源库抓取；事件判据样本来自公开新闻源。
- `phase0/timeline/sources/*.json` 共 14 份声明，`--list-sources` 输出 13 个可用源：
  - 中文源（6）：东方财富、新浪财经、36氪、巨潮资讯、北京证券交易所、国家统计局
  - 英文源（7）：Google News、Bing News、Yahoo Finance、CNBC、arXiv、ClinicalTrials.gov、Federal Register
  - 已退役（1）：华尔街见闻（`wallstreetcn.json`，`status: retired`）
- 新增源只加声明文件，不改引擎；契约见 [phase0/timeline/contract_source_plugin.md](phase0/timeline/contract_source_plugin.md)，校验 `python tests/check_source_contract.py`（当前 14 份全过）。
- 判据规则集：`phase0/timeline/rulesets/zh.json`（`rules_v2-zh.8`）与 `en.json`（`rules_v2`）；语言是数据、引擎不按语言写分支，校验 `python tests/check_ruleset_contract.py`。
- 清单外品类插件：契约 [contracts/plugin_judge_factor.md](contracts/plugin_judge_factor.md)、[contracts/plugin_panel.md](contracts/plugin_panel.md)、[contracts/plugin_ai_operator.md](contracts/plugin_ai_operator.md)，示例声明在 `plugins/`（5 份），校验 `python tests/check_plugin_contracts.py`；通知类未做。
- **数据本身的权利不归本项目**，本项目不授予你对第三方数据的任何权利；商用产出物前请自行核验数据源当时的服务条款。

### 数据存证与 BYOD

- 全量实体存证包：`OmniNexus-full-evidence-20261205.tar.gz`，12,839,393 字节，SHA-256 `1bfe3a755903ee1290b49d25006f1cc32e8cd55f4c63567f92ef01b27097339b`。该包仅本地留存，不随仓库分发。
- 外部时间戳：已向公共日历服务器提交该指纹（`evidence/OmniNexus-full-evidence-20261205.tar.gz.ots`，pending 状态），尚未完成最终区块链锚定。
- 自干净库起，590 条 fresh/benchmark 样本与 14 条第三方 `lead` 不保存正文，只保留 SHA-256 与规范化长度；58 条标题派生串与 8 条空串按原样保留并标注来源类型（见 [NOTICE](NOTICE) 第六节）。
- BYOD 工具：`python phase0/timeline/byod_verify.py --help`；只读本地输入，不联网、不写仓库。

### 贡献

- 见 [CONTRIBUTING.md](CONTRIBUTING.md)：代码与可执行规则集按 GNU AGPL-3.0 授权，作者原创文档与标注数据按 CC BY-SA 4.0 授权；轻量 CLA 待首个外部 PR 时启用，启用前不接受外部代码合并。
- 不要修改 `chains/*.yaml` 的 `judgement`、`chains/project_budget.json` 或运行账本；这些属预注册纪律资产。
- 更新记录：暂无 Release；以后只以 GitHub Releases 为唯一来源，不另建 `CHANGELOG.md`。
