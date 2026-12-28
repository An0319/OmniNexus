//! 桌面壳 F · 进程桥（骨架；本机尚未安装 Rust，未经编译验证）。
//!
//! 契约来源：`desktop/ui/src/lib/bridge.ts`（`mnx-shell-bridge/v1`）。
//!
//! 三条硬约束：
//! 1. 桥只搬运。`exitCode` / `stdout` / `stderr` / 产物路径原样回传，不做「友好化」；
//!    `status`、`verdict`、`reason_code` 的判定只允许发生在 `ui/src/lib/status-map.ts`。
//! 2. `failed` 时照样回传产物路径，界面自己决定拦不拦；桥不吞产物、不下结论。
//! 3. `--at` 必须由壳显式传入；本文件不读系统时钟、不给默认时刻。

use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;

use serde::{Deserialize, Serialize};
use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager};

/// 显式指路用的环境变量名：换机或装到非常规位置时用它，优先于自动发现。
const PYTHON_ENV: &str = "MNX_PYTHON";
/// 解释器文件名（Windows 是 `python.exe`；其他平台未验证，只按常见名找）。
#[cfg(windows)]
const PYTHON_EXE: &str = "python.exe";
#[cfg(not(windows))]
const PYTHON_EXE: &str = "python3";
/// 进度事件名，与 `bridge.js` 的 `onTimelineProgress` 对齐。
const PROGRESS_EVENT: &str = "timeline-progress";
/// 隐藏子进程控制台窗口（Windows）。
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// 统一返回形状：字段名与 `bridge.js` 的 `normalize()` 对齐。
#[derive(Debug, Serialize, Clone)]
struct Outcome {
    #[serde(rename = "exitCode")]
    exit_code: Option<i32>,
    stdout: String,
    stderr: String,
    data: Option<Value>,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct TimelineRequest {
    mode: String,
    topic: Option<String>,
    entity: Option<String>,
    start: String,
    end: String,
    sources: Option<Vec<String>>,
    max_per_source: Option<u32>,
    out_dir: Option<String>,
    python_path: Option<String>,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct RegisterRequest {
    payload: Value,
    at: String,
    ledger: String,
    python_path: Option<String>,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct VerifyRequest {
    at: String,
    id: Option<String>,
    ledger: String,
    python_path: Option<String>,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct LedgerRequest {
    ledger: String,
    python_path: Option<String>,
}

/// 布局读写：名字由前端拼成 `<surface>__<layout_id>`，这里只当文件名用。
#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct LayoutReadRequest {
    name: String,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct LayoutWriteRequest {
    name: String,
    content: String,
}

/* ── 校验 ──────────────────────────────────────────────────────── */

fn is_iso_date(text: &str) -> bool {
    let bytes = text.as_bytes();
    if bytes.len() != 10 {
        return false;
    }
    bytes.iter().enumerate().all(|(i, b)| {
        if i == 4 || i == 7 {
            *b == b'-'
        } else {
            b.is_ascii_digit()
        }
    })
}

/// 形如 `YYYY-MM-DD` 且是真实存在的日历日（挡住 2026-02-31 这类日期）。
fn is_valid_iso_date(text: &str) -> bool {
    if !is_iso_date(text) {
        return false;
    }
    let Ok(year) = text[0..4].parse::<u32>() else {
        return false;
    };
    let Ok(month) = text[5..7].parse::<u32>() else {
        return false;
    };
    let Ok(day) = text[8..10].parse::<u32>() else {
        return false;
    };
    if !(1..=12).contains(&month) || day == 0 {
        return false;
    }
    let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
    let max_day = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if leap {
                29
            } else {
                28
            }
        }
        _ => 0,
    };
    day <= max_day
}

/// `YYYY-MM-DDTHH:MM:SS(.fff)?Z`；与 `bridge.ts` 的 ISO_AT 同一口径。
fn is_iso_at(text: &str) -> bool {
    let Some(core) = text.strip_suffix('Z') else {
        return false;
    };
    let Some((date, rest)) = core.split_once('T') else {
        return false;
    };
    if !is_iso_date(date) {
        return false;
    }
    let mut parts = rest.splitn(2, '.');
    let hms = parts.next().unwrap_or("");
    let frac = parts.next();
    let cells: Vec<&str> = hms.split(':').collect();
    if cells.len() != 3 {
        return false;
    }
    if !cells
        .iter()
        .all(|c| c.len() == 2 && c.bytes().all(|b| b.is_ascii_digit()))
    {
        return false;
    }
    if let Some(f) = frac {
        if f.is_empty() || !f.bytes().all(|b| b.is_ascii_digit()) {
            return false;
        }
    }
    true
}

fn require_non_empty(value: &str, field: &str) -> Result<(), String> {
    if value.trim().is_empty() {
        return Err(format!("{field} 不能为空"));
    }
    Ok(())
}

/* ── 路径 / 进程 ───────────────────────────────────────────────── */

/// 仓库根：优先 `MNX_REPO_ROOT`，否则从当前目录向上找 `phase0/timeline/timeline.py`。
fn repo_root() -> Result<PathBuf, String> {
    if let Ok(raw) = std::env::var("MNX_REPO_ROOT") {
        if !raw.trim().is_empty() {
            return Ok(PathBuf::from(raw));
        }
    }
    let mut dir = std::env::current_dir().map_err(|e| format!("取当前目录失败：{e}"))?;
    loop {
        if dir
            .join("phase0")
            .join("timeline")
            .join("timeline.py")
            .is_file()
        {
            return Ok(dir);
        }
        match dir.parent() {
            Some(parent) => dir = parent.to_path_buf(),
            None => break,
        }
    }
    Err("找不到仓库根（缺 phase0/timeline/timeline.py）；可用 MNX_REPO_ROOT 显式指定".into())
}

/// 相对路径一律按仓库根解析；绝对路径原样使用。
fn resolve_path(raw: &str) -> Result<PathBuf, String> {
    let path = PathBuf::from(raw.trim());
    if path.is_absolute() {
        Ok(path)
    } else {
        Ok(repo_root()?.join(path))
    }
}

/* ── 解释器发现（D3-2）─────────────────────────────────────────────
 *
 * 不写死任何本机绝对路径。顺序：调用方传入 → `MNX_PYTHON` → 自动发现。
 * 显式路径不存在不直接报死，继续往下找——换机时最可能发生的就是「旧路径不在」。
 * 自动发现只认跑得起来的 Python 3：每个候选真起一次 `-c` 探测，
 * 免得把坏掉的安装、Python 2 或别的东西当成解释器。
 * 全部失败时报错必须说清「找过哪些地方」与「怎么手动指定」。
 */

/// 一个候选解释器：`source` 写进报错文案，`path` 用于探测。
struct PythonCandidate {
    source: String,
    path: PathBuf,
}

/// 版本探测：真起一次，只认 Python 3；Windows 下隐藏子进程窗口。
fn probe_python(path: &Path) -> Result<(), String> {
    if !path.is_file() {
        return Err("文件不存在".into());
    }
    let mut cmd = Command::new(path);
    cmd.arg("-c")
        .arg("import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    match cmd.status() {
        Ok(status) if status.success() => Ok(()),
        Ok(status) => {
            let code = status
                .code()
                .map(|c| c.to_string())
                .unwrap_or_else(|| "无（被信号终止）".to_string());
            Err(format!("探测未通过（退出码 {code}），不是可用的 Python 3"))
        }
        Err(err) => Err(format!("无法启动（{err}）")),
    }
}

/// PATH 里的解释器，按 PATH 顺序。
fn path_candidates() -> Vec<PythonCandidate> {
    let mut out = Vec::new();
    if let Some(raw) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&raw) {
            let exe = dir.join(PYTHON_EXE);
            if exe.is_file() {
                out.push(PythonCandidate {
                    source: format!("PATH 中的 {PYTHON_EXE}"),
                    path: exe,
                });
            }
        }
    }
    out
}

#[cfg(windows)]
fn env_dir(name: &str) -> Option<PathBuf> {
    std::env::var_os(name)
        .map(PathBuf::from)
        .filter(|p| !p.as_os_str().is_empty())
}

/// 常见安装落点。刻意不含 `%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe`：
/// 那是应用商店别名，不是真解释器，起它可能弹出商店窗口。
#[cfg(windows)]
fn install_dir_candidates() -> Vec<PythonCandidate> {
    let mut out: Vec<PythonCandidate> = Vec::new();

    // python.org 安装器：<root>\Python3xx\python.exe；同根下版本号大的先试。
    let mut roots: Vec<(&str, PathBuf)> = Vec::new();
    if let Some(base) = env_dir("LOCALAPPDATA") {
        roots.push((
            "LOCALAPPDATA\\Programs\\Python",
            base.join("Programs").join("Python"),
        ));
    }
    if let Some(base) = env_dir("ProgramFiles") {
        roots.push(("ProgramFiles", base));
    }
    if let Some(base) = env_dir("ProgramFiles(x86)") {
        roots.push(("ProgramFiles(x86)", base));
    }
    if let Some(base) = env_dir("SystemDrive") {
        roots.push(("SystemDrive 根目录", base));
    }
    for (label, root) in roots {
        let Ok(entries) = std::fs::read_dir(&root) else {
            continue;
        };
        let mut hits: Vec<(u32, PathBuf)> = Vec::new();
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            let Some(minor) = name
                .strip_prefix("Python3")
                .and_then(|v| v.parse::<u32>().ok())
            else {
                continue;
            };
            let exe = entry.path().join(PYTHON_EXE);
            if exe.is_file() {
                hits.push((minor, exe));
            }
        }
        hits.sort_by(|a, b| b.0.cmp(&a.0));
        for (_, path) in hits {
            out.push(PythonCandidate {
                source: format!("{label}\\Python3*\\{PYTHON_EXE}"),
                path,
            });
        }
    }

    // Conda 系。
    if let Some(home) = env_dir("USERPROFILE") {
        for dir in ["miniconda3", "anaconda3", "miniforge3"] {
            let exe = home.join(dir).join(PYTHON_EXE);
            if exe.is_file() {
                out.push(PythonCandidate {
                    source: format!("{dir}\\{PYTHON_EXE}"),
                    path: exe,
                });
            }
        }
    }

    // py 启动器：老安装器只装它、不写 PATH。
    if let Some(base) = env_dir("LOCALAPPDATA") {
        let exe = base
            .join("Programs")
            .join("Python")
            .join("Launcher")
            .join("py.exe");
        if exe.is_file() {
            out.push(PythonCandidate {
                source: "LOCALAPPDATA\\Programs\\Python\\Launcher\\py.exe".into(),
                path: exe,
            });
        }
    }
    if let Some(base) = env_dir("SystemRoot") {
        let exe = base.join("py.exe");
        if exe.is_file() {
            out.push(PythonCandidate {
                source: "SystemRoot\\py.exe".into(),
                path: exe,
            });
        }
    }

    out
}

#[cfg(not(windows))]
fn install_dir_candidates() -> Vec<PythonCandidate> {
    Vec::new()
}

fn python_missing_message(tried: &[String]) -> String {
    let mut text = String::from("找不到可用的 Python 3 解释器。已检查：\n");
    for line in tried {
        text.push_str("· ");
        text.push_str(line);
        text.push('\n');
    }
    text.push_str(&format!(
        "手动指定（任选其一）：\n\
         1) 设环境变量 {PYTHON_ENV}=<python.exe 的绝对路径>，然后重启本程序；\n\
         2) 调用时在请求里带 pythonPath（绝对路径）。\n\
         装好 Python 3 并 `pip install requests` 后重试即可，无需改配置（发现结果不缓存）。"
    ));
    text
}

fn python_binary(requested: Option<String>) -> Result<String, String> {
    let mut tried: Vec<String> = Vec::new();

    // 1) 调用方传入；2) 环境变量。任一失败都不报死，继续走自动发现。
    let explicit: Vec<(&str, String)> = vec![
        ("调用方指定", requested.unwrap_or_default()),
        (PYTHON_ENV, std::env::var(PYTHON_ENV).unwrap_or_default()),
    ]
    .into_iter()
    .filter(|(_, raw)| !raw.trim().is_empty())
    .map(|(label, raw)| (label, raw.trim().to_string()))
    .collect();
    if explicit.is_empty() {
        tried.push(format!("调用方指定：无；环境变量 {PYTHON_ENV}：未设置"));
    }
    for (label, raw) in &explicit {
        match probe_python(Path::new(raw)) {
            Ok(()) => return Ok(raw.clone()),
            Err(why) => tried.push(format!("{label} {raw}：{why}")),
        }
    }

    // 3) 自动发现。
    let candidates: Vec<PythonCandidate> = path_candidates()
        .into_iter()
        .chain(install_dir_candidates())
        .collect();
    for candidate in candidates {
        match probe_python(&candidate.path) {
            Ok(()) => return Ok(candidate.path.to_string_lossy().to_string()),
            Err(why) => tried.push(format!(
                "{}（{}）：{why}",
                candidate.path.display(),
                candidate.source
            )),
        }
    }

    Err(python_missing_message(&tried))
}

fn base_command(python: &str) -> Command {
    let mut cmd = Command::new(python);
    // 子进程输出按 UTF-8 解释；这是传输层设置，不改写任何内容。
    cmd.env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONUTF8", "1");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

fn join_lines(lines: &[String]) -> String {
    lines.join("\n")
}

/// 一次性执行的命令（注册 / 核验 / 列表 / 链校验 / 对账）。
/// script 是相对仓库根的脚本路径，必须作为第一个参数传给 Python。
fn run_once(python: &str, root: &Path, script: &str, args: &[String]) -> Result<Outcome, String> {
    let script_path = root.join(script);
    if !script_path.is_file() {
        return Err(format!("脚本不存在：{}", script_path.to_string_lossy()));
    }
    let output = base_command(python)
        .arg(&script_path)
        .args(args)
        .current_dir(root)
        .output()
        .map_err(|e| format!("启动 Python 失败：{e}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout).to_string();
    let stderr = String::from_utf8_lossy(&output.stderr).to_string();
    // stdout 若是合法 JSON，原样解析进 data；字段不改写、状态不重算。
    let data = serde_json::from_str::<Value>(stdout.trim()).ok();
    Ok(Outcome {
        exit_code: output.status.code(),
        stdout,
        stderr,
        data,
    })
}

/* ── 布局落盘（D2-3）：本机应用数据目录，不进仓库 ──────────────────
 *
 * 布局是个人配置，不进 git 跟踪的目录；写到 Tauri 的 app_data_dir().join("layouts")。
 * 目录不可写时本文件不回退——回退由前端做（退到 localStorage），这里只如实报 writable。
 */

/// 文件名挡住路径分隔符、通配符与 `..`；中文等非 ASCII 允许（surface 是自由字符串）。
fn is_layout_name_ok(name: &str) -> bool {
    let trimmed = name.trim();
    if trimmed.is_empty() || trimmed.len() > 200 {
        return false;
    }
    if trimmed.starts_with('.') || trimmed.contains("..") {
        return false;
    }
    !trimmed.chars().any(|c| {
        c.is_control() || matches!(c, '/' | '\\' | ':' | '*' | '?' | '"' | '<' | '>' | '|')
    })
}

fn layout_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let base = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("取应用数据目录失败：{e}"))?;
    let dir = base.join("layouts");
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("建布局目录失败（{}）：{e}", dir.display()))?;
    Ok(dir)
}

/// 真写一次再删：目录能建出来不等于可写（只读盘、组策略都可能让 create_dir_all 也返回成功）。
fn probe_writable(dir: &Path) -> bool {
    let probe = dir.join(".mnx-write-probe");
    match std::fs::write(&probe, b"mnx") {
        Ok(()) => {
            let _ = std::fs::remove_file(&probe);
            true
        }
        Err(_) => false,
    }
}

#[tauri::command]
fn layout_read(app: AppHandle, request: LayoutReadRequest) -> Result<Outcome, String> {
    let name = request.name.trim();
    if !is_layout_name_ok(name) {
        return Err(format!("布局名不合法：{name:?}"));
    }
    let dir = layout_dir(&app)?;
    let path = dir.join(format!("{name}.json"));
    let content = match std::fs::read_to_string(&path) {
        Ok(text) => Some(text),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => None,
        Err(err) => return Err(format!("读布局失败（{}）：{err}", path.display())),
    };
    let writable = probe_writable(&dir);
    Ok(Outcome {
        exit_code: Some(0),
        stdout: path.to_string_lossy().to_string(),
        stderr: String::new(),
        data: Some(serde_json::json!({
            "path": path.to_string_lossy(),
            "writable": writable,
            "content": content,
        })),
    })
}

#[tauri::command]
fn layout_write(app: AppHandle, request: LayoutWriteRequest) -> Result<Outcome, String> {
    let name = request.name.trim();
    if !is_layout_name_ok(name) {
        return Err(format!("布局名不合法：{name:?}"));
    }
    let dir = layout_dir(&app)?;
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, request.content.as_bytes())
        .map_err(|e| format!("写布局失败（{}）：{e}", path.display()))?;
    Ok(Outcome {
        exit_code: Some(0),
        stdout: path.to_string_lossy().to_string(),
        stderr: String::new(),
        data: Some(serde_json::json!({
            "path": path.to_string_lossy(),
            "bytes": request.content.len(),
        })),
    })
}

/* ── 时间线 ────────────────────────────────────────────────────── */

fn run_timeline_blocking(app: AppHandle, request: TimelineRequest) -> Result<Outcome, String> {
    let mode = request.mode.trim();
    if mode != "topic" && mode != "entity" {
        return Err(format!("mode 只能是 topic 或 entity，收到 {mode:?}"));
    }
    let query = if mode == "entity" {
        request.entity.clone().unwrap_or_default()
    } else {
        request.topic.clone().unwrap_or_default()
    };
    let query = query.trim().to_string();
    require_non_empty(&query, if mode == "entity" { "实体词" } else { "主题词" })?;

    let start = request.start.trim().to_string();
    let end = request.end.trim().to_string();
    if !is_valid_iso_date(&start) || !is_valid_iso_date(&end) {
        return Err("start / end 必须是真实存在的 YYYY-MM-DD 日期".into());
    }
    if start > end {
        return Err("start 不能晚于 end".into());
    }

    let max_per_source = request.max_per_source.unwrap_or(60);
    if !(1..=200).contains(&max_per_source) {
        return Err("maxPerSource 必须在 1–200".into());
    }

    let out_dir_raw = request
        .out_dir
        .clone()
        .unwrap_or_else(|| "phase0/timeline/out".to_string());
    require_non_empty(&out_dir_raw, "输出目录")?;
    let out_dir = resolve_path(&out_dir_raw)?;
    let root = repo_root()?;
    let script_path = root.join("phase0/timeline/timeline.py");
    if !script_path.is_file() {
        return Err(format!("脚本不存在：{}", script_path.to_string_lossy()));
    }
    let python = python_binary(request.python_path.clone())?;

    let mut args: Vec<String> = Vec::new();
    args.push(if mode == "entity" { "--entity" } else { "--topic" }.to_string());
    args.push(query);
    args.push("--start".into());
    args.push(start);
    args.push("--end".into());
    args.push(end);
    if let Some(sources) = request.sources.as_ref() {
        let names: Vec<&str> = sources
            .iter()
            .map(|name| name.trim())
            .filter(|name| !name.is_empty())
            .collect();
        if names.is_empty() {
            return Err("至少选择一个消息源".into());
        }
        args.push("--sources".into());
        args.push(names.join(","));
    }
    args.push("--max-per-source".into());
    args.push(max_per_source.to_string());
    args.push("--out-dir".into());
    args.push(out_dir.to_string_lossy().to_string());

    // 记录运行前 events.json 的修改时间：失败退出时若文件没被重写，
    // 说明它是上一次运行留下的旧产物，不能当成这次的结果回传。
    let events_json = out_dir.join("events.json");
    let events_md = out_dir.join("events.md");
    let raw_items_json = out_dir.join("raw_items.json");
    let events_before = std::fs::metadata(&events_json)
        .and_then(|meta| meta.modified())
        .ok();

    let mut child = base_command(&python)
        // `-u`：不让 Python 把 stdout 攒到进程结束，否则逐行进度要等抓完才出现。
        .arg("-u")
        .arg(&script_path)
        .args(&args)
        .current_dir(&root)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("启动 timeline.py 失败：{e}"))?;

    let stdout_pipe = child.stdout.take();
    let stderr_pipe = child.stderr.take();
    let out_lines: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
    let err_lines: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));

    // 逐行转发 stdout：长任务（几百条 × 1.2–1.8 秒）要能看到在跑，而不是像卡死。
    // 用 read_until + from_utf8_lossy：遇到非 UTF-8 字节也不静默截断后续输出。
    let stdout_thread = {
        let app = app.clone();
        let buffer = Arc::clone(&out_lines);
        thread::spawn(move || {
            if let Some(pipe) = stdout_pipe {
                let mut reader = BufReader::new(pipe);
                let mut seq: u64 = 0;
                let mut raw: Vec<u8> = Vec::new();
                loop {
                    raw.clear();
                    match reader.read_until(b'\n', &mut raw) {
                        Ok(0) | Err(_) => break,
                        Ok(_) => {
                            while matches!(raw.last(), Some(b'\n' | b'\r')) {
                                raw.pop();
                            }
                            let line = String::from_utf8_lossy(&raw).to_string();
                            seq += 1;
                            let _ = app.emit(
                                PROGRESS_EVENT,
                                serde_json::json!({ "kind": "line", "seq": seq, "line": line }),
                            );
                            if let Ok(mut guard) = buffer.lock() {
                                guard.push(line);
                            }
                        }
                    }
                }
            }
        })
    };

    let stderr_thread = {
        let buffer = Arc::clone(&err_lines);
        thread::spawn(move || {
            if let Some(pipe) = stderr_pipe {
                let mut reader = BufReader::new(pipe);
                let mut raw: Vec<u8> = Vec::new();
                loop {
                    raw.clear();
                    match reader.read_until(b'\n', &mut raw) {
                        Ok(0) | Err(_) => break,
                        Ok(_) => {
                            while matches!(raw.last(), Some(b'\n' | b'\r')) {
                                raw.pop();
                            }
                            let line = String::from_utf8_lossy(&raw).to_string();
                            if let Ok(mut guard) = buffer.lock() {
                                guard.push(line);
                            }
                        }
                    }
                }
            }
        })
    };

    let status = child
        .wait()
        .map_err(|e| format!("等待 timeline.py 结束失败：{e}"))?;
    let _ = stdout_thread.join();
    let _ = stderr_thread.join();

    let exit_code = status.code();
    let _ = app.emit(
        PROGRESS_EVENT,
        serde_json::json!({ "kind": "exit", "exitCode": exit_code }),
    );

    let stdout_text = out_lines
        .lock()
        .map(|g| join_lines(&g))
        .unwrap_or_default();
    let stderr_text = err_lines
        .lock()
        .map(|g| join_lines(&g))
        .unwrap_or_default();

    // failed 也照样回传产物路径：桥不替界面决定拦不拦。
    let events_after = std::fs::metadata(&events_json)
        .and_then(|meta| meta.modified())
        .ok();
    let events_fresh = match (&events_before, &events_after) {
        (_, None) => false,
        (None, Some(_)) => true,
        (Some(before), Some(after)) => exit_code == Some(0) || before != after,
    };
    let data = {
        let mut data = serde_json::json!({
            "outDir": out_dir.to_string_lossy(),
            "eventsJson": events_json.to_string_lossy(),
            "eventsMd": events_md.to_string_lossy(),
            "rawItemsJson": raw_items_json.to_string_lossy(),
            "eventsJsonExists": events_json.is_file(),
            "eventsJsonFresh": events_fresh,
            "rawItemsJsonExists": raw_items_json.is_file(),
        });
        // 界面要渲染必须拿到文档本身；路径照旧回传，桥不改写产物内容。
        // 失败退出且文件没被重写时不回传旧文档，免得界面把上一次的结果当本次结果。
        if events_fresh {
            if let Ok(text) = std::fs::read_to_string(&events_json) {
                if let Ok(doc) = serde_json::from_str::<serde_json::Value>(&text) {
                    data["eventsDoc"] = doc;
                }
            }
        }
        data
    };

    Ok(Outcome {
        exit_code,
        stdout: stdout_text,
        stderr: stderr_text,
        data: Some(data),
    })
}

/* ── Tauri 命令：全部只搬运 ────────────────────────────────────── */

#[tauri::command]
async fn run_timeline(app: AppHandle, request: TimelineRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || run_timeline_blocking(app, request))
        .await
        .map_err(|e| format!("run_timeline 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_register(request: RegisterRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        if !request.payload.is_object() {
            return Err("payload 必须是 JSON 对象".to_string());
        }
        if !is_iso_at(request.at.trim()) {
            return Err("--at 必须是 ISO-8601 UTC 时刻，且带 Z（如 2026-11-08T09:00:00Z）".into());
        }
        require_non_empty(&request.ledger, "账本路径")?;
        let root = repo_root()?;
        let python = python_binary(request.python_path)?;
        let ledger = resolve_path(&request.ledger)?;
        let payload_text = serde_json::to_string(&request.payload)
            .map_err(|e| format!("payload 序列化失败：{e}"))?;
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "register".into(),
            "--payload".into(),
            payload_text,
            "--at".into(),
            request.at.trim().to_string(),
        ];
        run_once(&python, &root, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_register 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_verify(request: VerifyRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        if !is_iso_at(request.at.trim()) {
            return Err("--at 必须是 ISO-8601 UTC 时刻，且带 Z（如 2026-11-08T09:05:00Z）".into());
        }
        require_non_empty(&request.ledger, "账本路径")?;
        let root = repo_root()?;
        let python = python_binary(request.python_path)?;
        let ledger = resolve_path(&request.ledger)?;
        let mut args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "verify".into(),
            "--at".into(),
            request.at.trim().to_string(),
        ];
        if let Some(id) = request.id.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
            args.push("--id".into());
            args.push(id.to_string());
        }
        run_once(&python, &root, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_verify 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_list(request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let root = repo_root()?;
        let python = python_binary(request.python_path)?;
        let ledger = resolve_path(&request.ledger)?;
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "list".into(),
        ];
        run_once(&python, &root, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_list 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_chain_check(request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let root = repo_root()?;
        let python = python_binary(request.python_path)?;
        let ledger = resolve_path(&request.ledger)?;
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "chain-check".into(),
        ];
        run_once(&python, &root, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_chain_check 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_reconcile(request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let root = repo_root()?;
        let python = python_binary(request.python_path)?;
        let ledger = resolve_path(&request.ledger)?;
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "reconcile".into(),
            "--json".into(),
        ];
        run_once(&python, &root, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_reconcile 线程异常：{e}"))?
}

fn main() {
    tauri::Builder::default()
        // 外部链接交给系统默认浏览器：人工复核的最后一环，不能在应用内开空窗口。
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            run_timeline,
            registry_register,
            registry_verify,
            registry_list,
            registry_chain_check,
            registry_reconcile,
            layout_read,
            layout_write
        ])
        .run(tauri::generate_context!())
        .expect("桌面壳启动失败");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn probe_rejects_missing_file() {
        let why = probe_python(Path::new(r"C:\mnx-nonexistent\python.exe")).unwrap_err();
        assert!(why.contains("文件不存在"), "{why}");
    }

    #[test]
    fn missing_message_lists_places_and_manual_step() {
        let text = python_missing_message(&[
            r"调用方指定 C:\gone\python.exe：文件不存在".to_string(),
            r"C:\Python312\python.exe（PATH 中的 python.exe）：文件不存在".to_string(),
        ]);
        assert!(text.contains("已检查"), "{text}");
        assert!(text.contains(r"C:\gone\python.exe"), "{text}");
        assert!(text.contains(r"C:\Python312\python.exe"), "{text}");
        assert!(text.contains("MNX_PYTHON"), "{text}");
        assert!(text.contains("pythonPath"), "{text}");
    }

    /// 换机场景：写死的旧路径不存在时，仍要按发现规则找到另一个可用解释器。
    #[test]
    fn falls_back_when_explicit_path_is_missing() {
        let found = python_binary(Some(r"C:\mnx-nonexistent\python.exe".to_string()))
            .expect("显式路径不存在时应回退到自动发现");
        assert!(Path::new(&found).is_file(), "{found}");
        probe_python(Path::new(&found)).expect("发现到的解释器要能真跑起来");
    }

    /// 可配置项优先：`MNX_PYTHON` 指向的可用解释器要被直接采用。
    #[test]
    fn env_override_is_used() {
        let found = python_binary(None).expect("本机至少要有一个可用的 Python 3");
        std::env::set_var(PYTHON_ENV, &found);
        let chosen = python_binary(None);
        std::env::remove_var(PYTHON_ENV);
        assert_eq!(chosen.unwrap(), found);
    }

    /// 换机场景（第二层）：PATH 里没有解释器时，常见安装目录要能兜住。
    #[cfg(windows)]
    #[test]
    fn install_dir_scan_finds_a_working_python() {
        let hits: Vec<PythonCandidate> = install_dir_candidates()
            .into_iter()
            .filter(|c| probe_python(&c.path).is_ok())
            .collect();
        assert!(!hits.is_empty(), "常见安装目录里应能找到可用的 Python 3");
        for hit in &hits {
            println!("可用解释器：{}（{}）", hit.path.display(), hit.source);
        }
    }
}
