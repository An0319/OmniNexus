# -*- coding: utf-8 -*-
"""AI 操作员插件通用执行器（共用层：加载、权限拒绝、超时、输出校验）。

契约见 contracts/plugin_ai_operator.md。硬约束：
- 只读：任务必须标 read_only=true 且路径落在声明白名单内；请求写/网络/越界路径一律拒绝；
- 失败响亮：所有失败路径都返回带 error_code 与 message 的对象，不静默回退、不返回部分结果；
- 换操作员只换声明路径，本文件不改；不按语言写分支。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from phase0.timeline import plugin_state  # noqa: E402

MAX_STDERR = 400
ALLOWED_TRANSPORTS = {"stdio_command"}
ALLOWED_FAILURE_POLICY = {
    "timeout": {"fail_closed"},
    "nonzero_exit": {"fail_closed"},
    "invalid_json": {"reject"},
    "permission_violation": {"reject"},
}
RESULT_REQUIRED = ("task_id", "op", "path", "read_only")
INPUT_REQUIRED_ALLOWED = {"task_id", "op", "path", "read_only", "params"}
INPUT_FIELDS = {"task_id": str, "op": str, "path": str, "read_only": bool}


class OperatorLoadError(Exception):
    """声明文件不符合契约（OP_LOAD）。"""


def _repo_path(rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise OperatorLoadError("路径必须是非空字符串")
    if rel.startswith(("/", "\\")) or ":" in rel or "\\" in rel:
        raise OperatorLoadError("路径必须是仓库相对 POSIX 路径：" + repr(rel))
    if ".." in Path(rel).parts:
        raise OperatorLoadError("路径不得包含 '..'：" + repr(rel))
    target = (ROOT / rel).resolve()
    try:
        target.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise OperatorLoadError("路径越出仓库：" + repr(rel)) from exc
    return target


def load_operator(path: str | Path, *, state_path: str | Path | None = None) -> tuple[dict, Path]:
    plugin_path = Path(path)
    if not plugin_path.is_absolute():
        plugin_path = (ROOT / plugin_path).resolve()
    try:
        spec = plugin_state.read_declaration(plugin_path)
    except plugin_state.PluginRejected as exc:
        raise OperatorLoadError(exc.message) from exc
    plugin_state.check_protocol(spec, plugin_path.stem, "ai_operator")
    plugin_state.default_enabled_of(spec, plugin_path.stem, "ai_operator")
    if spec.get("kind") != "ai_operator":
        raise OperatorLoadError("kind 必须为 ai_operator")
    if spec.get("schema_version") != 1:
        raise OperatorLoadError("schema_version 必须为 1")
    if spec.get("id") != plugin_path.stem:
        raise OperatorLoadError("id 与文件名 stem 不一致")
    if not isinstance(spec.get("name"), str) or not spec["name"]:
        raise OperatorLoadError("缺少 name")
    state = plugin_state.load_state(state_path)
    if not plugin_state.resolve_enabled(spec["id"], spec, state):
        raise plugin_state.PluginRejected(
            plugin_state.PLUGIN_DISABLED,
            "操作员在 plugin-state.json 中被禁用：" + spec["id"],
            spec["id"], "ai_operator",
        )
    if spec.get("transport") not in ALLOWED_TRANSPORTS:
        raise OperatorLoadError("transport 只允许 stdio_command")
    command = spec.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
        raise OperatorLoadError("command 必须是非空字符串数组")
    for token in command:
        if token.startswith(("/", "\\")) or ":" in token:
            raise OperatorLoadError("command 不允许绝对路径（用 {python}/{repo} 占位符）：" + token)
        if token not in {"{python}", "{repo}"} and "/" not in token and "\\" not in token:
            continue
        if token.startswith("{") and token.endswith("}"):
            if token not in {"{python}", "{repo}"}:
                raise OperatorLoadError("未知占位符：" + token)
            continue
        target = _repo_path(token)
        if not target.is_file():
            raise OperatorLoadError("command 指向的文件不存在：" + token)
    timeout_s = spec.get("timeout_s")
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s <= 0 or timeout_s > 300:
        raise OperatorLoadError("timeout_s 必须是 (0, 300] 内的数字")

    perms = spec.get("permissions")
    if not isinstance(perms, dict):
        raise OperatorLoadError("缺少 permissions")
    if perms.get("read_only") is not True:
        raise OperatorLoadError("permissions.read_only 必须为 true")
    if perms.get("write") is not False:
        raise OperatorLoadError("permissions.write 必须为 false")
    if perms.get("network") is not False:
        raise OperatorLoadError("permissions.network 必须为 false")
    paths = perms.get("paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
        raise OperatorLoadError("permissions.paths 必须是非空字符串数组")
    for rel in paths:
        target = _repo_path(rel)
        if not target.is_file():
            raise OperatorLoadError("permissions.paths 指向的文件不存在：" + rel)

    in_contract = spec.get("input_contract")
    if not isinstance(in_contract, dict) or not isinstance(in_contract.get("required"), list):
        raise OperatorLoadError("input_contract.required 必须是数组")
    required_in = in_contract["required"]
    if not all(isinstance(x, str) and x for x in required_in):
        raise OperatorLoadError("input_contract.required 只能包含非空字符串")
    if not set(RESULT_REQUIRED).issubset(set(required_in)):
        raise OperatorLoadError("input_contract.required 必须包含 task_id/op/path/read_only")
    if not set(required_in).issubset(INPUT_REQUIRED_ALLOWED):
        raise OperatorLoadError("input_contract.required 含契约外字段")

    out_contract = spec.get("output_contract")
    if not isinstance(out_contract, dict):
        raise OperatorLoadError("缺少 output_contract")
    succ = out_contract.get("success_required")
    err = out_contract.get("error_required")
    if not isinstance(succ, list) or not {"ok", "result"}.issubset(set(succ)):
        raise OperatorLoadError("output_contract.success_required 必须包含 ok 与 result")
    if not isinstance(err, list) or not {"ok", "error_code", "message"}.issubset(set(err)):
        raise OperatorLoadError("output_contract.error_required 必须包含 ok/error_code/message")

    policy = spec.get("failure_policy")
    if not isinstance(policy, dict):
        raise OperatorLoadError("缺少 failure_policy")
    for key, allowed in ALLOWED_FAILURE_POLICY.items():
        if policy.get(key) not in allowed:
            raise OperatorLoadError("failure_policy.%s 只允许 %s" % (key, sorted(allowed)))
    return spec, plugin_path


def _failure(operator_id: str | None, task_id, code: str, message: str) -> dict:
    return {
        "ok": False,
        "operator_id": operator_id,
        "task_id": task_id,
        "error_code": code,
        "message": message,
    }


def _check_task(task: dict, spec: dict) -> str | None:
    if not isinstance(task, dict):
        return "任务必须是 JSON 对象"
    for key in RESULT_REQUIRED:
        if key not in task:
            return "任务缺少必填字段：" + key
    for key, typ in INPUT_FIELDS.items():
        val = task.get(key)
        if typ is bool:
            if not isinstance(val, bool):
                return "任务字段 %s 必须是布尔" % key
        elif not isinstance(val, str) or not val:
            return "任务字段 %s 必须是非空字符串" % key
    if task.get("read_only") is not True:
        return "任务必须标 read_only=true"
    if task.get("write") or task.get("network"):
        return "任务请求了写或网络权限，v1 只接受只读任务"
    if "params" in task and not isinstance(task["params"], dict):
        return "任务 params 必须是对象"
    try:
        target = _repo_path(task["path"])
    except OperatorLoadError as exc:
        return str(exc)
    allowed = set()
    for rel in spec["permissions"]["paths"]:
        allowed.add(_repo_path(rel))
    if target not in allowed:
        return "任务路径不在操作员 permissions.paths 白名单内：" + task["path"]
    if not target.is_file():
        return "任务路径不是文件：" + task["path"]
    return None


def gate_operator(path: str | Path, *, state_path: str | Path | None = None) -> tuple[dict, Path]:
    """加载前门禁：只读声明 JSON 与引用文件，不导入任何代码。"""
    return load_operator(path, state_path=state_path)


def _run_task_loaded(spec: dict, operator_id: str, task: dict, task_id) -> dict:
    problem = _check_task(task, spec)
    if problem:
        return _failure(operator_id, task_id, "OP_PERMISSION_DENIED", problem)

    command = []
    for token in spec["command"]:
        if token == "{python}":
            command.append(sys.executable)
        elif token == "{repo}":
            command.append(str(ROOT))
        else:
            command.append(token)
    timeout_s = float(spec["timeout_s"])
    try:
        proc = subprocess.run(
            command,
            input=json.dumps(task, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=timeout_s,
            cwd=str(ROOT),
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return _failure(operator_id, task_id, "OP_TIMEOUT", "适配器超过 timeout_s=%s 秒" % timeout_s)
    except OSError as exc:
        return _failure(operator_id, task_id, "OP_EXEC_ERROR", "适配器无法启动：%s" % exc)

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().replace("\r", " ").replace("\n", " ")[:MAX_STDERR]
        return _failure(operator_id, task_id, "OP_NONZERO_EXIT", "适配器退出码 %d：%s" % (proc.returncode, stderr))

    raw = (proc.stdout or "").strip()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return _failure(operator_id, task_id, "OP_INVALID_JSON", "适配器输出不是合法 JSON：%s" % exc)
    if not isinstance(payload, dict) or not isinstance(payload.get("ok"), bool):
        return _failure(operator_id, task_id, "OP_BAD_OUTPUT", "适配器输出缺少布尔字段 ok")
    if payload["ok"]:
        if not isinstance(payload.get("result"), dict):
            return _failure(operator_id, task_id, "OP_BAD_OUTPUT", "成功输出缺少对象 result")
        return {"ok": True, "operator_id": operator_id, "task_id": task_id, "result": payload["result"]}
    error_code = payload.get("error_code")
    message = payload.get("message")
    if not isinstance(error_code, str) or not error_code or not isinstance(message, str):
        return _failure(operator_id, task_id, "OP_BAD_OUTPUT", "失败输出缺少 error_code / message")
    return {"ok": False, "operator_id": operator_id, "task_id": task_id, "error_code": error_code, "message": message}


def run_task(operator_path: str | Path, task: dict, *, state_path: str | Path | None = None) -> dict:
    task_id = task.get("task_id") if isinstance(task, dict) else None
    try:
        spec, _path = load_operator(operator_path, state_path=state_path)
    except plugin_state.PluginRejected as exc:
        return _failure(None, task_id, exc.code, exc.message)
    except OperatorLoadError as exc:
        return _failure(None, task_id, "OP_LOAD", str(exc))
    operator_id = spec["id"]
    try:
        return _run_task_loaded(spec, operator_id, task, task_id)
    except Exception as exc:  # noqa: BLE001 - 执行期失败隔离
        return _failure(
            operator_id, task_id, plugin_state.PLUGIN_RUNTIME_ERROR,
            "%s: %s" % (type(exc).__name__, exc),
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI 操作员插件通用执行器（只读）")
    parser.add_argument("--operator", required=True, help="操作员声明 JSON 路径")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--task", help="任务 JSON 字符串")
    group.add_argument("--task-file", help="任务 JSON 文件路径")
    args = parser.parse_args(argv)
    try:
        if args.task_file:
            task = json.loads(Path(args.task_file).read_text(encoding="utf-8"))
        else:
            task = json.loads(args.task)
    except (OSError, json.JSONDecodeError) as exc:
        payload = _failure(None, None, "OP_BAD_INPUT", "任务 JSON 无法解析：%s" % exc)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    payload = run_task(args.operator, task)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
