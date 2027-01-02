# 数据与文档权利清单

> 创建日：2026-12-04 ｜ 依据决策：`docs/决策账本.md`（该文件不入库、外部不可核）D18 ｜ 适用许可：GNU AGPL-3.0（代码与可执行规则集）、CC BY-SA 4.0（作者原创文档与标注数据）
> 本文件只回答一件事：仓库里哪份文件由本项目授权、哪份不能授权。许可证全文见 `LICENSE` 与 `LICENSES/CC-BY-SA-4.0.txt`。

## 1. 审计范围与方法

- 范围：`git ls-files` 列出的公开仓库文件；`docs/` 为本地私有目录，不随仓库分发，不在本清单内。
- 方法：按目录与文件名分组，逐组读取结构键与来源字段；对样例集核对 `items.json` 中的新闻标题、导语与来源 URL；对行情快照核对 `source` 字段。
- 边界：本清单是权利分类，不是法律意见；未做全量文本相似度比对，也未逐源核验第三方服务条款。发现新文件或来源变化时按第 5 节复核。

## 2. 授权总表

| 路径或模式 | 内容 | 权利归属 | 本项目授权 | 说明 |
|---|---|---|---|---|
| `LICENSE`、`LICENSES/**` | 许可证文本 | 各许可证发布方 | 不适用 | 按各自许可证原文使用，不再二次授权 |
| `NOTICE`、`DATASETS.md`、`CONTRIBUTING.md` | 项目声明与治理说明 | 项目作者 | CC BY-SA 4.0 | 项目名与商标不随许可授权；官方版本以本仓库为准 |
| `README.md`、`README.en.md`、`ROADMAP.md`、`POSITION.md`、`DECISIONS.md` | 项目说明与治理正本 | 项目作者 | CC BY-SA 4.0 | 同上 |
| `phase0/**/*.md`、`phase0/**/*.html`、`本地资料/content/**/*.md`、`desktop/README*.md`、`desktop/ui/**/*.md` | 方法论、判据说明、复盘长文、核验记录 | 项目作者 | CC BY-SA 4.0 | 文中引用的第三方原文仍归原权利人 |
| `omninexus/**`、`tools/**`、`tests/**`、`scripts/**`、`phase0/**/*.py`、`phase0/**/*.sh`、`dashboard/**`（除 `*.md`）、`desktop/ui/**`（除 `*.md`）、`desktop/src-tauri/**`、`requirements.txt`、`.github/**` | 软件代码、构建配置与依赖锁文件 | 项目作者 | AGPL-3.0-only | 含 CI 配置与依赖清单；`dashboard/public/brand/*.svg` 为品牌图形文件，按同一许可分发，不附加额外限制（`NOTICE` 第七节） |
| `chains/*.yaml` | 链配置与预注册判定参数 | 项目作者 | AGPL-3.0-only | 属可执行配置，不按文档授权 |
| `phase0/timeline/rulesets/*.json` | 可执行判据规则集 | 项目作者 | AGPL-3.0-only | 按 R24 属判据资产，不使用 CC 协议 |

## 3. 数据集逐组分类

### 3.1 可授权：作者原创标注、清单与派生统计

| 路径或模式 | 内容 | 授权 | 依据 |
|---|---|---|---|
| `phase0/timeline/zh_samples/labels_*.json` | 两侧独立标注 | CC BY-SA 4.0 | 作者标注，不含新闻正文 |
| `phase0/timeline/zh_fresh_*/labels_*.json` | 各批标注 | CC BY-SA 4.0 | 同上 |
| `phase0/timeline/benchmark_labels_*.json` | 基准集标注 | CC BY-SA 4.0 | 同上 |
| `phase0/timeline/**/manifest.json` | 采样窗口、来源、去重、SHA-256、冻结时刻 | CC BY-SA 4.0 | 作者生成的元数据 |
| `phase0/timeline/zh_samples/{README.md,agreement.md,blind_notes.md,labels_review.md,source_recon.md}` | 标注说明与一致性记录 | CC BY-SA 4.0 | 作者撰写 |
| `phase0/timeline/zh_fresh_*/{README.md,agreement.md,criteria_audit.md}` | 批次说明与判据审计 | CC BY-SA 4.0 | 作者撰写 |
| `phase0/timeline/benchmark_*_result.json`、`benchmark_def_body_model_result.json` | 评测指标与逐条结果 | CC BY-SA 4.0 | 作者计算的派生统计 |
| `phase0/timeline/{def_body_sources.json,model_probe.json,probe_sources.json}` | 来源清单与探针记录 | CC BY-SA 4.0 | 作者生成的元数据；不含正文 |
| `phase0/output/openalex_weekly*.csv` | OpenAlex 周度序列 | CC BY-SA 4.0 | 源数据为 CC0（`NOTICE` 数据源节） |
| `phase0/output/sector_weekly*.csv` | 板块周度聚合 | CC BY-SA 4.0 | 仅授权聚合与统计表达；底层行情权利不主张 |
| `phase0/output/xcorr*.csv`、`phase0/output/batch1_xcorr_*.csv`、`phase0/batch1_null_calibration_clinical.csv` | 相关性与零分布统计 | CC BY-SA 4.0 | 作者计算的派生统计 |
| `phase0/output/batch1_snapshot_*.md` | 数据核验快照备注 | CC BY-SA 4.0 | 作者撰写；引用的第三方数值不随之授权 |
| `phase0/controls/*.json`（`control_v2_raw.json`、`paths_summary.json`、`power_summary.json`、`data/snapshot.json`） | 对照实验摘要与快照元数据 | CC BY-SA 4.0 | 作者计算的派生统计与元数据 |

### 3.2 明确排除：第三方内容

| 路径或模式 | 内容 | 权利归属 | 本项目授权 | 说明 |
|---|---|---|---|---|
| `phase0/timeline/zh_samples/items.json` | 80 条新闻样本，含东方财富等来源的标题与导语 | 原新闻媒体与作者 | 不授权 | 仅按引用关系保留来源链接；本项目不主张权利 |
| `phase0/timeline/zh_fresh_*/items.json` | 各批新闻样本 | 原新闻媒体与作者 | 不授权 | 同上 |
| `phase0/timeline/benchmark_items*.json` | 基准集新闻标题、摘要与 Google News 链接 | 原新闻媒体与聚合平台 | 不授权 | 同上 |
| `data/**` | 行情快照、运行状态、GitHub 流量数据 | 各数据源与平台 | 不授权 | 含第三方行情与平台数据，按源站条款使用 |
| `phase0/controls/data/*`（除 `snapshot.json`） | 第三方原始序列 | 各数据源 | 不授权 | 已被 `.gitignore` 排除，不入库 |

### 3.3 第三方来源

- 领先面：OpenAlex，数据以 CC0 1.0 释放。
- 滞后面：东方财富、新浪财经等，经 AkShare（MIT）等开源库抓取。
- 新闻样本：东方财富、新浪、Google News、巨潮资讯等原发布方。
- 本项目不对上述来源的数据主张任何权利，也不向你授予任何第三方权利；公开发布或商用前请自行核验各来源当时的服务条款。

## 4. 与许可文件的关系

- 本清单是 `NOTICE` 的细化，不改变 `LICENSE` 与 `LICENSES/CC-BY-SA-4.0.txt` 的文本。
- 清单与许可证冲突时，以许可证文本为准；清单与第三方权利冲突时，以第三方权利为准。
- 商业双许可与贡献者 CLA 的联系方式见 `NOTICE`。

## 5. 来源站再分发核验（2026-12-05，只出清单，未改数据）

方法：从 670 条样本的 `url` / `source` 字段与 `data/` 快照的 `source` 字段提取来源；对主要来源抓取 `robots.txt` 与使用条款页。`robots.txt` 只约束自动抓取，不等于再分发授权；下列「能否再分发正文」以条款文本为准。

| 来源 | 出现位置与条数 | robots 核验 | 条款核验 | 能否再分发正文 | 处置建议 |
|---|---|---|---|---|---|
| 东方财富 | 样本 201 条；`data/` 快照 `em_sector` | `www.eastmoney.com/robots.txt` 允许全站；`finance.eastmoney.com/robots.txt` 返回 404 | 法律声明第八条：未经书面许可，不得复制、修改、转载、传播、经销、翻印、演示、出版或以其他形式散发；第十条：行情信息须经交易所书面同意 | 否 | 改为链接 + 哈希 + 抓取时刻；行情只保留派生统计与元数据 |
| 未标注来源 | 样本 177 条，URL 多为 `news.google.com` 聚合链接 | `news.google.com/robots.txt` 仅允许白名单路径，`/rss/articles` 不在允许列表 | Google News Publisher Agreement 只授予 Google 使用 Publisher Content，未授予第三方权利 | 否 | 仅保留链接；不存正文 |
| 36氪 | 样本 97 条 | `36kr.com/robots.txt` 返回 HTML，非标准 robots，不可判定 | 用户服务协议 6.1：未经许可，不得通过机器人、蜘蛛等程序监视、复制、传播、展示、镜像、上载、下载平台内容 | 否 | 改为链接 + 哈希 + 抓取时刻 |
| 巨潮资讯 | 样本 90 条，多为 `static.cninfo.com.cn` PDF 链接 | `www.cninfo.com.cn/robots.txt` 返回 404 | 页面版权归深圳证券信息有限公司；未检索到明确再分发授权 | 未获明确授权 | 保留 PDF 链接与哈希，不存正文 |
| 长尾来源（56 家，各 1–8 条） | 新华网、中国新闻网、新浪网、Sohu、紫牛新闻、央广网、凤凰网、ThePaper.cn、21财经、央视网、钛媒体、BBC、联合早报、人民网、新浪财经_金融信息服务商、新京报、同花顺财经、央广财经、www.tmgm.com、大众网、DW.com、紫荆网、Jiemian.com、中华网、中国西藏网、中国日报网、中宏网、科学网—新闻、新浪新闻、中国科技网、中国经济网、新湖南、东南网、手机网易网、国际金融报、新浪财经、河北新闻、中华人民共和国应急管理部、www.olympics.com、华龙网、news.cnjiwang.com、新华网客户端、杭州网、新浪新闻_手机新浪网、纽约时报中文网、厦门网、新蓝网、国家体育总局、山东宣传网、财联社电报、中财网、党建网、虎扑、中国雄安官网、中华军事、新华报业网 | 未逐站核验 | 未逐站核验 | 未核实 | 按保守原则统一处置，见下 |

补充来源：

- OpenAlex：CC0 1.0，可再分发；`openalex_weekly*.csv` 属可授权派生统计。
- `us_index`：新浪美股指数，条款未核验；仅以派生统计形式出现。
- `data/traffic/`：GitHub API 平台数据，本项目不主张权利。
- 代码中的其他外部接口（Yahoo Finance、EIA、FRED、clinicaltrials.gov、Federal Register、arXiv 等）只在运行时抓取，未把原始正文入库。

### 5.1 处置方案（待作者确认后执行，本轮不改数据）

1. `items.json`、`benchmark_items*.json`：每条只保留 `id`、`url`、`source`、`published_at`、`fetched_at`、`sha256`，删除 `title`、`lead`、`summary`、`body` 等第三方正文；标注文件 `labels_*.json` 不动。
2. `data/` 快照：只保留 `source`、`endpoint`、查询参数、`fetched_at`、`sha256` 与派生统计，删除原始行情序列。
3. 影响面：670 条样本、30+ 个文件；标签仍按 `id` 关联，但标注复核与基准复算需要重新抓取；历史可复算性下降；本地可保留私有副本，但按证据约定二不能作为对外证据。
4. 依赖 `data/` 原始字段的测试、快照契约与看板需要同步迁移；该代码改动不在本轮范围，登记为待办。

## 6. 复核触发条件

出现下列任一情形时更新本清单，并在 `docs/决策账本.md`（该文件不入库、外部不可核）D18 登记：

1. 新增数据集、标注批次或第三方来源。
2. 某来源的服务条款或授权状态变化。
3. 新增公开文档类型，或私有文档迁入公开树。
4. 许可组合变更。
