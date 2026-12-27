# 脉络 · 桌面壳（F 片）

中文 | [English](README.en.md)

> 这是一个**本机**运行的桌面壳：把仓库里已有的命令行流水线（`phase0/timeline/`、`phase0/registry/`）搬到界面上，
> 让你能输入一个话题、跑一次抓取、把判断登记下来、到期再核对。
> 壳只负责搬运参数与结果，**不做任何状态判定**——判定在 `desktop/ui/src/lib/status-map.ts` 一处完成。

## 先看这一条：它依赖你本机的东西

跑之前必须自备两样，装完就跑不起来不是 bug：

| 依赖 | 说明 |
|---|---|
| **本机 Python 3** | 壳不打包解释器；它直接调用一个已装好的 Python，并需要 `requests`（`pip install requests`，或按仓库根 `requirements.txt` 安装） |
| **WebView2（Windows）** | Tauri 的前端运行时。Windows 10/11 一般自带；没有需自行安装 |

另外两个现实约束，先写清楚：

- **Python 解释器自动发现**：壳不写死任何绝对路径。顺序是「调用时传入 `pythonPath` → 环境变量 `MNX_PYTHON` → `PATH` 里的 `python.exe` → 常见安装目录（`%LOCALAPPDATA%\Programs\Python\Python3*`、`Program Files`、`Program Files (x86)`、系统盘根目录、Conda、`py` 启动器）」。每个候选都真起一次 `python -c` 探测，只认 Python 3；**不检查 `requests` 是否装好**。全找不到时报错会逐条列出检查过的位置，并给出两种手动指路方式。
- **仓库根靠猜**：壳优先读环境变量 `MNX_REPO_ROOT`，否则从当前目录向上找 `phase0/timeline/timeline.py`。移动了这个目录结构就需要显式设置该变量。

## 现在能做什么

- 输入一个**话题**，或一家**公司 / 一只代号**，选时间范围、消息源、每源上限，跑一次抓取与抽取。
- 结果按档展示：正常完成 / 真无数据 / 实体零命中 / 判不了 / 部分覆盖 / 失败 / 状态未知。**这七档不合并**，因为「没抓到」和「抓到了但认不出」是两件事。
- 每条线索都带来源地址，点一下交给系统默认浏览器打开原文；打不开会如实报错，不假装成功。
- 把一句话判断连同判据一起登记进「我的记录」，到期项可以一键核对。判据在登记时冻结，被拒不会留下半条。
- 顶栏可切换界面时区（默认取系统时区）：只影响布局「最后保存」这类新建时间戳的显示与写入；已存布局按自带偏移原样读取，不改写。

## 现在不能做什么（别指望）

- **抽取引擎仍是英文口径，中文话题搜不到可用结果。** 具体是：动作词表 `rules_v2` 全英文；「不是事件」的规则只匹配英文开头；Google 新闻源写死 `hl=en-US&gl=US&ceid=US:en`；另外两个源（临床试验登记、美国联邦公报）本身就是英文库。用中文话题去搜，多数结果是**认不出来**，不是「没有事件」。
- **界面只有中文。** 文案已集中到 `desktop/ui/src/i18n/`，为将来加英文留了位，但英文词表**还没做**。
- **没有签名与自动更新。** NSIS 安装包已能由 `cargo tauri build` 生成（D3-1，见下「Windows 安装包（D3-1 实跑）」），但未做代码签名、没有自动更新；干净机安装与启动验证归 D3-3，尚未做。
- **不是后台服务。** 关机期间不核验；到期项在打开时补核一次。
- **只在 Windows 上实际跑过。** Tauri 本身跨平台，但窗口配置与「隐藏子进程控制台」都按 Windows 写的，其他系统未验证。

## 怎么跑起来

前置：Node.js（Vite 8 要求 `^20.19.0 || >=22.12.0`）、Rust 工具链、上面那两个依赖。

```bash
# 1. 先构建前端（产物会被 cargo 打进二进制，改前端后必须重跑这一步）
cd desktop/ui
npm install
npm run build

# 2. 再构建并启动桌面壳
cd ../src-tauri
cargo run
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
| `npm run build` | `desktop/ui` | 退出码 0；`✓ 26 modules transformed`；`✓ built in 454ms`；产物在 `desktop/ui/dist/`：`index.html` 412 B、`index-*.css` 65770 B、`index-*.js` 280855 B |
| `cargo build` | `desktop/src-tauri` | 退出码 0；耗时 28.53s（增量）；产物 `target\debug\OmniNexus.exe`，13,579,264 字节 |
| `cargo run` | `desktop/src-tauri` | 打开窗口，标题「脉络 · 预注册验证流水线（F 桌面壳）」，尺寸按逻辑像素 1280×900 |

窗口宽高写在 `desktop/src-tauri/tauri.conf.json` 的 `width`/`height`（1280/900），按逻辑像素解释。本机为 150% 缩放，屏幕上实际占 1920×1350 物理像素；**判据定为逻辑像素，不改 `tauri.conf.json`**，免得不同缩放的机器各写一套尺寸。

截图 `docs/桌面壳启动截图.png` 为 1942×1406 像素（比窗口物理尺寸多出的部分是窗口边框与阴影），记录了窗口标题、左侧导航与「你想看什么？」页面。

### 启动时会发生什么

- 窗口打开后，界面挂载时会发一次**只读**的 `registry_list`，取「我的判断」里的记录列表：`desktop/ui/src/App.tsx` 的 `load()`（L101–L115，挂载副作用在 L117–L119）→ `desktop/ui/src/lib/bridge.ts` 的 `registryList`（L301–L309）→ `desktop/src-tauri/src/main.rs` 的 `registry_list`（L766–L782）。
- 启动阶段不跑抓取、不跑判定，也不写账本。这条只读请求会先过 `main.rs` 的 `python_binary()`（L368–L407）：显式传入与 `MNX_PYTHON` 都不可用时按发现规则自动找解释器，一个都找不到才报「找不到可用的 Python 3 解释器」并列出检查过的位置；本机实测能自动找到 Python 3.12.10，所以打开界面不会被这一步挡住。
- 解释器发现实现在 `main.rs` L189–L407：`probe_python()`（L205–L231）真起一次 `-c` 探测，`path_candidates()`（L234–L248）与 `install_dir_candidates()`（L259–L346）出候选，`python_missing_message()`（L352–L366）拼报错文案，`python_binary()`（L368–L407）按序定夺。`desktop/ui/src/lib/bridge.ts` 已无默认路径：`pythonPath` 传 `null` 表示交给壳。
- 写死的解释器绝对路径在壳里已零处（D3-2 完成）。仓库内仍有一处解释器绝对路径是**历史记录**——`phase0/timeline/zh_fresh_20261130_rolling/manifest.json` L112 的 `sampling_command_actual`，记的是当时跑过的命令，壳不读它、改它也不改变壳的行为，**不归 D3-2**。

### 边界

- 截图与构建日志原文都在 `docs/` 下，已被 `.gitignore` 排除，**不入库**；本节不写具体时刻，产物与截图的修改时间只能按本机文件系统时间（客户端时间）引用，没有独立于本机的时刻记录，不据此宣称任何服务端时刻或「已冻结」。
- 开发时仍可 `cargo run`；安装包已能生成（D3-1，见下「Windows 安装包（D3-1 实跑）」），未做代码签名，干净机安装与启动验证归 D3-3（押后：等作者回国（2027 年 1 月）拿到独立、无开发环境的 Windows 电脑后再做）。
- 解释器发现只核「文件在、跑得起来、是 Python 3」，不核 `requests` 是否装好；缺依赖时表现为脚本自身报 `ModuleNotFoundError`，桥原样回传 `stderr`，不改写、不替用户装包。发现结果不缓存，每次桥命令都重新走一遍（一条命令多起一次探测进程），换机后无需重启即可生效。
- `npm install` 留下的 `desktop/ui/package-lock.json` 一行改动（补 `"license": "AGPL-3.0-only"`）已随提交 978fa1691e451a78046fad1a6c82dd6cf66d26af 入库并推送。
- 打包相关改动（`desktop/src-tauri/tauri.conf.json`、`desktop/src-tauri/Cargo.toml` 与 `Cargo.lock` 的包名、`desktop/src-tauri/icons/` 的 5 份已跟踪位图、`desktop/README.md`、`desktop/README.en.md`）入库推送；`cargo tauri icon` 额外生成的未入库图标（`64x64.png`、`icon.icns`、`StoreLogo.png`、`Square*Logo.png`、`ios/`、`android/`）留在本机工作区。
- 未改 `chains/*.yaml` 的 `judgement`、`chains/project_budget.json`、`*.record.runs.jsonl`、`.github/workflows/test.yml`。

### Python 解释器发现（D3-2 实跑）

| 命令 | 工作目录 | 结果 |
|---|---|---|
| `cargo test` | `desktop/src-tauri` | 退出码 0；5 条测试全绿（含 1 条 Windows 专用） |
| `cargo test -- --nocapture --test-threads=1` | `desktop/src-tauri` | 退出码 0；打印出常见安装目录里探测通过的 4 个解释器 |
| `npm run build` | `desktop/ui` | 退出码 0；`✓ 29 modules transformed`、`✓ built in 699ms` |

五条测试各管一件事：`probe_rejects_missing_file`（不存在的路径判「文件不存在」）、`missing_message_lists_places_and_manual_step`（报错逐条列位置并给出 `MNX_PYTHON` 与 `pythonPath` 两种指路）、`falls_back_when_explicit_path_is_missing`（**换机场景**：显式路径不存在时仍发现到可用解释器并探测通过）、`env_override_is_used`（`MNX_PYTHON` 指向的解释器被直接采用）、`install_dir_scan_finds_a_working_python`（PATH 里没有解释器时，常见安装目录兜住；本机列出 `Python314`、`Python313`、`Python312` 与 `Launcher\py.exe` 四个可用解释器）。

没做到的一层：没有卸掉本机 Python 去真跑界面，「换机」是用不存在的显式路径模拟的；真机安装与启动验证归 D3-3。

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
| `cargo tauri build` | 退出码 0；主程序 `target\release\OmniNexus.exe` 9,737,216 B，SHA-256 `ADFDDEA4EEBBAE7C5EE2C070B9765FB5D0002E9F1A4CBC75BF208B2FFC0242AA`；安装包 `target\release\bundle\nsis\OmniNexus_0.1.0_x64-setup.exe` 2,156,332 B，SHA-256 `17BDD1289C07A4A2EF98F73ABAC7D564417413E5D79D211FFD00A0C4756839F0`，`ProductName=OmniNexus`、`FileVersion=0.1.0`，文件名与元数据均无中文、无乱码 |

本机实际重跑记录：`cargo tauri build` 有两次以退出码 1 结束，报 `Error failed to bundle project: 目录不是空的。 (os error 145)`，发生在清理 `target\release\nsis\x64` 临时目录时；随后重跑退出码 0，产出上列安装包。

`desktop/src-tauri/tauri.conf.json` 的打包相关配置：

- `productName` 与 `mainBinaryName` 均为 `OmniNexus`，`desktop/src-tauri/Cargo.toml` 的包名同为 `OmniNexus`：Tauri 2 用 `productName` 生成安装包文件名（`<productName>_<version>_<arch>-setup.exe`）、安装目录与开始菜单项，主程序名与 cargo 产物统一为 `OmniNexus.exe`；用 ASCII 名避免 NSIS 下非 ASCII 文件名失败或乱码，中文名不进入安装包文件名与元数据。
- 窗口标题 `app.windows[0].title` 仍是「脉络 · 预注册验证流水线（F 桌面壳）」，界面文案未改。
- `identifier` 保持 `com.omninexus.mnx-shell` 不动：它是 AppData 目录名（`%APPDATA%\com.omninexus.mnx-shell\`），改了会让已有布局数据丢失。
- `bundle.active` 为 `true`，`targets` 为 `"nsis"`，`bundle.icon` 列出已入库的四份位图：`icons/32x32.png`、`icons/128x128.png`、`icons/128x128@2x.png`、`icons/icon.ico`。

边界：

- 安装包未做代码签名，也没有自动更新；Windows SmartScreen 可能对未签名安装程序给出提示。
- 只在本机跑通了「产出安装包」；没有运行安装包（未装、未双击），干净 Windows 上的安装、启动与完成一次判定归 D3-3，押后：等作者回国（2027 年 1 月）拿到独立、无开发环境的 Windows 电脑后再做，尚未验证。
- 构建日志另存本机 `%TEMP%\tauri-build-omninexus-final2.log`（不入库、外部不可核）。日志有一条警告 `Failed to add bundler type to the binary: __TAURI_BUNDLE_TYPE variable not found in binary`：当前 `tauri` crate 为 2.12.5、`tauri-cli` 为 2.13.1，该标记只用于更新插件识别；本壳未接更新插件，NSIS 安装包仍正常产出。

## 目录

```
desktop/
├── README.md / README.en.md   本文件
├── src-tauri/                 Rust 壳：spawn Python、逐行转发进度、回传 exitCode/stdout/stderr/data
├── ui/                        React + Vite + Tailwind 前端
│   ├── src/components/        与设计系统对齐的基础组件
│   ├── src/pages/             两个页面：看什么 / 我的判断
│   ├── src/lib/               bridge（进程桥）、status-map（唯一判定点）、records（记录分组）
│   └── src/i18n/              界面文案表（当前只有中文）与术语对照表
└── tools/build_dev_data.py    生成本地回放用的 dev-data（不入库）
```

## 与仓库其他部分的关系

这个桌面壳只是把根目录 `phase0/` 的流水线搬到界面上，不新增判定口径、不复制状态词表。项目要做什么、不做什么，见[仓库根 README](../README.md)。
