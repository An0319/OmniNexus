# 脉络 · 桌面壳（F 片）

中文 | [English](README.en.md)

> 这是一个**本机**运行的桌面壳：把仓库里已有的命令行流水线（`phase0/timeline/`、`phase0/registry/`）搬到界面上。
> 安装包自带嵌入式 Python 运行时与引擎源码，装完即可双击使用；源码开发模式下壳也按同一套引擎调用。
> 壳只负责搬运参数与结果，**不做任何状态判定**——判定在 `desktop/ui/src/lib/status-map.ts` 一处完成。

## 先看这一条：安装版自带运行时，源码开发另有前置

| 形态 | 依赖 | 说明 |
|---|---|---|
| **安装版（目标形态）** | 仅 WebView2（Windows） | 安装包自带官方 Windows embeddable Python 3.12.10（含 `requests 2.34.2`、`pandas 2.3.3`、`numpy 2.3.5`）与引擎源码（`phase0/timeline`、`phase0/registry`）；装完双击即可，不需要本机装 Python |
| **源码开发 / 构建安装包** | Node.js、Rust 工具链、本机构建用 Python（仅构建期） | 开发可直接用系统 Python 3（需 `requests`）；要构建/验证随包运行时，先在仓库根跑 `python desktop/tools/prepare_runtime.py` |

### 随包运行时：路线、理由与翻案条件

- **选定路线**：嵌入式 Python 随包分发。用官方 `python-3.12.10-embed-amd64.zip`（SHA-256 `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`），由 `desktop/tools/prepare_runtime.py` 解压到 `desktop/src-tauri/resources/python` 并按 `desktop/requirements-runtime.txt` 装依赖；Tauri `bundle.resources` 把运行时与引擎源码（直接取仓库 `phase0/` 单一份源，不复制第二份）打进 NSIS 安装包。产物目录 `desktop/src-tauri/resources/` 被 `.gitignore` 排除，由脚本按需重建。
- **为什么选它**：不改引擎实现与判定口径；随包运行时与包内引擎同版本；构建步骤是一条可重跑脚本（下载地址、Python 版本与依赖版本全部 pin，zip 有 SHA-256 校验）；安装包从 2.1MB 增到约 26.8MB，可接受。
- **淘汰的路线**：① 打包成独立 exe（PyInstaller/Nuitka）：要引入第二套 Python 构建链、产物不透明且易被杀软误报，引擎源文件仍要维护；② 安装时引导用户装 Python：干净机离线装不上，仍需用户操作，不满足「双击装完即可」。
- **翻案条件**：若以后要求安装包压到约 30MB 以下且必须隐藏 CPython 痕迹，或要在无 VC 运行时的老系统上分发，再评估冻结单文件 exe；翻案前需先补跨机构建与杀软误报验证。

两个现实约束，先写清楚：

- **Python 解释器自动发现**：壳不写死任何绝对路径。顺序是「调用时传入 `pythonPath` → 环境变量 `MNX_PYTHON` → 随包 `python\python.exe`（Tauri 资源目录或可执行文件同级的 `python/`；源码开发时查 `desktop/src-tauri/resources/python/`）→ `PATH` 里的 `python.exe` → 常见安装目录（`%LOCALAPPDATA%\Programs\Python\Python3*`、`Program Files`、`Program Files (x86)`、系统盘根目录、Conda、`py` 启动器）」。每个候选都真起一次 `python -c` 探测，只认 Python 3；随包运行时已带 `requests` 与 `pandas`，系统兜底解释器是否装好依赖不在探测内（缺依赖时脚本原样报错回传）。全找不到时报错会逐条列出检查过的位置，并给出手动指路与「重装安装包」选项。
- **引擎根与工作区**：源码仓库模式（读 `MNX_REPO_ROOT`，否则从当前目录向上找 `phase0/timeline/timeline.py`）引擎与工作区同根；安装模式下引擎根是只读资源目录 `<安装目录>\engine\`，相对 `outDir` / `ledger` 路径解析到可写的应用数据目录 `%APPDATA%\com.omninexus.desktop\workspace\`（安装目录在 Program Files 下不可写，产物与账本不能写那里）。

## 现在能做什么

- 输入一个**话题**，或一家**公司 / 一只代号**，选时间范围、消息源、每源上限，跑一次抓取与抽取。
- 结果按档展示：正常完成 / 真无数据 / 实体零命中 / 判不了 / 部分覆盖 / 失败 / 状态未知。**这七档不合并**，因为「没抓到」和「抓到了但认不出」是两件事。
- 每条线索都带来源地址，点一下交给系统默认浏览器打开原文；打不开会如实报错，不假装成功。
- 把一句话判断连同判据一起登记进「我的记录」，到期项可以一键核对。判据在登记时冻结，被拒不会留下半条。
- 顶栏可切换界面时区（默认取系统时区）：只影响布局「最后保存」这类新建时间戳的显示与写入；已存布局按自带偏移原样读取，不改写。

## 现在不能做什么（别指望）

- **抽取引擎仍是英文口径，中文话题搜不到可用结果。** 具体是：动作词表 `rules_v2` 全英文；「不是事件」的规则只匹配英文开头；Google 新闻源写死 `hl=en-US&gl=US&ceid=US:en`；另外两个源（临床试验登记、美国联邦公报）本身就是英文库。用中文话题去搜，多数结果是**认不出来**，不是「没有事件」。
- **界面只有中文。** 文案已集中到 `desktop/ui/src/i18n/`，为将来加英文留了位，但英文词表**还没做**。
- **没有签名与自动更新。** NSIS 安装包已能由 `cargo tauri build` 生成并自带嵌入式 Python 运行时（D3-1 与随包运行时，见下），但未做代码签名、没有自动更新；干净机双击安装与界面点击验证归 D3-3，尚未做（只做了等价验证，见下「随包运行时等价验证」）。
- **不是后台服务。** 关机期间不核验；到期项在打开时补核一次。
- **只在 Windows 上实际跑过。** Tauri 本身跨平台，但窗口配置与「隐藏子进程控制台」都按 Windows 写的，其他系统未验证。

## 怎么跑起来

前置：Node.js（Vite 8 要求 `^20.19.0 || >=22.12.0`）、Rust 工具链；源码开发直接用本机 Python 3（需 `requests`），或先准备随包运行时。

```bash
# 0.（可选但推荐）在仓库根准备随包嵌入式 Python 运行时
python desktop/tools/prepare_runtime.py

# 1. 构建前端（产物会被 cargo 打进二进制，改前端后必须重跑这一步）
cd desktop/ui
npm install
npm run build

# 2. 构建并启动桌面壳
cd ../src-tauri
cargo run

# 3. 产出 Windows 安装包（在 desktop/src-tauri 下；release 构建缺随包运行时会直接失败）
cargo tauri build
```

只想调界面布局时，可以 `cd desktop/ui && npm run dev` 在普通浏览器里看；此时**没有进程桥**，界面会显示「进程桥未接入」，这是预期行为，不是坏了。

## 构建与启动记录（本机实跑）

> 本节记本机实跑结果，对应验收清单的 D1「能在 PC 上启动的图形界面程序」。构建日志原文另存 `docs/桌面壳构建记录.md`，窗口截图是 `docs/桌面壳启动截图.png`；`docs/` 被 `.gitignore` 排除，**两者都不入库、外部不可核**，外部读者只能按上面的命令在自己机器上复跑。

### 环境

| 项 | 取值 | 来源 |
|---|---|---|
| Node.js | v24.14.1 | `node --version` |
| npm | 11.11.0 | `npm --version` |
| cargo / rustc | 1.99.1 / 1.99.1 | `cargo --version`、`rustc --version` |
| WebView2 | 158.0.4370.61 | 本机注册表 `EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` 的 `pv` |
| 显示缩放 | 150% | 本机显示设置 |

Node 版本满足 Vite 8 的要求（`^20.19.0 || >=22.12.0`）。

### 命令与结果

| 命令 | 工作目录 | 结果 |
|---|---|---|
| `npm run build` | `desktop/ui` | 退出码 0；`✓ 36 modules transformed`；`✓ built in 702ms`；产物在 `desktop/ui/dist/`：`index.html` 412 B、`assets/index-*.css` 69.36 kB、`assets/index-*.js` 312.24 kB |
| `cargo build` | `desktop/src-tauri` | 退出码 0；耗时 14.23s（增量）；产物 `target\debug\OmniNexus.exe`，13,753,856 字节 |
| `cargo run` | `desktop/src-tauri` | 打开窗口，标题「脉络 · 预注册验证流水线（F 桌面壳）」，尺寸按逻辑像素 1280×900 |

窗口宽高写在 `desktop/src-tauri/tauri.conf.json` 的 `width`/`height`（1280/900），按逻辑像素解释。本机为 150% 缩放，屏幕上实际占 1920×1350 物理像素；**判据定为逻辑像素，不改 `tauri.conf.json`**，免得不同缩放的机器各写一套尺寸。

截图 `docs/桌面壳启动截图.png` 为 1942×1406 像素（比窗口物理尺寸多出的部分是窗口边框与阴影），记录了窗口标题、左侧导航与「你想看什么？」页面。

### 启动时会发生什么

- 窗口打开后，界面挂载时会发一次**只读**的 `registry_list`，取「我的判断」里的记录列表：`desktop/ui/src/App.tsx` 的 `load()` → `desktop/ui/src/lib/bridge.ts` 的 `registryList` → `desktop/src-tauri/src/main.rs` 的 `registry_list`。
- 启动阶段不跑抓取、不跑判定，也不写账本。这条只读请求先过 `main.rs` 的 `runtime_roots()`（源码模式取仓库根；安装模式取资源目录 `engine\` 与 `%APPDATA%\com.omninexus.desktop\workspace\`）与 `python_binary()`：`pythonPath`、`MNX_PYTHON` 都不可用时先找随包解释器，再退到系统发现；随包解释器缺失且系统也没有才报「找不到可用的 Python 3 解释器」并列出检查过的位置。
- 解释器发现实现在 `main.rs`：`probe_python()` 真起一次 `-c` 探测，`bundled_python_candidates()` 出随包候选，`path_candidates()` 与 `install_dir_candidates()` 出系统候选，`python_missing_message()` 拼报错文案，`python_binary()` 按序定夺。`desktop/ui/src/lib/bridge.ts` 已无默认路径：`pythonPath` 传 `null` 表示交给壳。
- 写死的解释器绝对路径在壳里已零处（D3-2 完成）。仓库内仍有一处解释器绝对路径是**历史记录**——`phase0/timeline/zh_fresh_20261130_rolling/manifest.json` 的 `sampling_command_actual`，记的是当时跑过的命令，壳不读它、改它也不改变壳的行为，**不归 D3-2**。

### 边界

- 截图与构建日志原文都在 `docs/` 下，已被 `.gitignore` 排除，**不入库**；本节不写具体时刻，产物与截图的修改时间只能按本机文件系统时间（客户端时间）引用，没有独立于本机的时刻记录，不据此宣称任何服务端时刻或「已冻结」。
- 开发时仍可 `cargo run`；安装包已能生成且自带嵌入式 Python 运行时（见下「Windows 安装包（D3-1 实跑）」与「随包运行时等价验证」），未做代码签名；干净机安装与启动验证归 D3-3（押后：等作者回国（2027 年 1 月）拿到独立、无开发环境的 Windows 电脑后再做）。
- 解释器发现只核「文件在、跑得起来、是 Python 3」，不核依赖是否装全；随包运行时已带 `requests 2.34.2` / `pandas 2.3.3` / `numpy 2.3.5`，系统兜底解释器缺依赖时表现为脚本自身报 `ModuleNotFoundError`，桥原样回传 `stderr`，不改写、不替用户装包。发现结果不缓存，每次桥命令都重新走一遍（一条命令多起一次探测进程），换机后无需重启即可生效。
- `npm install` 留下的 `desktop/ui/package-lock.json` 一行改动（补 `"license": "AGPL-3.0-only"`）已随提交 978fa1691e451a78046fad1a6c82dd6cf66d26af 入库并推送。
- 打包相关改动（`desktop/src-tauri/tauri.conf.json`、`desktop/src-tauri/Cargo.toml` 与 `Cargo.lock` 的包名、`desktop/src-tauri/icons/` 的 5 份已跟踪位图、`desktop/README.md`、`desktop/README.en.md`）入库推送；`cargo tauri icon` 额外生成的未入库图标（`64x64.png`、`icon.icns`、`StoreLogo.png`、`Square*Logo.png`、`ios/`、`android/`）留在本机工作区。
- 未改 `chains/*.yaml` 的 `judgement`、`chains/project_budget.json`、`*.record.runs.jsonl`、`.github/workflows/test.yml`。

### Python 解释器发现与随包运行时（D3-2 实跑）

| 命令 | 工作目录 | 结果 |
|---|---|---|
| `python desktop/tools/prepare_runtime.py` | 仓库根 | 退出码 0；下载/校验官方 zip 并装依赖；末尾打印裁剪后的空 PATH 探测结果：`python=3.12.10`、`requests=2.34.2`、`pandas=2.3.3`、`numpy=2.3.5`，并写 `resources/runtime-manifest.json` |
| `cargo test -- --test-threads=1` | `desktop/src-tauri` | 退出码 0；23 条测试全绿（含 1 条 Windows 专用），耗时约 9.32s |
| `npm run build` | `desktop/ui` | 退出码 0；`✓ 36 modules transformed`、`✓ built in 702ms` |

23 条测试里与解释器/安装态相关的有：`desktop_identifier_is_formal_name`（`tauri.conf.json` 的 `identifier` 必须是 `com.omninexus.desktop`）、`probe_rejects_missing_file`、`missing_message_lists_places_and_manual_step`、`falls_back_when_explicit_path_is_missing`、`env_override_is_used`、`install_dir_scan_finds_a_working_python`、`bundled_python_is_preferred_before_system_python`（显式路径不存在时也先落到随包解释器）、`bundled_runtime_used_when_path_and_system_python_hidden`（**等价隐藏系统 Python**：PATH 置空，`LOCALAPPDATA`/`USERPROFILE`/`ProgramFiles`/`ProgramFiles(x86)`/`SystemDrive` 全指向空临时目录，仍发现随包解释器且探测通过）、`resolve_roots_separates_bundled_engine_and_workspace`（安装态引擎根与可写工作区分开，源码模式两处同根，缺引擎报错带检查位置）、`bundled_python_runs_engine_and_registry_from_install_layout`（模拟安装布局下用随包 Python 跑 `timeline.py --list-sources` 与 `registry/cli.py list`，并在 `env_clear()` 无 PATH 子进程里各再跑一遍）。

没做到的一层：没有卸掉本机 Python 去真跑界面，也没有干净 Windows 电脑可双击安装；真机安装与界面点击验证归 D3-3（等价验证见下一节）。

### 随包运行时等价验证（D3-3 的前置验证，D3 仍 ✗）

D3-3（干净机双击安装并点通一次判定）要等作者回国拿到无开发环境的电脑，本机只做等价验证，**不改 `docs/清单-最终产物清单.md` 的 D3 状态**。等价做法：从构建产出的 `target/release/nsis/x64/installer.nsi` 解析全部 `File /a "/oname=..."` 行，把 4381 个文件按安装后的相对路径还原到临时目录 `%TEMP%\mnx-install-sim`（其中 `engine\phase0\timeline\timeline.py`、`engine\phase0\registry\cli.py`、`python\python.exe`、`runtime-manifest.json` 与主程序 `OmniNexus.exe` 均在），清空 PATH、把系统 Python 目录与 `APPDATA`/`LOCALAPPDATA` 全部指向空目录，再用随包解释器把产物与账本写进新标识工作区 `%APPDATA%\com.omninexus.desktop\workspace\`。

环境（单条 PowerShell 会话内）：
`$env:PATH=''`、`$env:APPDATA/$env:LOCALAPPDATA/$env:USERPROFILE/$env:ProgramFiles/${env:ProgramFiles(x86)}` 全部指向 `%TEMP%\mnx-install-sim\empty-user\` 下的空目录（运行前 `roaming_before=0`），不在仓库内。

关键命令与输出（均为本机实跑，退出码 0）：

```text
PATH=[]
APPDATA=C:\Users\24063\AppData\Local\Temp\mnx-install-sim\empty-user\roaming
LOCALAPPDATA=C:\Users\24063\AppData\Local\Temp\mnx-install-sim\empty-user\local
roaming_before=0
& "$sim\python\python.exe" -c "import sys, requests, pandas, numpy; ..."
python=C:\Users\24063\AppData\Local\Temp\mnx-install-sim\python\python.exe ver=3.12.10 requests=2.34.2 pandas=2.3.3 numpy=2.3.5
probe_exit=0

& "$sim\python\python.exe" "$sim\engine\phase0\timeline\timeline.py" --topic "clinical trial" --lang en --start 2026-12-15 --end 2026-12-30 --max-per-source 10 --out-dir "$env:APPDATA\com.omninexus.desktop\workspace\phase0\timeline\out"
[fetch] google_news: 10 条 / 1.83s
[fetch] bing_news: 10 条 / 1.4s
[fetch] clinicaltrials: 10 条 / 1.53s
[fetch] federal_register: 10 条 / 1.51s
[window] 输入剔除窗口外 8 条；边界保留 0 条（仅限无时区时间戳，标 window_edge）
[result] raw=32 events=23 rejects=9 merged=0 reasons={'unparsed_action': 8, 'unparsed_subject': 1}
[status] ok  sources={"google_news": {"fetched": 10, "accepted": 4, "rejected": 6, "elapsed_s": 1.83}, "bing_news": {"fetched": 10, "accepted": 7, "rejected": 3, "elapsed_s": 1.4}, "clinicaltrials": {"fetched": 10, "accepted": 2, "rejected": 0, "elapsed_s": 1.53}, "federal_register": {"fetched": 10, "accepted": 10, "rejected": 0, "elapsed_s": 1.51}}
[write] C:\Users\24063\AppData\Local\Temp\mnx-install-sim\empty-user\roaming\com.omninexus.desktop\workspace\phase0\timeline\out\events.json
timeline_exit=0
judgment_status=ok
events_count=23 rejects_count=9
sources=["google_news","bing_news","clinicaltrials","federal_register"]
event0=Health and Human Services Department | policy | https://www.federalregister.gov/documents/2026/12/15/2026-25439/amendments-to-the-final-rule-regarding-the-list-of-bulk-drug-substances-that-can-be-used-to-compound
```

产物 `events.json`（47,787 B）、`events.md`（12,582 B）、`raw_items.json`（30,767 B）都落在 `%APPDATA%\com.omninexus.desktop\workspace\phase0\timeline\out\`（模拟的空 APPDATA 下只创建新标识目录）。

同一隐藏环境下再跑账本入口（`$sim\engine\phase0\registry\cli.py`）：`list` 退出码 0 输出 `[]`、`chain-check` 退出码 0 输出 `{"ok": true, "count": 0, "problems": [], "head_sha256": null}`；`register` 被拒并退出码 2，原因 `SOURCE_UNREACHABLE`（本机网络到 `fred.stlouisfed.org` 读取超时），账本未落半条——这是外部数据源不可达，不是随包运行时失败；模拟 APPDATA 下未生成旧标识目录（`old_dir_exists=False`）。

边界：本次没有运行 NSIS 安装程序本身（避免在本机改注册表/开始菜单），也没有启动 GUI 点击界面；验证覆盖的是「安装后的文件树 + 隐藏系统 Python 的完整时间线判定 + 账本入口」。真机双击安装、启动窗口与点击判定的验收仍归 D3-3，押后，D3 保持 ✗。

### Windows 安装包（D3-1 实跑）

| 项 | 取值 | 来源 |
|---|---|---|
| tauri-cli | 2.13.1（输出 `tauri-cli 2.13.1`；可执行文件 `%USERPROFILE%\.cargo\bin\cargo-tauri.exe`，没有独立的 `tauri.exe`，入口是 `cargo tauri`） | `cargo tauri --version` |
| NSIS | 3.13 与 `nsis_tauri_utils` 0.6.1，首次 `cargo tauri build` 自动下载到 `%LOCALAPPDATA%\tauri` | 构建日志 `Downloading .../nsis-3.13.zip` |

`tauri-cli` 用机器级安装，不写进本项目的 `package.json`：

```bash
cargo install tauri-cli --version "^2" --locked
```

`--locked` 必带：tauri-cli 2.13.1 的 `Cargo.toml` 只写 `minisign = "0.10"`，不带 `--locked` 时解析到 `minisign 0.10.1`，其 `generate_encrypted_keypair` 多了 `KeyAlgorithm` 参数，tauri-cli 编译报 `E0061` 并以退出码 101 失败；`--locked` 让 cargo 用 tauri-cli 发布包自带 `Cargo.lock` 里的 `minisign 0.10.0`，退出码 0。

构建命令与结果（工作目录均为 `desktop/src-tauri`）：

| 命令 | 结果 |
|---|---|
| `cargo tauri --version` | 退出码 0；输出 `tauri-cli 2.13.1` |
| `cargo tauri icon ../../dashboard/public/brand/OmniNexus-logo.svg --output icons` | 退出码 0；从仓库内品牌矢量源重生成 `icons/`：`32x32.png`（510 B，32×32）、`64x64.png`（883 B）、`128x128.png`（1574 B，128×128）、`128x128@2x.png`（3138 B，256×256）、`icon.png`（7063 B，512×512）、`icon.ico`（7128 B）、`icon.icns`（43331 B）、`StoreLogo.png` 与八张 `Square*Logo.png`、`ios/` 与 `android/` 各套。日志有一条非致命警告 `Warn Failed to load a font face 0 from 'C:\windows\Fonts\mstmc.ttf' cause malformed font.`，退出码仍为 0 |
| `cargo tauri build`（先跑 `python desktop/tools/prepare_runtime.py`） | 退出码 0；主程序 `target\release\OmniNexus.exe` 9,880,576 B，SHA-256 `54B6FC9FDC17EE28E29F7452BF8FF81C8D06B9FA953D6BA196ABCF4FB0B53DFC`；安装包 `target\release\bundle\nsis\OmniNexus_0.1.0_x64-setup.exe` 28,102,572 B（26.80 MiB），SHA-256 `8ECCC1C06783016D690278D4C023A1BAE222C366C13542324364016E453CEC4E`，`ProductName=OmniNexus`、`FileVersion=0.1.0`，文件名与元数据均无中文、无乱码；随包运行时 manifest：Python 3.12.10、requests 2.34.2、pandas 2.3.3、numpy 2.3.5 |

本机实际重跑记录：`cargo tauri build` 仍会偶发以退出码 1 结束，报 `Error failed to bundle project: 目录不是空的。 (os error 145)`（清理 `target\release\nsis\x64` 临时目录时）；本轮首次构建命中一次，重跑退出码 0，产出上列安装包。release 构建若缺 `desktop/src-tauri/resources/python/python.exe` 或 `runtime-manifest.json`，`build.rs` 会直接 panic 中止，避免产出不含运行时的安装包。

`desktop/src-tauri/tauri.conf.json` 的打包相关配置：

- `productName` 与 `mainBinaryName` 均为 `OmniNexus`，`desktop/src-tauri/Cargo.toml` 的包名同为 `OmniNexus`：Tauri 2 用 `productName` 生成安装包文件名（`<productName>_<version>_<arch>-setup.exe`）、安装目录与开始菜单项，主程序名与 cargo 产物统一为 `OmniNexus.exe`；用 ASCII 名避免 NSIS 下非 ASCII 文件名失败或乱码，中文名不进入安装包文件名与元数据。
- 窗口标题 `app.windows[0].title` 仍是「脉络 · 预注册验证流水线（F 桌面壳）」，界面文案未改。
- `identifier` 为 `com.omninexus.desktop`：它是 AppData 目录名（`%APPDATA%\com.omninexus.desktop\`，`layouts\` 与 `workspace\` 都在其下）；不设兼容别名、不双写旧目录。
- `bundle.active` 为 `true`，`targets` 为 `"nsis"`，`bundle.icon` 列出已入库的四份位图：`icons/32x32.png`、`icons/128x128.png`、`icons/128x128@2x.png`、`icons/icon.ico`。
- `bundle.resources` 以映射方式随包：`../../phase0/timeline/timeline.py`、`../../phase0/timeline/rulesets`、`../../phase0/timeline/sources`、`../../phase0/registry/*.py`、`../../omninexus/plugin_state.py` → 安装目录 `engine/phase0/...` 与 `engine/omninexus/...`；`resources/python` → `python/`；`resources/runtime-manifest.json` → `runtime-manifest.json`。引擎源码直接取仓库单一份，不另复制副本。

边界：

- 安装包未做代码签名，也没有自动更新；Windows SmartScreen 可能对未签名安装程序给出提示。
- 只在本机跑通了「产出安装包」与「按安装脚本还原文件树后的隐藏系统 Python 等价判定」；没有运行安装包（未装、未双击），干净 Windows 上的安装、启动与完成一次判定归 D3-3，押后：等作者回国（2027 年 1 月）拿到独立、无开发环境的 Windows 电脑后再做，尚未验证。
- 构建日志另存本机 `%TEMP%\tauri-build-omninexus-id2.log`（不入库、外部不可核）。日志有一条警告 `Failed to add bundler type to the binary: __TAURI_BUNDLE_TYPE variable not found in binary`：当前 `tauri` crate 为 2.12.5、`tauri-cli` 为 2.13.1，该标记只用于更新插件识别；本壳未接更新插件，NSIS 安装包仍正常产出。

## 目录

```
desktop/
├── README.md / README.en.md   本文件
├── requirements-runtime.txt   随包嵌入式 Python 的精确依赖 pin
├── tools/prepare_runtime.py   构建期准备随包运行时（下载校验官方 zip + pip 安装 + manifest）
├── src-tauri/                 Rust 壳：spawn Python、逐行转发进度、回传 exitCode/stdout/stderr/data
│   └── resources/             构建期生成（gitignore）：python/ 运行时与 runtime-manifest.json
├── ui/                        React + Vite + Tailwind 前端
│   ├── src/components/        与设计系统对齐的基础组件
│   ├── src/pages/             两个页面：看什么 / 我的判断
│   ├── src/lib/               bridge（进程桥）、status-map（唯一判定点）、records（记录分组）
│   └── src/i18n/              界面文案表（当前只有中文）与术语对照表
└── tools/build_dev_data.py    生成本地回放用的 dev-data（不入库）
```

## 与仓库其他部分的关系

这个桌面壳只是把根目录 `phase0/` 的流水线搬到界面上，不新增判定口径、不复制状态词表。项目要做什么、不做什么，见[仓库根 README](../README.md)。
