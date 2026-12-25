# -*- coding: utf-8 -*-
"""trace_check —— 结论留痕的缺字段拒绝器（A4-3）。

判据 owner：`docs/留痕字段.md` 第 4 节（交叉规则 1–6）与第 8.2 节（拒绝码表）。
本模块只做两件事：
1. 形状与交叉规则：五个字段齐不齐、数组空不空、指纹覆盖全不全、`run_at` 带不带偏移；
2. 文件真伪：`fingerprint[].sha256` 是否等于文件字节、`data[].rows/first/last` 是否等于文件自身数出来的值
   （口径见第 8.4 节：数文件自身，不数「参与结论的那部分」）。

拒绝就是拒绝，不是 warning：任一条不满足即 `TraceRejected`，不修复、不补默认值、不写占位。

用法：
    python -m omninexus.trace_check data/trace_sample.json [更多文件 ...]
退出码：0 全过（含 -h/--help）；1 有拒绝项或读取失败；2 未给文件（用法错误）。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

TOP_FIELDS = ("data", "fingerprint", "params", "rules", "run_at")

# 拒绝码表：owner 是 docs/留痕字段.md 第 8.2 节（本表与那一节逐条对应，改一处必须回写另一处，R3）
REJECT_CODES = {
    "TRACE-101": "顶层缺必填字段（data / fingerprint / params / rules / run_at），或顶层不是对象",
    "TRACE-102": "顶层字段类型不符：data / fingerprint / rules 须为数组，params 须为对象",
    "TRACE-103": "必填集合为空：data、rules、fingerprint 至少一条，params 至少一个键",
    "TRACE-111": "data 行形状不合法：缺 role / path / rows / first / last，或取值不合规",
    "TRACE-112": "data 行与文件自身对不上：rows / first / last 须数文件，不数派生序列",
    "TRACE-113": "数据地址读不到：路径不存在、越出仓库根，或首列数不出日期行数",
    "TRACE-121": "fingerprint 行形状不合法：缺 path / sha256，或 sha256 不是 64 位小写十六进制",
    "TRACE-122": "fingerprint 覆盖不全：data[].path ∪ rules[].file 有文件没记指纹",
    "TRACE-123": "fingerprint 有重复项：同一 path 记了多次",
    "TRACE-124": "fingerprint 与磁盘字节不符：sha256 对不上，或文件读不到",
    "TRACE-131": "rules 行形状不合法：缺 id / file / line，或 line 不是从 1 起的整数",
    "TRACE-132": "规则指针读不到：规则文件不存在，或行号越出文件行数",
    "TRACE-141": "run_at 不是带时区偏移的 ISO 8601（无偏移即拒收）",
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_OFFSET_RE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")


class TraceRejected(ValueError):
    """一条结论的留痕缺项时抛出；`findings` 是拒绝码列表，供调用方与测试逐项核对。"""

    def __init__(self, findings: list[dict]):
        self.findings = findings
        self.codes = [f["code"] for f in findings]
        lines = [f"[{f['code']}] {f['where']}: {f['message']}" for f in findings]
        super().__init__(f"trace 被拒绝（{len(findings)} 项）：\n" + "\n".join(lines))


def _finding(code: str, where: str, message: str) -> dict:
    return {"code": code, "where": where, "message": message}


def _is_date(value) -> bool:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _resolve(root: Path, rel: str) -> Path | None:
    """trace 里的路径一律相对仓库根；绝对路径或跳出仓库根都按「读不到」处理。"""
    candidate = Path(rel)
    if candidate.is_absolute():
        return None
    target = (root / candidate).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def _file_rows_dates(path: Path) -> tuple[int, str, str] | None:
    """数文件自身的行数与首末日期（第 8.4 节裁决口径）。

    首列按日期解析，与 `omninexus/run_chain.py` 的 `_data_ref` 同一读法；
    数不出日期索引就返回 None（账本类来源怎么填空，见留痕字段第 8.3 节，本期不支持）。
    """
    try:
        idx = pd.read_csv(path, index_col=0, parse_dates=True).index
    except Exception:
        return None
    if not isinstance(idx, pd.DatetimeIndex) or len(idx) == 0 or idx.isna().all():
        return None
    return len(idx), idx.min().date().isoformat(), idx.max().date().isoformat()


def check_trace(trace, root: str | Path | None = None) -> list[dict]:
    """逐条核对一个 trace 对象，返回全部拒绝项（空列表＝通过）。

    一次收齐所有缺项，不在第一条就停——报错要给全，改的时候才能一次改完。
    """
    root = Path(root) if root is not None else ROOT
    findings: list[dict] = []

    def add(code: str, where: str, message: str) -> None:
        findings.append(_finding(code, where, message))

    if not isinstance(trace, dict):
        add("TRACE-101", "trace", "顶层必须是 JSON 对象")
        return findings

    for key in TOP_FIELDS:
        if key not in trace:
            add("TRACE-101", key, f"缺必填字段 {key}（五项一个不能少）")

    for key in ("data", "fingerprint", "rules"):
        value = trace.get(key)
        if value is not None and not isinstance(value, list):
            add("TRACE-102", key, f"{key} 必须是数组")
    params = trace.get("params")
    if params is not None:
        if not isinstance(params, dict):
            add("TRACE-102", "params", "params 必须是对象")
        elif not params:
            add("TRACE-103", "params", "params 为空；至少要有一个本次实际代入的键")

    data_list = trace.get("data") if isinstance(trace.get("data"), list) else []
    if "data" in trace and isinstance(trace["data"], list) and not data_list:
        add("TRACE-103", "data", "data 为空；至少要有一份数据地址")

    data_paths: list[str] = []
    for i, row in enumerate(data_list):
        where = f"data[{i}]"
        if not isinstance(row, dict):
            add("TRACE-111", where, "data 的每一项必须是对象")
            continue
        missing = [k for k in ("role", "path", "rows", "first", "last") if k not in row]
        if missing:
            add("TRACE-111", where, "缺必填键 " + "、".join(missing))
        role = row.get("role")
        if "role" in row and (not isinstance(role, str) or not role.strip()):
            add("TRACE-111", where, "role 必须是非空字符串")
        path = row.get("path")
        if not isinstance(path, str) or not path.strip():
            if "path" in row:
                add("TRACE-111", where, "path 必须是非空字符串")
            continue
        data_paths.append(path)

        rows = row.get("rows")
        rows_ok = isinstance(rows, int) and not isinstance(rows, bool) and rows >= 0
        if "rows" in row and not rows_ok:
            add("TRACE-111", where, f"rows 必须是非负整数，收到 {rows!r}")
        first, last = row.get("first"), row.get("last")
        for name, value in (("first", first), ("last", last)):
            if name in row and not _is_date(value):
                add("TRACE-111", where, f"{name} 必须是真实的 YYYY-MM-DD 日期，收到 {value!r}")
        if _is_date(first) and _is_date(last) and first > last:
            add("TRACE-111", where, "first 晚于 last")

        target = _resolve(root, path)
        if target is None:
            add("TRACE-113", where, f"path 必须是仓库内的相对路径：{path}")
            continue
        if not target.is_file():
            add("TRACE-113", where, f"文件不存在：{path}")
            continue
        counted = _file_rows_dates(target)
        if counted is None:
            add("TRACE-113", where,
                f"文件首列数不出日期行数：{path}（表格类来源之外暂不支持，见留痕字段 8.3）")
            continue
        if rows_ok and rows != counted[0]:
            add("TRACE-112", where,
                f"rows={rows}，文件自身 {counted[0]} 行（第 8.4 节口径：数文件）")
        if _is_date(first) and first != counted[1]:
            add("TRACE-112", where, f"first={first}，文件自身首行日期 {counted[1]}")
        if _is_date(last) and last != counted[2]:
            add("TRACE-112", where, f"last={last}，文件自身末行日期 {counted[2]}")

    fp_list = trace.get("fingerprint") if isinstance(trace.get("fingerprint"), list) else []
    if "fingerprint" in trace and isinstance(trace["fingerprint"], list) and not fp_list:
        add("TRACE-103", "fingerprint", "fingerprint 为空；被引用的每个文件都要有指纹")

    fp_paths: list[str] = []
    for i, row in enumerate(fp_list):
        where = f"fingerprint[{i}]"
        if not isinstance(row, dict):
            add("TRACE-121", where, "fingerprint 的每一项必须是对象")
            continue
        path, sha = row.get("path"), row.get("sha256")
        if not isinstance(path, str) or not path.strip():
            add("TRACE-121", where, "path 必须是非空字符串")
            continue
        fp_paths.append(path)
        sha_ok = isinstance(sha, str) and bool(_SHA256_RE.match(sha))
        if not sha_ok:
            add("TRACE-121", where, f"sha256 必须是 64 位小写十六进制，收到 {sha!r}")
        target = _resolve(root, path)
        if target is None or not target.is_file():
            add("TRACE-124", where, f"指纹指向的文件读不到：{path}")
        elif sha_ok:
            actual = hashlib.sha256(target.read_bytes()).hexdigest()
            if sha != actual:
                add("TRACE-124", where, f"sha256 与磁盘字节不符（文件实际 {actual}）")

    for path, count in Counter(fp_paths).items():
        if count > 1:
            add("TRACE-123", "fingerprint", f"同一 path 出现 {count} 次：{path}")

    rules_list = trace.get("rules") if isinstance(trace.get("rules"), list) else []
    if "rules" in trace and isinstance(trace["rules"], list) and not rules_list:
        add("TRACE-103", "rules", "rules 为空；至少要指到一条规则")

    rule_files: list[str] = []
    for i, row in enumerate(rules_list):
        where = f"rules[{i}]"
        if not isinstance(row, dict):
            add("TRACE-131", where, "rules 的每一项必须是对象")
            continue
        missing = [k for k in ("id", "file", "line") if k not in row]
        if missing:
            add("TRACE-131", where, "缺必填键 " + "、".join(missing))
        rule_id = row.get("id")
        if "id" in row and (not isinstance(rule_id, str) or not rule_id.strip()):
            add("TRACE-131", where, "id 必须是非空字符串")
        line = row.get("line")
        line_ok = isinstance(line, int) and not isinstance(line, bool) and line >= 1
        if "line" in row and not line_ok:
            add("TRACE-131", where, f"line 必须是从 1 起的整数，收到 {line!r}")
        file = row.get("file")
        if not isinstance(file, str) or not file.strip():
            if "file" in row:
                add("TRACE-131", where, "file 必须是非空字符串")
            continue
        rule_files.append(file)
        target = _resolve(root, file)
        if target is None or not target.is_file():
            add("TRACE-132", where, f"规则文件读不到：{file}")
            continue
        if line_ok:
            total = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
            if line > total:
                add("TRACE-132", where, f"line={line} 越界，{file} 只有 {total} 行")

    if isinstance(trace.get("fingerprint"), list):
        uncovered = sorted((set(data_paths) | set(rule_files)) - set(fp_paths))
        if uncovered:
            add("TRACE-122", "fingerprint",
                "以下文件没有指纹：" + "、".join(uncovered))

    run_at = trace.get("run_at")
    if "run_at" in trace:
        if not isinstance(run_at, str) or not _OFFSET_RE.search(run_at):
            add("TRACE-141", "run_at", f"必须带时区偏移（如 +09:00 或 Z），收到 {run_at!r}")
        else:
            try:
                dt.datetime.fromisoformat(run_at.replace("Z", "+00:00"))
            except ValueError:
                add("TRACE-141", "run_at", f"不是可解析的 ISO 8601 时刻：{run_at!r}")

    return findings


def assert_trace(trace, root: str | Path | None = None) -> dict:
    """通过则原样返回 trace；缺任一项即抛 `TraceRejected`（拒绝，不是 warning）。"""
    findings = check_trace(trace, root=root)
    if findings:
        raise TraceRejected(findings)
    return trace


def check_file(path: str | Path, root: str | Path | None = None) -> list[dict]:
    """读一份 trace JSON 文件并核对；JSON 本身读不了时抛 OSError / JSONDecodeError。"""
    trace = json.loads(Path(path).read_text(encoding="utf-8"))
    return check_trace(trace, root=root)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or any(a in ("-h", "--help") for a in args):
        print("用法：python -m omninexus.trace_check <trace.json> [更多 ...]")
        print("判据：docs/留痕字段.md 第 4 节（交叉规则）与第 8.2 节（拒绝码表）")
        return 2 if not args else 0

    ok = True
    for path in args:
        try:
            findings = check_file(path)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"{path}：读取失败 —— {exc}")
            ok = False
            continue
        if not findings:
            print(f"{path}：通过（五个字段齐全，交叉规则 1–6 全过）")
            continue
        ok = False
        print(f"{path}：拒绝（{len(findings)} 项）")
        for f in findings:
            print(f"  [{f['code']}] {f['where']}: {f['message']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
