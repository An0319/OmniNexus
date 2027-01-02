# -*- coding: utf-8 -*-
"""插件协议版本、外置启停表与失败隔离的共用模块。

替代原先散落在各加载器里的隐式判断：
- 协议：只认 SUPPORTED_PROTOCOLS，缺失或不支持统一拒绝 PLUGIN_PROTOCOL_UNSUPPORTED；
- 启停表：plugin-state.json 独立于插件声明，绝不写回声明文件；
  只记录用户改过的项，未记录时读声明里的 default_enabled（必填布尔）；
- 路径：沿用桌面壳同一套 workspace 解析思路（MNX_REPO_ROOT / 当前目录向上找仓库根，
  安装态落到应用数据目录 workspace），不写死两处路径字面量；
- 超时与拒绝记录：给判据/因子/操作员调用一个统一默认超时与结构化失败记录。
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

PLUGIN_PROTOCOL = "mnx-plugin/1"
SUPPORTED_PROTOCOLS = (PLUGIN_PROTOCOL,)
STATE_FILE_NAME = "plugin-state.json"
APP_IDENTIFIER = "com.omninexus.desktop"
WORKSPACE_DIR_NAME = "workspace"
DEV_STATE_REL = Path("phase0") / "timeline" / "out" / STATE_FILE_NAME
DEFAULT_CALL_TIMEOUT_S = 5.0

PLUGIN_PROTOCOL_UNSUPPORTED = "PLUGIN_PROTOCOL_UNSUPPORTED"
PLUGIN_CONTRACT_INVALID = "PLUGIN_CONTRACT_INVALID"
PLUGIN_DISABLED = "PLUGIN_DISABLED"
PLUGIN_TIMEOUT = "PLUGIN_TIMEOUT"
PLUGIN_RUNTIME_ERROR = "PLUGIN_RUNTIME_ERROR"


class PluginStateError(Exception):
    """启停表文件损坏或结构不合法。"""


class PluginRejected(Exception):
    """插件被门禁拒绝（协议/契约/禁用/超时/运行失败），带统一拒绝码。"""

    def __init__(self, code: str, message: str, plugin_id: str | None = None, kind: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.plugin_id = plugin_id
        self.kind = kind


class PluginTimeoutError(PluginRejected):
    """插件执行超过 timeout_s。"""

    def __init__(self, timeout_s: float):
        super().__init__(PLUGIN_TIMEOUT, "插件执行超过 timeout_s=%s 秒" % timeout_s)
        self.timeout_s = timeout_s


def _repo_root_from(start: Path) -> Path | None:
    cur = start.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / "phase0" / "timeline" / "timeline.py").is_file():
            return candidate
    return None


def repo_root_if_any() -> Path | None:
    """源码仓库根：优先 MNX_REPO_ROOT，否则从当前目录向上找 phase0/timeline/timeline.py。

    与 desktop/src-tauri/src/main.rs 的 repo_root_if_any / runtime_roots 同一口径；
    安装态引擎在 <资源目录>/engine/ 下，向上找不到仓库根，改走应用数据目录。
    """
    env_root = os.environ.get("MNX_REPO_ROOT")
    if env_root:
        root = Path(env_root).resolve()
        if (root / "phase0" / "timeline" / "timeline.py").is_file():
            return root
    cwd_root = _repo_root_from(Path.cwd())
    if cwd_root is not None:
        return cwd_root
    # 直接以脚本路径启动时：仅当脚本所在根带仓库标记才认作源码态，
    # 避免把安装态随包引擎 <安装目录>/resources/engine 误判成仓库根。
    script_root = Path(__file__).resolve().parents[2]
    if (script_root / "phase0" / "timeline" / "timeline.py").is_file() and (
        (script_root / "POSITION.md").is_file() or (script_root / ".git").exists()
    ):
        return script_root
    return None


def app_data_dir() -> Path:
    """应用数据目录（安装态）：Windows 为 %APPDATA%\\<identifier>。"""
    if os.name == "nt" or os.environ.get("APPDATA"):
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_IDENTIFIER
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_IDENTIFIER
    return Path.home() / ".local" / "share" / APP_IDENTIFIER


def workspace_dir() -> Path:
    """可写工作区：源码态是仓库根；安装态是应用数据目录下的 workspace/。"""
    repo = repo_root_if_any()
    if repo is not None:
        return repo
    return app_data_dir() / WORKSPACE_DIR_NAME


def plugin_state_path() -> Path:
    """启停表落点：开发态 phase0/timeline/out/plugin-state.json；安装态 workspace/plugin-state.json。"""
    repo = repo_root_if_any()
    if repo is not None:
        return repo / DEV_STATE_REL
    return app_data_dir() / WORKSPACE_DIR_NAME / STATE_FILE_NAME


def _empty_state() -> dict:
    return {"protocol": PLUGIN_PROTOCOL, "plugins": {}}


def load_state(path: str | Path | None = None) -> dict:
    state_path = Path(path) if path is not None else plugin_state_path()
    if not state_path.is_file():
        return _empty_state()
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PluginStateError("读取启停表失败：%s" % exc) from exc
    if not isinstance(data, dict):
        raise PluginStateError("启停表顶层必须是 JSON 对象")
    if data.get("protocol") not in SUPPORTED_PROTOCOLS:
        raise PluginStateError("启停表 protocol 不受支持：%r" % (data.get("protocol"),))
    plugins = data.get("plugins")
    if not isinstance(plugins, dict):
        raise PluginStateError("启停表 plugins 必须是对象")
    for plugin_id, entry in plugins.items():
        if not isinstance(plugin_id, str) or not plugin_id:
            raise PluginStateError("启停表 plugins 键必须是非空字符串")
        if not isinstance(entry, dict):
            raise PluginStateError("启停表 plugins[%s] 必须是对象" % plugin_id)
        if "enabled" in entry and not isinstance(entry["enabled"], bool):
            raise PluginStateError("启停表 plugins[%s].enabled 必须是布尔" % plugin_id)
    return data


def save_state(state: dict, path: str | Path | None = None) -> None:
    state_path = Path(path) if path is not None else plugin_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def set_plugin_enabled(plugin_id: str, enabled: bool, path: str | Path | None = None) -> dict:
    """只写启停表，绝不写回插件声明文件；未改动的项保持原样。"""
    if not isinstance(plugin_id, str) or not plugin_id:
        raise PluginStateError("plugin_id 必须是非空字符串")
    if not isinstance(enabled, bool):
        raise PluginStateError("enabled 必须是布尔")
    state = load_state(path)
    state.setdefault("plugins", {})[plugin_id] = {"enabled": enabled}
    save_state(state, path)
    return state


def read_declaration(path: str | Path) -> dict:
    declaration_path = Path(path)
    try:
        spec = json.loads(declaration_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PluginRejected(PLUGIN_CONTRACT_INVALID, "读取插件声明失败：%s" % exc) from exc
    except json.JSONDecodeError as exc:
        raise PluginRejected(PLUGIN_CONTRACT_INVALID, "插件声明不是合法 JSON：%s" % exc) from exc
    if not isinstance(spec, dict):
        raise PluginRejected(PLUGIN_CONTRACT_INVALID, "插件声明顶层必须是 JSON 对象")
    return spec


def check_protocol(spec: dict, plugin_id: str | None = None, kind: str | None = None) -> str:
    """协议缺失或不支持一律拒绝 PLUGIN_PROTOCOL_UNSUPPORTED，不设旧版兼容分支。"""
    if not isinstance(spec, dict):
        raise PluginRejected(PLUGIN_CONTRACT_INVALID, "插件声明顶层必须是 JSON 对象", plugin_id, kind)
    protocol = spec.get("protocol")
    if protocol not in SUPPORTED_PROTOCOLS:
        raise PluginRejected(
            PLUGIN_PROTOCOL_UNSUPPORTED,
            "插件协议缺失或不受支持：%r（支持 %s）" % (protocol, ", ".join(SUPPORTED_PROTOCOLS)),
            plugin_id if isinstance(plugin_id, str) else spec.get("id"),
            kind if isinstance(kind, str) else spec.get("kind"),
        )
    return protocol


def default_enabled_of(spec: dict, plugin_id: str | None = None, kind: str | None = None) -> bool:
    value = spec.get("default_enabled")
    if not isinstance(value, bool):
        raise PluginRejected(
            PLUGIN_CONTRACT_INVALID,
            "声明缺少布尔 default_enabled（启停表未记录时必须读它）",
            plugin_id if isinstance(plugin_id, str) else spec.get("id"),
            kind if isinstance(kind, str) else spec.get("kind"),
        )
    return value


def resolve_enabled(plugin_id: str, spec: dict, state: dict | None = None,
                    state_path: str | Path | None = None) -> bool:
    default = default_enabled_of(spec, plugin_id, spec.get("kind") if isinstance(spec, dict) else None)
    table = state if state is not None else load_state(state_path)
    entry = (table.get("plugins") or {}).get(plugin_id)
    if isinstance(entry, dict) and isinstance(entry.get("enabled"), bool):
        return entry["enabled"]
    return default


def reject_record(plugin_id: str | None, kind: str | None, code: str, message: str) -> dict:
    text = str(message).replace("\r", " ").replace("\n", " ")
    return {
        "plugin_id": plugin_id,
        "kind": kind,
        "status": "failed",
        "error_code": code,
        "message": text[:300],
    }


def call_with_timeout(fn, timeout_s: float | None, *args, **kwargs):
    """在守护线程中执行插件调用，超时抛 PluginTimeoutError，异常原样抛出。"""
    timeout = DEFAULT_CALL_TIMEOUT_S if timeout_s is None else float(timeout_s)
    if timeout <= 0:
        raise PluginRejected(PLUGIN_CONTRACT_INVALID, "timeout_s 必须为正数")
    box: dict = {}

    def runner():
        try:
            box["result"] = fn(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 - 交回调用方按失败隔离处理
            box["exc"] = exc

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise PluginTimeoutError(timeout)
    if "exc" in box:
        raise box["exc"]
    return box.get("result")
