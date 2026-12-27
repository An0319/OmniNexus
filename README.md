# 脉络 · OmniNexus

中文 | [English](README.en.md)

> **产品定位**：唯一正本见仓库根 [POSITION.md](POSITION.md)，本文不复述全文。
> 定位副句：「找跨域传导关系；验证由用户自己的预算完成。」

OmniNexus 把「预注册判定」做成可运行的工程件：判定线先于数据写定，修订留痕并计入额度，未通过与证伪都照实记录。

### 这是什么 / 适用边界

OmniNexus（脉络）是一套把跨域传导假设变成可核查判定的工具，面向想用公开数据自己做验证的研究者、学生和开发者。它提供一条可复算的流程：

1. **找关系**：在两条公开数据序列之间检验领先—滞后关联；
2. **写预注册**：把窗口、滞后范围、判定线与降级路径先写进配置文件；
3. **拿判定**：按冻结口径跑出结果，通过、失败、灰区与「未通过」都照实输出；
4. **留账本**：保存数据来源、参数、规则与运行记录，供外部复核。

**适用范围与边界**

- 全部内容仅供研究方法参考，不构成投资建议，也不提供买卖点、目标价或收益承诺。
- 判定参数在预注册后冻结；修订必须登记并计尝试额度，不做事后调参。
- 验证由使用者按自己的预算与方法完成，项目只提供验证结果与过程记录，不替使用者做决定。
- 早期概念「套利引擎」「实时预期差」已退役，不再作为当前产品能力或对外承诺；「信号」类说法同样仅作历史概念。

---

## 当前状态

> 状态核验日：2026-12-27（数字取自仓库内 `data/streak.json`、`chains/`、`phase0/timeline/`）。

| 项 | 事实 |
|---|---|
| 在线看板 | <https://an0319.github.io/OmniNexus/>（中文界面；英文界面待办。看板只读三条链的旧快照，尚未接入中文事件判据流水线） |
| 工程闭环（T1） | 2026-09-30 → 2026-10-29 曾达成连续 30 天无人值守日更（30/30）；此后有断更记录（2026-11-15、12-04、12-05）。当前连续 **22 天**，起于 2026-12-06，最近成功日 2026-12-27 |
| 运行方式 | GitHub Actions 双 cron（UTC 00:30 / 12:30），任一班次完整成功即当日达标；作业只做数据新鲜度监控与降级披露，不判定 |
| 阶段 0 预注册判定 | 3 条链、全部未通过（明细见下）；尝试预算 3/3 用尽，同一假设族不再开新链 |
| 批次一（临床 XBI） | 验证段窗口内峰值 +0.2035（k=13，n=91），落在灰区、未成立；留出段未开封；报告见 [phase0/batch1_report.md](phase0/batch1_report.md) |
| 中文事件判据（当前主线） | 最新样本 `zh_fresh_20261213` 95 条，双人标注一致率 71.58%（68/95）、κ 0.3903，未过 90% 第一关，本批引擎数字不得引用；出口判据 0/5 满足（2026-12-27 核验） |
| 已落地产物 | 内核三件套（对齐、传导、落差）、留痕与复算校验、本地 Windows 桌面壳（可启动、块可由用户拼装）、静态看板；插件契约与免命令行安装尚未完成 |
| 数据快照 | 每次运行写入 `data/`，提交即版本化历史 |

### 阶段 0：三次预注册判定（历史）

| # | 链 | 假设 | 结果 |
|---|---|---|---|
| 1 | chain01 | AI 学术热度（LLM / 推理优化）→ 光模块板块 | ❌ 无传导：收益 ρ −0.108 @7 周 / 成交额 ρ −0.123 @1 周 |
| 2 | chain10 | 人形机器人学术热度 → A 股机器人板块 | 未通过：收益 ρ +0.149 @20 周 ❌ / 成交额 ρ +0.167 @26 周（灰区） |
| 3 | chain20 | 费城半导体指数 → A 股半导体 ETF（隔夜快传导） | 未通过：窗口 [1,2] 内最优 k=1，ρ +0.215，未达判定线 0.3；峰值 k=0，ρ +0.263 属前视诊断，不计入结论 |

判定线 `pass_corr = 0.3`；弱信号带 `noise_band` 在 chain01 / chain10 为 0.15，在 chain20 为 0.19。候选 ≠ 结论：链级结论由作者裁定，指标徽章只表示该指标是否触达判定线。

阶段 0 的尝试预算为 3/3，现已用尽，该假设族不再开新链；后续验证（批次一、中文事件判据）按各自的预注册单独推进。

## 判定怎么读

1. **判定线先于数据**：`chains/*.yaml` 的 `judgement` 段在数据写入前注册，冻结后任何修改都必须新增 `revisions` 条目并消耗尝试额度（工具强制，不靠自觉）。
2. **哈希链**：每次运行核对 `data/streak.json` 记录的上一提交 SHA，账本历史被改写会响亮失败（`rewritten`）。最近一次核对状态为 `gap`（记录 SHA 不是 HEAD 直接父提交，但仍在历史中，由人工提交夹层造成）。
3. **降级披露**：数据源不可用时按既有降级链兜底（akshare → 东财直连 → 指数代理 → 个股代理），并在看板「数据质量」块披露具体路径——降级不是故障遮掩。
4. **前视诊断**：k=0 同周共动只作诊断披露，不计入可交易结论。

## 仓库结构

```
chains/       预注册链配置（判定线 + 修订登记）与运行账本
data/         日更快照与运行状态（快照即历史）
omninexus/    计算分析层：抓数适配器 / 对齐 / 传导 / 落差 / 判定引擎 / 留痕校验
tools/        无人值守日更入口（daily_update.py）与数据源探针
tests/        守卫：依赖方向 / 回归 / 纪律测试 / 快照契约 / T1 幂等
phase0/       阶段 0 验证脚本、批次一报告与中文事件判据流水线（timeline/、registry/）
desktop/      Windows 桌面壳（Tauri + React；调用本机 Python 流水线）
dashboard/    看板（Vite + React + TS，纯静态读快照）
schemas/      留痕、报告与布局的 JSON schema
evidence/     外部存证凭证与说明
audit/        数据迁移与脱敏摘要、SHA 映射
scripts/      画像物化脚本
content/      证伪复盘长文
```

> 设计文档、思考逻辑与内部审计记录**不随公开仓库分发**，仅保留在作者本地。

## 本地复现

```bash
# 1. Python 侧（3.11）
pip install -r requirements.txt
python tools/daily_update.py          # 跑一次完整日更（只做数据监控，不判定）

# 2. 看板
cd dashboard
pnpm install
pnpm dev                              # http://localhost:5173
```

Windows 下可直接双击 `start-dashboard.bat`。桌面壳的依赖、构建与边界见 [desktop/README.md](desktop/README.md)（需要本机 Python 3、Node.js、Rust 与 WebView2；目前仍走命令行构建）。

可选环境变量：

| 变量 | 用途 |
|---|---|
| `OPENALEX_API_KEY` | OpenAlex 免费 API key，仅提升配额（不配置会 429，当日失败） |
| `OPENALEX_MAILTO` | OpenAlex 礼貌池邮箱，建议填真实可联系邮箱 |

## 数据源

- 领先面：**OpenAlex**（数据以 CC0 1.0 释放）。
- 滞后面：东方财富 / 新浪财经等，经 **AkShare**（MIT）等开源库抓取。
- 事件判据样本：东方财富、新浪财经、华尔街见闻、36氪、Google News、巨潮资讯等公开新闻源。

代码与判定流程遵循本仓库许可；**数据本身的权利不归本项目**，本项目不授予你对第三方数据的任何权利。商用产出物前请自行核验数据源当时的服务条款。

## 免责声明 / Disclaimer

**中文**：本项目仅作方法论演示与公开留痕，**不构成任何投资建议、要约或推荐**。全部结论均为预注册判定的公开结果，历史相关性不代表未来收益；任何依据本仓库内容做出的决策及其后果，由使用者自行承担。

**English**: This project is a methodology demo and a public audit trail. It does **not** constitute investment advice, an offer, or a recommendation of any kind. All results are pre-registered verdicts published as-is; past correlation does not imply future returns. You are solely responsible for any decision you make based on this repository.

## 许可 / License

本仓库按资产类型分别授权：

- **软件代码与可执行规则集**：**[GNU AGPL-3.0](LICENSE)**（AGPL-3.0-only）。具体权利与义务以许可全文为准。
- **作者原创文档与标注数据**：**[CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt)**。具体权利与义务以许可全文为准。
- **第三方内容**：新闻样本中的标题与导语、`data/` 下的行情快照、第三方依赖不属本项目授权范围，权利归原权利人。
- **名称与标识**：名称与标识只用于指认官方版本，不随之授予商标使用权；`dashboard/public/brand/` 下的图形文件本身按 AGPL-3.0 分发，边界见 [NOTICE](NOTICE) 第七节。

商业双许可：若需将本软件嵌入闭源产品，可通过仓库 issue 联系维护者；能否授予及条件以双方协议为准。外部贡献的 CLA 流程待首个外部 PR 时启用，见 [CONTRIBUTING.md](CONTRIBUTING.md)。

逐文件权利分类见 [DATASETS.md](DATASETS.md)，完整声明见 [NOTICE](NOTICE)。

## 数据存证与迁移断点

- 全量实体存证包：`OmniNexus-full-evidence-20261205.tar.gz`，12,839,393 字节，SHA-256 `1bfe3a755903ee1290b49d25006f1cc32e8cd55f4c63567f92ef01b27097339b`。该包仅本地留存，不随仓库分发。
- 外部时间戳：已向公共日历服务器提交该指纹（pending 状态），尚未完成最终区块链锚定。
- 纯离线基准：80 条基准样本中 75 条可仅凭仓库内的标题、时间、来源直接复算；5 条（A01、A04、A08、A09、A19，均为东方财富）需要 BYOD 输入原文后才可复算。
- 590 条 fresh/benchmark 样本剥离正文后全部走 BYOD；仓库只保留 `excerpt_raw_sha256`、`excerpt_norm_sha256`、`excerpt_norm_len`，不保存正文。
- 迁移断点见 `data/streak.json` 的 `migration_breakpoint`；旧到新 SHA 映射见 `audit/sha_migration_map.json`。
- BYOD 工具：`python phase0/timeline/byod_verify.py --help`；只读本地输入，不联网、不写仓库。
