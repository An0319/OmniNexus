//! 桌面壳 F · 进程桥（骨架；本机尚未安装 Rust，未经编译验证）。
//!
//! 契约来源：`desktop/ui/src/lib/bridge.ts`（`omninexus-bridge/v1`）。
//!
//! 三条硬约束：
//! 1. 桥只搬运。`exitCode` / `stdout` / `stderr` / 产物路径原样回传，不做「友好化」；
//!    `status`、`verdict`、`reason_code` 的判定只允许发生在 `ui/src/lib/status-map.ts`。
//! 2. `failed` 时照样回传产物路径，界面自己决定拦不拦；桥不吞产物、不下结论。
//! 3. `--at` 必须由壳显式传入；本文件不读系统时钟、不给默认时刻。

use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager, State};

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
    cancelled: bool,
}

/* ── 取消：共享句柄 + 竞态判定 ───────────────────────────────────
 *
 * 只有用户点「取消」才终止子进程，不设自动超时（多源抓取正常就要几十秒）。
 * 等待线程与取消命令共用同一把子进程锁：取消先在锁内确认进程还活着，再置位
 * `cancelled` 并 kill；等待线程只在同一把锁里 try_wait，因此不会出现
 * 「取消命令说已取消、结果却按正常结束回传」的矛盾。
 */

#[derive(Debug, Serialize, Clone, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum CancelStatus {
    Cancelled,
    AlreadyFinished,
    NotRunning,
    Failed,
}

#[derive(Debug, Serialize, Clone, PartialEq, Eq)]
struct CancelOutcome {
    status: CancelStatus,
    #[serde(skip_serializing_if = "Option::is_none")]
    message: Option<String>,
}

impl CancelOutcome {
    fn from_status(status: CancelStatus) -> Self {
        Self {
            status,
            message: None,
        }
    }
}

struct RunningTimeline {
    id: u64,
    child: Arc<Mutex<Child>>,
    cancelled: Arc<AtomicBool>,
}

#[derive(Default)]
struct TimelineStateInner {
    current: Mutex<Option<RunningTimeline>>,
    next_id: AtomicU64,
}

#[derive(Clone, Default)]
struct TimelineState {
    inner: Arc<TimelineStateInner>,
}

fn register_running(
    state: &TimelineState,
    child: Arc<Mutex<Child>>,
    cancelled: Arc<AtomicBool>,
) -> Result<u64, String> {
    let id = state.inner.next_id.fetch_add(1, Ordering::SeqCst);
    let mut guard = state
        .inner
        .current
        .lock()
        .map_err(|_| "进程状态锁异常".to_string())?;
    *guard = Some(RunningTimeline {
        id,
        child,
        cancelled,
    });
    Ok(id)
}

fn clear_running(state: &TimelineState, id: u64) {
    if let Ok(mut guard) = state.inner.current.lock() {
        if guard.as_ref().map(|run| run.id) == Some(id) {
            *guard = None;
        }
    }
}

fn wait_for_child(child: &Arc<Mutex<Child>>) -> Result<ExitStatus, String> {
    loop {
        {
            let mut guard = child
                .lock()
                .map_err(|_| "子进程句柄锁异常".to_string())?;
            match guard.try_wait() {
                Ok(Some(status)) => return Ok(status),
                Ok(None) => {}
                Err(err) => return Err(format!("等待 timeline.py 结束失败：{err}")),
            }
        }
        thread::sleep(Duration::from_millis(25));
    }
}

fn cancel_current(state: &TimelineState) -> Result<CancelOutcome, String> {
    cancel_with_kill(state, |child| child.kill())
}

fn cancel_with_kill<F>(state: &TimelineState, kill: F) -> Result<CancelOutcome, String>
where
    F: FnOnce(&mut Child) -> std::io::Result<()>,
{
    cancel_with_ops(state, |child| child.try_wait(), kill)
}

fn cancel_with_ops<P, F>(
    state: &TimelineState,
    mut probe: P,
    kill: F,
) -> Result<CancelOutcome, String>
where
    P: FnMut(&mut Child) -> std::io::Result<Option<ExitStatus>>,
    F: FnOnce(&mut Child) -> std::io::Result<()>,
{
    let (child_arc, cancelled) = {
        let guard = state
            .inner
            .current
            .lock()
            .map_err(|_| "进程状态锁异常".to_string())?;
        match guard.as_ref() {
            Some(run) => (Arc::clone(&run.child), Arc::clone(&run.cancelled)),
            None => return Ok(CancelOutcome::from_status(CancelStatus::NotRunning)),
        }
    };
    let mut child = child_arc
        .lock()
        .map_err(|_| "子进程句柄锁异常".to_string())?;
    // 进程已自行结束（界面可能还没收到结果）：按「已结束」处理，不报错、不标取消。
    // 状态检查本身失败时不能冒充「已结束」，否则用户点取消只看到没反应。
    match probe(&mut child) {
        Ok(Some(_)) => return Ok(CancelOutcome::from_status(CancelStatus::AlreadyFinished)),
        Ok(None) => {}
        Err(err) => {
            return Ok(CancelOutcome {
                status: CancelStatus::Failed,
                message: Some(format!("检查抓取进程状态失败：{err}")),
            })
        }
    }
    cancelled.store(true, Ordering::SeqCst);
    match kill(&mut child) {
        Ok(()) => Ok(CancelOutcome::from_status(CancelStatus::Cancelled)),
        Err(err) => {
            // kill 失败时再看一眼：若恰在这瞬间结束，撤掉取消标记，让结果按正常路径回传。
            match probe(&mut child) {
                Ok(Some(_)) => {
                    cancelled.store(false, Ordering::SeqCst);
                    Ok(CancelOutcome::from_status(CancelStatus::AlreadyFinished))
                }
                _ => {
                    cancelled.store(false, Ordering::SeqCst);
                    Ok(CancelOutcome {
                        status: CancelStatus::Failed,
                        message: Some(format!("终止抓取进程失败：{err}")),
                    })
                }
            }
        }
    }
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

/// 源声明里的元数据（唯一 owner 是 `phase0/timeline/sources/<id>.json`）。
#[derive(Debug, Deserialize, Clone)]
struct SourceInfo {
    id: String,
    lang: String,
    #[serde(default)]
    status: Option<String>,
}

#[derive(Debug, Deserialize, Clone)]
#[serde(rename_all = "camelCase")]
struct SourcesRequest {
    python_path: Option<String>,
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

/// 源码仓库根：优先 `MNX_REPO_ROOT`，否则从当前目录向上找 `phase0/timeline/timeline.py`。
fn repo_root_if_any() -> Option<PathBuf> {
    if let Ok(raw) = std::env::var("MNX_REPO_ROOT") {
        if !raw.trim().is_empty() {
            return Some(PathBuf::from(raw));
        }
    }
    let mut dir = std::env::current_dir().ok()?;
    loop {
        if dir
            .join("phase0")
            .join("timeline")
            .join("timeline.py")
            .is_file()
        {
            return Some(dir);
        }
        match dir.parent() {
            Some(parent) => dir = parent.to_path_buf(),
            None => return None,
        }
    }
}

#[cfg(test)]
fn repo_root() -> Result<PathBuf, String> {
    repo_root_if_any().ok_or_else(|| {
        "找不到仓库根（缺 phase0/timeline/timeline.py）；可用 MNX_REPO_ROOT 显式指定".into()
    })
}

/// 相对路径按可写工作区解析；绝对路径原样使用。
fn resolve_path(raw: &str, data_root: &Path) -> PathBuf {
    let path = PathBuf::from(raw.trim());
    if path.is_absolute() {
        path
    } else {
        data_root.join(path)
    }
}

/// 安装态与源码态的两处根：引擎（脚本与规则/源声明，只读）与工作区（产物/账本，可写）。
#[derive(Debug, Clone)]
struct RuntimeRoots {
    engine_root: PathBuf,
    data_root: PathBuf,
}

/// 随包引擎目录：安装目录下的 `engine/phase0/timeline/timeline.py`。
fn bundled_engine_dir(resource_dir: &Path) -> Option<PathBuf> {
    let engine = resource_dir.join("engine");
    if engine
        .join("phase0")
        .join("timeline")
        .join("timeline.py")
        .is_file()
    {
        Some(engine)
    } else {
        None
    }
}

/// 把已收集好的输入落成两处根；纯函数便于在临时目录里模拟安装态。
fn resolve_roots(
    repo: Option<PathBuf>,
    resource_dir: Option<&Path>,
    workspace: Option<PathBuf>,
) -> Result<RuntimeRoots, String> {
    if let Some(root) = repo {
        return Ok(RuntimeRoots {
            engine_root: root.clone(),
            data_root: root,
        });
    }
    let checked = resource_dir
        .map(|dir| dir.join("engine").to_string_lossy().to_string())
        .unwrap_or_else(|| "（未取到资源目录）".to_string());
    match resource_dir.and_then(bundled_engine_dir) {
        Some(engine_root) => {
            let data_root = workspace.ok_or_else(|| {
                format!("找到随包引擎但取不到可写工作区目录（检查过的随包位置：{checked}）")
            })?;
            Ok(RuntimeRoots {
                engine_root,
                data_root,
            })
        }
        None => Err(format!(
            "找不到引擎（缺 phase0/timeline/timeline.py）。已检查仓库根（MNX_REPO_ROOT 或当前目录向上）\
             与随包位置：{checked}。开发时请在仓库内启动或设 MNX_REPO_ROOT；\
             若是安装版，说明安装包随包资源缺失，请重新安装。"
        )),
    }
}

fn app_resource_dir(app: &AppHandle) -> Option<PathBuf> {
    app.path().resource_dir().ok().or_else(|| {
        std::env::current_exe()
            .ok()
            .and_then(|exe| exe.parent().map(Path::to_path_buf))
    })
}

/// 安装态工作区：应用数据目录下的 `workspace/`（安装目录只读，产物与账本不能写那里）。
fn workspace_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let base = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("取应用数据目录失败：{e}"))?;
    let dir = base.join("workspace");
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("建应用工作区失败（{}）：{e}", dir.display()))?;
    Ok(dir)
}

fn runtime_roots(app: &AppHandle) -> Result<RuntimeRoots, String> {
    let repo = repo_root_if_any();
    let resource_dir = app_resource_dir(app);
    let workspace = if repo.is_none()
        && resource_dir
            .as_deref()
            .and_then(bundled_engine_dir)
            .is_some()
    {
        Some(workspace_dir(app)?)
    } else {
        None
    };
    resolve_roots(repo, resource_dir.as_deref(), workspace)
}

/* ── 解释器发现（D3-2 / D3-随包运行时）───────────────────────────
 *
 * 不写死任何本机绝对路径。顺序：调用方传入 → `MNX_PYTHON` → 随包嵌入式 Python → 自动发现。
 * 显式路径不存在不直接报死，继续往下找——换机时最可能发生的就是「旧路径不在」。
 * 随包解释器优先于系统 Python：安装包自带运行环境，干净机不依赖本机安装。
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

/// 随包嵌入式 Python 候选：安装态资源目录 / 可执行文件旁的 `python/`，
/// 以及源码开发时由 `desktop/tools/prepare_runtime.py` 生成的 `desktop/src-tauri/resources/python/`。
fn bundled_python_candidates(resource_dir: Option<&Path>) -> Vec<PythonCandidate> {
    let mut paths: Vec<(String, PathBuf)> = Vec::new();
    if let Some(dir) = resource_dir {
        paths.push((
            "随包资源目录".to_string(),
            dir.join("python").join(PYTHON_EXE),
        ));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            paths.push((
                "可执行文件同级".to_string(),
                dir.join("python").join(PYTHON_EXE),
            ));
        }
    }
    if let Some(root) = repo_root_if_any() {
        paths.push((
            "源码仓库 resources/python".to_string(),
            root.join("desktop")
                .join("src-tauri")
                .join("resources")
                .join("python")
                .join(PYTHON_EXE),
        ));
    }
    let mut out: Vec<PythonCandidate> = Vec::new();
    for (source, path) in paths {
        if !out.iter().any(|c| c.path == path) {
            out.push(PythonCandidate { source, path });
        }
    }
    out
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
         2) 调用时在请求里带 pythonPath（绝对路径）；\n\
         3) 重新安装带随包运行时的安装包（随包解释器缺失时出现本提示）。\n\
         装好 Python 3 并 `pip install requests` 后重试即可，无需改配置（发现结果不缓存）。"
    ));
    text
}

fn python_binary(requested: Option<String>, resource_dir: Option<&Path>) -> Result<String, String> {
    let mut tried: Vec<String> = Vec::new();

    // 1) 调用方传入；2) 环境变量。任一失败都不报死，继续往下找。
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

    // 3) 随包嵌入式 Python（安装包自带运行环境，优先于系统里的任何解释器）。
    for candidate in bundled_python_candidates(resource_dir) {
        match probe_python(&candidate.path) {
            Ok(()) => return Ok(candidate.path.to_string_lossy().to_string()),
            Err(why) => tried.push(format!(
                "{}（{}）：{why}",
                candidate.path.display(),
                candidate.source
            )),
        }
    }

    // 4) 系统自动发现（开发环境或随包解释器缺失时的兜底）。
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

/// 壳自己追加的诊断行前缀：与引擎输出区分开，不改写引擎原有行。
const SHELL_NOTE_PREFIX: &str = "[omninexus-shell] ";

fn push_shell_note(lines: &Arc<Mutex<Vec<String>>>, text: String) {
    if let Ok(mut guard) = lines.lock() {
        guard.push(format!("{SHELL_NOTE_PREFIX}{text}"));
    }
}

/// 逐行读管道：正常 EOF 返回 None，读错误返回原因（调用方负责把它记成可见诊断）。
fn read_lines<R: BufRead>(reader: &mut R, mut on_line: impl FnMut(u64, &str)) -> Option<String> {
    let mut seq: u64 = 0;
    let mut raw: Vec<u8> = Vec::new();
    loop {
        raw.clear();
        match reader.read_until(b'\n', &mut raw) {
            Ok(0) => return None,
            Ok(_) => {
                while matches!(raw.last(), Some(b'\n' | b'\r')) {
                    raw.pop();
                }
                let line = String::from_utf8_lossy(&raw).to_string();
                seq += 1;
                on_line(seq, &line);
            }
            Err(err) => return Some(err.to_string()),
        }
    }
}

/// 一次性执行的命令（注册 / 核验 / 列表 / 链校验 / 对账）。
/// script 是相对仓库根的脚本路径，必须作为第一个参数传给 Python。
fn run_once(
    python: &str,
    roots: &RuntimeRoots,
    script: &str,
    args: &[String],
) -> Result<Outcome, String> {
    let script_path = roots.engine_root.join(script);
    if !script_path.is_file() {
        return Err(format!("脚本不存在：{}", script_path.to_string_lossy()));
    }
    let output = base_command(python)
        .arg(&script_path)
        .args(args)
        .current_dir(&roots.data_root)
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
        cancelled: false,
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
        cancelled: false,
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
        cancelled: false,
    })
}

/* ── 源清单与语言推导 ──────────────────────────────────────────
 *
 * 源清单只从引擎的 `--list-sources` 读（owner 是 sources/<id>.json），壳里不另存名单。
 * 判据语言由所选源组推导：同语言才允许运行，混选直接拒绝并说清原因。
 */

fn load_source_infos(python: &str, roots: &RuntimeRoots) -> Result<Vec<SourceInfo>, String> {
    let outcome = run_once(
        python,
        roots,
        "phase0/timeline/timeline.py",
        &["--list-sources".to_string()],
    )?;
    if outcome.exit_code != Some(0) {
        return Err(format!(
            "读取可用源清单失败（退出码 {:?}）：{}",
            outcome.exit_code,
            outcome.stderr.trim()
        ));
    }
    let value = outcome
        .data
        .ok_or_else(|| "读取可用源清单失败：输出不是合法 JSON".to_string())?;
    serde_json::from_value::<Vec<SourceInfo>>(value)
        .map_err(|e| format!("解析可用源清单失败：{e}"))
}

fn lang_label(lang: &str) -> &str {
    match lang {
        "zh" => "中文源",
        "en" => "英文源",
        other => other,
    }
}

fn derive_lang(sources: &[SourceInfo], selected: &[String]) -> Result<String, String> {
    if selected.is_empty() {
        return Err("至少选择一个消息源".into());
    }
    let mut by_lang: std::collections::BTreeMap<String, Vec<String>> =
        std::collections::BTreeMap::new();
    for name in selected {
        let info = sources
            .iter()
            .find(|s| s.id == *name)
            .ok_or_else(|| format!("未知消息源：{name}"))?;
        if info.status.as_deref() == Some("retired") {
            return Err(format!("消息源已退役，不可选：{name}"));
        }
        by_lang
            .entry(info.lang.clone())
            .or_default()
            .push(name.clone());
    }
    if by_lang.len() > 1 {
        let detail = by_lang
            .iter()
            .map(|(lang, names)| format!("{}（{}）", lang_label(lang), names.join("、")))
            .collect::<Vec<_>>()
            .join("；");
        return Err(format!(
            "一次抓取只能选同一种语言的源：{detail}。请取消其中一组后再运行。"
        ));
    }
    by_lang
        .keys()
        .next()
        .cloned()
        .ok_or_else(|| "无法从所选消息源推导语言".to_string())
}

/* ── 时间线 ────────────────────────────────────────────────────── */

fn run_timeline_blocking(
    app: AppHandle,
    request: TimelineRequest,
    state: TimelineState,
) -> Result<Outcome, String> {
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
    let roots = runtime_roots(&app)?;
    let out_dir = resolve_path(&out_dir_raw, &roots.data_root);
    let script_path = roots.engine_root.join("phase0/timeline/timeline.py");
    if !script_path.is_file() {
        return Err(format!("脚本不存在：{}", script_path.to_string_lossy()));
    }
    let resource_dir = app_resource_dir(&app);
    let python = python_binary(request.python_path.clone(), resource_dir.as_deref())?;

    let mut args: Vec<String> = Vec::new();
    args.push(if mode == "entity" { "--entity" } else { "--topic" }.to_string());
    args.push(query);
    args.push("--start".into());
    args.push(start);
    args.push("--end".into());
    args.push(end);
    let mut derived_lang: Option<String> = None;
    if let Some(sources) = request.sources.as_ref() {
        let names: Vec<String> = sources
            .iter()
            .map(|name| name.trim().to_string())
            .filter(|name| !name.is_empty())
            .collect();
        if names.is_empty() {
            return Err("至少选择一个消息源".into());
        }
        let infos = load_source_infos(&python, &roots)?;
        derived_lang = Some(derive_lang(&infos, &names)?);
        args.push("--sources".into());
        args.push(names.join(","));
    }
    args.push("--max-per-source".into());
    args.push(max_per_source.to_string());
    args.push("--out-dir".into());
    args.push(out_dir.to_string_lossy().to_string());
    // 判据语言由所选源组推导，与源清单同源；不另设固定语言常量。
    if let Some(lang) = derived_lang {
        args.push("--lang".into());
        args.push(lang);
    }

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
        .current_dir(&roots.data_root)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("启动 timeline.py 失败：{e}"))?;

    let stdout_pipe = child.stdout.take();
    let stderr_pipe = child.stderr.take();
    let child_arc = Arc::new(Mutex::new(child));
    let cancelled = Arc::new(AtomicBool::new(false));
    let run_id = register_running(&state, Arc::clone(&child_arc), Arc::clone(&cancelled))?;
    let out_lines: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
    let err_lines: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));

    // 逐行转发 stdout：长任务（几百条 × 1.2–1.8 秒）要能看到在跑，而不是像卡死。
    // 用 read_until + from_utf8_lossy：遇到非 UTF-8 字节也不静默截断后续输出。
    let stdout_thread = {
        let app = app.clone();
        let buffer = Arc::clone(&out_lines);
        let warn_lines = Arc::clone(&err_lines);
        thread::spawn(move || {
            if let Some(pipe) = stdout_pipe {
                let mut reader = BufReader::new(pipe);
                let mut emit_failed = false;
                let read_err = read_lines(&mut reader, |seq, line| {
                    if !emit_failed {
                        if let Err(err) = app.emit(
                            PROGRESS_EVENT,
                            serde_json::json!({ "kind": "line", "seq": seq, "line": line }),
                        ) {
                            emit_failed = true;
                            push_shell_note(
                                &warn_lines,
                                format!("进度事件发送失败：{err}（实时日志可能不刷新；完整结果仍会回传）"),
                            );
                        }
                    }
                    if let Ok(mut guard) = buffer.lock() {
                        guard.push(line.to_string());
                    }
                });
                if let Some(err) = read_err {
                    let note = format!("读取 stdout 失败：{err}（后续输出可能缺失）");
                    push_shell_note(&buffer, note.clone());
                    push_shell_note(&warn_lines, note);
                }
            }
        })
    };

    let stderr_thread = {
        let buffer = Arc::clone(&err_lines);
        thread::spawn(move || {
            if let Some(pipe) = stderr_pipe {
                let mut reader = BufReader::new(pipe);
                let read_err = read_lines(&mut reader, |_, line| {
                    if let Ok(mut guard) = buffer.lock() {
                        guard.push(line.to_string());
                    }
                });
                if let Some(err) = read_err {
                    push_shell_note(&buffer, format!("读取 stderr 失败：{err}（后续错误信息可能缺失）"));
                }
            }
        })
    };

    let status = wait_for_child(&child_arc);
    clear_running(&state, run_id);
    let status = status?;
    let _ = stdout_thread.join();
    let _ = stderr_thread.join();

    let exit_code = status.code();
    let was_cancelled = cancelled.load(Ordering::SeqCst);
    if let Err(err) = app.emit(
        PROGRESS_EVENT,
        serde_json::json!({ "kind": "exit", "exitCode": exit_code, "cancelled": was_cancelled }),
    ) {
        push_shell_note(
            &err_lines,
            format!("进度结束事件发送失败：{err}（不影响本次结果回传）"),
        );
    }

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
    // 用户主动取消时，中间文件保留在原处，但不当作本次的完整结果回传。
    let events_fresh = !was_cancelled
        && match (&events_before, &events_after) {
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
        cancelled: was_cancelled,
    })
}

/* ── Tauri 命令：全部只搬运 ────────────────────────────────────── */

#[tauri::command]
async fn run_timeline(
    app: AppHandle,
    state: State<'_, TimelineState>,
    request: TimelineRequest,
) -> Result<Outcome, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || run_timeline_blocking(app, request, state))
        .await
        .map_err(|e| format!("run_timeline 线程异常：{e}"))?
}

#[tauri::command]
async fn list_sources(app: AppHandle, request: SourcesRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        run_once(
            &python,
            &roots,
            "phase0/timeline/timeline.py",
            &["--list-sources".to_string()],
        )
    })
    .await
    .map_err(|e| format!("list_sources 线程异常：{e}"))?
}

#[tauri::command]
fn cancel_timeline(state: State<'_, TimelineState>) -> Result<CancelOutcome, String> {
    cancel_current(state.inner())
}

#[tauri::command]
async fn registry_register(app: AppHandle, request: RegisterRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        if !request.payload.is_object() {
            return Err("payload 必须是 JSON 对象".to_string());
        }
        if !is_iso_at(request.at.trim()) {
            return Err("--at 必须是 ISO-8601 UTC 时刻，且带 Z（如 2026-11-08T09:00:00Z）".into());
        }
        require_non_empty(&request.ledger, "账本路径")?;
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        let ledger = resolve_path(&request.ledger, &roots.data_root);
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
        run_once(&python, &roots, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_register 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_verify(app: AppHandle, request: VerifyRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        if !is_iso_at(request.at.trim()) {
            return Err("--at 必须是 ISO-8601 UTC 时刻，且带 Z（如 2026-11-08T09:05:00Z）".into());
        }
        require_non_empty(&request.ledger, "账本路径")?;
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        let ledger = resolve_path(&request.ledger, &roots.data_root);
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
        run_once(&python, &roots, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_verify 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_list(app: AppHandle, request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        let ledger = resolve_path(&request.ledger, &roots.data_root);
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "list".into(),
        ];
        run_once(&python, &roots, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_list 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_chain_check(app: AppHandle, request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        let ledger = resolve_path(&request.ledger, &roots.data_root);
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "chain-check".into(),
        ];
        run_once(&python, &roots, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_chain_check 线程异常：{e}"))?
}

#[tauri::command]
async fn registry_reconcile(app: AppHandle, request: LedgerRequest) -> Result<Outcome, String> {
    tauri::async_runtime::spawn_blocking(move || {
        require_non_empty(&request.ledger, "账本路径")?;
        let roots = runtime_roots(&app)?;
        let resource_dir = app_resource_dir(&app);
        let python = python_binary(request.python_path, resource_dir.as_deref())?;
        let ledger = resolve_path(&request.ledger, &roots.data_root);
        let args: Vec<String> = vec![
            "--ledger".into(),
            ledger.to_string_lossy().to_string(),
            "reconcile".into(),
            "--json".into(),
        ];
        run_once(&python, &roots, "phase0/registry/cli.py", &args)
    })
    .await
    .map_err(|e| format!("registry_reconcile 线程异常：{e}"))?
}

fn main() {
    tauri::Builder::default()
        // 外部链接交给系统默认浏览器：人工复核的最后一环，不能在应用内开空窗口。
        .plugin(tauri_plugin_opener::init())
        .manage(TimelineState::default())
        .invoke_handler(tauri::generate_handler![
            run_timeline,
            cancel_timeline,
            list_sources,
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

    /// 环境变量相关单测串行化，避免并行测试互相踩 PATH/MNX_PYTHON。
    static ENV_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

    fn unique_temp_dir(tag: &str) -> PathBuf {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!("mnx-{tag}-{}-{nanos}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("建临时目录");
        dir
    }

    fn copy_tree(src: &Path, dest: &Path) {
        std::fs::create_dir_all(dest).expect("建目标目录");
        for entry in std::fs::read_dir(src).expect("读源目录") {
            let entry = entry.expect("读目录项");
            let from = entry.path();
            let to = dest.join(entry.file_name());
            if from.is_dir() {
                if from.file_name().and_then(|n| n.to_str()) == Some("__pycache__") {
                    continue;
                }
                copy_tree(&from, &to);
            } else {
                std::fs::copy(&from, &to).expect("复制文件");
            }
        }
    }

    fn bundled_python_path() -> PathBuf {
        bundled_python_candidates(None)
            .into_iter()
            .map(|c| c.path)
            .find(|p| p.is_file())
            .expect("随包嵌入式 Python 不存在：先在仓库根跑 python desktop/tools/prepare_runtime.py")
    }

    /// 安装标识为正式名，AppData 布局与工作区目录落在该标识下（防回到带旧名的路径）。
    #[test]
    fn desktop_identifier_is_formal_name() {
        let conf = include_str!("../tauri.conf.json");
        let parsed: serde_json::Value = serde_json::from_str(conf).expect("tauri.conf.json 可解析");
        assert_eq!(parsed["identifier"].as_str(), Some("com.omninexus.desktop"));
    }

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
        let found = python_binary(Some(r"C:\mnx-nonexistent\python.exe".to_string()), None)
            .expect("显式路径不存在时应回退到自动发现");
        assert!(Path::new(&found).is_file(), "{found}");
        probe_python(Path::new(&found)).expect("发现到的解释器要能真跑起来");
    }

    /// 可配置项优先：`MNX_PYTHON` 指向的可用解释器要被直接采用。
    #[test]
    fn env_override_is_used() {
        let _guard = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let found = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let saved = std::env::var_os(PYTHON_ENV);
        std::env::set_var(PYTHON_ENV, &found);
        let chosen = python_binary(None, None);
        match saved {
            Some(value) => std::env::set_var(PYTHON_ENV, value),
            None => std::env::remove_var(PYTHON_ENV),
        }
        assert_eq!(chosen.unwrap(), found);
    }

    /// 随包解释器优先：即使指定了不存在的显式路径，也先落到随包解释器而不是本机 Python。
    #[test]
    fn bundled_python_is_preferred_before_system_python() {
        let expected = bundled_python_path();
        let found = python_binary(Some(r"C:\mnx-nonexistent\python.exe".to_string()), None)
            .expect("应落到随包解释器");
        assert_eq!(Path::new(&found), expected.as_path(), "{found}");
        probe_python(Path::new(&found)).expect("随包解释器要能真跑起来");
    }

    /// 等价于干净机：PATH 为空、常见安装目录全指向空临时目录，仍只靠随包解释器跑通探测。
    #[test]
    fn bundled_runtime_used_when_path_and_system_python_hidden() {
        let _guard = ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let expected = bundled_python_path();
        let keys = [
            "PATH",
            "LOCALAPPDATA",
            "USERPROFILE",
            "ProgramFiles",
            "ProgramFiles(x86)",
            "SystemDrive",
            PYTHON_ENV,
            "MNX_REPO_ROOT",
        ];
        let saved: Vec<(&str, Option<std::ffi::OsString>)> = keys
            .iter()
            .map(|key| (*key, std::env::var_os(key)))
            .collect();
        let fake = unique_temp_dir("empty-host");
        std::env::set_var("PATH", "");
        std::env::set_var("LOCALAPPDATA", fake.join("local"));
        std::env::set_var("USERPROFILE", fake.join("home"));
        std::env::set_var("ProgramFiles", fake.join("pf"));
        std::env::set_var("ProgramFiles(x86)", fake.join("pf86"));
        std::env::set_var("SystemDrive", &fake);
        std::env::remove_var(PYTHON_ENV);
        std::env::remove_var("MNX_REPO_ROOT");
        let found = python_binary(None, None);
        for (key, value) in saved {
            match value {
                Some(value) => std::env::set_var(key, value),
                None => std::env::remove_var(key),
            }
        }
        let found = found.expect("PATH 清空且系统目录为空时仍应找到随包解释器");
        assert_eq!(Path::new(&found), expected.as_path(), "{found}");
        probe_python(Path::new(&found)).expect("随包解释器在隐藏系统 Python 后仍能运行");
        let _ = std::fs::remove_dir_all(&fake);
    }

    /// 安装态路径拆分：随包引擎只读，工作区单独落应用数据目录；源码仓库模式仍两处同根。
    #[test]
    fn resolve_roots_separates_bundled_engine_and_workspace() {
        let temp = unique_temp_dir("roots");
        let resource = temp.join("install");
        let engine = resource.join("engine");
        std::fs::create_dir_all(engine.join("phase0/timeline")).unwrap();
        std::fs::write(engine.join("phase0/timeline/timeline.py"), "# stub").unwrap();
        let workspace = temp.join("workspace");
        let roots = resolve_roots(None, Some(&resource), Some(workspace.clone())).unwrap();
        assert_eq!(roots.engine_root, engine);
        assert_eq!(roots.data_root, workspace);

        let repo = temp.join("repo");
        let roots = resolve_roots(Some(repo.clone()), Some(&resource), Some(workspace)).unwrap();
        assert_eq!(roots.engine_root, repo);
        assert_eq!(roots.data_root, repo);

        let err = resolve_roots(None, Some(&temp.join("empty")), None).unwrap_err();
        assert!(err.contains("找不到引擎"), "{err}");
        let _ = std::fs::remove_dir_all(&temp);
    }

    /// 安装态布局（引擎在 resources/engine、工作区在独立目录）：随包 Python 在空 PATH 下
    /// 能跑通 timeline --list-sources（含 requests 导入）与 registry list（含 pandas 导入）。
    #[test]
    fn bundled_python_runs_engine_and_registry_from_install_layout() {
        let repo = repo_root().expect("仓库根");
        let python_path = bundled_python_path();
        let python = python_path.to_string_lossy().to_string();
        let temp = unique_temp_dir("install");
        let resource = temp.join("install");
        let engine = resource.join("engine");
        std::fs::create_dir_all(engine.join("phase0/timeline")).unwrap();
        std::fs::copy(
            repo.join("phase0/timeline/timeline.py"),
            engine.join("phase0/timeline/timeline.py"),
        )
        .unwrap();
        copy_tree(
            &repo.join("phase0/timeline/rulesets"),
            &engine.join("phase0/timeline/rulesets"),
        );
        copy_tree(
            &repo.join("phase0/timeline/sources"),
            &engine.join("phase0/timeline/sources"),
        );
        copy_tree(
            &repo.join("phase0/registry"),
            &engine.join("phase0/registry"),
        );
        std::fs::create_dir_all(engine.join("omninexus")).unwrap();
        for rel in ["omninexus/__init__.py", "omninexus/plugin_state.py"] {
            std::fs::copy(repo.join(rel), engine.join(rel)).unwrap();
        }
        let workspace = temp.join("workspace");
        std::fs::create_dir_all(&workspace).unwrap();
        let roots = resolve_roots(None, Some(&resource), Some(workspace.clone())).unwrap();
        assert_eq!(roots.engine_root, engine);
        assert_eq!(roots.data_root, workspace);

        let infos = load_source_infos(&python, &roots).expect("读取 --list-sources");
        assert_eq!(infos.iter().filter(|s| s.lang == "zh").count(), 6);

        let ledger = roots
            .data_root
            .join("phase0")
            .join("registry")
            .join("registry.ledger.jsonl");
        std::fs::create_dir_all(ledger.parent().unwrap()).unwrap();
        let outcome = run_once(
            &python,
            &roots,
            "phase0/registry/cli.py",
            &[
                "--ledger".to_string(),
                ledger.to_string_lossy().to_string(),
                "list".to_string(),
            ],
        )
        .expect("跑 registry list");
        assert_eq!(outcome.exit_code, Some(0), "stderr={}", outcome.stderr);
        assert_eq!(outcome.stdout.trim(), "[]");

        // 子进程环境清空（无 PATH、无用户变量）再跑一遍两个入口，验证随包运行时自足。
        let system_root = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
        let stripped = Command::new(&python)
            .env_clear()
            .env("SystemRoot", system_root)
            .env("PYTHONIOENCODING", "utf-8")
            .arg(roots.engine_root.join("phase0/timeline/timeline.py"))
            .arg("--list-sources")
            .current_dir(&roots.data_root)
            .output()
            .expect("空环境启动随包解释器");
        assert!(
            stripped.status.success(),
            "stderr={}",
            String::from_utf8_lossy(&stripped.stderr)
        );
        let stripped_registry = Command::new(&python)
            .env_clear()
            .env("SystemRoot", std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into()))
            .env("PYTHONIOENCODING", "utf-8")
            .arg(roots.engine_root.join("phase0/registry/cli.py"))
            .args([
                "--ledger",
                &ledger.to_string_lossy(),
                "list",
            ])
            .current_dir(&roots.data_root)
            .output()
            .expect("空环境启动随包解释器跑 registry");
        assert!(
            stripped_registry.status.success(),
            "stderr={}",
            String::from_utf8_lossy(&stripped_registry.stderr)
        );
        let _ = std::fs::remove_dir_all(&temp);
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

    fn spawn_registered(
        state: &TimelineState,
        python: &str,
        code: &str,
    ) -> (u64, Arc<Mutex<Child>>, Arc<AtomicBool>) {
        let mut cmd = base_command(python);
        cmd.arg("-c")
            .arg(code)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        let child = cmd.spawn().expect("假命令要能启动");
        let child = Arc::new(Mutex::new(child));
        let cancelled = Arc::new(AtomicBool::new(false));
        let id = register_running(state, Arc::clone(&child), Arc::clone(&cancelled)).expect("登记运行中进程");
        (id, child, cancelled)
    }

    /// 取消真的终止长任务子进程，并在同一轮标记 cancelled，供结果按「用户停止」回传。
    #[test]
    fn cancel_terminates_running_child() {
        let state = TimelineState::default();
        let python = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let (id, child, cancelled) = spawn_registered(&state, &python, "import time; time.sleep(30)");
        let started = std::time::Instant::now();
        assert_eq!(
            cancel_current(&state).unwrap().status,
            CancelStatus::Cancelled
        );
        let status = wait_for_child(&child).expect("等待被终止的子进程");
        assert!(started.elapsed() < Duration::from_secs(5), "取消后应尽快结束");
        assert!(!status.success(), "被终止的进程不应以成功退出");
        assert!(cancelled.load(Ordering::SeqCst), "取消标记应置位");
        clear_running(&state, id);
        assert_eq!(
            cancel_current(&state).unwrap().status,
            CancelStatus::NotRunning
        );
    }

    /// 竞态：进程已经结束但结果还没回传时点取消，按「已结束」返回，不标取消、不报错。
    #[test]
    fn cancel_after_child_exited_is_already_finished() {
        let state = TimelineState::default();
        let python = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let (id, child, cancelled) = spawn_registered(&state, &python, "pass");
        let _ = wait_for_child(&child).expect("短命令应正常结束");
        assert_eq!(
            cancel_current(&state).unwrap().status,
            CancelStatus::AlreadyFinished
        );
        assert!(!cancelled.load(Ordering::SeqCst), "已结束的进程不能被标成用户取消");
        clear_running(&state, id);
    }

    /// 没有任务在跑时点取消：返回 not_running，不报错。
    #[test]
    fn cancel_without_running_is_not_running() {
        let state = TimelineState::default();
        assert_eq!(
            cancel_current(&state).unwrap().status,
            CancelStatus::NotRunning
        );
    }

    /// 杀进程失败：必须回传可观测的 failed 回执与原因，不能静默归成 not_running / already_finished。
    #[test]
    fn cancel_reports_kill_failure_instead_of_silently_succeeding() {
        let state = TimelineState::default();
        let python = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let (id, child, cancelled) = spawn_registered(&state, &python, "import time; time.sleep(30)");
        let outcome = cancel_with_kill(&state, |_| {
            Err(std::io::Error::new(
                std::io::ErrorKind::PermissionDenied,
                "模拟杀进程失败",
            ))
        })
        .expect("杀失败要作为回执返回");
        assert_eq!(outcome.status, CancelStatus::Failed);
        let message = outcome.message.clone().unwrap_or_default();
        assert!(message.contains("模拟杀进程失败"), "message={message}");
        assert!(!cancelled.load(Ordering::SeqCst), "杀失败后不能留下取消标记");
        let wire = serde_json::to_value(&outcome).expect("回执要能序列化给桥");
        assert_eq!(wire["status"], "failed");
        assert!(wire["message"].as_str().is_some_and(|text| !text.is_empty()));
        let _ = child.lock().expect("子进程句柄锁").kill();
        let _ = wait_for_child(&child);
        clear_running(&state, id);
    }

    /// 状态检查失败：必须回传 failed + 原因，不能冒充「已结束」让取消静默失效。
    #[test]
    fn cancel_reports_probe_failure_instead_of_already_finished() {
        let state = TimelineState::default();
        let python = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let (id, child, cancelled) = spawn_registered(&state, &python, "import time; time.sleep(30)");
        let kill_called = std::cell::Cell::new(false);
        let outcome = cancel_with_ops(
            &state,
            |_| {
                Err(std::io::Error::new(
                    std::io::ErrorKind::Other,
                    "模拟状态检查失败",
                ))
            },
            |_| {
                kill_called.set(true);
                Ok(())
            },
        )
        .expect("检查失败要作为回执返回");
        assert_eq!(outcome.status, CancelStatus::Failed);
        let message = outcome.message.clone().unwrap_or_default();
        assert!(message.contains("模拟状态检查失败"), "message={message}");
        assert!(!cancelled.load(Ordering::SeqCst), "检查失败后不能留下取消标记");
        assert!(!kill_called.get(), "状态不明时不应继续杀进程");
        let wire = serde_json::to_value(&outcome).expect("回执要能序列化给桥");
        assert_eq!(wire["status"], "failed");
        assert!(wire["message"].as_str().is_some_and(|text| !text.is_empty()));
        let _ = child.lock().expect("子进程句柄锁").kill();
        let _ = wait_for_child(&child);
        clear_running(&state, id);
    }

    struct FailingReader {
        pending: Vec<u8>,
    }

    impl std::io::Read for FailingReader {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            if self.pending.is_empty() {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::BrokenPipe,
                    "模拟管道读错误",
                ));
            }
            let n = self.pending.len().min(buf.len());
            buf[..n].copy_from_slice(&self.pending[..n]);
            self.pending.drain(..n);
            Ok(n)
        }
    }

    /// 管道读错误要返回原因，已经读到的行照常保留；诊断行带壳前缀，不冒充引擎输出。
    #[test]
    fn read_lines_reports_pipe_error_without_dropping_earlier_lines() {
        let mut reader = BufReader::new(FailingReader {
            pending: b"first line\n".to_vec(),
        });
        let mut lines: Vec<String> = Vec::new();
        let err = read_lines(&mut reader, |seq, line| lines.push(format!("#{seq} {line}")));
        assert_eq!(lines, vec!["#1 first line".to_string()]);
        let err = err.expect("读错误不能被当成正常 EOF");
        assert!(err.contains("模拟管道读错误"), "{err}");
        let notes: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
        push_shell_note(&notes, "读取 stdout 失败".to_string());
        let notes = notes.lock().unwrap();
        assert_eq!(notes.len(), 1);
        assert!(notes[0].starts_with(SHELL_NOTE_PREFIX), "{:?}", notes[0]);
    }

    fn sample_sources() -> Vec<SourceInfo> {
        vec![
            SourceInfo {
                id: "eastmoney_news".into(),
                lang: "zh".into(),
                status: Some("active".into()),
            },
            SourceInfo {
                id: "kr36".into(),
                lang: "zh".into(),
                status: Some("active".into()),
            },
            SourceInfo {
                id: "federal_register".into(),
                lang: "en".into(),
                status: Some("active".into()),
            },
            SourceInfo {
                id: "wallstreetcn".into(),
                lang: "zh".into(),
                status: Some("retired".into()),
            },
        ]
    }

    #[test]
    fn derive_lang_from_zh_group() {
        let selected = vec!["eastmoney_news".to_string(), "kr36".to_string()];
        assert_eq!(derive_lang(&sample_sources(), &selected).unwrap(), "zh");
    }

    #[test]
    fn derive_lang_from_en_group() {
        let selected = vec!["federal_register".to_string()];
        assert_eq!(derive_lang(&sample_sources(), &selected).unwrap(), "en");
    }

    #[test]
    fn derive_lang_rejects_mixed_languages() {
        let selected = vec!["eastmoney_news".to_string(), "federal_register".to_string()];
        let err = derive_lang(&sample_sources(), &selected).unwrap_err();
        assert!(err.contains("同一种语言"), "{err}");
        assert!(err.contains("中文源") && err.contains("英文源"), "{err}");
    }

    #[test]
    fn derive_lang_rejects_retired_and_unknown_sources() {
        let retired = vec!["wallstreetcn".to_string()];
        assert!(derive_lang(&sample_sources(), &retired)
            .unwrap_err()
            .contains("退役"));
        let unknown = vec!["not_a_source".to_string()];
        assert!(derive_lang(&sample_sources(), &unknown)
            .unwrap_err()
            .contains("未知"));
    }

    /// 引擎 --list-sources：6 个中文源、若干英文源，退役源 wallstreetcn 不在清单里。
    #[test]
    fn source_list_exposes_lang_and_excludes_retired() {
        let root = repo_root().expect("仓库根");
        let roots = RuntimeRoots {
            engine_root: root.clone(),
            data_root: root,
        };
        let python = python_binary(None, None).expect("本机至少要有一个可用的 Python 3");
        let infos = load_source_infos(&python, &roots).expect("读取 --list-sources");
        let zh: Vec<&str> = infos
            .iter()
            .filter(|s| s.lang == "zh")
            .map(|s| s.id.as_str())
            .collect();
        assert_eq!(zh.len(), 6, "中文源应为 6 个：{zh:?}");
        for expected in [
            "eastmoney_news",
            "sina_roll",
            "kr36",
            "cninfo",
            "bse",
            "nbs_stats",
        ] {
            assert!(zh.contains(&expected), "缺少中文源 {expected}：{zh:?}");
        }
        assert!(infos.iter().any(|s| s.lang == "en"), "应有英文源");
        assert!(
            !infos.iter().any(|s| s.id == "wallstreetcn"),
            "退役源不得出现在可选清单里"
        );
    }

    /// 时区渲染单测：直接加载界面里的 renderInZone，喂固定 UTC 串与固定时区，断言输出字符串。
    #[test]
    fn timezone_rendering_matches_fixed_output() {
        let root = repo_root().expect("仓库根");
        let module = root.join("desktop/ui/src/lib/timezone.ts");
        let url = format!("file:///{}", module.to_string_lossy().replace('\\', "/"));
        let script = format!(
            "import assert from 'node:assert/strict';\n\
             import {{ renderInZone }} from '{url}';\n\
             assert.equal(renderInZone('2026-11-08T09:00:00Z', 'Asia/Shanghai'), '2026-11-08 17:00:00 (Asia/Shanghai, +08:00)');\n\
             assert.equal(renderInZone('2026-11-07T23:00:00Z', 'America/New_York'), '2026-11-07 18:00:00 (America/New_York, -05:00)');\n\
             assert.equal(renderInZone('2026-11-08T09:00:00Z', 'Not/AZone'), '2026-11-08T09:00:00Z');\n\
             assert.equal(renderInZone('2026-11-08T09:00:00Z', ''), '2026-11-08T09:00:00Z');\n\
             assert.equal(renderInZone('not-a-timestamp', 'Asia/Shanghai'), 'not-a-timestamp');"
        );
        let output = Command::new("node")
            .args(["--experimental-strip-types", "--input-type=module", "-e", &script])
            .output()
            .expect("需要本机 Node 运行时区渲染单测");
        assert!(
            output.status.success(),
            "时区渲染单测未通过：{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }

    /// 界面错误可观测性单测：进度监听失败要回调 onError，损坏布局要带出 loadError 而不是当成无布局。
    #[test]
    fn ui_progress_and_layout_errors_are_observable() {
        let root = repo_root().expect("仓库根");
        let module = root.join("desktop/ui/src");
        let base = format!("file:///{}", module.to_string_lossy().replace('\\', "/"));
        let script = r##"
import assert from 'node:assert/strict';
import { register } from 'node:module';

const loader = `
import { existsSync, statSync } from 'node:fs'
import { fileURLToPath, pathToFileURL } from 'node:url'
import path from 'node:path'
export async function resolve(specifier, context, nextResolve) {
  if ((specifier.startsWith('./') || specifier.startsWith('../')) && context.parentURL?.startsWith('file:')) {
    const base = path.resolve(path.dirname(fileURLToPath(context.parentURL)), specifier)
    for (const candidate of [base, base + '.ts', base + '.tsx', path.join(base, 'index.ts'), path.join(base, 'index.tsx')]) {
      if (existsSync(candidate) && statSync(candidate).isFile()) {
        return nextResolve(pathToFileURL(candidate).href, context)
      }
    }
  }
  return nextResolve(specifier, context)
}
`;
register(`data:text/javascript,${encodeURIComponent(loader)}`);

const root = process.env.MNX_UI_SRC;
const { onTimelineProgress } = await import(`${root}/lib/bridge.ts`);
const { loadLayout, saveLayout } = await import(`${root}/layout/store.ts`);

delete globalThis.__TAURI__;
{
  const errors = [];
  const off = onTimelineProgress(() => {}, (reason) => errors.push(reason));
  assert.equal(errors.length, 1);
  assert.ok(errors[0].includes('事件接口不可用'), errors[0]);
  off();
}
{
  globalThis.__TAURI__ = { event: { listen: async () => { throw new Error('模拟监听失败'); } } };
  const errors = [];
  const off = onTimelineProgress(() => {}, (reason) => errors.push(reason));
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(errors.length, 1);
  assert.ok(errors[0].includes('模拟监听失败'), errors[0]);
  off();
}
{
  globalThis.__TAURI__ = {
    event: {
      listen: async (_name, handler) => {
        handler({ payload: { kind: 'line', seq: 1, line: 'hello' } });
        return () => {};
      },
    },
  };
  const lines = [];
  const errors = [];
  const off = onTimelineProgress((p) => lines.push(p.line), (reason) => errors.push(reason));
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(lines, ['hello']);
  assert.equal(errors.length, 0);
  off();
}

const store = new Map();
globalThis.localStorage = {
  getItem: (key) => (store.has(key) ? store.get(key) : null),
  setItem: (key, value) => store.set(key, String(value)),
  removeItem: (key) => store.delete(key),
};
let layoutContent = null;
let layoutWritable = true;
globalThis.__TAURI__ = {
  core: {
    invoke: async (cmd) => {
      if (cmd === 'layout_read') {
        return {
          exitCode: 0,
          stdout: '',
          stderr: '',
          cancelled: false,
          data: { path: 'C:/appdata/layouts/home__default-home.json', writable: layoutWritable, content: layoutContent },
        };
      }
      if (cmd === 'layout_write') {
        return {
          exitCode: 0,
          stdout: '',
          stderr: '',
          cancelled: false,
          data: { path: 'C:/appdata/layouts/home__default-home.json', bytes: 10 },
        };
      }
      throw new Error(`unexpected command ${cmd}`);
    },
  },
};
{
  layoutWritable = true;
  layoutContent = '{bad json';
  const result = await loadLayout('home', 'default-home');
  assert.equal(result.layout, null);
  assert.equal(result.state.backend, 'appdata');
  assert.equal(result.state.error, null);
  assert.ok(result.state.loadError && result.state.loadError.includes('不是合法 JSON'), String(result.state.loadError));
}
{
  layoutWritable = true;
  layoutContent = JSON.stringify({ version: 'mnx-layout/1', surface: 'home' });
  const result = await loadLayout('home', 'default-home');
  assert.equal(result.layout, null);
  assert.ok(result.state.loadError && result.state.loadError.includes('grid.columns'), String(result.state.loadError));
}
{
  layoutWritable = true;
  layoutContent = JSON.stringify({
    version: 'mnx-layout/1',
    layout_id: 'default-home',
    surface: 'home',
    grid: { columns: 12 },
    blocks: [],
    saved_at: '2026-12-31T00:00:00+08:00',
  });
  const result = await loadLayout('home', 'default-home');
  assert.ok(result.layout);
  assert.equal(result.state.loadError, null);
}
{
  layoutWritable = true;
  layoutContent = null;
  const result = await loadLayout('home', 'default-home');
  assert.equal(result.layout, null);
  assert.equal(result.state.loadError, null);
}
{
  layoutWritable = false;
  store.set('mnx-layout:home:default-home', '{bad');
  const result = await loadLayout('home', 'default-home');
  assert.equal(result.layout, null);
  assert.equal(result.state.backend, 'local');
  assert.ok(result.state.loadError && result.state.loadError.includes('不是合法 JSON'), String(result.state.loadError));
}
{
  layoutWritable = true;
  const state = await saveLayout({
    version: 'mnx-layout/1',
    layout_id: 'default-home',
    surface: 'home',
    grid: { columns: 12 },
    blocks: [],
    saved_at: '2026-12-31T00:00:00+08:00',
  });
  assert.equal(state.backend, 'appdata');
  assert.equal(state.loadError, null);
}
console.log('ui error state checks passed');
"##;
        let output = Command::new("node")
            .args(["--experimental-strip-types", "--input-type=module", "-e", script])
            .env("MNX_UI_SRC", &base)
            .output()
            .expect("需要本机 Node 运行界面错误可观测性单测");
        assert!(
            output.status.success(),
            "界面错误可观测性单测未通过：{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
}
