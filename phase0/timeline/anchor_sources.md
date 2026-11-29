# 真值锚来源侦察（只侦察，未接入）

> 创建日：2026-11-08 ｜ 依据代际：壳前置能力（phase0/timeline） ｜ 最后实质修订：2026-11-08
> 边界：本文件**不接任何源、不写集成代码、不改现有实现**。用途只有一条——回答「中文语境下，哪些公开来源能当『某公司某日确实发生了某事』的外部事实锚，且能被程序读取」。
> 证据规则：下表每一行都对应一次真实请求；「未测」就是没调过，不写「预期可用」。请求时刻均为**本机记录的 UTC 时钟**，不是服务端时间。
> 探针脚本放在仓库外临时目录（`%TEMP%\omninexus_anchor_probe`），**不入库**；报告内已内联请求行与返回前缀，可照此复现。

---

## 0. 一句话结论

**真正调通、并返回可直接当锚的结构化记录的，只有 4 个**：巨潮资讯（沪深北公告）、深交所公告列表、新三板（NEEQ）公告列表、东方财富公告（第三方，降级使用）。另有 2 个「单篇可取、不能枚举」：市场监管总局处罚文章页、Google Patents（第三方镜像）。

**看着能用、实际没打通的**有十余个方向：上交所公告接口（返回空）、北交所官网（JS 挑战）、证监会处罚（列表 JS 加载 + 搜索接口 total=0）、国家企业信用信息公示系统（JS 挑战）、信用中国（需会话 token）、药监局（412）、国知局（202 混淆脚本）、药物临床试验登记平台（202 挑战页）、ChiCTR（JS cookie）、中国政府采购网（反爬页）、工信部公告/电信许可（列表 JS/SPA）、上市公司官网新闻页（列表 JS 渲染）。

**最小可行锚集**：巨潮资讯 + 新三板（第三个可加深交所做交叉校验）。它能覆盖「中国上市公司（沪/深/北）+ 非上市公众公司（新三板挂牌）」。**但要如实说：它覆盖的是「制度性市场分层」，不是「某个非上市行业」——按行业覆盖非上市企业的那一格，本次实测是空的。**

---

## 1. 总表（按实测结果组织）

图例：**能当锚** = 它本身即事件事实（例：某公司某日披露了某份公告，标题/时间/PDF 即事实）；**不能** = 只是文章或索引，仍需人判；**取不到** = 本次实测没拿到条目。

| # | 源与入口 | 实测时刻（UTC） | 能不能取 | 返回的是什么 | 能不能当锚 | 稳定性与代价 | 证据（状态码 / 返回前缀） |
|---|---|---|---|---|---|---|---|
| 1 | 巨潮资讯 公告检索 `POST http://www.cninfo.com.cn/new/hisAnnouncement/query` | 13:53:36Z（另 13:56:28Z、14:08 复测） | **能** | JSON：`secCode`、`secName`、`announcementTitle`、`announcementTime`(毫秒)、`adjunctUrl`(PDF 相对路径)、`announcementType`(代码串)、`pageColumn` | **能**（锚「披露行为」） | 免费、无密钥；需 `Referer`+`Origin`+`X-Requested-With`；本轮约 20 次请求未见限频 | `200`，21423B，`{"totalAnnouncement":5929,...}`；样例 603378 *ST亚士「亚士创能关于公司庭外重组的进展公告」 |
| 2 | 巨潮 PDF 下载 `GET https://static.cninfo.com.cn/{adjunctUrl}` | 13:56–13:58Z（脚本未逐条打点，仅记整段运行） | **能** | 二进制 PDF | **能**（文件级锚） | 免费，无鉴权 | `200`，`application/pdf`，188660B，文件头 `%PDF-1.7`（连续 6 个 PDF 均 200） |
| 3 | 深交所公告列表 `POST https://www.szse.cn/api/disc/announcement/annList` | 14:07:55Z（另 14:08:54Z 复测） | **能**（有前置条件） | JSON：`annId`、`title`、`publishTime`、`attachPath`、`secCode`、`secName`、`bigIndustryCode`、`smallCategoryId`、`channelCode` | **能**（锚「披露行为」） | 免费；必须**先 GET 页面**再用同一 session POST，并带 `X-Request-Type: ajax`；否则连接被重置 | 首次裸 POST：`ConnectionResetError 10054`（13:53:41Z）；带 session+header：`200`，`announceCount=2961` |
| 4 | 深交所 PDF `GET https://www.szse.cn{attachPath}` | 14:07:55Z、14:08:54Z | **取不到** | 反爬页 HTML（gzip） | 不能 | 需绕行（未做）——加 `Referer`、带 session 均 403 | `403`，`text/html`，2834B |
| 5 | 新三板 `GET http://www.neeq.com.cn/disclosureInfoController/infoResult.do` | 14:07:40Z | **能**（仅接口） | JSON：`listInfo.content[]`，含 `companyCd`、`companyName`、`disclosureTitle`、`destFilePath`(PDF 路径)、`disclosureType` | **能**（锚「披露行为」） | 免费；页面本身 403，只能直连接口；参数必须齐全，否则返回「请求参数异常」 | `200`；样例 `400035` 比特5「[临时公告]比特5:股票交易异常波动公告」，`/disclosure/2026/2026-11-06/...pdf` |
| 6 | 东方财富公告 `GET https://np-anotice-stock.eastmoney.com/api/security/ann` | 14:08:02Z | **能** | JSON：`art_code`、`codes[]`（含 `stock_code`/`short_name`/`market_code`）、`columns[]`（中文公告类型，如「回购预案」）、`notice_date`、`title` | **能，但属第三方二次搬运**（覆盖全 A 股含北交所） | 免费、无密钥；限频未测 | `200`，20 条；`stock_list=920309` 亦返回 20 条（北交所覆盖） |
| 7 | 市场监管总局 处罚文章页 `/zw/xzcfjd/art/2026/art_xxx.html` | 14:09:53Z | **能（单篇）** | 服务端渲染 HTML：标题、`发布时间：2026-09-28 17:00`、处罚决定书正文 | **能**（定点核验），**不能枚举** | 免费；栏目索引页只有 3355B、列表由 JS 加载，无法批量列出 | `200`，10000B；正文前段含「市场监管总局发布…行政处罚决定书 发布时间：2026-09-28 17:00」 |
| 8 | Google Patents `GET https://patents.google.com/xhr/query` | 14:00:35Z | **能** | JSON：`results.total_num_results` 等结构化检索结果 | **能，但属第三方镜像**（非中国官方） | 免费、无密钥；单次只验了 1 条查询 | `200`，29131B，`total_num_results=67089` |
| 9 | 上交所公告 `GET https://query.sse.com.cn/security/stock/queryCompanyBulletinNew.do` | 13:53:38Z（另 6 组参数复测） | **取不到** | JSONP，`result: []`、`pageHelp.total: 0` | 不能（本次） | 接口在、参数不明；免费 | 全部 `200`，约 550–593B，`"total":0`；返回体只回显参数 |
| 10 | 北交所官网 `https://www.bse.cn/` 与公告页 | 13:53:45Z、13:54:36Z | **取不到** | 404 页 + 345B 混淆 JS（设 `HMY_JC` cookie） | 不能（本次） | **需绕行，不做**（JS cookie 挑战） | `404`、`200/345B`，体为 `var _$daewqwskl=["\x64\x6f\x63..."` |
| 11 | 证监会处罚 `https://www.csrc.gov.cn/csrc/c101928/common_list.shtml` + `/searchList/{id}` | 14:01:31Z、14:05:50Z、14:08:51Z | **取不到** | 栏目页 10885B，正文为空壳，靠 `common_list.js` 拉数据；`searchList/c101928` 返回 `total:0` | 不能（本次） | 免费；曾有 168 秒连接超时（13:57:23Z） | `200`，`{"data":{"total":0,..."results":[]}}`；页面尾部只挂 `common_list.js` |
| 12 | 国家企业信用信息公示系统 `https://www.gsxt.gov.cn/` | 14:00:19Z | **取不到** | 875B JS 挑战 | 不能 | **需绕行，不做**（JS cookie 挑战） | `521`，`document.cookie=('_')+('_')+('j')...` |
| 13 | 信用中国 `https://public.creditchina.gov.cn/private-api/catalogSearchHome` | 14:06:25Z | **取不到** | JSON 错误 | 不能 | 需会话 token（`请刷新后重试`）；未尝试绕行 | `500`，`{"status":40001,"message":"请刷新后重试！"}`；首页亦 `412` |
| 14 | 药监局数据查询 `https://www.nmpa.gov.cn/datasearch/...` | 14:00:30Z、14:06:17Z | **取不到** | 412 反爬页 | 不能 | 需绕行，不做 | `412`，2541B/2633B |
| 15 | 国知局 `http://epub.cnipa.gov.cn/` | 14:00:33Z、14:06:42Z | **取不到** | 202 + 混淆脚本（`<meta id="K5MK4FPPNWrv">`） | 不能 | 需绕行，不做 | `202`，2695B/2705B |
| 16 | 药物临床试验登记与信息公示平台 `http://www.chinadrugtrials.org.cn/` | 14:00:23Z、14:05:52Z | **取不到** | 首页 200；检索 POST 返回 202 挑战页 | 不能 | 需绕行，不做 | 首页 `200`；POST `202`，25198B |
| 17 | ChiCTR `http://www.chictr.org.cn/searchproj.html` | 14:06:01Z | **取不到** | `var arg1='A422F3...'` JS 设 cookie | 不能 | 需绕行，不做 | `200`，17136B |
| 18 | 中国政府采购网 `http://search.ccgp.gov.cn/bxsearch` | 14:09:06Z、14:10:26Z | **取不到** | 2920B 反爬提示页 | 不能 | IP/频次限制；未换策略 | `200`，2920B，标题为「频繁访问!中国政府采购网」 |
| 19 | 工信部公告列表 `https://www.miit.gov.cn/zwgk/zcwj/index.html` | 14:01:47Z | **取不到** | 2116B 空壳页；首页无 `/art/2026` 链接 | 不能（本次） | 列表 JS 渲染；未继续挖 | `200`，2116B |
| 20 | 工信部电信业务许可 `https://tsm.miit.gov.cn/` | 14:11:23Z | **取不到** | 959B SPA 外壳 | 不能（本次） | 需执行 JS 才见数据 | `200`，959B |
| 21 | 上市公司官网新闻（CATL / BYD） | 14:00:41Z、14:00:44Z | **取不到列表** | HTML 200，但新闻条目由 JS 渲染 | 不能（本次） | 免费；需浏览器端渲染 | CATL 50KB 中文锚文本 0 条；BYD 190KB 只有语言切换链接 |
| 22 | 全国公共资源交易平台 `https://www.ggzy.gov.cn/` | 14:10:10Z | **未打通** | 首页 67898B 可用；列表路径 404 | 未测（未找到列表接口） | 未测 | `200` 首页；`/information/html/b/` `404` |

---

## 2. 按「能当锚」排序（最强的排前面）

### 第 1 名 · 巨潮资讯（上市公司公告）

**为什么最强**：唯一一个同时满足「字段完整 + 覆盖沪深北 + 可按公司/关键词/日期检索 + 原文 PDF 可直接下载」的源。交易所自己的接口要么空、要么被 JS 挑战，而巨潮把沪（`SHZB`）、深（`SZZB`）、科创（`SHKCB`）、北（`plate=bj`）都统一在一个接口里。

实测字段（一次返回即可直接判断「谁·哪天·披露了什么」）：

```text
secCode=603378  secName=*ST亚士
announcementTitle=亚士创能关于公司庭外重组的进展公告
announcementTime=1793980800000   → UTC 2026-11-06T16:00:00Z（即北京时间 11-07 00:00）
adjunctUrl=finalpage/2026-11-07/1225662716.PDF
announcementType=01010501||010113||012399
```

覆盖实测：`column=szse` 与 `column=sse` 返回同一批混合结果（代码前两位 `60/68/00`，栏目 `SHZB/SHKCB/SZZB`），说明 `column` 参数不切板块；`plate=bj&column=third` 返回 **341 条**北交所公告（样例 `920309 菊乐股份`）。同周 `totalAnnouncement=5929`。

按公司检索实测：`searchkey=宁德时代` 与 `searchkey=300750` 均返回 **27 条**（2026-10-01~11-08），首条「关于授予2026年A股第二期员工持股计划预留份额的公告」。`stock=300750` 过滤参数返回 0 条，格式未摸清（未测）。

**边界（很重要）**：它锚的是「**披露行为**」——某公司在某日确实发布过这份公告。它**不锚**「公告里说的交易已完成」；标题写「拟收购」时，只能说「披露了拟收购」，不能说「收购发生了」。要核后者，得靠监管/登记源（见第 4 名）。

**代价**：免费、无密钥；需带 `Referer`、`Origin`、`X-Requested-With`；本轮约 20 次请求未见限频，但未做压力测试。

### 第 2 名 · 深交所公告列表（独立官方源）

**为什么强**：官方二次确认，字段还带 `bigIndustryCode` / `smallCategoryId`（行业与公告类别），可以与巨潮交叉比对，防止单一源漏条。

**坑**：裸 POST 会被断连（`ConnectionResetError 10054`）；必须 `GET` 页面建立 session 后再 POST，并带 `X-Request-Type: ajax`。同周 `announceCount=2961`。**PDF 403**，文件级锚要回退到巨潮。

### 第 3 名 · 新三板 NEEQ（非上市公众公司）

**为什么强**：它覆盖「非上市公众公司」，与上市公司体系不重叠；字段含 `companyCd`、`companyName`、`disclosureTitle`、`destFilePath`、`disclosureType`，本身就是可核对记录。

**坑**：官网页面 403，只能直连接口；参数缺一项就返回「请求参数异常」（实测 `page`、`companyCd`、`isNew`、`disclosureType` 四个参数齐全才出数据）。PDF 未下载验证（未测）。

### 第 4 名 · 市场监管总局 处罚文章页（单篇强锚）

**为什么可用**：单篇文章就是处罚事实本身，含「发布时间：2026-09-28 17:00」与决定书正文，可直接核「某公司某日被处罚」。

**为什么排后面**：**不能枚举**。栏目索引页只有 3355B，列表由 JS 加载；所以只能做「已知 URL 的定点核验」，不能做「这个月全国有哪些处罚」的全量对照。

### 第 5 名 · 东方财富公告（第三方，仅作补充/交叉校验）

**为什么可用**：免费、覆盖全 A 股并含北交所（`stock_list=920309` 实测 20 条），还给出中文公告类型（`columns.column_name`，如「回购预案」）。

**为什么要降级**：它是二次搬运，不是原始发布者；可用来补全/比对，不应作为唯一权威锚。

### 第 6 名 · Google Patents（第三方镜像）

**为什么可用**：一次查询即返回 67089 条结构化结果；专利公开日 + 受让人天然构成「某公司某日公开了某专利」。

**为什么要降级**：镜像 CNIPA 数据，非中国官方源；CNIPA 官网本身被 JS 挑战挡住。

---

## 3. 最小可行锚集（2～3 个）

**选 3 个：巨潮 + 新三板 + 深交所。**

- **巨潮**：覆盖上市公司（沪/深/北），字段最全、PDF 可下、可按公司检索。它是主力。
- **新三板**：覆盖非上市公众公司，补上巨潮不覆盖的制度层；接口直接可读。
- **深交所**：作为上市公司的**独立第二源**做交叉校验——同一周巨潮 5929 条、深交所 2961 条（范围不同，未做交集比对），至少能发现「同一公司同一日，一个源有、另一个源没有」的异常。

**如果只选 2 个：巨潮 + 新三板。** 上市公司与场外挂牌公司各有一个可核对源，且都免费、无需密钥。

**必须说清的缺口**：这三个源覆盖的是「上市公司 + 非上市公众公司」，**不是「某个非上市行业」**。按行业覆盖非上市企业的源（药监局、ChiCTR、药物临床试验、国知局、政府采购、工信部许可）本次**全部未打通**。所以「上市公司 + 一个非上市行业」这个目标，本次只能兑现前一半。

---

## 4. 做不到的（明确写清卡在哪）

| 方向 | 卡在哪 | 属于哪种措施 | 是否绕行 |
|---|---|---|---|
| 上交所公告接口 | 接口 `200` 但 `total=0`；共 9 次接口请求（含去日期、`productId=0`、`securityType=0101`、`reportType2=DQBG` 等）全部空 | 参数语义不明，非反爬 | 未绕过（但上交所公告可从巨潮 `SHZB/SHKCB` 取到） |
| 北交所官网 | `404` + 345B 混淆 JS 设 `HMY_JC` cookie | JS cookie 挑战 | **不做** |
| 证监会处罚 | 栏目页正文为空壳（10885B），数据由 `common_list.js` 拉；`/searchList/c101928` 返回 `total:0`；另有一次 168 秒连接超时 | JS 渲染 + 频道 id 未知 | 未绕过 |
| 国家企业信用信息公示系统 | `521` + `_js_l_clear` cookie 挑战 | JS cookie 挑战 | **不做** |
| 信用中国 | 首页 `412`；接口 `500 / status 40001「请刷新后重试」` | 需会话 token | 未绕过 |
| 药监局数据查询 | `412` 反爬页 | 反爬网关 | **不做** |
| 国知局 `epub.cnipa.gov.cn` | `202` + 混淆脚本（`K5MK4FPPNWrv`） | JS 挑战 | **不做** |
| 药物临床试验登记平台 | 检索 POST 返回 `202` 挑战页 | 反爬/JS 挑战 | **不做** |
| ChiCTR | `200` 但返回 `var arg1='A422F3...'` 设 cookie | JS cookie 挑战 | **不做** |
| 中国政府采购网 | 两次请求均返回 2920B「频繁访问」提示页 | IP/频次限制 | 未换策略 |
| 工信部公告列表 / 电信许可 | 列表页 2116B 空壳；`tsm.miit.gov.cn` 是 959B SPA | JS 渲染 | **不做** |
| 上市公司官网新闻（CATL/BYD） | HTML `200`，但新闻列表由 JS 渲染（中文锚文本 0 条 / 仅语言切换） | 浏览器端渲染 | **不做** |
| 全国公共资源交易平台 | 首页 67898B 可用，列表路径 `404`，未找到接口 | 未找到接口 | 未测 |
| 深交所公告 PDF | 列表可取，PDF `403`（加 Referer、带 session 均失败） | 文件层反爬 | **不做**（改用巨潮 PDF） |

**硬边界执行情况**：以上「需绕行」的一律没有尝试绕过验证码、登录墙或 JS 挑战；没有使用代理池、没有伪装成浏览器执行脚本。

---

## 5. 我不知道的（只有一次请求证据 / 只看了页面没调接口）

**只有一次（或少数几次）请求证据，结论可能是当时的瞬时状态：**

- 上交所：共 9 次接口请求（另有 1 次页面 GET），全部空；不能排除是参数问题而不是接口退役。
- 证监会：`searchList` 只试了 `c101928`、`101928` 两个频道 id；可能正确 id 是别的数字，未继续找。
- 中国政府采购网：两次都被反爬页挡住，未尝试间隔更久的重试或不同出口 IP。
- Google Patents：只发了 1 条查询（关键词「宁德时代」），未测分页、日期过滤、受让人字段。
- 市场监管总局：只打开 1 篇文章页；索引页的 JS 接口未继续挖。
- 新三板：公告 PDF 未下载（只验证了 `destFilePath` 字段存在）。
- 巨潮：只做了约 20 次请求，未测频次上限、未测 `stock` 参数的正确格式（直接传代码返回 0）。
- 深交所：只测了 `channelCode=listedNotice_disc` 一个频道；其它频道（债券、基金）未测。

**只看了页面、没调内部接口的：**

- 工信部公告列表、电信业务许可：只看了 HTML 外壳，未找 JS 里的 XHR。
- 全国公共资源交易平台：只看了首页，未找列表接口。
- 证监会处罚：只看了栏目页与 `common_list.js` 的片段，未把 `channelId` 挖出来。
- 上市公司官网：只判「列表不在 HTML 里」，未逐站找 RSS 或 JSON。

**不能从本次数据推断的：**

- 巨潮 5929 条与深交所 2961 条的口径差异（是否含债券/基金/重复），**未做交集比对**，不能据此谈覆盖率。
- 各源的时间戳语义（如巨潮 `announcementTime` 换算为北京时间 00:00，说明它是「披露日」的零点，不是精确发布时刻）；深交所 `publishTime` 也是 `00:00:00`，同样只有日级精度。**日级精度对「某日发生」够用，对「几点发生」不够**。
- 所有结论都依赖本机出口 IP 与网络路径；换网络环境可能表现不同（尤其「频繁访问」「连接重置」类结果）。

---

## 6. 复现用的最小请求（照此即可重跑）

**巨潮（公告检索）**

```text
POST http://www.cninfo.com.cn/new/hisAnnouncement/query
Header: User-Agent: <浏览器 UA>
        Referer: http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice
        Origin: http://www.cninfo.com.cn
        X-Requested-With: XMLHttpRequest
        Content-Type: application/x-www-form-urlencoded; charset=UTF-8
Body: pageNum=1&pageSize=30&column=szse&tabName=fulltext&seDate=2026-11-01~2026-11-07&isHLtitle=true
```

**深交所（公告列表，必须先建 session）**

```text
GET  https://www.szse.cn/disclosure/listed/notice/index.html     ← 先拿 session
POST https://www.szse.cn/api/disc/announcement/annList
Header: Content-Type: application/json
        X-Request-Type: ajax
        X-Requested-With: XMLHttpRequest
        Referer: https://www.szse.cn/disclosure/listed/notice/index.html
Body: {"seDate":["2026-11-01","2026-11-07"],"channelCode":["listedNotice_disc"],"pageSize":30,"pageNum":1}
```

**新三板（公告列表）**

```text
GET http://www.neeq.com.cn/disclosureInfoController/infoResult.do
    ?callback=jQuery1&page=0&companyCd=&isNew=true&disclosureType=0
Header: Referer: http://www.neeq.com.cn/disclosure/announcement.html
```

---

## 7. 一句话给下一轮

**先只接巨潮**：它一个源就能做到「某公司某日披露了哪份公告 + 原文 PDF」，字段与文件都可核。**再接新三板**补非上市公众公司。**深交所作为校验源**，不单独承担结论。**非上市行业**这一格不要假装已经有源——本次实测是空的。
